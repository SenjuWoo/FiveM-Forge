"""Runs scenarios at every size, writes the pictures, and turns what happened into findings an agent can act on."""

from __future__ import annotations

import base64
import html
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import pictures, simbuild, simrun, uilive, uiplay, uishot, uisteps
from .resources import Resource
from .uishot import Reply
from .util import ForgeError, read_text, short, write_bytes, write_text

RATE = "move by time: position += speed * seconds since the last picture, or fixed steps as kit/arcade.js does: fivemforge guide games#speed"
LEVEL = {  # audit rules of ui/mock.js; what is not listed is an error
    "tiny": "warning",
    "wide": "warning",
    "radar": "warning",
    "mouse-only": "warning",
    "unnamed": "warning",
    "blur": "warning",
    "ring": "warning",
    "sideways": "warning",
    "reason": "warning",
    "empty": "info",
    "picture": "info",
    "ellipsis": "info",
}
FIX = {
    "blank": "send the message, or run the command, that opens the page before this picture; `see` proves that it is open",
    "cut": "let the box grow, wrap the text, or shorten it on purpose with text-overflow: ellipsis",
    "spill": "let the box grow with its text (min-width, wrap) instead of a fixed size",
    "offscreen": "size and place with the viewport: min(100%, ..), max-height with a scroll area",
    "covered": "nothing may lie over a control: check z-index and pointer-events",
    "overlap": "two texts share the same place: use the flow of a grid or flex box instead of absolute positions",
    "contrast": "darker plate behind the text, or a lighter text colour",
    "tiny": "nobody reads this from a sofa: use at least 12 px at 1080p, and scale with the screen height",
    "wide": "keep the UI in the centred 16:9 area on ultrawide, as the game does",
    "radar": "move it, or read the minimap anchor: fivemforge guide hud#minimap",
    "font": "ship the font file with the resource (files{}, @font-face)",
    "image": "put the file in the resource and in files{}",
    "scrollbar": "html, body { overflow: hidden } and a scroll area inside the panel",
    "mouse-only": "use <button>, or add tabindex and key handling",
    "unnamed": "give it a text or an aria-label",
    "blur": "Page.blur(true) blurs the game itself, or use a solid colour: fivemforge guide ui-looks#blur",
    "sideways": "nobody finds what is to the side: columns that may shrink, minmax(0, 1fr) and min-width: 0, let the text wrap or end in an ellipsis",
    "ring": "give the scroll area padding: .375rem and margin: -.375rem, or draw the line inside with a negative outline-offset",
    "reason": "say it next to the button or in its title: 'You have $20', 'Choose a colour first'",
    "empty": "make the window as big as what it holds, or say what belongs there",
    "picture": "`fivemforge vanilla icons` renders the props, weapons and vehicles of your game as pictures",
}


# ---- what the client scripts say ------------------------------------------------------------------------------------


def client_code(res: Resource) -> list[tuple[str, str]]:
    return [
        (f["rel"], read_text(Path(f["path"])))
        for f in res.script_files("client")
        if f["owner"] == res.name and not f.get("missing") and f["rel"].endswith((".lua", ".js"))
    ]


def registered(res: Resource) -> set[str] | None:
    """Callback names the client scripts register; None when that cannot be told from the text."""
    names, unknown = set(), any(v.endswith(".net.dll") for v in res.manifest.values("client_script"))
    for _, text in client_code(res):
        for m in re.finditer(
            r"\bRegister(?:NUICallback|NuiCallback|NuiCallbackType|NUICallbackType|RawNuiCallback)\s*\(\s*(?:(['\"`])([^'\"`$]+)\1)?", text
        ):
            if m[2]:
                names.add(m[2])
            else:
                unknown = True
    return None if unknown or not names else names


def commands(res: Resource) -> list[str]:
    out = []
    for _, text in client_code(res):
        out += [m[2] for m in re.finditer(r"\bRegisterCommand\s*\(\s*(['\"])([^'\"]+)\1", text)]
    return [c for c in dict.fromkeys(out) if not c.startswith("-")]


