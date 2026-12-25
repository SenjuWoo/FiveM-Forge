"""Server scripts in the genuine FXServer, without a licence key: `fivemforge real`.

Started without a server.cfg, the Legacy server goes into monitor mode, the mode txAdmin lives in. It runs one resource,
<citizen_dir>/system_resources/monitor, and opens no game server. The forge gives it a throwaway citizen_dir with a copy of the
resource under that name; the program itself runs from a folder of links, because it writes a token next to itself.

In this mode the server asks cfx.re for a txAdmin address and loads a list of pool sizes. Both are pointed at a closed door on this
PC (Door), and with them every request the scripts make to other machines. `network=True` leaves them alone. The program itself listens
nowhere in this mode; what a JavaScript file of the resource opens is moved to 127.0.0.1 (BENCH_JS).
"""
from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import socket
import tempfile
import threading
from pathlib import Path

from . import simrun
from .resources import Resource
from .server import artifacts, logs
from .server.process import run_until
from .util import ForgeError, home, offline

BENCH = "forge_bench"
ANSWER = 10  # seconds one --lua may take
START = 240  # seconds the server may take to come up; one second on an idle PC, a hundred on a very busy one
TOKEN = "server-monitor-token.key"  # the server makes one next to its program at every start
DONE = re.compile(r"@@forge done|^Fatal Error: |Native Crash Reporting")
SKIP = ("stream", "stream_enhanced", ".git", ".forge", ".fivemforge", "node_modules/.cache")
LIMITS = ["other resources: this mode holds one, and calls it monitor", "players and entities",
          "TriggerClientEvent and writing GlobalState: they end the server in this mode"]

# Stands first in the manifest, so that it runs whatever the manifest holds. Once all scripts are loaded: console commands, then Lua in the
# resource's own state, then the end mark.
BENCH_LUA = """local trace, plan = Citizen.Trace, json.decode(LoadResourceFile(GetCurrentResourceName(), '%s.json'))
trace('@@forge ready\\n')
CreateThread(function()
    Wait(0)
    for _, line in ipairs(plan.run) do
        ExecuteCommand(line)
        Wait(100)
    end
    for i, code in ipairs(plan.lua) do
        local fn, err = load('return ' .. code, '=lua', 't')
        if not fn then fn, err = load(code, '=lua', 't') end
        local out = not fn and { n = 2, false, err }
        CreateThread(function() out = out or table.pack(pcall(fn)) end)
        local till = GetGameTimer() + %d * 1000
        while not out and GetGameTimer() < till do Wait(0) end
        out = out or { n = 2, false, 'gave no answer within %d s' }
        for k = 2, out.n do out[k] = type(out[k]) == 'table' and json.encode(out[k]) or tostring(out[k]) end
        trace(('@@forge lua %%d %%s %%s\\n'):format(i, out[1] and 'ok' or 'failed', table.concat(out, '\\t', 2, out.n)))
    end
    Wait(plan.ms)
    trace('@@forge done\\n')
end)
""" % (BENCH, ANSWER, ANSWER)

# Runs before the resource's own JavaScript. A web server or UDP socket on all addresses would make Windows ask about the firewall.
BENCH_JS = """{ // a block: all scripts of a resource share one scope
const net = require('net'), dgram = require('dgram');
const { listen } = net.Server.prototype, { bind } = dgram.Socket.prototype;
const whole = (x) => typeof x === 'number' || (typeof x === 'string' && /^\\d+$/.test(x));
net.Server.prototype.listen = function (...args) {
    const done = args.filter((x) => typeof x === 'function').slice(-1);
    if (args[0] && typeof args[0] === 'object' && 'port' in args[0]) return listen.call(this, { ...args[0], host: '127.0.0.1' }, ...done);
    if (whole(args[0]) || args[0] == null || args[0] === done[0])
      return listen.call(this, { port: whole(args[0]) ? args[0] : 0, host: '127.0.0.1' }, ...done);
    return listen.apply(this, args);
};
dgram.Socket.prototype.bind = function (...args) {
    const done = args.filter((x) => typeof x === 'function').slice(-1), first = args[0];
    const options = first && typeof first === 'object' ? first : { port: whole(first) ? first : 0 };
    if ('fd' in options) return bind.apply(this, args);
    return bind.call(this, { ...options, address: this.type === 'udp6' ? '::1' : '127.0.0.1' }, ...done);
};
}
"""


