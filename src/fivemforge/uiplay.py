"""Plays a scenario against a resource's NUI page: FiveM's side of the page, the steps, and what is measured on the way.

A scenario is JSON next to the resource's tests (tests/ui/*.json):

    {"title": "Buy two items", "callbacks": {"buy": {"reply": {"ok": true}, "after": 300, "send": [{"action": "balance", "value": 40}]}},
     "steps": [{"send": {"action": "open"}}, {"see": "#shop"}, {"click": "text=Buy"}, {"called": "buy", "with": {"item": "bread"}},
               {"shot": "bought"}, {"press": "Escape"}, {"gone": "#shop"}]}

With "live": true the messages come from the resource's own client script, running in the simulator with the server, and the
page's callbacks go back to it: {"command": "shop"} instead of "send". `VERBS` lists every step.
"""

from __future__ import annotations

import base64
import json
import queue
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import frameworks, simbuild, simrun, uihost, uishot
from .resources import Resource
from .uishot import Reply
from .util import NO_WINDOW, PKG, ForgeError, dumps, load_json, short

UI = PKG / "ui"
SIZES = [(1920, 1080), (1280, 720), (3440, 1440), (3840, 2160)]
RATES = (60, 144, 240)

VERBS = {
    "send": "a message for the page, as SendNUIMessage sends it",
    "command": "live: run a client command, such as the one that opens the page",
    "lua": "live: Lua with `player` and `sim` of the test API",
    "load": "loading screen: progress up to this fraction, `over` milliseconds",
    "wait": "milliseconds",
    "click": "left click on a target",
    "hover": "mouse over a target",
    "drag": "drag a target `by` [x, y] pixels, or `to` another target",
    "scroll": "mouse wheel over a target, `by` pixels",
    "type": "text, `into` a target",
    "press": "a key: Escape, ArrowDown, Tab, Shift+Tab, a; `times`",
    "hold": "a key, held for `over` milliseconds (500)",
    "down": "a key goes down and stays down",
    "up": "a key goes up again",
    "rightclick": "right click on a target",
    "touch": "a tap with a finger on a target",
    "swipe": "a quick stroke over a target, `by` [x, y] pixels",
    "pad": "a button of the controller, as Page sends it: up, down, left, right, accept, back, previous, next",
    "play": "games of the kit: let the demo player play for so many milliseconds, at once",
    "sound": "a sound was played since the last step that asked: click, open, close, error, success, or a file name",
    "see": "a target, or a list, is visible",
    "gone": "a target, or a list, is not visible",
    "text": "{target: text it must contain}",
    "focused": "the target has keyboard focus",
    "called": "a callback was called, `with` these fields, `times` in total",
    "not_called": "a callback was not called",
    "js": "an expression in the page that must be truthy",
    "shot": "take a picture and check the layout",
}
FOCUSED = ("click", "type", "press", "drag", "hover", "scroll", "hold", "down", "up", "rightclick", "touch", "swipe", "play")
WAIT = 6000  # milliseconds a step waits for what it needs; long, because a busy PC is no reason to call a page broken
EXTRA = {"over", "by", "to", "into", "times", "with", "within", "note"}
PAD = ("up", "down", "left", "right", "accept", "back", "previous", "next")
NUMBER = (int, float)
# What a value must be: (test, words for the message). A verb that is not here takes a string; `send` and `with` take anything.
VALUES = {
    **dict.fromkeys(("load", "wait", "over", "times", "within", "play"), (lambda v: isinstance(v, NUMBER) and not isinstance(v, bool) and v >= 0, "a number")),
    **dict.fromkeys(("see", "gone"), (lambda v: all(isinstance(x, str) for x in (v if isinstance(v, list) else [v])), "a target or a list of targets")),
    **dict.fromkeys(("type", "shot"), (lambda v: isinstance(v, (str, *NUMBER)), "a text")),
    "text": (lambda v: isinstance(v, dict) and not any(isinstance(x, (dict, list)) for x in v.values()), 'an object: {"#title": "words it must contain"}'),
    **dict.fromkeys(("send", "with", "note"), (lambda v: True, "")),
}
STRING = (lambda v: isinstance(v, str), "a text")
BY = {
    "drag": (lambda v: isinstance(v, list) and len(v) == 2 and all(isinstance(x, NUMBER) for x in v), "two numbers, [x, y] in pixels"),
    "scroll": (lambda v: isinstance(v, NUMBER), "a number of pixels"),
}
BY["swipe"] = BY["drag"]
VALUES["pad"] = (lambda v: v in PAD, f"one of {', '.join(PAD)}")
WORLD = {"items", "jobs", "files", "convars", "sql"}  # what Sim.new takes and JSON can hold
LIVE = {"players", "lua", "framework", *WORLD}
REPLY = {"reply", "after", "status", "send", "never"}
TOP = {"title", "page", "live", "focus", "handover", "callbacks", "steps", "radar", "languages", "closes", "blur"}