def actions(res: Resource) -> list[str]:
    out = []
    for _, text in client_code(res):
        for m in re.finditer(r"\bSend(?:NUI|Nui)Message\s*\(", text):
            out += re.findall(r"\b(?:action|type|event|name|eventName)['\"]?\]?\s*[=:]\s*['\"]([\w:.-]+)['\"]", text[m.end() : m.end() + 300])[:1]
    return list(dict.fromkeys(out))


def starter(res: Resource, loading: bool = False) -> dict:
    """The first scenario for a resource that has none: what its scripts allow, nothing invented."""
    if loading:
        return {
            "title": "A join",
            "page": "loadscreen",
            "handover": {"name": "Player"},
            "steps": [{"load": 0.35}, {"shot": "loading"}, {"load": 0.95}, {"shot": "nearly there"}],
        }
    cmds = commands(res)
    if cmds and simbuild.probe().get("ready"):
        return {"title": f"/{cmds[0]}", "live": True, "steps": [{"command": cmds[0]}, {"wait": 500}, {"shot": cmds[0]}]}
    names = sorted(actions(res), key=lambda n: not re.search("open|show|visible|toggle", n, re.I))
    if names:
        return {"title": names[0], "steps": [{"send": {"action": names[0]}}, {"wait": 500}, {"shot": names[0]}]}
    return {"title": "Start", "steps": [{"wait": 500}, {"shot": "start"}]}


# ---- running ---------------------------------------------------------------------------------------------------------


def play(
    res: Resource,
    others: list[Resource],
    scenarios: list[dict],
    sizes: list[tuple[int, int]],
    out: Path,
    *,
    exe: str | None = None,
    edition: str = "legacy",
    online: bool = False,
    libs: list[str] = (),
    framework: str | None = None,
    reduced: bool = False,
    record: Path | None = None,
    force: bool = False,
    own: bool = False,
    baseline=None,
    rates: tuple[int, ...] | None = None,
    host: str | None = None,
    look: str | None = None,
    scene: str | None = None,
) -> dict:
    by_name = simrun.Running(res, others, libs)
    plans = {
        s["name"]: uilive.live_plan(res, s["live"] if isinstance(s["live"], dict) else {}, list(libs), framework) for s in scenarios if s.get("live")
    }
    findings, rows, sheets, lone = _Findings(len(sizes)), [], [], 0
    smallest = min(range(len(sizes)), key=lambda i: sizes[i][1])
    known = registered(res)
    captured = set()
    if out.is_dir():  # only pictures an earlier run wrote; own: the folder is the forge's
        for f in out.glob("*.png"):
            old_diff = re.fullmatch(r"[\w-]+-[\w-]+-\d+x\d+\.diff\.png", f.name) and pictures.ours(f)
            if old_diff or (re.fullmatch(r"sheet-.+|.+-\d+x\d+", f.stem) and (own or pictures.ours(f))):
                f.unlink()
        for f in out.glob("*.png"):
            if any(f.stem.startswith((f"sheet-{_file(s['name'])}", f"{_file(s['name'])}-")) for s in scenarios):
                pictures.claim(f, force)
    browser, silent = uishot.start(exe, online, edition), None
    try:
        for s in scenarios:

            shown = by_name[s["page"]] if s.get("page", "loadscreen") != "loadscreen" else res

            how = {"edition": edition, "online": online, "plan": plans.get(s["name"]), "reduced": reduced, "host": host, "look": look, "scene": scene}

            def one(i: int) -> uiplay.Play:
                p = uiplay.Play(browser, shown, by_name, s, sizes[i], first=i == 0, contrast=i in (0, smallest), **how).run()
                if shown is not res:  # the page is somebody else's work: only what the script did with it counts
                    p.findings, p.console, p.requests, p.calls, p.lost, p.cost, p.escape = [], [], [], [], [], {}, None
                return p

            def every(at_once: int) -> tuple[list[uiplay.Play], list[Path]]:
                with ThreadPoolExecutor(min(at_once, len(sizes))) as pool:
                    done = list(pool.map(one, range(len(sizes))))
                if silent:  # the PC is short of time: a step that waited too long gets a second chance before it counts
                    done = [one(i) if p.failure else p for i, p in enumerate(done)]
                return done, _sheets(browser, res, s, done, out)

            try:
                plays, made = every(1 if silent else 4)
            except uishot.Silent as e:
                if silent:
                    raise _gave_up(res, s, e) from e
                silent = e
                browser.close()
                browser = uishot.start(exe, online, edition)
                try:
                    plays, made = every(1)
                except uishot.Silent as again:
                    raise _gave_up(res, s, again) from again
            for p in plays:
                for shot in p.shots:
                    lone += 1
                    path = out / f"{_file(s['name'])}-{_file(shot['name'])}-{shot['size']}.png"
                    write_bytes(path, pictures.signed(shot["png"]))
                    captured.add(path.name)
            rows.append(_summary(s, plays))
            _collect(findings, s, plays, known)
            drawn = plays[0].cost.get("open") or {}
            if not plays[0].failure and shown is res and (rates or rates is None and drawn.get("frames", 0) > 20):
                rows[-1]["speed"] = _speed(browser, findings, s, rates or uiplay.RATES, lambda hz, browser=browser, shown=shown, s=s, how=how: uiplay.Play(browser, shown, by_name, s, (1280, 720), first=False, hz=hz, **how).run())
            sheets += made
            if record and not plays[0].failure and s.get("live"):
                write_text(record, written(recorded(s, plays[0])) + "\n")
        engine = {"browser": browser.version, "major": browser.major}
        if baseline:
            comparison = baseline.compare(browser, out, captured, force)
    finally:
        browser.close()
    found = findings.rows()
    report = {
        "ok": all(r["ok"] for r in rows) and not any(f["level"] == "error" for f in found),
        "resource": res.name,
        "look_at": [str(p) for p in sheets],
        "scenarios": rows,
        "findings": found,
        "pictures": lone,
        "folder": str(out),
    }
    if silent:
        report["browser_restarted"] = f"{silent}; a new browser did it, one size at a time"
    if baseline:
        report["comparison"] = comparison
        report["ok"] = report["ok"] and comparison["ok"]
    client = uishot.CLIENT_CHROMIUM[edition]
    if engine["major"] > client + 1:
        report["engine"] = (
            f"{engine['browser']} is newer than Chromium {client} of the client on GTA V {edition.capitalize()}: newer CSS and JavaScript pass here and fail in the game. "
            f"`{uishot.BUILDS[edition].setup}` installs the same version"
        )
    return report


