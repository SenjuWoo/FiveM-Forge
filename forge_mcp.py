#!/usr/bin/env python3
"""MCP server (stdio) for the fivemforge CLI. Standard library only, opt-in: nothing starts it automatically.

Five tools: plan, capabilities, doctor, run and look (a picture file as an image). The CLI carries everything else.

Every call gets a process of its own, and the next one is already waiting with everything loaded: an answer costs what the command costs,
nothing of one call is left over in the next, and a cancelled call is stopped with all it started.

Register it in an MCP host:   command: python   args: ["<forge root>/forge_mcp.py"]
Check it without a host:      python forge_mcp.py --check
"""
from __future__ import annotations

import base64
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

BRIDGE_VERSION = "2.0.0"
ROOT = Path(__file__).resolve().parent
CODE = ROOT.parent if ROOT.name == "_root" else ROOT / "src" / "fivemforge"        # installed as a Python package, or a checkout
ID, TITLE = "fivemforge", "FiveM-Forge"
OUTPUT_LIMIT = 60_000
IMAGE_LIMIT = 5_000_000
IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}
# The first says its version in every request; the others begin with `initialize`.
MODERN = "2026-07-28"
PROTOCOLS = (MODERN, "2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
META = "io.modelcontextprotocol/"
AT_ONCE = 4             # calls that run side by side; the others wait
PULSE = 10              # seconds between two signs of life of a long call
LAST_WORDS = 60         # seconds a running call may still take after the host has gone


# ---- processes -------------------------------------------------------------------------------------------------------------

def _python() -> str:
    for rel in (".forge/tools/python/python.exe", ".venv/Scripts/python.exe", ".venv/bin/python"):
        if (ROOT / rel).is_file():
            return str(ROOT / rel)
    return sys.executable


def _start() -> subprocess.Popen:
    """A process that has loaded the forge and waits for one call (start.py --one-call)."""
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"} | {"PYTHONIOENCODING": "utf-8"}
    return subprocess.Popen([_python(), "-S", str(ROOT / "src/start.py"), "--one-call"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, creationflags=0x08000000 if os.name == "nt" else 0,       # CREATE_NO_WINDOW
                            start_new_session=os.name != "nt")


def _kill(p: subprocess.Popen) -> None:
    """With everything it started: Blender, a test server, a browser."""
    if p.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run([os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "taskkill.exe"), "/T", "/F", "/PID", str(p.pid)],
                       capture_output=True, creationflags=0x08000000)
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    p.kill()


def _version() -> str:
    return (CODE / "__init__.py").read_text(encoding="utf-8").partition('__version__ = "')[2].partition('"')[0]


class Spare:
    """The process that waits for the next call."""

    def __init__(self):
        self.lock, self.process, self.code = threading.Lock(), None, None

    @staticmethod
    def _code() -> list:
        """Changes when the forge was updated: a process that loaded the old one is of no use."""
        return [(e.name, e.stat().st_mtime_ns) for folder in (CODE, CODE / "commands") for e in os.scandir(folder) if e.name.endswith(".py")]

    def take(self) -> subprocess.Popen:
        with self.lock:
            p, self.process = self.process, None
            if p and p.poll() is None and self.code == self._code():
                return p
        if p:
            self._drop(p)
        return _start()

    def refill(self) -> None:
        with self.lock:
            if not self.process or self.process.poll() is not None:
                self.process, self.code = _start(), self._code()

    def close(self) -> None:
        with self.lock:
            if self.process:
                self._drop(self.process)
            self.process = None

    @staticmethod
    def _drop(p: subprocess.Popen) -> None:
        _kill(p)
        p.communicate()


SPARE = Spare()


class Call:
    """One request of the host while it runs."""

    def __init__(self, token=None):
        self.token, self.process, self.cancelled, self.lock = token, None, False, threading.Lock()

    def cancel(self) -> None:
        with self.lock:
            self.cancelled = True
            if self.process:
                _kill(self.process)

    def cli(self, args: list[str], timeout: float = 900, cwd: str | None = None) -> dict:
        """{exit, text, stderr} of one command; exit is None when it was stopped."""
        order = json.dumps({"args": args, "cwd": cwd or os.getcwd()}).encode() + b"\n"
        with self.lock:
            if self.cancelled:
                return {"exit": None, "text": "", "stderr": ""}
            self.process = p = SPARE.take()
        SPARE.refill()
        began, step = time.monotonic(), order
        while True:
            left = timeout - (time.monotonic() - began)
            try:
                out, err = p.communicate(step, timeout=max(0.1, min(PULSE, left)))
                break
            except subprocess.TimeoutExpired:
                step = None         # it was sent; from now on only waiting
                past = time.monotonic() - began
                if past >= timeout:
                    _kill(p)
                    out, err = p.communicate()
                    return {"exit": None, "text": json.dumps({"ok": False, "error": f"stopped after {timeout:g} s", "fix": "give a larger timeout_s (at most 7200), or a smaller task"}),
                            "stderr": err.decode("utf-8", "replace")}
                self.pulse(args, past)
        return {"exit": p.returncode, "text": out.decode("utf-8", "replace").strip(), "stderr": err.decode("utf-8", "replace").strip()}

    def pulse(self, args: list[str], seconds: float) -> None:
        if self.token is not None and not self.cancelled:
            send({"jsonrpc": "2.0", "method": "notifications/progress",
                  "params": {"progressToken": self.token, "progress": round(seconds), "message": f"{' '.join(args[:2])}: {seconds:.0f} s"}})


# ---- the tools: each returns the content of its answer and whether it failed ---------------------------------------------------

def answer(res: dict) -> tuple[list, bool]:
    """The JSON of the command as it is, once. Findings (exit 1) are an answer; a wrong call, a bug and a stopped call are errors."""
    text = res["text"]
    if len(text) > OUTPUT_LIMIT:
        text = json.dumps({"ok": res["exit"] == 0, "truncated": True, "note": f"the output has {len(text)} characters; narrow the call (a sub-command, a filter, --limit)",
                           "head": text[:OUTPUT_LIMIT - 2000]}, ensure_ascii=False)
    if not text:
        return wrong(f"the command ended without an answer (exit {res['exit']})", stderr=res["stderr"][-3000:])
    return [{"type": "text", "text": text}], res["exit"] not in (0, 1)


def wrong(error: str, **more) -> tuple[list, bool]:
    return [{"type": "text", "text": json.dumps({"ok": False, "error": error, **more}, ensure_ascii=False)}], True


def tool_plan(call: Call, a: dict):
    req = str(a.get("request") or "").strip()
    if not req:
        return wrong('request is required, e.g. plan(request="a job with a boss menu for qbox")')
    cwd = str(a.get("cwd") or "")
    if cwd and not os.path.isdir(cwd):
        return wrong(f"cwd is not a folder: {cwd}")
    return answer(call.cli(["plan", "--", req], 120, cwd or None))


def tool_capabilities(call: Call, a: dict):
    full, offset, limit = a.get("full"), a.get("offset"), a.get("limit")
    if full is not None and not isinstance(full, bool):
        return wrong("full must be a boolean")
    for name, value, least in (("offset", offset, 0), ("limit", limit, 1)):
        if value is not None and (type(value) is not int or value < least):
            return wrong(f"{name} must be a whole number from {least}")
    words = _words(a.get("command") or "")
    if words and (full or offset is not None or limit is not None):
        return wrong("command goes without full, offset and limit")
    if not full:
        if offset is not None or limit is not None:
            return wrong("offset and limit require full=true")
        return answer(call.cli(["capabilities", *words], 120))
    size = limit or 16
    while True:
        res = call.cli(["capabilities", "--full", "--offset", str(offset or 0), "--limit", str(size)], 120)
        if len(res["text"]) <= OUTPUT_LIMIT - 200 or size == 1:
            break
        size //= 2
    if res["exit"] == 0:
        page = json.loads(res["text"])
        if "next_offset" in page:
            page["next_arguments"] = {"full": True, "offset": page["next_offset"], "limit": size}
            res["text"] = json.dumps(page, ensure_ascii=False, separators=(",", ":"))
    return answer(res)


def tool_doctor(call: Call, a: dict):
    return answer(call.cli(["doctor", *(["--full"] if a.get("full") else [])], 300))


def _words(args) -> list[str]:
    """Arguments as they are, or a line as one would type it; backslashes of Windows paths stay. The word `fivemforge` in front is not one."""
    if isinstance(args, str):
        split = shlex.shlex(args, posix=True)
        split.whitespace_split, split.escape, split.commenters = True, "", ""
        args = list(split)
    words = [str(x) for x in args]
    return words[1:] if words and re.fullmatch(r"(?:\./)?fivemforge(?:\.cmd)?", words[0]) else words


def tool_run(call: Call, a: dict):
    args, cwd = a.get("args"), a.get("cwd")
    try:
        words = _words(args) if isinstance(args, (list, str)) else []
    except ValueError as e:     # a quotation that never ends
        return wrong(f"args: {e}", fix="give a list, one element per argument")
    if not words:
        return wrong('args must be a list of CLI arguments, e.g. run(args=["check", "resources/shop"])')
    if cwd and not os.path.isdir(str(cwd)):
        return wrong(f"cwd is not a folder: {cwd}")
    try:
        timeout = max(5.0, min(float(a.get("timeout_s") or 900), 7200.0))
    except (TypeError, ValueError):
        return wrong("timeout_s must be a number of seconds")
    return answer(call.cli(words, timeout, str(cwd) if cwd else None))


def tool_look(call: Call, a: dict):
    p = Path(str(a.get("path") or ""))
    kind = IMAGES.get(p.suffix.lower())
    if not kind or not p.is_file():
        return wrong(f"not a picture file: {p}", fix=f"a file ending in {', '.join(IMAGES)}; asset view, ui and map info write some")
    size = p.stat().st_size
    if size > IMAGE_LIMIT:
        return wrong(f"{p.name} has {size:,} bytes, the limit is {IMAGE_LIMIT:,}", fix="look at a smaller copy or one view")
    return [{"type": "text", "text": json.dumps({"ok": True, "path": str(p), "bytes": size})},
            {"type": "image", "data": base64.b64encode(p.read_bytes()).decode("ascii"), "mimeType": kind}], False


def _spec(title, description, props, required=(), read_only=True):
    return {"title": title, "description": description,
            "inputSchema": {"type": "object", "properties": props, **({"required": list(required)} if required else {})},
            "annotations": {"readOnlyHint": read_only, "destructiveHint": not read_only, "openWorldHint": not read_only}}


TOOLS = {
    "plan": (tool_plan, _spec("Plan a task", "Call first for any FiveM task. Routes a plain-language request to the exact commands, the guide to read "
                              "and the traps, or to a few ways to choose from.",
                              {"request": {"type": "string", "description": "One wish in English: the thing (car, shop, interior, menu, error text), what "
                                           "should happen, the framework"},
                               "cwd": {"type": "string", "description": "Folder of the project the wish is about"}}, ["request"])),
    "capabilities": (tool_capabilities, _spec("List commands", "Discover commands or get options for e.g. 'live place' or 'server mailbox push'. Page full lists with offset/limit.",
                                              {"command": {"type": "string"}, "full": {"type": "boolean"},
                                               "offset": {"type": "integer"}, "limit": {"type": "integer"}})),
    "doctor": (tool_doctor, _spec("Health check", "What works on this PC, what is missing and the command that fixes it.", {"full": {"type": "boolean"}})),
    "run": (tool_run, _spec("Run a command", "Run any fivemforge command with an argument list (no shell). Returns the JSON the command prints.",
                            {"args": {"type": "array", "items": {"type": "string"}, "description": 'e.g. ["new", "script", "shop", "--set", "framework=qbox"]'},
                             "cwd": {"type": "string", "description": "Folder that relative paths start from; default: the server's own"},
                             "timeout_s": {"type": "number", "description": "Default 900, at most 7200"}}, ["args"], read_only=False)),
    "look": (tool_look, _spec("Look at a picture", "Returns a picture file as an image: a UI screenshot, a model render, a map plan.",
                              {"path": {"type": "string"}}, ["path"])),
}
INSTRUCTIONS = (f"{TITLE}: make, check, test and ship anything for FiveM. Start with {ID}_plan(request). {ID}_capabilities(command) shows options, "
                f"{ID}_run(args) runs a command, {ID}_look(path) shows a picture it wrote. {ID}_doctor explains missing setup. "
                "To let the person try a change in their own game and say what to alter: preflight start, then preflight read --wait 600. "
                "On a server that others work on too, run host sync --all before you change anything; an answer says so under server_first. "
                "Every result has ok; false with findings is an answer, an error comes with fix and next, the exact command to run instead.")


# ---- the protocol ----------------------------------------------------------------------------------------------------------

_out = threading.Lock()
_calls: dict = {}                       # id of the request -> Call
_room = threading.Semaphore(AT_ONCE)


def send(message) -> None:
    with _out:
        try:
            sys.stdout.buffer.write(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
            sys.stdout.buffer.flush()
        except (OSError, ValueError):
            pass    # the host has gone


def error(mid, code: int, message: str, **data) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message, **({"data": data} if data else {})}}