# FiveM's table (NUISchemeHandler.cpp). Whatever is missing there is served as text/html.
MIME = {
    "html": "text/html",
    "htm": "text/html",
    "css": "text/css",
    "js": "application/javascript",
    "mjs": "application/javascript",
    "json": "application/json",
    "map": "application/json",
    "svg": "image/svg+xml",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
    "apng": "image/apng",
    "bmp": "image/bmp",
    "woff": "font/woff",
    "woff2": "font/woff2",
    "ttf": "font/ttf",
    "otf": "font/otf",
    "wasm": "application/wasm",
    "mp3": "audio/mpeg",
    "ogg": "audio/ogg",
    "oga": "audio/ogg",
    "wav": "audio/wav",
    "weba": "audio/webm",
    "m4a": "audio/mp4",
    "mp4": "video/mp4",
    "webm": "video/webm",
    "ogv": "video/ogg",
    "txt": "text/plain",
    "xml": "text/xml",
    "csv": "text/csv",
    "bin": "application/octet-stream",
}
TEXT = {"html", "htm", "css", "js", "mjs", "svg"}


def radar_box(width: int, height: int) -> dict:
    """Fractions of the screen where the game draws the minimap at the default safe zone: always inside the centred 16:9 area."""
    wide = min(1.0, height * 16 / 9 / width)
    margin = 0.025
    return {
        "x": round((1 - wide) / 2 + wide * (margin - 0.0045), 5),
        "y": round(1 - margin + 0.002 - 0.188888, 5),
        "w": round(0.150 * wide, 5),
        "h": 0.188888,
    }


# ---- scenario files ---------------------------------------------------------------------------------------------------


def scenario(path: Path) -> dict:
    try:
        s = load_json(path)
    except ValueError as e:
        raise ForgeError(f"{path.name} is not valid JSON: {e}", "fix the file", next="fivemforge guide ui-scenarios") from e
    return checked(s, path.stem)


def checked(s: dict, name: str) -> dict:
    where = f"scenario {name}"
    hint = "fivemforge guide ui-scenarios"
    if not isinstance(s, dict) or not isinstance(s.get("steps"), list):
        raise ForgeError(f"{where} has no steps", 'a scenario is {"title": "..", "steps": [..]}', next=hint)
    if set(s) - TOP:
        raise ForgeError(f"{where}: unknown field {sorted(set(s) - TOP)[0]!r}", f"fields: {', '.join(sorted(TOP))}", next=hint)
    live = s.get("live")
    if isinstance(live, dict) and set(live) - LIVE:
        raise ForgeError(f"{where}: unknown field {sorted(set(live) - LIVE)[0]!r} in live", f"fields: {', '.join(sorted(LIVE))}", next=hint)
    for cb, rows in (s.get("callbacks") or {}).items():
        for r in rows if isinstance(rows, list) else [rows]:
            if not isinstance(r, dict) or set(r) - REPLY:
                raise ForgeError(
                    f"{where}: callback {cb!r} needs an object with {', '.join(sorted(REPLY))}", f'"{cb}": {{"reply": {{"ok": true}}}}', next=hint
                )
    for i, step in enumerate(s["steps"], 1):
        verbs = [k for k in step if k in VERBS] if isinstance(step, dict) else []
        if len(verbs) != 1 or set(step) - set(VERBS) - EXTRA:
            bad = sorted(set(step) - set(VERBS) - EXTRA) if isinstance(step, dict) else []
            raise ForgeError(
                f"{where}, step {i}: " + (f"unknown field {bad[0]!r}" if bad else "a step has exactly one verb"),
                f"verbs: {', '.join(VERBS)}",
                next=hint,
            )
        if verbs[0] in ("drag", "swipe") and "by" not in step and not (verbs[0] == "drag" and "to" in step):
            raise ForgeError(f"{where}, step {i}: {verbs[0]!r} needs `by`", f'{{"{verbs[0]}": "#window", "by": [120, 0]}}', next=hint)
        for key, value in step.items():
            fits, words = BY.get(verbs[0], STRING) if key == "by" else VALUES.get(key, STRING)
            if not fits(value):
                raise ForgeError(f"{where}, step {i}: {key!r} is {short(dumps(value), 60)} and has to be {words}", f"{verbs[0]}: {VERBS[verbs[0]]}", next=hint)
        if verbs[0] in ("command", "lua") and not s.get("live"):
            raise ForgeError(
                f"{where}, step {i}: {verbs[0]!r} needs the resource's scripts", 'add "live": true to the scenario, or use "send"', next=hint
            )
    return {"name": name, "title": name.replace("_", " ").replace("-", " "), **s}


def scenarios_of(res: Resource) -> list[Path]:
    return sorted((res.path / "tests" / "ui").glob("*.json"))


# ---- the resource's scripts, live ----------------------------------------------------------------------------------------