def _speed(browser: uishot.Browser, findings: "_Findings", s: dict, rates: tuple[int, ...], run) -> dict:
    """The same moments at other picture rates. What moves by the picture and not by the clock is somewhere else then."""
    plays = {hz: run(hz) for hz in dict.fromkeys((60, *rates))}
    base, out = plays.pop(60), {}
    if base.failure:
        return {"not_compared": f"with a clock of its own the page did not get to step {base.failure['step']}: {short(base.failure['message'], 160)}"}
    tab = browser.tab(400, 300, base.answer)
    try:
        tab.goto("https://nui-game-internal/ui/root.html")

        def apart(a: bytes, b: bytes) -> float:
            return tab.eval(f"differ('{base64.b64encode(a).decode()}', '{base64.b64encode(b).decode()}')", timeout=60)

        for hz, p in plays.items():
            if p.failure:
                out[f"{hz} Hz"] = "stops at step " + str(p.failure["step"])
                findings.add("error", "speed", f"at {hz} pictures a second the scenario fails at step {p.failure['step']}, at 60 it passes: {short(p.failure['message'], 160)}", fix=RATE)
                continue
            worst = 0.0
            for a, b in zip(base.shots, p.shots):
                moved, off = apart(a["png"], base.after[a["name"]]), apart(a["png"], b["png"])
                worst = max(worst, off)
                if off > max(0.004, moved * 2.5):
                    findings.add("error", "speed", f"after the same time the page looks different at {hz} pictures a second than at 60: it moves by the picture, not by the clock", shot=a["name"], fix=RATE)
            out[f"{hz} Hz"] = "same" if worst <= 0.004 else f"{worst:.1%} of the picture differs"
    finally:
        tab.close()
    return out