def reply(mid, result: dict, lasts: bool = False) -> dict:
    """`lasts`: the same until the server is updated, so the host may keep it for an hour."""
    who = {META + "serverInfo": {"name": ID, "title": TITLE, "version": _version()}}
    return {"jsonrpc": "2.0", "id": mid, "result": {"resultType": "complete", **result, **({"ttlMs": 3_600_000, "cacheScope": "public"} if lasts else {}), "_meta": who}}


def handle(msg: dict) -> dict | None:
    """The answer to one message. A tool call runs in a thread and sends its own."""
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if method == "notifications/cancelled":
        call = _calls.get(params.get("requestId"))
        if call:
            call.cancel()
    if mid is None or method is None:
        return None
    meta = params.get("_meta") or {}
    asked = meta.get(META + "protocolVersion")
    if asked and asked not in PROTOCOLS:
        return error(mid, -32022, "Unsupported protocol version", supported=list(PROTOCOLS), requested=asked)
    tools = {"tools": {"listChanged": False}}
    if method == "server/discover":
        return reply(mid, {"supportedVersions": list(PROTOCOLS), "capabilities": tools, "instructions": INSTRUCTIONS}, lasts=True)
    if method == "initialize":
        want = params.get("protocolVersion")
        return reply(mid, {"protocolVersion": want if want in PROTOCOLS[1:] else PROTOCOLS[1], "capabilities": tools,
                           "serverInfo": {"name": ID, "title": TITLE, "version": _version()}, "instructions": INSTRUCTIONS})
    if method == "ping":
        return reply(mid, {})
    if method == "tools/list":
        return reply(mid, {"tools": [{"name": f"{ID}_{k}", **spec} for k, (_, spec) in TOOLS.items()]}, lasts=True)
    if method == "tools/call":
        key = str(params.get("name", "")).removeprefix(ID + "_")
        if key not in TOOLS:
            return error(mid, -32602, f"unknown tool {params.get('name')!r}")
        call = _calls[mid] = Call(meta.get("progressToken"))
        threading.Thread(target=work, args=(mid, call, TOOLS[key][0], params.get("arguments") or {}), daemon=True).start()
        return None
    if method in ("resources/list", "prompts/list"):
        return reply(mid, {method.split("/")[0]: []}, lasts=True)
    return error(mid, -32601, f"method not found: {method}")


