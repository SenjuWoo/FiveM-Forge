#!/usr/bin/env python3
"""MCP server (stdio) for the fivemforge CLI. Standard library only, opt-in: nothing starts it automatically.

Five tools: plan, capabilities, doctor, run and look (a picture file as an image). The CLI carries everything else.

Register it in an MCP host:   command: python   args: ["<forge root>/forge_mcp.py"]
Check it without a host:      python forge_mcp.py --check
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

BRIDGE_VERSION = "1.0.0"
ROOT = Path(__file__).resolve().parent
ID, TITLE = "fivemforge", "FiveM-Forge"
OUTPUT_LIMIT = 60_000
IMAGE_LIMIT = 5_000_000
IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


def _python() -> str:
    for rel in (".venv/Scripts/python.exe", ".venv/bin/python"):
        if (ROOT / rel).is_file():
            return str(ROOT / rel)
    return sys.executable


def run_cli(args: list[str], timeout: float = 900, cwd: str | None = None) -> dict:
    """Run the CLI with an argument list (never a shell string) and return one result object."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONSAFEPATH="1")
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT / "src"), *filter(None, [env.get("PYTHONPATH")])])
    try:
        p = subprocess.run([_python(), str(ROOT / "src/start.py"), *args], cwd=cwd or os.getcwd(), env=env, capture_output=True,
                           stdin=subprocess.DEVNULL, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as e:
        return {"ok": False, "exit_code": None, "error": f"timed out after {timeout:g} s", "stdout": (e.stdout or b"").decode("utf-8", "replace")[-4000:]}
    except OSError as e:
        return {"ok": False, "exit_code": None, "error": f"could not start the CLI: {e}"}
    text, err = p.stdout.decode("utf-8", "replace").strip(), p.stderr.decode("utf-8", "replace").strip()
    res: dict = {"ok": p.returncode == 0, "exit_code": p.returncode}
    if len(text) > OUTPUT_LIMIT:
        res.update(truncated=True, note=f"the output has {len(text)} characters; narrow the call (a sub-command, a filter, --limit)",
                   head=text[:OUTPUT_LIMIT - 2000])
    else:
        try:
            res["data"] = json.loads(text) if text else None
        except ValueError:
            res["text"] = text
    if err:
        res["stderr"] = err[-3000:]
    return res


def tool_plan(a: dict) -> dict:
    req = str(a.get("request") or "").strip()
    return run_cli(["plan", req], 120) if req else {"ok": False, "error": 'request is required, e.g. plan(request="a job with a boss menu for qbox")'}


def tool_capabilities(a: dict) -> dict:
    full = a.get("full")
    if full is not None and not isinstance(full, bool):
        return {"ok": False, "error": "full must be a boolean"}
    offset = a.get("offset")
    if offset is not None:
        if not isinstance(offset, int) or isinstance(offset, bool):
            return {"ok": False, "error": "offset must be an integer"}
        if offset < 0:
            return {"ok": False, "error": "offset must be 0 or greater"}
    limit = a.get("limit")
    if limit is not None:
        if not isinstance(limit, int) or isinstance(limit, bool):
            return {"ok": False, "error": "limit must be an integer"}
        if limit <= 0:
            return {"ok": False, "error": "limit must be positive"}
    cmd = str(a.get("command") or "").split()
    if cmd:
        if full or offset is not None or limit is not None:
            return {"ok": False, "error": "cannot combine command with full, offset or limit"}
        return run_cli(["capabilities", *cmd], 120)
    if full:
        start = offset or 0
        page_limit = limit or 16
        while page_limit >= 1:
            res = run_cli(["capabilities", "--full", "--offset", str(start), "--limit", str(page_limit)], 120)
            if not res.get("truncated") or page_limit == 1:
                break
            page_limit = page_limit // 2
        if res.get("ok") and isinstance(res.get("data"), dict) and "next_offset" in res["data"]:
            res["next_arguments"] = {"full": True, "offset": res["data"]["next_offset"], "limit": page_limit}
        return res
    if offset is not None or limit is not None:
        return {"ok": False, "error": "offset and limit require full=true"}
    return run_cli(["capabilities"], 120)


def tool_doctor(a: dict) -> dict:
    return run_cli(["doctor", *(["--full"] if a.get("full") else [])], 300)


def tool_run(a: dict) -> dict:
    args, cwd = a.get("args"), a.get("cwd")
    if not isinstance(args, list) or not args:
        return {"ok": False, "error": 'args must be a list of CLI arguments, e.g. run(args=["check", "resources/shop"])'}
    if cwd and not os.path.isdir(str(cwd)):
        return {"ok": False, "error": f"cwd is not a folder: {cwd}"}
    try:
        timeout = max(5.0, min(float(a.get("timeout_s") or 900), 7200.0))
    except (TypeError, ValueError):
        return {"ok": False, "error": "timeout_s must be a number of seconds"}
    return run_cli([str(x) for x in args], timeout, str(cwd) if cwd else None)


def tool_look(a: dict) -> dict:
    p = Path(str(a.get("path") or ""))
    kind = IMAGES.get(p.suffix.lower())
    if not kind or not p.is_file():
        return {"ok": False, "error": f"not a picture file: {p}", "fix": f"a file ending in {', '.join(IMAGES)}; asset view, ui and map info write some"}
    if p.stat().st_size > IMAGE_LIMIT:
        return {"ok": False, "error": f"{p.name} has {p.stat().st_size:,} bytes, the limit is {IMAGE_LIMIT:,}", "fix": "look at a smaller copy or one view"}
    return {"ok": True, "path": str(p), "bytes": p.stat().st_size, "_image": (base64.b64encode(p.read_bytes()).decode("ascii"), kind)}


def _spec(title, description, props, required=(), read_only=True):
    return {"title": title, "description": description,
            "inputSchema": {"type": "object", "properties": props, **({"required": list(required)} if required else {})},
            "annotations": {"readOnlyHint": read_only, "destructiveHint": not read_only, "openWorldHint": not read_only}}


TOOLS = {
    "plan": (tool_plan, _spec("Plan a task", "Call first for any FiveM task. Routes a plain-language request to the exact commands, the guide to read "
                              "and the traps.", {"request": {"type": "string", "description": "What to make or fix, in plain words"}}, ["request"])),
    "capabilities": (tool_capabilities, _spec("List commands", "Every fivemforge command in one line; with command, its options (supports 'cmd action'). Full lists page via offset/limit.",
                                              {"command": {"type": "string"}, "full": {"type": "boolean"},
                                               "offset": {"type": "integer"}, "limit": {"type": "integer"}})),
    "doctor": (tool_doctor, _spec("Health check", "What works on this PC, what is missing and the command that fixes it.", {"full": {"type": "boolean"}})),
    "run": (tool_run, _spec("Run a command", "Run any fivemforge command with an argument list (no shell). Returns exit_code and the parsed JSON.",
                            {"args": {"type": "array", "items": {"type": "string"}, "description": 'e.g. ["new", "script", "shop", "--set", "framework=qbox"]'},
                             "cwd": {"type": "string", "description": "Folder that relative paths start from; default: the server's own"},
                             "timeout_s": {"type": "number", "description": "Default 900, at most 7200"}}, ["args"], read_only=False)),
    "look": (tool_look, _spec("Look at a picture", "Returns a picture file as an image: a UI screenshot, a model render, a map plan.",
                              {"path": {"type": "string"}}, ["path"])),
}
INSTRUCTIONS = (f"{TITLE}: make, check, test and ship anything for FiveM. Start with {ID}_plan(request). {ID}_capabilities(command) shows options, "
                f"{ID}_run(args) runs a command, {ID}_look(path) shows a picture it wrote. {ID}_doctor explains missing setup. "
                "Every result has ok and exit_code: 0 ok, 1 findings, 2 bad input with a fix, 3 forge bug.")


def _version() -> str:
    r = run_cli(["--version"], 30)
    return str(r.get("text") or r.get("data") or "unknown")


def handle(msg: dict) -> dict | None:
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if mid is None:
        return None  # a notification
    if method == "initialize":
        want = params.get("protocolVersion")
        result = {"protocolVersion": want if want in PROTOCOLS else PROTOCOLS[0], "capabilities": {"tools": {"listChanged": False}},
                  "serverInfo": {"name": ID, "title": TITLE, "version": _version()}, "instructions": INSTRUCTIONS}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [{"name": f"{ID}_{k}", **spec} for k, (_, spec) in TOOLS.items()]}
    elif method == "tools/call":
        name = str(params.get("name", ""))
        key = name.removeprefix(ID + "_")
        if key not in TOOLS:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"unknown tool {name!r}"}}
        try:
            out = TOOLS[key][0](params.get("arguments") or {})
        except Exception as e:  # noqa: BLE001 - report it, keep the server alive
            out = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        image = out.pop("_image", None)
        content = [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}]
        if image:
            content.append({"type": "image", "data": image[0], "mimeType": image[1]})
        result = {"content": content, "structuredContent": out, "isError": not out.get("ok", False)}
    elif method in ("resources/list", "prompts/list"):
        result = {method.split("/")[0]: []}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve() -> int:
    for raw in sys.stdin.buffer:
        if not raw.strip():
            continue
        try:
            msg = json.loads(raw)
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            replies = [r for r in (handle(m) for m in (msg if isinstance(msg, list) else [msg]) if isinstance(m, dict)) if r]
            if not replies:
                continue
            reply = replies if isinstance(msg, list) else replies[0]
        sys.stdout.buffer.write(json.dumps(reply, ensure_ascii=False).encode("utf-8") + b"\n")
        sys.stdout.buffer.flush()
    return 0


def check() -> int:
    r = tool_capabilities({})
    groups = (r.get("data") or {}).get("commands") or {}
    print(json.dumps({"ok": r["ok"], "forge": ID, "version": _version(), "bridge": BRIDGE_VERSION, "tools": [f"{ID}_{k}" for k in TOOLS],
                      "commands": sum(len(g) for g in groups.values())}))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    if "--version" in sys.argv[1:]:
        print(BRIDGE_VERSION)
        sys.exit(0)
    sys.exit(check() if "--check" in sys.argv[1:] else serve())