def _gave_up(res: Resource, s: dict, e: ForgeError) -> ForgeError:
    return ForgeError(
        f"the browser stopped answering twice in scenario {s['name']}: {e}",
        "either a script of the page never yields (a `while` without `await`), or this PC has no time left for a browser: "
        "close what else runs, then play this scenario alone",
        next=f"fivemforge ui {res.path.as_posix()} {s['name']} --size 1280x720",
    )


def _file(name: str) -> str:
    return re.sub(r"[^\w-]+", "-", name).strip("-").lower() or "shot"


class _Findings:
    """One row per problem, however many sizes, pictures and elements show it."""

    def __init__(self, sizes: int):
        self.by, self.total = {}, sizes

    def add(
        self, level: str, rule: str, message: str, *, el: str = "", text: str = "", size: str = "", shot: str = "", fix: str = "", rank: float = 0
    ) -> None:
        key = (
            (rule, message)
            if rule == "font" or not el
            else (rule, el)
            if rule == "contrast"
            else (rule, el, re.sub(r"\d+", "#", text), re.sub(r"[\d.]+", "#", message))
        )
        row = self.by.get(key)
        if row is None or rank > row["rank"]:
            row = self.by[key] = {
                "level": level,
                "rule": rule,
                "message": message,
                "el": el,
                "text": text,
                "fix": fix,
                "shot": shot,
                "rank": rank,
                "sizes": (row or {}).get("sizes", []),
            }
        if size and size not in row["sizes"]:
            row["sizes"].append(size)

    def rows(self) -> list[dict]:
        order = ["error", "warning", "info"]
        got = sorted(self.by.values(), key=lambda r: (order.index(r["level"]), r["rule"]))
        fixes, out = set(), []
        for r in got:
            row = {k: r[k] for k in ("level", "rule", "message", "el", "text", "shot", "sizes") if r[k]}
            if len(r["sizes"]) == self.total:  # nothing to tell
                row.pop("sizes")
            if r["fix"] and r["fix"] not in fixes:  # once is enough
                fixes.add(r["fix"])
                row["fix"] = r["fix"]
            out.append(row)
        return out