class Live:
    """A simulator process that stays up: sim/nui.lua."""

    def __init__(self, plan: dict, page: str, size: tuple[int, int], options: dict):
        exe = simbuild.require()
        self.folder = tempfile.TemporaryDirectory(prefix="fivemforge-")
        pf = simrun.write_plan({**plan, "mode": "nui", "page": page}, self.folder.name)
        self.proc = subprocess.Popen(
            [str(exe), "run", str(simrun.SIM / "main.lua"), str(pf)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
        )
        self.lines: queue.Queue = queue.Queue()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        self.focus, self.keep, self.blur, self.closed, self.errors, self.at = [False, False], False, False, False, [], time.monotonic()
        w, h = size
        box = radar_box(w, h)
        # What the client script measures must match the screen the page is on.
        setup = (
            f"sim:mock('GetActiveScreenResolution', function() return nil, {w}, {h} end, 'client')\n"
            f"sim:mock('GetScriptGfxPosition', function(x, y) return nil, {box['x']} + (x + 0.0045) * {box['w']} / 0.150, {box['y']} + (y - 0.002 + 0.188888) end, 'client')\n"
            f"sim:mock('GetAspectRatio', function() return {w / h} end, 'client')\n"
        )
        self.out = self.ask({"op": "start", "players": options.get("players", 1), "setup": setup, "lua": options.get("lua"),
                             "world": {k: v for k, v in options.items() if k in WORLD}}, 60)

    def _read(self) -> None:
        for line in self.proc.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def ask(self, request: dict, timeout: float = 30) -> dict:
        self.proc.stdin.write((dumps(request) + "\n").encode("utf-8"))
        self.proc.stdin.flush()
        while True:
            try:
                line = self.lines.get(timeout=timeout)
            except queue.Empty:
                raise ForgeError(f"the simulator did not answer {request['op']!r} in {timeout:.0f} s", "a client script loops without Wait") from None
            if line is None:
                raise ForgeError("the simulator stopped", "run `fivemforge boot` on the resource; it shows the reason")
            if line.startswith(b"{"):
                break
        r = json.loads(line)
        self.focus, self.keep, self.closed = r.get("focus") or [False, False], bool(r.get("keep")), bool(r.get("loadingDone"))
        self.blur = bool(r.get("blur"))
        self.errors += r.get("errors") or []
        if r.get("fail"):
            raise ForgeError(f"live {request['op']}: {r['fail']}", "check the step, or the script it runs")
        return r

    def close(self) -> None:
        try:
            self.proc.stdin.write(b'{"op":"quit"}\n')
            self.proc.stdin.close()
            self.proc.wait(5)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()
            self.proc.wait(5)
        self.reader.join(2)
        self.proc.stdout.close()
        self.folder.cleanup()


def live_plan(res: Resource, options: dict, libs: list[str], framework: str | None) -> dict:
    from .staging import plan as planned
    from .staging import world

    _, found, plan = planned(str(res.path), libs, framework or options.get("framework"))
    if plan["missing"]:
        raise ForgeError(
            f"{res.name} depends on {', '.join(plan['missing'])}, not found",
            frameworks.missing_hint(plan["missing"]) or "pass --lib <folder that holds them>",
        )
    return {**world(plan, set()), "targets": {r.name: True for r in found}}  # with the convars of the server it stands in


# ---- one scenario at one size ------------------------------------------------------------------------------------------


class Failure(Exception):
    pass


class Play:
    def __init__(
        self,
        browser: uishot.Browser,
        res: Resource,
        others: dict[str, Resource],
        s: dict,
        size: tuple[int, int],
        *,
        first: bool,
        edition: str = "legacy",
        online: bool = False,
        plan: dict | None = None,
        reduced: bool = False,
        contrast: bool | None = None,
        hz: int = 0,
        host: str | None = None,
        look: str | None = None,
        scene: str | None = None,
    ):
        self.hz, self.host, self.look = hz, host, look
        self.scene, self.own_scene = uihost.scene(scene)
        self.checks_contrast = first if contrast is None else contrast
        self.heard = 0
        self.after: dict[str, bytes] = {}  # hz: each picture a moment later
        self.res, self.others, self.s, self.size, self.first, self.edition, self.online = res, others, s, size, first, edition, online
        self.loading = s.get("page") == "loadscreen"
        self.page = res.manifest.first("loadscreen" if self.loading else "ui_page")
        self.frame = "loadingScreen" if self.loading else res.name
        self.packed = res.client_files()
        listed = {f for v in res.manifest.values("file") for f in res.expand(v)}
        self.private = {f["rel"] for f in res.script_files("client", others) if f["owner"] == res.name} - listed
        strict = (res.manifest.first("nui_callback_strict_mode") or "").lower()
        self.strict = strict == "true" or (edition != "legacy" and strict != "false")
        self.calls: list[dict] = []
        self.requests: list[dict] = []
        self.sent: list[dict] = []
        self.shots: list[dict] = []
        self.findings: list[dict] = []
        self.failure = None
        self.cost: dict = {}
        self.used: dict[str, int] = {}
        self.waiting: dict[int, tuple] = {}
        self.answered: dict[str, list] = {}  # callback: [url, answers given at once]
        self.live, self.step, self.lost, self.escape = None, 0, [], None
        steps = [next(k for k in x if k in VERBS) for x in s["steps"]]
        self.focus = s.get("focus", any(v in FOCUSED for v in steps))
        self.blurred = bool(s.get("blur"))  # the game behind the page: said by the scenario, or done by the live scripts
        self.radar = radar_box(*size) if s.get("radar", not self.focus and not self.loading) else None
        self.browser, self.plan, self.reduced = browser, plan, reduced

    # FiveM's side of the network
    def answer(self, r: dict) -> Reply | None:
        u = urlsplit(r["url"])
        host, path = u.hostname or "", unquote(u.path)
        if host == "nui-game-internal":
            if self.own_scene and path.rsplit("/", 1)[-1] == self.scene:
                return Reply(200, self.own_scene, MIME[self.scene.rsplit(".", 1)[-1]])
            f = UI / path.rsplit("/", 1)[-1]
            return Reply(200, f.read_bytes(), MIME[f.suffix[1:]]) if f.suffix in (".html", ".webp") and f.is_file() else Reply(404, b"", "text/html")
        if r["method"] == "OPTIONS":
            return Reply(204)
        if host.startswith("cfx-nui-"):
            return self.file(host[8:], path, r)
        if "." not in host:
            return self.callback(host, path.lstrip("/"), r)
        self.requests.append({"url": r["url"], "why": "remote", "type": r["type"]})
        return None

    def resource(self, host: str) -> Resource | None:  # a browser lower-cases host names; FiveM compares without case
        if host == self.res.name.lower():
            return self.res
        return next((r for n, r in self.others.items() if n.lower() == host), None)

    def file(self, host: str, path: str, r: dict) -> Reply:
        rel, res = path.lstrip("/"), self.resource(host)
        if rel == "forge-host.html" and self.host:
            return Reply(200, uihost.host_page(self.host, self.frame, self.url()).encode("utf-8"), "text/html; charset=utf-8")
        ext = rel.rsplit(".", 1)[-1].lower()
        if res is None:
            self.requests.append({"url": r["url"], "why": f"resource {host} is not here", "type": r["type"]})
            return Reply(404, b"", "text/html")
        packed = self.packed if res is self.res else res.client_files()
        disk = res.path / rel
        why = None
        if not disk.resolve().is_relative_to(res.path.resolve()) or not disk.is_file():
            why = "missing"
        elif rel not in packed:
            same = next((f for f in packed if f.lower() == rel.lower()), None)
            why = f"wrong case, the file is {same}" if same else "not in files{}"
        elif res is self.res and rel in self.private:
            why = "a client script; FiveM does not hand those to pages unless files{} lists them too"
        if rel == "favicon.ico":
            return Reply(404, b"", "text/html")
        if why and self.look and res is self.res and uihost.look_file(self.look, rel):
            why, disk = None, uihost.look_file(self.look, rel)  # a font only the other look has
        if why:
            self.requests.append({"url": r["url"], "why": why, "type": r["type"], "file": rel, "resource": res.name})
            return Reply(404, b"", "text/html")
        if self.look and res is self.res:
            disk = uihost.look_file(self.look, rel) or disk
        body = disk.read_bytes()
        if ext in TEXT:  # a normal Chromium has no nui:// scheme
            body = body.replace(b"nui://", b"https://cfx-nui-")
        kind = MIME.get(ext, "text/html")  # as FiveM does; avif, ico, opus and flac work all the same
        return Reply(200, body, kind + ("; charset=utf-8" if kind in ("text/html", "text/css", "application/javascript") else ""))

    def callback(self, host: str, name: str, r: dict) -> Reply:
        body = r.get("postData")
        try:
            data = json.loads(body) if body else None
        except ValueError:
            data = {"not JSON": body[:200]}
        call = {"name": name, "data": data, "n": len(self.calls), "step": self.step}
        res = self.resource(host)
        if res is not self.res:
            call["resource"] = host
        self.calls.append(call)
        blocked = self.resource(host) is not self.res and (self.strict if res is None else self._strict(res))
        reply = self.refuse(call) if blocked else self.ask_script(call) if self.live and (res is self.res or res is None) else self.scripted(call)
        if not reply.after:
            self.answered.setdefault(name, [r["url"], 0])[1] += 1
        return reply

    def refuse(self, call: dict) -> Reply:
        call["status"] = 403 if self.edition != "legacy" else 404
        return Reply(call["status"], b"")

    def scripted(self, call: dict) -> Reply:
        name = call["name"]
        rows = (self.s.get("callbacks") or {}).get(name)
        if rows is None:
            call["reply"] = "default {}"
            return Reply(200, b"{}")
        rows = rows if isinstance(rows, list) else [rows]
        i = self.used.get(name, 0)
        self.used[name] = i + 1
        row = rows[min(i, len(rows) - 1)]
        wait = (row.get("after") or 0) / 1000
        for m in row.get("send") or []:
            self.tab.wire.later(wait + 0.02, lambda m=m: self.send(m))
        call["reply"] = row.get("reply")
        return Reply(row.get("status", 200), dumps(row.get("reply")).encode("utf-8"), after=-1 if row.get("never") else wait)

    def _strict(self, res: Resource) -> bool:
        own = (res.manifest.first("nui_callback_strict_mode") or "").lower()
        return own == "true" or (self.edition != "legacy" and own != "false")

    def arrived(self, name: str) -> None:
        """Let the page work through an answer that is on its way, so that the next step does not overtake it."""
        url, n = self.answered.get(name, ("", 0))
        if n:
            code = f"performance.getEntriesByType('resource').filter(e => e.name === {json.dumps(url)}).length >= {n}"
            self.tab.until(lambda: self.tab.eval(code, self.frame), 0.6, self.tick)
            self.tab.eval("new Promise(r => setTimeout(r, 0))", self.frame)

    def ask_script(self, call: dict) -> Reply:
        r = self.live.ask({"op": "callback", "id": call["n"], "resource": self.res.name, "name": call["name"], "data": call["data"]})
        if r.get("missing"):
            call["status"] = 404
            return Reply(404, b"")
        got = self.absorb(r)
        if call["n"] in got:
            return self.script_reply(call, got[call["n"]])
        # The script waits for something: the request is answered from tick().
        reply = Reply(200, b"", after=-1)
        self.waiting[call["n"]] = (call, reply)
        return reply

    def script_reply(self, call: dict, a: dict) -> Reply:
        if a.get("empty"):
            call["reply"] = "cb() without a value: never answered"
            return Reply(after=-1)
        call["reply"] = json.loads(a["value"])
        return Reply(200, a["value"].encode("utf-8"))

    def absorb(self, r: dict) -> dict[int, dict]:
        """Hand the script's messages to the page; returns the answers to callbacks by their number."""
        for text in (r.get("loading") if self.loading else r.get("messages")) or []:
            self.post(text)
        self.tab.wire.post(
            "Runtime.evaluate", {"expression": f"nui.focus({json.dumps(self.frame)}, {str(any(self.live.focus)).lower()})"}, self.tab.session
        ) if any(self.live.focus) != self._had_focus else None
        self._had_focus = any(self.live.focus)
        if self.live.blur != self.blurred:
            self.blurred = self.live.blur
            self.tab.wire.post("Runtime.evaluate", {"expression": f"nui.blur({str(self.blurred).lower()})"}, self.tab.session)
        return {a["id"]: a for a in r.get("answers") or []}

    def pause(self, seconds: float) -> None:
        """Wait: real time, or with `hz` exactly that much of the page's own time."""
        if self.hz:
            left = round(seconds * 1000)
            while left > 0:
                self.tick(min(left, 50))
                left -= 50
        else:
            self.tab.sleep(seconds, self.tick)

    def tick(self, virtual: int = 50) -> None:
        """Virtual time follows real time while the page is being watched; with `hz` it goes in steps of the same length."""
        if self.hz:
            if self.tab.frame(self.frame):
                self.tab.eval(f"__forge.run({virtual})", self.frame, timeout=60)
            if self.live:
                self.live_advance(virtual)
            return
        if not self.live:
            return
        now = time.monotonic()
        ms = int((now - self.live.at) * 1000)
        if ms < 16:
            return
        self.live.at = now
        self.live_advance(min(ms, 1000))

    def live_advance(self, ms: int) -> None:
        for n, a in self.absorb(self.live.ask({"op": "advance", "ms": ms})).items():
            if n in self.waiting:
                call, held = self.waiting.pop(n)
                self.tab.release(held, self.script_reply(call, a))

    def send(self, message) -> None:
        self.post(dumps(self.fill(message)))

    def fill(self, v):
        """ "$radar.x" and friends become this screen's numbers."""
        if isinstance(v, dict):
            return {k: self.fill(x) for k, x in v.items()}
        if isinstance(v, list):
            return [self.fill(x) for x in v]
        m = re.fullmatch(r"\$radar\.([xywh])", v) if isinstance(v, str) else None
        return radar_box(*self.size)[m[1]] if m else v

    def post(self, text: str) -> None:
        # A message belongs to the callback before it in the same step, otherwise to the step.
        self.sent.append(
            {"message": text, "step": self.step, "call": self.calls[-1]["n"] if self.calls and self.calls[-1]["step"] == self.step else None}
        )
        text = text.replace("nui://", "https://cfx-nui-")
        self.tab.wire.post("Runtime.evaluate", {"expression": f"nui.send({json.dumps(self.frame)}, {json.dumps(text)})"}, self.tab.session)

    # steps
    def ask(self, code: str, *args):
        return self.tab.eval(f"__forge.{code}({', '.join(json.dumps(a) for a in args)})", self.frame)

    def expect(self, test, message, within: float = WAIT):
        if not self.tab.until(test, within / 1000, self.tick):
            raise Failure(message() if callable(message) else message)

    @staticmethod
    def way(a: dict, b: dict) -> list[float]:
        return [b["x"] - a["x"], b["y"] - a["y"]]

    def aim(self, want: str, step: dict) -> dict:
        if self.live:
            self.expect(
                lambda: self.live.focus[1], "the page has no mouse: the script did not call SetNuiFocus(true, true)", step.get("within", WAIT)
            )
        self.tab.until(lambda: self.ask("sees", want), step.get("within", WAIT) / 1000, self.tick)
        at = self.ask("locate", want)
        if "x" not in at:
            raise Failure(
                f"{want} is {'in the page but not visible' if at['found'] else 'not in the page'}; controls on screen: {', '.join(at['near']) or 'none'}"
            )
        for _ in range(20):  # a click on something that still slides would miss it
            self.tab.sleep(0.035, self.tick)
            last, at = at, self.ask("locate", want)
            if "x" not in at or (at["x"], at["y"]) == (last["x"], last["y"]):
                break
        if "x" not in at:
            raise Failure(f"{want} disappeared before the click")
        if at["covered"]:
            raise Failure(f"{want} is covered by {at['covered']}; a click lands there")
        return at

    def do(self, step: dict) -> None:
        verb = next(k for k in step if k in VERBS)
        v, tab, within = step[verb], self.tab, step.get("within", WAIT)
        if verb == "send":
            self.send(v)
        elif verb == "command":
            self.absorb(self.live.ask({"op": "command", "line": v}))
        elif verb == "lua":
            self.absorb(self.live.ask({"op": "lua", "code": v}))
        elif verb == "load":
            self.load(float(v), step.get("over", 1500))
        elif verb == "wait":
            self.pause(v / 1000)
        elif verb == "hold":
            self.keyboard()
            tab.key(v, "down")
            self.pause(step.get("over", 500) / 1000)
            tab.key(v, "up")
        elif verb in ("down", "up"):
            self.keyboard()
            tab.key(v, verb)
        elif verb == "pad":
            self.send({"action": "pad", "data": v})
        elif verb == "play":
            self.expect(lambda: self.ask("play", v), "no game of the kit with a demo player is running: `play` needs kit/arcade.js, `demo` in the game and a round that has begun", within)
        elif verb == "sound":
            self.expect(lambda: v in self.ask("sounds")[self.heard :], lambda: f"no sound {v!r}; heard: {', '.join(dict.fromkeys(self.ask('sounds')[self.heard :])) or 'nothing'}", within)
            self.heard = len(self.ask("sounds"))
        elif verb in ("click", "hover", "drag", "scroll", "rightclick", "touch", "swipe"):
            at = self.aim(v, step)
            if verb == "click":
                tab.click(at["x"], at["y"])
            elif verb == "rightclick":
                tab.click(at["x"], at["y"], "right")
            elif verb == "touch":
                tab.touch(at["x"], at["y"])
            elif verb == "hover":
                tab.move(at["x"], at["y"])
            elif verb == "scroll":
                tab.wheel(at["x"], at["y"], step.get("by", 300))
            else:
                k = self.size[1] / 1080
                by = [x * k for x in step["by"]] if "by" in step else self.way(at, self.aim(step["to"], step))
                tab.drag(at["x"], at["y"], *by, 3 if verb == "swipe" else 8)
        elif verb == "type":
            if step.get("into"):
                at = self.aim(step["into"], step)
                tab.click(at["x"], at["y"])
            self.keyboard()
            tab.type(str(v))
        elif verb == "press":
            self.keyboard()
            for _ in range(step.get("times", 1)):
                tab.key(v)
                self.pause(0.02)
        elif verb == "see":
            for want in v if isinstance(v, list) else [v]:
                self.expect(lambda want=want: self.ask("sees", want), f"{want} did not become visible", within)
        elif verb == "gone":
            for want in v if isinstance(v, list) else [v]:
                self.expect(lambda want=want: not self.ask("sees", want), f"{want} is still visible", within)
        elif verb == "text":
            for want, text in v.items():
                self.expect(
                    lambda want=want, text=text: str(text).lower() in (self.ask("text", want) or "").lower(),
                    lambda want=want, text=text: f"{want} says {self.ask('text', want)!r}, expected {text!r}",
                    within,
                )
        elif verb == "focused":
            self.expect(lambda: self.ask("focused", v), lambda: f"keyboard focus is on {self.ask('active') or 'nothing'}, expected {v}", within)
        elif verb == "called":
            want, times = step.get("with"), step.get("times")

            def hits():
                return [c for c in self.calls if c["name"] == v and (want is None or _part(c["data"], want))]

            self.expect(
                lambda: len(hits()) == times if times else hits(),
                lambda: (
                    f"callback {v!r} "
                    + (
                        f"was called {len(hits())} times, expected {times}"
                        if times and hits()
                        else "was called with " + short(dumps([c["data"] for c in self.calls if c["name"] == v][-1]), 200)
                        if any(c["name"] == v for c in self.calls)
                        else f"was not called; called: {', '.join(dict.fromkeys(c['name'] for c in self.calls)) or 'none'}"
                    )
                ),
                within,
            )
            self.arrived(v)
        elif verb == "not_called":
            tab.sleep(0.15, self.tick)
            if any(c["name"] == v for c in self.calls):
                raise Failure(f"callback {v!r} was called with {short(dumps(next(c for c in self.calls if c['name'] == v)['data']), 200)}")
        elif verb == "js":
            self.expect(lambda: tab.eval(v, self.frame), f"not true: {short(v, 200)}", within)
        elif verb == "shot":
            self.shot(str(v))

    def keyboard(self) -> None:
        if self.live:
            self.expect(lambda: self.live.focus[0], "the page has no keyboard: the script did not call SetNuiFocus(true, ...)")

    def load(self, to: float, over: float) -> None:
        """The events of a real join, in their order, up to a fraction."""
        start, types = getattr(self, "loaded", 0.0), ["INIT_BEFORE_MAP_LOADED", "INIT_AFTER_MAP_LOADED", "INIT_SESSION"]
        names = [
            "CGtaAnimManager",
            "CDecalManager",
            "CWeaponMgr",
            "CStreaming",
            "CTrain",
            "CVehicleModelInfo",
            "CPopulationStreaming",
            "CExtraContentWrapper",
            "CNetwork",
            "CAudioScriptAudioEntity",
        ]
        n = max(4, int(over / 60))
        for i in range(1, n + 1):
            f = start + (to - start) * i / n
            stage = types[min(2, int(f * 3))]
            if stage != getattr(self, "stage", None):
                self.stage = stage
                self.send({"eventName": "startInitFunction", "type": stage})
                self.send({"eventName": "startInitFunctionOrder", "type": stage, "order": 1, "count": 40})
                if stage == types[1]:
                    self.send({"eventName": "startDataFileEntries", "count": 60})
            self.send({"eventName": "initFunctionInvoking", "type": stage, "name": names[i % len(names)], "idx": i, "count": 40})
            if stage == types[1]:
                self.send({"eventName": "onDataFileEntry", "name": f"dlc_pack_{i}/setup2.xml", "type": 9, "isNew": True})
            self.send({"eventName": "loadProgress", "loadFraction": round(f, 4)})
            self.tab.sleep(over / n / 1000, self.tick)
        self.loaded = to

    # pictures and measurements
    def settle(self) -> None:
        self.tab.eval("document.fonts.ready.then(() => __forge.frame())", self.frame)
        self.tab.until(
            lambda: (
                not self.tab.eval(
                    "document.getAnimations().some(a => a.playState === 'running' && a.effect?.getComputedTiming().endTime < 1500)", self.frame
                )
            ),
            1.6,
            self.tick,
        )

    def shot(self, name: str) -> None:
        self.settle()
        w, h = self.size
        minimum = 9 if h < 1000 else 11
        if self.hz:  # only to compare the same moment at other rates
            self.tab.eval("document.getAnimations().forEach(a => { try { a.finish() } catch { a.cancel() } })", self.frame)
            self.shots.append({"name": name, "size": f"{self.hz} Hz", "png": self.tab.shot(), "texts": {}, "frames": self.ask("frames")})
            self.pause(0.05)
            self.after[name] = self.tab.shot()
            return
        a = self.ask("audit", {"radar": self.radar, "minimum": minimum})
        self.shots.append({"name": name, "size": f"{w}x{h}", "png": self.tab.shot(), "texts": a["sizes"]})
        for f in a["found"]:
            self.findings.append({**f, "shot": name})
        if self.checks_contrast:
            self.contrast(name)
        if self.first:
            self.cost.setdefault("open", self.measure())

    def contrast(self, shot: str) -> None:
        for scene in dict.fromkeys((self.scene, "street-day.webp", "street-night.webp")):
            self.tab.eval(f"nui.game('{scene}')")
            self.tab.sleep(0.1, self.tick)
            # a text that is just fading in is not what players read
            self.tab.eval(
                "document.getAnimations().forEach(a => { if (a.playState === 'running' && a.playbackRate && a.effect?.getComputedTiming().endTime < 1500)"
                " a.finish() })",
                self.frame,
            )
            runs = self.ask("runs")
            shown = base64.b64encode(self.tab.shot()).decode()
            self.ask("bare", True)
            bare = base64.b64encode(self.tab.shot()).decode()
            self.ask("bare", False)
            for r, c in zip(runs, self.tab.eval(f"contrast({json.dumps(runs)}, '{shown}', '{bare}')", timeout=60)):
                need = 3.0 if r["size"] >= 24 * self.size[1] / 1080 or r["bold"] and r["size"] >= 18.6 * self.size[1] / 1080 else 4.5
                if c["ratio"] < need and not r["disabled"] and c["ink"] >= 8:
                    self.findings.append(
                        {
                            "rule": "contrast",
                            "el": r["el"],
                            "text": r["text"],
                            "ratio": c["ratio"],
                            "shot": shot,
                            "at": [round(r[k]) for k in "xywh"],
                            "message": f"contrast {c['ratio']}:1, needs {need}:1"
                            + (" over a dark scene" if "night" in scene else " over a bright scene" if "day" in scene else " over this scene"),
                        }
                    )
        self.tab.eval(f"nui.game('{self.scene}')")

    def idle(self) -> dict:
        """A closed page costs nothing. On a busy PC its start still runs on, so a page that seems to work is measured a second time."""
        first = self.measure()
        return min(first, self.measure(), key=lambda c: c["script_ms"] + c["paints"] + c["layouts"]) if first["script_ms"] > 5 or first["paints"] > 2 else first

    def measure(self, seconds: float = 1.0) -> dict:
        """Work the page does while nothing happens."""

        def metrics():
            return {m["name"]: m["value"] for m in self.tab.call("Performance.getMetrics")["metrics"]}

        a, frames = metrics(), self.ask("frames")
        fid = next((f for f, n in self.tab.frames.items() if n == self.frame), "")
        rows = self.tab.trace(seconds, self.tick)
        b = metrics()
        paints = sum(1 for r in rows if r.get("name") == "Paint" and ((r.get("args") or {}).get("data") or {}).get("frame") == fid)
        return {
            "paints": paints,
            "layouts": int(b["LayoutCount"] - a["LayoutCount"]),
            "script_ms": round((b["ScriptDuration"] - a["ScriptDuration"]) * 1000, 1),
            "moving": self.ask("animations"),
            "frames": self.ask("frames") - frames,
            "drawing": self.ask("took"),
        }

    def run(self) -> "Play":
        self._had_focus = False
        self.tab = uishot.Tab(self.browser, *self.size, self.answer)
        try:
            if self.reduced:
                self.tab.call("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]})
            options = {
                "name": self.frame,
                "handover": self.s.get("handover") or {},
                "languages": self.s.get("languages") or ["en-US"],
                "loading": self.loading,
                "hosted": bool(self.host),
                "game": self.scene if self.edition == "legacy" else None,
            }
            for name, word, value in (("clock.js", "HZ", self.hz or None), ("mock.js", "OPTIONS", options)):
                self.tab.before((UI / name).read_text(encoding="utf-8").replace(f"}})({word});", f"}})({json.dumps(value)});"))
            if uihost.app_script(self.host):
                self.tab.before(f"if (window.name === {json.dumps(self.frame)}) {{ {uihost.app_script(self.host)} }}")
            self.tab.goto("https://nui-game-internal/ui/root.html")
            self.tab.eval(f"nui.game('{self.scene}'), nui.blur({str(self.blurred).lower()})")
            if self.radar:
                self.tab.eval(f"nui.radar({json.dumps(self.radar)})")
            if self.plan:
                self.live = Live(self.plan, self.res.name, self.size, self.s["live"] if isinstance(self.s["live"], dict) else {})
                self.lost = [] if self.loading else self.live.out["messages"]  # nothing listens yet, in the game neither
            if self.host:
                self.tab.eval(f"nui.host({json.dumps(self.frame)}, 'https://cfx-nui-{uihost.HOSTS[self.host][0]}/forge-host.html')", timeout=30)
            else:
                self.tab.eval(f"nui.open({json.dumps(self.frame)}, {json.dumps(self.url())})", timeout=30)
            if not self.tab.until(
                lambda: (
                    self.tab.frame(self.frame)
                    and self.tab.eval("typeof __forge", self.frame) == "object"
                    and self.tab.eval("document.readyState", self.frame) == "complete"
                ),
                15,
            ):
                raise Failure(f"{self.page} did not load")
            if self.live:
                self.live.at = time.monotonic()
            elif self.focus:
                self.tab.eval(f"nui.focus({json.dumps(self.frame)}, true)")
            self.tab.sleep(0.15, self.tick)
            if self.first and not self.loading:
                self.start_content = self.ask("content")
                self.cost["closed"] = self.idle() if not self.start_content else None
            for i, step in enumerate(self.s["steps"], 1):
                self.step = i
                self.do(step)
            self.leave()
        except uishot.Silent:
            raise  # says nothing about the page: uireport.play tries again with a new browser
        except (Failure, RuntimeError, ForgeError) as e:
            self.failure = {"step": self.step, "message": str(e)}
            try:
                self.shots.append({"name": "failed", "size": f"{self.size[0]}x{self.size[1]}", "png": self.tab.shot(), "failed": True})
            except (ForgeError, RuntimeError, OSError):
                pass  # the reason above matters more than its picture
        finally:
            self.console = self.tab.console
            self.script_errors = self.live.errors if self.live else []
            if self.live:
                self.live.close()
            self.tab.close()
        return self

    def url(self) -> str:
        page = self.page if "://" in self.page else f"https://cfx-nui-{self.res.name}/{self.page.lstrip('/')}"
        return page.replace("nui://", "https://cfx-nui-")

    def leave(self) -> None:
        """Escape must close a page that took the focus, and give the focus back."""
        if self.loading or not self.focus or self.s.get("closes") is False or self.hz or self.host:
            return
        self.step += 1
        before = len(self.calls)
        what = "dialogs" if self.ask("dialogs") else "content"  # a HUD may stay when its dialog closes

        def closed():
            return not self.ask(what) and not (self.live and any(self.live.focus))

        for _ in range(4):  # a dialog on top may close first
            if closed():
                break
            self.tab.key("Escape")
            self.tab.until(closed, 3, self.tick)
        called = [c["name"] for c in self.calls[before:]]
        self.escape = {"closed": not self.ask(what), "callbacks": called}
        if self.live:
            self.escape["focus_released"] = not any(self.live.focus)
        if self.first and self.escape["closed"] and self.cost.get("closed"):
            seen = self.measure(), self.measure()  # the state a player has most of the time; the first second may still save or tidy up
            self.cost["closed"] = min(seen, key=lambda c: (c["paints"], c["script_ms"]))


def _part(a, b) -> bool:
    if isinstance(b, dict):
        return isinstance(a, dict) and all(k in a and _part(a[k], v) for k, v in b.items())
    if isinstance(b, list):
        return isinstance(a, list) and len(a) == len(b) and all(_part(x, y) for x, y in zip(a, b))
    return a == b
