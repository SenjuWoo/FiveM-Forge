"""The pages of the running game, over the DevTools port its browser opens in developer mode: list, picture, JavaScript, errors."""
from __future__ import annotations

import base64
import http.client
import json
import time
from pathlib import Path

from .. import pictures
from ..util import ForgeError, short, write_bytes


def _cdp_targets(port: int) -> list[dict]:
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        c.request("GET", "/json/list")
        resp = c.getresponse()
        body = resp.read()
    except (OSError, http.client.HTTPException):
        raise ForgeError(
            f"no FiveM CEF DevTools answering on 127.0.0.1:{port}",
            "launch FiveM in developer mode: `FiveM.exe +set moo 31337` (Legacy) or `sv_devMode true` (Enhanced)",
        ) from None
    finally:
        c.close()
    try:
        data = json.loads(body)
        return data if isinstance(data, list) else []
    except ValueError:
        return []


def _cdp_call(sock, method: str, params: dict | None = None, req_id: int = 1, timeout: float = 15.0, seen: list | None = None) -> dict:
    """`seen` collects the events that arrive before the answer: what a page logged earlier comes that way."""
    sock.send(json.dumps({"id": req_id, "method": method, "params": params or {}}))
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        raw = sock.recv(max(0.2, end - time.monotonic()))
        if not raw:
            break
        try:
            msg = json.loads(raw)
        except ValueError:
            continue
        if msg.get("id") == req_id:
            if msg.get("error"):
                raise ForgeError(f"CDP {method} failed: {msg['error']}", "")
            return msg.get("result") or {}
        if seen is not None:
            seen.append(msg)
    raise ForgeError(f"CDP {method} timed out", "")


def _exception(d: dict) -> str:
    """`Uncaught` alone says nothing: the description of the exception holds its message, the rest where it was."""
    what = (d.get("exception") or {}).get("description") or (d.get("exception") or {}).get("value") or d.get("text") or ""
    where = f" ({d['url']}:{d.get('lineNumber', 0) + 1})" if d.get("url") else ""
    return short(f"{what}{where}", 400)


def _page_event(msg: dict) -> dict | None:
    params = msg.get("params") or {}
    match msg.get("method"):
        case "Runtime.exceptionThrown":
            return {"kind": "exception", "text": _exception(params.get("exceptionDetails") or {})}
        case "Log.entryAdded":
            entry = params.get("entry") or {}
            if entry.get("level") in ("error", "warning"):
                return {"kind": entry["level"], "text": short(str(entry.get("text", "")), 400), "url": entry.get("url")}
        case "Runtime.consoleAPICalled" if params.get("type") in ("error", "warning"):
            text = " ".join(str(x.get("value", x.get("description", ""))) for x in params.get("args") or ())
            return {"kind": params["type"], "text": short(text, 400)}
    return None


def ui(action: str = "list", *, page: str = "", code: str = "", port: int = 13172,
       out: Path | None = None, seconds: float = 2.0, force: bool = False) -> dict:
    """Inspect a running FiveM client's live NUI pages over local CEF DevTools (list, shot, eval, errors)."""
    from urllib.parse import urlparse
    from .. import uishot

    if action not in ("list", "shot", "eval", "errors"):
        raise ForgeError(f"unknown ui action {action!r}", "use list, shot, eval or errors")
    if action == "shot" and out:
        pictures.claim(Path(out).resolve(), force)
    targets = _cdp_targets(port)
    if action == "list":
        return {
            "ok": True,
            "port": port,
            "targets": [{"id": t.get("id"), "title": t.get("title"), "url": t.get("url"), "type": t.get("type")} for t in targets],
        }
    pages = [t for t in targets if t.get("webSocketDebuggerUrl")]
    if page:
        chosen = next((t for t in pages if page.lower() in f"{t.get('url', '')} {t.get('title', '')}".lower()), None)
    else:
        chosen = next((t for t in pages if "cfx-nui-" in str(t.get("url", ""))), pages[0] if pages else None)
    if not chosen:
        raise ForgeError(
            f"no matching NUI target for {page or '(any)'}",
            "run `fivemforge live ui list` to see available targets",
        )
    ws_url = urlparse(chosen["webSocketDebuggerUrl"])
    ws_path = ws_url.path + (f"?{ws_url.query}" if ws_url.query else "")
    sock = uishot.Socket(ws_url.port or port, ws_path)
    try:
        if action == "shot":
            res = _cdp_call(sock, "Page.captureScreenshot", {"format": "png"}, req_id=1, timeout=20.0)
            raw = base64.b64decode(res.get("data") or "")
            if raw[:8] != b"\x89PNG\r\n\x1a\n":
                raise ForgeError("CEF returned no PNG data", "")
            path = Path(out).resolve() if out else Path.cwd() / ".fivemforge" / "shots" / f"nui-{time.strftime('%Y%m%d-%H%M%S')}.png"
            write_bytes(path, pictures.signed(raw))
            return {"ok": True, "url": chosen.get("url"), "file": str(path), "bytes": len(raw)}
        if action == "eval":
            if not code:
                raise ForgeError("live ui eval needs JavaScript code", 'fivemforge live ui eval "document.title"')
            res = _cdp_call(sock, "Runtime.evaluate", {"expression": code, "returnByValue": True, "awaitPromise": True}, req_id=1, timeout=20.0)
            if res.get("exceptionDetails"):
                return {"ok": False, "url": chosen.get("url"), "exception": _exception(res["exceptionDetails"])}
            return {"ok": True, "url": chosen.get("url"), "value": (res.get("result") or {}).get("value")}
        # errors
        seen: list[dict] = []
        _cdp_call(sock, "Log.enable", req_id=1, timeout=5.0, seen=seen)
        _cdp_call(sock, "Runtime.enable", req_id=2, timeout=5.0, seen=seen)
        end = time.monotonic() + max(0.5, min(float(seconds), 15.0))
        while time.monotonic() < end:
            raw = sock.recv(max(0.1, end - time.monotonic()))
            if not raw:
                break
            try:
                seen.append(json.loads(raw))
            except ValueError:
                continue
        events = [e for e in map(_page_event, seen) if e]
        return {"ok": not any(e["kind"] in ("error", "exception") for e in events), "url": chosen.get("url"), "total": len(events), "events": events[:20]}
    finally:
        sock.sock.close()