def _collect(out: _Findings, s: dict, plays: list, known: set[str] | None) -> None:
    for p in plays:
        size = f"{p.size[0]}x{p.size[1]}"
        for f in p.findings:
            rank = 1 / f["ratio"] if "ratio" in f else 0  # the worst place speaks for all of them
            out.add(
                LEVEL.get(f["rule"], "error"),
                f["rule"],
                f["message"],
                el=f["el"],
                text=f.get("text") or "",
                size=size,
                shot=f["shot"],
                fix=FIX.get(f["rule"], ""),
                rank=rank,
            )
        for c in p.console:
            if c["level"] == "log" or "from the audio device" in c["text"]:  # the second is this PC, busy or without a loudspeaker
                continue
            at = re.sub(r"^https?://cfx-nui-[^/]+/", "", c["url"]) + (f":{c['line']}" if c["line"] > 0 else "")
            out.add(c["level"], "console", short(c["text"].split("\n")[0], 220) + (f" ({at})" if at.strip(":0") else ""), size=size)
        for r in p.requests:
            if r["why"] == "remote":
                out.add(
                    "error",
                    "remote",
                    f"loads {short(r['url'], 140)} from the internet",
                    size=size,
                    fix="ship the file with the resource: a remote file can vanish, change, or track your players",
                )
            else:
                fix = (
                    f"add '{r.get('file')}' to files {{}} in fxmanifest.lua"
                    if "not in files" in r["why"]
                    else "check the path; the page's own files need relative paths"
                )
                out.add("error", "request", f"{r.get('file') or short(r['url'], 140)}: {r['why']}", size=size, fix=fix)
        for c in p.calls:
            name = c["name"]
            if c.get("resource"):
                blocked = c.get("status") in (403, 404)
                out.add(
                    "error" if blocked else "info",
                    "callback",
                    f"calls {name!r} of another resource ({c['resource']})" + ("; blocked by its callback strict mode" if blocked else ""),
                    size=size,
                    fix="call your own client script; it can use an export or event of the other resource" if blocked else "",
                )
            elif c.get("status") == 404 and p.live or known is not None and name not in known and not p.live:
                out.add(
                    "error",
                    "callback",
                    f"no client script registers the callback {name!r}",
                    size=size,
                    fix=f"RegisterNUICallback('{name}', function(data, cb) ... cb({{}}) end)",
                )
            elif isinstance(c.get("reply"), str) and c["reply"].startswith("cb()"):
                out.add(
                    "error",
                    "callback",
                    f"{name!r}: cb() without a value sends nothing, so the page waits forever",
                    size=size,
                    fix="cb({}) or cb('ok')",
                )
            elif c.get("reply") == "default {}":
                out.add(
                    "info",
                    "callback",
                    f"{name!r} has no reply in the scenario; it was answered with {{}}",
                    fix='add it to "callbacks", or use "live": true',
                )
        for call, _ in p.waiting.values():
            out.add(
                "error", "callback", f"{call['name']!r} was never answered", size=size, fix="call cb(value) once on every path, also after an error"
            )
        for e in p.script_errors:
            out.add("error", "script", short(e, 300), size=size)
        if p.lost:
            out.add(
                "warning",
                "early",
                f"the client script sent {len(p.lost)} message(s) before the page was loaded; the game drops them",
                size=size,
                fix="let the page call a `ready` callback when it listens, and send then",
            )
        e = p.escape
        if e and not e["closed"]:
            out.add(
                "error",
                "escape",
                "Escape does not close the page: the player is stuck",
                size=size,
                fix="keydown Escape -> POST your close callback, which calls SetNuiFocus(false, false) and hides the page",
            )
        elif e and e.get("focus_released") is False:
            out.add(
                "error",
                "focus",
                "the page closed but the game never got its focus back",
                size=size,
                fix="SetNuiFocus(false, false) in the close callback",
            )
        for state, c in p.cost.items():
            if not c:
                continue
            moving = [m for m in c["moving"] if m["endless"]]
            if state == "closed" and c["frames"] > 10:
                out.add("warning", "loop", f"while closed the page still asks for {c['frames']} pictures a second", fix="end the loop when the page closes: cancelAnimationFrame, or do not ask again")
            elif state == "closed" and (c["paints"] > 2 or c["layouts"] > 2 or c["script_ms"] > 5 or moving):
                out.add(
                    "warning",
                    "idle",
                    f"while closed the page still works: {c['paints']} paints, {c['layouts']} layouts, {c['script_ms']} ms script in one second"
                    + _names(moving),
                    fix="display: none on the root while closed; stop timers, requestAnimationFrame loops and endless animations",
                )
            elif state == "open" and c["frames"] > 20 and c["drawing"]:  # a game or an animation: how long one picture takes counts
                if c["drawing"]["p95"] > 6:
                    out.add("warning", "fps", f"one picture takes {c['drawing']['p95']} ms of script; at 144 pictures a second the game and the page share 7 ms",
                            fix="draw less, keep what does not move in a second canvas, make no objects while drawing")
            elif state == "open" and (c["paints"] > 6 or c["layouts"] > 6 or c["script_ms"] > 30):
                out.add(
                    "warning",
                    "idle",
                    f"with nothing happening the open page does {c['paints']} paints, {c['layouts']} layouts and {c['script_ms']} ms script per second"
                    + _names([m for m in moving if m["paints"]]),
                    fix="animate only transform and opacity; update on messages, not on timers",
                )
    small, big = (
        {el: px for p in plays if p.size == size for x in p.shots for el, px in (x.get("texts") or {}).items()}
        for size in ((1920, 1080), (3840, 2160))
    )
    fixed = [el for el in small if el in big and big[el] < small[el] * 1.3]
    if fixed and len(fixed) * 2 > len(small):
        out.add(
            "warning",
            "scale",
            f"{fixed[0]} is {small[fixed[0]]} px at 1080p and still {big[fixed[0]]} px at 2160p: the page looks smaller on every larger screen",
            fix="size in rem and set the root size from the screen height: html { font-size: calc(100vh / 67.5) }",
        )