def work(mid, call: Call, tool, arguments: dict) -> None:
    try:
        with _room:
            try:
                content, failed = tool(call, arguments)
            except Exception as e:  # noqa: BLE001 - report it, keep the server alive
                content, failed = wrong(f"{type(e).__name__}: {e}")
        if not call.cancelled:
            send(reply(mid, {"content": content, "isError": failed}))
    finally:
        _calls.pop(mid, None)


def serve() -> int:
    threading.Thread(target=SPARE.refill, daemon=True).start()
    for raw in sys.stdin.buffer:
        if not raw.strip():
            continue
        try:
            msg = json.loads(raw)
        except ValueError:
            send(error(None, -32700, "parse error"))
            continue
        for m in msg if isinstance(msg, list) else [msg]:       # a batch, as until 2025-03-26: answered one by one
            got = handle(m) if isinstance(m, dict) else error(None, -32600, "a message is an object")
            if got:
                send(got)
    end = time.monotonic() + LAST_WORDS
    while _calls and time.monotonic() < end:
        time.sleep(0.02)
    for call in list(_calls.values()):
        call.cancel()
    SPARE.close()
    return 0


def check() -> int:
    content, failed = tool_capabilities(Call(), {})
    SPARE.close()
    page = json.loads(content[0]["text"])
    print(json.dumps({"ok": not failed, "forge": ID, "version": _version(), "bridge": BRIDGE_VERSION, "tools": [f"{ID}_{k}" for k in TOOLS],
                      "commands": sum(len(g) for g in page.get("commands", {}).values())}))
    return int(failed)


if __name__ == "__main__":
    if "--version" in sys.argv[1:]:
        print(BRIDGE_VERSION)
        sys.exit(0)
    sys.exit(check() if "--check" in sys.argv[1:] else serve())