class Door:
    """A proxy on this PC that lets nothing through and remembers who was asked for."""

    def __enter__(self):
        self.asked: dict[str, int] = {}
        self.open = True
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.sock.settimeout(0.3)
        self.thread = threading.Thread(target=self._answer, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.open = False
        self.thread.join(3)
        self.sock.close()

    def _answer(self):
        while self.open:
            try:
                c, _ = self.sock.accept()
            except OSError:
                continue
            with c:
                c.settimeout(1)
                try:
                    line = c.recv(4096).split(b"\r\n")[0].decode("latin1")
                    c.sendall(b"HTTP/1.1 403 not from here\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                except OSError:
                    continue
            m = re.match(r"\w+ (?:https?://)?([^/:\s]+)", line)
            if m:
                self.asked[m[1]] = self.asked.get(m[1], 0) + 1

    def env(self) -> dict:
        e = dict(os.environ, NODE_USE_ENV_PROXY="1")
        for k in ("http_proxy", "https_proxy", "all_proxy"):
            e[k] = e[k.upper()] = f"http://127.0.0.1:{self.sock.getsockname()[1]}"
        e["no_proxy"] = e["NO_PROXY"] = "127.0.0.1,localhost,::1"
        return e


OWN_HOSTS = ("cfx.re", "gss.cfx-services.net")


def _link(src: Path, dst: Path) -> None:
    try:
        os.link(src, dst)
    except OSError:  # another drive, or a file system without links
        shutil.copy2(src, dst)


def _bench(exe: Path, build: int, folder: Path) -> tuple[Path, Path]:
    """(program, citizen folder). The program runs from a folder of links that stays, because a virus scanner reads new files first and that
    takes longer than the run; the citizen folder is new each time and holds no system resource."""
    citizen = folder / "citizen"
    if exe.suffix != ".exe":  # Linux: run.sh starts the program inside its own small root file system
        shutil.copytree(
            exe.parent / "alpine" / "opt" / "cfx-server" / "citizen", citizen, ignore=lambda d, names: ["system_resources"], symlinks=True
        )
        return exe, citizen
    fx = home() / "cache" / "real" / str(build)
    if not (fx / exe.name).is_file():
        new = folder / "fx"
        shutil.copytree(exe.parent, new, copy_function=_link, ignore=lambda d, names: ["system_resources", "crashes"])
        fx.parent.mkdir(parents=True, exist_ok=True)
        try:
            new.rename(fx)
        except OSError:  # another run was faster
            if not (fx / exe.name).is_file():
                raise
    shutil.copytree(exe.parent / "citizen" / "scripting", citizen / "scripting", copy_function=_link)
    return fx / exe.name, citizen


def _place(res: Resource, dest: Path, plan: dict) -> None:
    """The resource as `monitor`: real copies, since its scripts may write, without what only a client loads."""
    shutil.copytree(res.path, dest, ignore=lambda d, names: [n for n in names if n in SKIP])
    manifest = dest / res.manifest_path.name
    text = manifest.read_bytes()
    bom = b"\xef\xbb\xbf" if text.startswith(b"\xef\xbb\xbf") else b""
    first = f"server_script '{BENCH}.lua'; "
    if any(f["owner"] == res.name and f["rel"].endswith((".js", ".ts")) for f in res.script_files("server")):
        first = f"server_script '{BENCH}.js'; " + first
        (dest / f"{BENCH}.js").write_text(BENCH_JS, encoding="utf-8", newline="\n")
    manifest.write_bytes(bom + first.encode() + text[len(bom):])  # on the first line: the numbers in messages stay right
    (dest / f"{BENCH}.lua").write_text(BENCH_LUA, encoding="utf-8", newline="\n")
    (dest / f"{BENCH}.json").write_text(json.dumps(plan), encoding="utf-8")


def _word(text: str) -> str:
    if '"' in text or "\n" in text:
        raise ForgeError(f"a convar cannot hold this: {text!r}", "no quotes and no line breaks")
    return f'"{text}"'


def run(res: Resource, seconds: float = 3, convars: dict | None = None, commands=(), lua=(), network: bool = False,
        build: int | None = None) -> dict:
    """{build, lines, ended: match|exit|timeout, code, seconds, asked: {host: times}}. The process tree is gone afterwards."""
    if network and offline():
        raise ForgeError("offline mode: --network would let requests out", "leave --network away, or allow it with `fivemforge config offline=`")
    build, exe = artifacts.require("legacy", build)
    base = home() / "tmp"
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="real-", dir=base, ignore_cleanup_errors=True) as td, Door() as door:
        folder = Path(td)
        program, citizen = _bench(exe, build, folder)
        _place(res, citizen / "system_resources" / "monitor", {"ms": int(seconds * 1000), "run": list(commands), "lua": list(lua)})
        cwd = folder / "run"
        cwd.mkdir()
        rows = [f"set {k} {_word(v)}" for k, v in (convars or {}).items()]
        (cwd / "monitor_autoexec.cfg").write_text("\n".join(["add_ace resource.monitor command allow", *rows, ""]), encoding="utf-8")
        env = dict(os.environ) if network else door.env()
        limit = seconds + 0.2 * len(tuple(commands)) + ANSWER * len(tuple(lua)) + 15
        r = run_until([program, "+set", "citizen_dir", citizen.as_posix() + "/"], cwd, DONE, START + limit, env=env, up=("@@forge ready", limit))
        r["folder"] = citizen.as_posix()
        if program != exe:
            (program.parent / TOKEN).unlink(missing_ok=True)
            for dump in (program.parent / "crashes").glob("*.dmp"):  # some hundred megabytes each
                dump.unlink()
    return {**r, "build": build, "asked": door.asked}


# ---- reading the console ----------------------------------------------------------------------------------------------------------------------

SCRIPT = re.compile(r"^\[ *script:monitor\] ?(.*)$")
OTHER = re.compile(r"^\[ *([\w:+./ -]+?)\] ?(.*)$")
STACK = re.compile(r"^\s*(?:> (?P<fn>.+?) \((?P<at>.*)\)|at (?P<js>.+?:\d+:\d+\)?|\S+ ?\(.*\) \[0x\w+\].*))$")
# How an error of a script starts: what Lua and C#, JavaScript, a promise nobody waits for, and the loader print.
ERROR = re.compile(
    r"^(?:SCRIPT ERROR(?: in (?:event `[^']*'|[^:]+))?:(?: |$)|\(node:\d+\) UnhandledPromiseRejectionWarning: "
    r"|Error: Unhandled promise failure: |(?=Failed to run a tick for |Error calling system tick function in resource )"
    r"|(?=Error (?:loading|parsing|running) script )|(?=Fatal Error: )|(?=Could not find (?:server|shared)_script ))"
)
SERVER_ERROR = re.compile(
    r"Could not (?:load|find|start|open|parse)|Couldn't (?:load|start|find)|^Error: "
    r"|No such command|Access denied|does not have a|failed to (?:load|start)",
    re.I,
)
# Printed next to an error that is told already, or by the way the forge starts the server.
AGAIN = re.compile(r"^script error in native |^Failed to load script |^Error: Assertion failure|^File: .*, Line: \d+$|^\(Use `node |^\(node:\d+\) \[")
NOISE = re.compile(r"^(Creating script environments for monitor|Started resource monitor|Found new resource monitor)|@@forge ready|@@forge done")
KIND = (
    ("crash", re.compile(r"^Fatal Error: ")),
    ("command", re.compile(r"^No such command")),
    ("syntax", re.compile(r"^Error parsing script|SyntaxError")),
    ("load", re.compile(r"^Error loading script|Could not|Couldn't", re.I)),
)
EXPORT = re.compile(
    r"^(?P<at>@\S+:\d+:)?\s*(?P<text>An error occurred while calling export `[^`]+` in resource `[^`]+`:)\s*(?P<cause>.*?)\s*---$", re.S
)


def _unwarned(lines: list[str]) -> list[str]:
    """Without Node's six lines about the proxy that keeps requests on this PC."""
    out, skip = [], False
    for line in lines:
        skip = "[UNDICI-EHPA]" in line or skip and line.startswith("    at ")
        if not skip:
            out.append(line)
    return out


def read(raw: dict, name: str) -> dict:
    """{ready, done, log, errors: [{where, kind, message, trace?, times?}], lua: [..]} with the resource's own name back in place."""
    folder = re.compile(re.escape(raw.get("folder", "\0")) + "/*", re.I)

    def own(text: str) -> str:
        text = folder.sub("citizen:/", text.replace("@monitor/", f"@{name}/")).replace("citizen:/system_resources/monitor/", f"@{name}/")
        return re.sub(r"(?<=in resource )(`?)monitor\b", rf"\g<1>{name}", text)

    out: dict = {"ready": False, "done": False, "log": [], "errors": [], "lua": []}
    errors: dict[str, dict] = {}
    last = frame = None  # the error whose stack follows; the lines of a failed export, up to its dashes

    def note(message: str, trace=()):
        kind = next((k for k, rx in KIND if rx.search(message)), "script")
        row = errors.setdefault(message, {"where": f"{name}@server", "kind": kind, "message": message, "trace": [], "times": 0, "fn": set()})
        row["times"] += 1
        for x in trace:
            step(row, x)
        return row

    def step(row: dict, text: str):
        m = STACK.match(text)
        if not m:
            return
        line = f"{m['at']}: in {m['fn']}" if m["fn"] else re.sub(r"^(\S+) \((@.*?)(?::\d+)?\)$", r"\2: in \1", m["js"])
        if f"{BENCH}.lua" not in line and "citizen:/" not in line and "(node:" not in line and " node:" not in line and row["times"] == 1:
            if line not in row["trace"] and len(row["trace"]) < 8:  # an error in a command comes with its stack twice
                row["trace"].append(line)

    for line in _unwarned(raw["lines"]):
        m = SCRIPT.match(line)
        other = None if m else OTHER.match(line)
        text = own(m[1] if m else other[2] if other else line).rstrip()
        out["ready"] = out["ready"] or "@@forge ready" in text
        out["done"] = out["done"] or "@@forge done" in text
        got = re.search(r"@@forge lua (\d+) (ok|failed) ?(.*)", text)
        if got:
            out["lua"].append({"ok": got[2] == "ok", "value": got[3]})
            continue
        if frame is not None and not other:
            frame.append(text)
            if text.strip() == "---":
                last, frame = note(*_export("\n".join(frame))), None
            continue
        if NOISE.search(text) or not text.strip() or AGAIN.search(text):
            continue
        if last is not None and STACK.match(text):
            step(last, text)
            continue
        last = None
        head = ERROR.match(text)
        if other and not head:
            if "monitor" not in other[1] and SERVER_ERROR.search(text):
                last = note(text)
            continue
        out["log"].append(text)
        if head:
            message = text[head.end():]
            if re.fullmatch(r"@\S+:\d+:", message):
                frame = [message]
            else:
                last = note(re.sub(r"^Error: (?=\S)", "", message))
    if frame:
        note("\n".join(frame))
    for e in errors.values():
        row = {k: v for k, v in e.items() if k in ("where", "kind", "message")}
        if e["trace"]:
            row["trace"] = "\n".join(e["trace"])
        if e["times"] > 1:
            row["times"] = e["times"]
        cause = re.sub(r"^.*? in resource `[^`]+`: ", "", row["message"])
        out["errors"].append({**row, **{k: v for k, v in logs.explain(cause).items() if k == "fix"}})
    return out


def _export(text: str) -> tuple[str, list[str]]:
    """(message, stack) of a failed export: one line instead of the frame the scheduler prints. `nil` as its cause: it stands above."""
    m = EXPORT.match(text)
    if not m:
        return text, []
    first, *rest = (x for x in m["cause"].splitlines() if x.strip())
    cause = re.sub(r"^(?:citizen:/\S+ )?(?:SCRIPT ERROR(?: in [^:]+)?: )?", "", first.strip())
    return " ".join(x for x in (m["at"], m["text"].rstrip(":") + ("" if cause == "nil" else ":"), "" if cause == "nil" else cause) if x), rest


def names_itself(res: Resource) -> list[str]:
    """Places that use the resource's own name, which is `monitor` here: exports.shop, 'shop' as an argument of a resource native."""
    rx = re.compile(rf"exports(?:\.{re.escape(res.name)}\b|\[\s*['\"]{re.escape(res.name)}['\"]\s*\])|==\s*['\"]{re.escape(res.name)}['\"]")
    rows = []
    for f in res.script_files("server"):
        if f.get("missing") or not f["path"].endswith((".lua", ".js")):
            continue
        text = Path(f["path"]).read_text(encoding="utf-8", errors="replace")
        rows += [f"{f['rel']}:{text.count(chr(10), 0, m.start()) + 1}" for m in rx.finditer(text)]
    return rows


# ---- the same resource in both engines --------------------------------------------------------------------------------------------------------

def simulate(res: Resource, seconds: float = 3, convars: dict | None = None, commands=(), lua=()) -> dict:
    """The resource alone in the simulator under the name `monitor`, without a player: {log, errors} as `read` gives them."""
    with tempfile.TemporaryDirectory(prefix="fivemforge-") as td:
        dest = Path(td) / "monitor"
        _place(res, dest, {"ms": int(seconds * 1000), "run": list(commands), "lua": list(lua)})
        copy = Resource(dest)
        raw = simrun.run(
            {
                "mode": "boot",
                "resources": [simrun.resource_def(copy, {copy.name: copy})],
                "targets": {"monitor": True},
                "players": 0,
                "run": int(seconds * 1000) + 200 * len(tuple(commands)) + 500,
                "commands": [],
                "logLines": 100000,
                "shims": [],
                "schema": [],
                "replicated": [],
                "convars": convars or {},
                "aces": [{"principal": "resource.monitor", "object": "command", "allow": True}],
                "sqlFiles": [],
            }
        )
    text = "\n".join(x.partition(": ")[2] for x in raw.get("log") or [])
    out = read({"lines": [f"[ script:monitor] {x}" for x in re.sub(r"\^\d", "", text).split("\n")]}, res.name)
    out["errors"] = [{k: v.replace("@monitor/", f"@{res.name}/").replace("`monitor`", f"`{res.name}`") if isinstance(v, str) else v
                      for k, v in e.items() if k in ("where", "kind", "message", "trace", "times")} for e in raw.get("errors") or []]
    return out


def differences(real: dict, sim: dict) -> dict:
    """What the two engines printed differently, line by line in their order: {same, different: [{real, simulator}]}. Errors are not part of it."""
    a, b = ([x for x in side["log"] if not ERROR.match(x)] for side in (real, sim))
    match = difflib.SequenceMatcher(None, a, b, autojunk=False)
    rows, same = [], 0
    for op, i1, i2, j1, j2 in match.get_opcodes():
        if op == "equal":
            same += i2 - i1
        else:
            rows.append({"real": a[i1:i2], "simulator": b[j1:j2]})
    return {"same": same, "different": rows}