def _names(moving: list[dict]) -> str:
    return (
        ": " + ", ".join(f"{m['name']} on {m['el']}" + (f" animates {', '.join(m['paints'])}" if m["paints"] else "") for m in moving[:3])
        if moving
        else ""
    )


def _summary(s: dict, plays: list) -> dict:
    bad = [p for p in plays if p.failure]
    row = {"name": s["name"], "title": s["title"], "ok": not bad, "steps": len(s["steps"])}
    if bad:
        first = bad[0]
        i = first.failure["step"]
        row["failed"] = {
            "step": i,
            "of": s["steps"][i - 1] if 0 < i <= len(s["steps"]) else "opening the page",
            "why": short(first.failure["message"], 500),
            "sizes": [f"{p.size[0]}x{p.size[1]}" for p in bad],
        }
    first = plays[0]
    if first.calls:
        names = [c["name"] for c in first.calls]
        row["callbacks"] = {n: names.count(n) for n in dict.fromkeys(names)}
    if first.escape:
        row["escape"] = "closes" + (", focus released" if first.escape.get("focus_released") else "") if first.escape["closed"] else "does not close"
    cost = {k: {x: v[x] for x in ("paints", "layouts", "script_ms")} | ({"pictures": v["frames"], "ms_per_picture": v["drawing"]} if v["frames"] > 20 and v["drawing"] else {})
            for k, v in first.cost.items() if v}
    if cost:
        row["per_second"] = cost
    return row


# ---- one picture for the eyes ------------------------------------------------------------------------------------------


def _mark(rule: str, x: float, y: float, w: float, h: float, width: float, height: float) -> str:
    left, top = min(max(0, x), width - 8), min(max(0, y), height - 8)
    right, bottom = max(left + 6, min(width, x + w)), max(top + 6, min(height, y + h))
    return f'<i style="left:{left:.0f}px;top:{top:.0f}px;width:{right - left:.0f}px;height:{bottom - top:.0f}px"><b{" class=in" if left > width - 60 else ""}>{rule}</b></i>'


def _sheets(browser: uishot.Browser, res: Resource, s: dict, plays: list, out: Path, height: int = 400, per: int = 5) -> list[Path]:
    """Every shot of a scenario, a row each, the sizes side by side, the places with findings outlined."""
    names = list(dict.fromkeys(x["name"] for p in plays for x in p.shots))
    made = []
    for part in range(0, len(names), per):
        pics, body = {}, []
        for name in names[part : part + per]:
            cells = []
            for p in plays:
                shot = next((x for x in p.shots if x["name"] == name), None)
                if not shot:
                    continue
                key = f"/{len(pics)}.png"
                pics[key] = shot["png"]
                k = height / p.size[1]
                marks = [(f, f.get("at")) for f in p.findings if f["shot"] == name and f.get("at") and LEVEL.get(f["rule"]) != "info"]
                boxes = "".join(_mark(f["rule"], *(v * k for v in a), p.size[0] * k, height) for f, a in marks[:12])
                cells.append(
                    f'<figure style="width:{p.size[0] * k:.0f}px"><div><img src="{key}" height="{height}">{boxes}</div><figcaption>{shot["size"]}</figcaption></figure>'
                )
            body.append(f"<h2>{html.escape(name)}</h2><section>{''.join(cells)}</section>")
        page = (
            f"<!doctype html><meta charset=utf-8><style>html{{overflow:hidden}}body{{margin:0;padding:16px;background:#15171a;color:#e8e6e1;font:15px/1.3 'Segoe UI',sans-serif;width:max-content}}"
            f"h1{{font-size:20px;margin:0 0 4px}}h2{{font-size:16px;margin:14px 0 6px}}section{{display:flex;gap:12px}}figure{{margin:0}}figure div{{position:relative;height:{height}px}}img{{display:block}}"
            f"figcaption{{color:#a5a29b;font-size:13px;margin-top:2px}}i{{position:absolute;outline:2px solid #ff3b30}}i b{{position:absolute;left:-2px;bottom:100%;background:#ff3b30;color:#fff;font:11px 'Segoe UI';padding:0 3px;white-space:nowrap}}i b.in{{left:auto;right:-2px}}"
            f"</style><h1>{html.escape(res.name)}: {html.escape(s['title'])}</h1>{''.join(body)}"
        )

        def answer(r, page=page, pics=pics):
            path = "/" + r["url"].split("/", 3)[-1]
            return Reply(200, pics[path], "image/png") if path in pics else Reply(200, page.encode("utf-8"), "text/html; charset=utf-8")

        tab = browser.tab(1600, 900, answer)
        try:
            tab.goto("https://nui-game-internal/sheet")
            w, h = tab.eval("[document.body.scrollWidth, document.body.scrollHeight]")
            tab.call("Emulation.setDeviceMetricsOverride", {"width": w, "height": h, "deviceScaleFactor": 1, "mobile": False})
            path = out / f"sheet-{_file(s['name'])}{'-' + str(part // per + 1) if len(names) > per else ''}.png"
            write_bytes(path, pictures.signed(tab.shot()))
            made.append(path)
        finally:
            tab.close()
    return made


def side_by_side(reports: dict[str, dict], what: str, out: Path, limit: int) -> dict:
    """The same page in several looks, or in the browsers of both editions: one answer, one sheet with a column for each."""
    names = list(reports)
    shots: dict[str, dict[str, Path]] = {}
    for name in names:
        for f in sorted((out / name).glob("*.png")):
            if not f.name.startswith("sheet-"):
                shots.setdefault(f.stem, {})[name] = f
    findings = []
    for name, r in reports.items():
        findings += [{**f, what: name} for f in r["findings"]]
    order = ["error", "warning", "info"]
    findings.sort(key=lambda f: order.index(f["level"]))
    browser = uishot.start(None, False, "legacy")
    try:
        if what == "edition":
            tab = browser.tab(400, 300, lambda r: Reply(200, (uiplay.UI / "root.html").read_bytes(), "text/html"))
            tab.goto("https://nui-game-internal/ui/root.html")
            for stem, by in shots.items():
                if len(by) == 2 and "-failed-" not in stem:
                    a, b = (base64.b64encode(by[n].read_bytes()).decode() for n in names)
                    off = tab.eval(f"differ('{a}', '{b}')", timeout=60)
                    if off > 0.01:
                        findings.append({"level": "warning", "rule": "edition", "message": f"{off:.1%} of the picture looks different on Enhanced", "shot": stem,
                                         "fix": "Enhanced runs Chromium 103: no nesting, :has(), color-mix(), container queries: fivemforge guide enhanced"})
            tab.close()
        sheet = _grid(browser, shots, names, out / f"sheet-{what}s.png")
    finally:
        browser.close()
    rep = {"ok": all(r["ok"] for r in reports.values()), "resource": reports[names[0]]["resource"], "look_at": [str(sheet)],
           what + "s": {n: "ok" if r["ok"] else "failed" for n, r in reports.items()}, "findings": findings[:limit], "pictures": sum(r["pictures"] for r in reports.values()), "folder": str(out)}
    failed = {n: [s["failed"] for s in r["scenarios"] if not s["ok"]] for n, r in reports.items() if not r["ok"]}
    if any(failed.values()):
        rep["failed"] = {n: f[:2] for n, f in failed.items() if f}
    if len(findings) > limit:
        rep["not_shown"] = f"{len(findings) - limit} more findings: --limit {len(findings)}"
    return rep


def _grid(browser: uishot.Browser, shots: dict[str, dict[str, Path]], names: list[str], path: Path, width: int = 760) -> Path:
    pics, body = {}, []
    columns = min(len(names), 3)
    for stem, by in shots.items():
        cells = []
        for n in names:
            if n in by:
                key = f"/{len(pics)}.png"
                pics[key] = by[n].read_bytes()
                cells.append(f'<figure><img src="{key}" width="{width}"><figcaption>{html.escape(n)}</figcaption></figure>')
        body.append(f"<h2>{html.escape(stem)}</h2><section>{''.join(cells)}</section>")
    page = (f"<!doctype html><meta charset=utf-8><style>html{{overflow:hidden}}body{{margin:0;padding:16px;background:#15171a;color:#e8e6e1;font:16px/1.3 'Segoe UI',sans-serif;width:max-content}}"
            f"h2{{font-size:16px;margin:14px 0 6px}}section{{display:grid;grid-template-columns:repeat({columns},{width}px);gap:12px}}figure{{margin:0}}img{{display:block}}</style>{''.join(body)}")

    def answer(r):
        at = "/" + r["url"].split("/", 3)[-1]
        return Reply(200, pics[at], "image/png") if at in pics else Reply(200, page.encode("utf-8"), "text/html; charset=utf-8")

    tab = browser.tab(1600, 900, answer)
    try:
        tab.goto("https://nui-game-internal/sheet")
        w, h = tab.eval("[document.body.scrollWidth, document.body.scrollHeight]")
        tab.call("Emulation.setDeviceMetricsOverride", {"width": w, "height": min(h, 16000), "deviceScaleFactor": 1, "mobile": False})
        write_bytes(path, pictures.signed(tab.shot()))
    finally:
        tab.close()
    return path


# ---- a live run as a file -------------------------------------------------------------------------------------------------


def written(v, pad: str = "") -> str:
    """JSON as a person writes a scenario: what fits into a line stays in one."""
    line = json.dumps(v, ensure_ascii=False)
    if len(pad) + len(line) <= 150 and pad or not v or not isinstance(v, (dict, list)):
        return line
    inner = pad + "  "
    rows = (
        [f"{json.dumps(k, ensure_ascii=False)}: {written(x, inner)}" for k, x in v.items()] if isinstance(v, dict) else [written(x, inner) for x in v]
    )
    a, b = "{}" if isinstance(v, dict) else "[]"
    return f"{a}\n{inner}" + f",\n{inner}".join(rows) + f"\n{pad}{b}"


def recorded(s: dict, p) -> dict:
    """The live scenario as a plain one: the messages the script sent and the answers it gave."""

    def msgs(step, call=None):
        return [m["message"] for m in p.sent if m["step"] == step and m["call"] == call]

    steps = [{"send": json.loads(t)} for t in msgs(0)]
    for i, step in enumerate(s["steps"], 1):
        sent = [{"send": json.loads(t)} for t in msgs(i)]
        if "command" in step or "lua" in step:
            steps += sent
        elif step.keys() & {"click", "press", "type", "drag", "hover", "scroll"}:
            steps += [step, *sent]
        else:  # a step that waits for something got what it waited for
            steps += [*sent, step]
    callbacks: dict[str, list] = {}
    for c in p.calls:
        row = {"reply": c.get("reply")} if "status" not in c else {"status": c["status"]}
        later = [m["message"] for m in p.sent if m["call"] == c["n"]]
        if later:
            row["send"] = [json.loads(t) for t in later]
        callbacks.setdefault(c["name"], []).append(row)
    keep = {k: v for k, v in s.items() if k in uisteps.TOP and k not in ("live", "steps", "callbacks")}
    return {**keep, "callbacks": {k: v[0] if len(v) == 1 or all(x == v[0] for x in v) else v for k, v in callbacks.items()}, "steps": steps}


def load_scenarios(res: Resource, wanted: list[str], loading: bool = False) -> list[dict]:
    files = uisteps.scenarios_of(res)
    if not wanted and not (loading and not res.manifest.first("ui_page")):
        return [uisteps.scenario(f) for f in files]
    out = [] if wanted else [uisteps.scenario(f) for f in files]
    for w in wanted:
        hit = [f for f in files if w in (f.stem, f.name)] or ([Path(w)] if Path(w).is_file() else [])
        if not hit:
            raise ForgeError(
                f"no scenario {w!r}",
                f"there are: {', '.join(f.stem for f in files) or 'none in tests/ui'}; or give the path of a JSON file",
                next="fivemforge guide ui-scenarios",
            )
        out += [uisteps.scenario(f) for f in hit]
    return [{"page": "loadscreen", **s} for s in out] if loading else out  # a file need not say that it is about the loading screen
