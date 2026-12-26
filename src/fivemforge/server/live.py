"""The PC side of `fivemforge live`: installs the forge-live resource in a server folder and talks to it over HTTP on 127.0.0.1.

The resource runs any code for whoever holds its token, so it goes only into servers that nobody outside can reach, and
`live remove` takes every trace out again. Token: resources/[dev]/forge-live/token.txt, new with every installation.
"""
from __future__ import annotations

import base64
import difflib
import http.client
import json
import math
import os
import re
import secrets
import shutil
import time
from pathlib import Path

from .. import pictures
from ..util import PKG, ForgeError, clip, fitting, read_text, short, write_bytes, write_text
from . import cfg, load_state, logs, process, quote, state_dir

NAME = "forge-live"
SOURCE = PKG / "live" / NAME
MARK = "# forge-live: development only. `fivemforge live remove` takes these lines out."
BLOCK = re.compile(r"\n*^# forge-live: development only\..*\n(?:.*\bforge-live\b.*(?:\n|\Z))+", re.M)
SLOTS = 10


def folder(server: Path) -> Path:
    return server / "resources" / "[dev]" / NAME


def installed(server: Path) -> bool:
    return (folder(server) / "token.txt").is_file()


def _refuse_public(server: Path, parsed: cfg.Cfg) -> None:
    again = f"fivemforge live install {quote(server)}"
    if cfg.is_public(parsed):
        raise ForgeError(
            "this server listens on more than this PC",
            'live drives development servers only: endpoint_add_tcp "127.0.0.1:30120", the same for udp',
            next=again,
        )
    if cfg.slots(parsed) > SLOTS:
        raise ForgeError(f"sv_maxClients is {cfg.slots(parsed)}", f"live works up to {SLOTS} slots; it is for development servers only", next=again)
    line = parsed.get("sv_master1")
    if not line or line.convar[1].strip():
        raise ForgeError(
            "this server puts itself into the public list", 'add sv_master1 "" to server.cfg; live is for development servers only', next=again
        )


def install(server: Path) -> dict:
    _refuse_public(server, cfg.parse(server))
    dest = folder(server)
    if dest.exists():
        if not (dest / ".forge-dev-only").is_file():
            raise ForgeError(f"{dest} was not made by the forge", "rename that resource first")
        shutil.rmtree(dest)
    shutil.copytree(SOURCE, dest)
    write_text(dest / "token.txt", secrets.token_hex(32) + "\n")
    write_text(dest / ".gitignore", "*\n")
    p = server / "server.cfg"
    text = BLOCK.sub("\n", read_text(p)).rstrip("\n")
    write_text(p, f"{text}\n\n{MARK}\nadd_ace resource.{NAME} command allow\nensure {NAME}\n")
    out = {"installed": str(dest), "changed": ["server.cfg"], "remove": f"fivemforge live remove {quote(server)}"}
    if process.state(server).get("phase") == "ready":
        for line in ("refresh", f"add_ace resource.{NAME} command allow", f"ensure {NAME}"):
            process.run(server, line, 1.5)
        return {**out, "running": True, "next": f"fivemforge live status {quote(server)}"}
    return {**out, "running": False, "next": f"fivemforge server start {quote(server)}"}


def remove(server: Path) -> dict:
    dest, p = folder(server), server / "server.cfg"
    gone = dest.is_dir() and (dest / ".forge-dev-only").is_file()
    if gone and process.state(server).get("phase") == "ready":
        process.run(server, f"stop {NAME}", 1)
    if gone:
        shutil.rmtree(dest)
        if not any(dest.parent.iterdir()):
            dest.parent.rmdir()
    old = read_text(p)
    new = BLOCK.sub("\n", old)
    if new != old:
        write_text(p, new.rstrip("\n") + "\n")
    return {"removed": gone or new != old, **({"note": "it was not installed"} if not gone and new == old else {})}


# ---- talking to it ------------------------------------------------------------------------------------------------------------


def call(server: Path, op: str, args: dict | None = None, timeout: float = 45) -> dict:
    """Run one operation in the server. Its errors become ForgeErrors."""
    if not installed(server):
        raise ForgeError(
            "forge-live is not installed in this server",
            "it lets the forge drive a development server and its players",
            next=f"fivemforge live install {quote(server)}",
        )
    parsed = cfg.parse(server)
    _refuse_public(server, parsed)
    port = cfg.endpoints(parsed)["tcp"][0][1]
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        c.request(
            "POST",
            f"/{NAME}/{op}",
            json.dumps({k: v for k, v in (args or {}).items() if v is not None}).encode(),
            {"Content-Type": "application/json", "X-Forge-Token": read_text(folder(server) / "token.txt").strip()},
        )
        r = c.getresponse()
        status, body = r.status, r.read()
    except ConnectionRefusedError:
        raise ForgeError(f"no server answers on 127.0.0.1:{port}", "start it first", next=f"fivemforge server start {quote(server)}") from None
    except (OSError, http.client.HTTPException) as e:
        raise ForgeError(
            f"the server on port {port} did not answer: {e}", "look at its log; a script may block it", next=f"fivemforge server logs {quote(server)}"
        ) from e
    finally:
        c.close()
    try:
        d = json.loads(body)
    except ValueError:
        d = {}
    if status == 404 and "error" not in d:
        raise ForgeError(
            f"the server on port {port} runs without {NAME}",
            "restart it, or run `ensure forge-live` in its console",
            next=f"fivemforge server restart {quote(server)}",
        )
    if status == 401:
        raise ForgeError(
            f"{NAME} runs with another token",
            "it was installed again while it was running",
            next=f"fivemforge server run ensure {NAME} --server {quote(server)}",
        )
    if status == 404 and d.get("error") == "unknown operation":
        raise ForgeError(
            f"{NAME} on this server is older than the forge and does not know `{op}`",
            "install it again, then restart the server",
            next=f"fivemforge live install {quote(server)}",
        )
    if status != 200:
        raise ForgeError(
            f"{NAME} refused: {d.get('error', f'HTTP {status}')}", "it works only on a development server that is not listed, up to 10 slots"
        )
    if not d.get("ok"):
        text = str(d.get("error"))
        first = text == "no player is connected"
        raise ForgeError(
            text,
            "join the server first: F8 console of the game, connect 127.0.0.1:" + str(port) if first else "",
            next=f"fivemforge live players {quote(server)}",
        )
    return d["result"]


# ---- errors ------------------------------------------------------------------------------------------------------------------------


def client_log() -> Path | None:
    """The newest log of a FiveM client on this PC, if it was written in the last quarter of an hour."""
    base = os.environ.get("LOCALAPPDATA")
    found = sorted(Path(base).glob("FiveM/FiveM.app/logs/CitizenFX_log_*.log"), key=lambda p: p.stat().st_mtime) if base else []
    return found[-1] if found and time.time() - found[-1].stat().st_mtime < 900 else None


def _client_tail(mark: tuple[Path, int] | None) -> list[str]:
    if not mark:
        return []
    with open(mark[0], "rb") as f:
        f.seek(mark[1])
        return f.read(4_000_000).decode("utf-8", "replace").splitlines()


def client_mark() -> tuple[Path, int] | None:
    p = client_log()
    return (p, p.stat().st_size) if p else None


def problems(server_lines: list[str], client_lines: list[str]) -> dict:
    out: dict = {"ok": True}
    for side, lines in (("server", server_lines), ("client", client_lines)):
        found = logs.problems(lines, 12)
        if found["items"]:
            out["ok"] = out["ok"] and not found["errors"]
            out[side] = found
    return out


def restart(server: Path, resource: str, seconds: float = 3) -> dict:
    """Restart a resource the way a developer does, and report what both sides said about it."""
    mark = client_mark()
    r = call(server, "command", {"line": f"refresh\nensure {resource}", "seconds": seconds, "resource": resource}, timeout=seconds + 30)
    if r.get("state") == "missing":
        raise ForgeError(
            f"the server knows no resource {resource}",
            "the folder needs a fxmanifest.lua below resources/",
            next=f"fivemforge survey {quote(server)}",
        )
    seen = problems(r["lines"], _client_tail(mark))
    if r.get("state") != "started":
        seen["ok"] = False
    return {
        **seen,
        "resource": resource,
        "state": r.get("state"),
        "client_log": str(mark[0]) if mark else "no client log on this PC from the last 15 minutes",
    }


def errors(server: Path) -> dict:
    """What went wrong since the last time this was asked."""
    saved = load_state(server, "live")
    up = call(server, "status")["uptime"]
    fresh = up < saved.get("uptime", 0)  # the server was started again; its line count began anew
    r = call(server, "log", {"cursor": 0 if fresh else saved.get("cursor", 0)})
    log = client_log()
    at = saved.get("client", {}).get(str(log), 0) if log else 0
    seen = problems(r["lines"], _client_tail((log, at)) if log else [])
    write_text(
        state_dir(server) / "live.json", json.dumps({"cursor": r["cursor"], "uptime": up, "client": {str(log): log.stat().st_size} if log else {}})
    )
    return {**seen, "client_log": str(log) if log else "no client log on this PC from the last 15 minutes"}


# ---- pictures and recordings -------------------------------------------------------------------------------------------------------------


def shot(server: Path, player: int | None, out: Path | None, width: int,
         *, at: list[float] | None = None, look: list[float] | None = None, fov: float | None = None, force: bool = False) -> dict:
    path = pictures.claim(Path(out).resolve(), force) if out else state_dir(server) / "shots" / f"{time.strftime('%Y%m%d-%H%M%S')}.jpg"
    png = path.suffix.lower() == ".png"
    payload: dict = {"player": player, "width": width, "png": png, "quality": 0.85}
    if (at is None) != (look is None):
        raise ForgeError("--at and --look belong together", "fivemforge live shot --at 215 -810 32 --look 220 -805 30")
    if at is not None and look is not None:
        payload["at"], payload["look"] = list(at), list(look)
        if fov is not None:
            payload["fov"] = float(fov)
    r = call(server, "shot", payload, timeout=110)
    head, _, data = r["image"].partition(",")
    raw = base64.b64decode(data)
    if raw[:3] != b"\xff\xd8\xff" and raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ForgeError(f"the client sent no picture ({head[:40]})", "")
    write_bytes(path, pictures.signed(raw))
    return {
        "file": str(path),
        "width": r["width"],
        "height": r["height"],
        "bytes": len(raw),
        "player": r["player"],
        "pos": r["pos"],
        "shows": "the game itself; the pages of resources, HUDs and menus are not in it",
        "next": f"look at {quote(path)}",
    }


def orbit(server: Path, player: int | None, center: list[float] | None, out_dir: Path | None,
          radius: float = 12.0, height: float = 2.5, width: int = 1280, force: bool = False) -> dict:
    """Capture 5 automated angles (N/S/E/W + overview) around a world point using a temporary scripted cam."""
    if center is None:
        p = call(server, "where", {"player": player})["pos"]
        center = [float(p["x"]), float(p["y"]), float(p["z"]) + 0.8]
    cx, cy, cz = center
    dest = Path(out_dir).resolve() if out_dir else state_dir(server) / "shots" / f"orbit-{time.strftime('%Y%m%d-%H%M%S')}"
    dest.mkdir(parents=True, exist_ok=True)
    angles = [
        ("south", [cx, cy - radius, cz + height]),
        ("north", [cx, cy + radius, cz + height]),
        ("west", [cx - radius, cy, cz + height]),
        ("east", [cx + radius, cy, cz + height]),
        ("overview", [cx - radius * 1.15, cy - radius * 1.15, cz + max(radius * 0.9, height + 5.0)]),
    ]
    for name, _ in angles:
        pictures.claim(dest / f"{name}.jpg", force)
    made = []
    for name, eye in angles:
        res = shot(server, player, dest / f"{name}.jpg", width, at=eye, look=[cx, cy, cz], fov=70.0, force=force)
        made.append({"view": name, "file": res["file"]})
    return {"ok": True, "center": [round(cx, 2), round(cy, 2), round(cz, 2)], "folder": str(dest), "pictures": made}


def pins(server: Path, clear: bool = False, out_dir: Path | None = None) -> dict:
    """Fetch in-game /pin bundles from forge-live, saving screenshots and JSON metadata locally. Cleared is only what was saved."""
    r = call(server, "pins", {"clear": False})
    dest = Path(out_dir).resolve() if out_dir else state_dir(server) / "pins"
    if dest.is_file():
        raise ForgeError(f"{dest} is a file", "--out takes a folder")
    dest.mkdir(parents=True, exist_ok=True)
    items, saved = [], []
    for row in r.get("pins") or []:
        entry = {k: v for k, v in row.items() if k != "image"}
        # the number starts again with the resource, the time does not
        name = f"pin_{time.strftime('%Y%m%d-%H%M%S', time.localtime(row.get('time') or 0))}_{int(row.get('id') or 0):03d}"
        _, _, data = str(row.get("image") or "").partition(",")
        try:
            raw = base64.b64decode(data)
        except ValueError:
            raw = b""
        if raw:
            img_path = dest / (name + (".png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else ".jpg"))
            write_bytes(img_path, raw)
            entry["image"] = str(img_path)
        write_text(dest / f"{name}.json", json.dumps(entry, indent=2) + "\n")
        entry["json"] = str(dest / f"{name}.json")
        items.append(entry)
        saved.append(row.get("id"))
    if clear and saved:
        call(server, "pins", {"drop": saved})
    brief = [{k: e[k] for k in ("id", "name", "note", "pos", "image", "json") if e.get(k) is not None} for e in items]
    listed = clip(brief, fitting(brief, None, 50, 5500), "the others are in the folder")
    return {"ok": True, "total": len(items), "cleared": bool(clear and saved), "folder": str(dest), "pins": listed["items"],
            **({"more": listed["more"]} if listed.get("more") else {})}


# ---- live in-game NUI inspection via FiveM CEF DevTools -------------------------------------------------------------------------------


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


_FALLBACK_BONES = {
    "ph_r_hand": 28422,
    "ph_l_hand": 60309,
    "skel_r_hand": 57005,
    "skel_l_hand": 18905,
    "skel_head": 31086,
    "skel_spine3": 24818,
    "skel_pelvis": 11816,
    "skel_root": 0,
}


def resolve_bone_id(bone: str | int) -> int:
    """Resolve a ped bone name or numeric ID via the bundled bones table."""
    if isinstance(bone, int):
        return bone
    text = str(bone or "PH_R_Hand").strip()
    if text.isdigit():
        return int(text)
    if text.lower().startswith("0x"):
        try:
            return int(text, 16)
        except ValueError:
            pass
    low = text.lower()
    if low in _FALLBACK_BONES:
        return _FALLBACK_BONES[low]
    try:
        from .. import data
        tbl = data.table("bones")
        for row in tbl.rows:
            if str(row[1]).lower() == low:
                return int(row[0])
    except Exception:
        pass
    raise ForgeError(f"unknown ped bone {bone!r}", "use a bone ID or name such as PH_R_Hand, SKEL_R_Hand or SKEL_Head")


def attach(server: Path, model: str = "", *, bone: str | int = "PH_R_Hand",
           pos: tuple[float, float, float] = (0.0, 0.0, 0.0),
           rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
           clear: bool = False, player: int | None = None,
           out: Path | None = None, width: int = 1600) -> dict:
    """Attach a preview prop to a player's ped bone in-game and optionally capture a screenshot."""
    if clear:
        return call(server, "attach", {"clear": True, "player": player})
    if not model:
        raise ForgeError("live attach needs a prop model name", "fivemforge live attach prop_ld_flow_bottle --bone PH_R_Hand")
    bone_id = resolve_bone_id(bone)
    res = call(server, "attach", {
        "model": model,
        "bone": bone_id,
        "pos": [float(v) for v in pos],
        "rot": [float(v) for v in rot],
        "player": player,
    }, timeout=30)
    if out:
        res["shot"] = shot(server, player, out, width)
    return res


def preview_ped(server: Path, model: str = "", *, scenario: str = "", anim: str = "",
                at: list[float] | None = None, clear: bool = False,
                player: int | None = None, out: Path | None = None, width: int = 1600) -> dict:
    """Spawn a frozen preview ped in front of the player (with optional scenario/anim) and optionally photograph it."""
    if clear:
        return call(server, "ped", {"clear": True, "player": player})
    if not model:
        raise ForgeError("live ped needs a ped model name", "fivemforge live ped s_m_y_cop_01 --scenario WORLD_HUMAN_COP_IDLES")
    anim_dict, anim_clip = "", ""
    if anim:
        parts = anim.strip().split(None, 1)
        if len(parts) == 2:
            anim_dict, anim_clip = parts[0], parts[1]
        else:
            raise ForgeError("live ped --anim needs 'dict clip'", 'fivemforge live ped ig_bankman --anim "mp_common givetake1_a"')
    if scenario:
        from .. import data

        try:
            known = {str(row[0]).upper(): str(row[0]) for row in data.table("scenarios").rows if row}
        except ForgeError:  # the list is not on this PC and could not be fetched: the game will tell
            known = {scenario.upper(): scenario}
        if scenario.upper() not in known:
            close = difflib.get_close_matches(scenario.upper(), known, 3, 0.5)
            raise ForgeError(f"the game has no scenario {scenario}", f"close: {', '.join(close)}" if close else "fivemforge data scenarios",
                             next="fivemforge data scenarios")
        scenario = known[scenario.upper()]
    res = call(server, "ped", {
        "model": model,
        "scenario": scenario,
        "dict": anim_dict,
        "anim": anim_clip,
        "at": at,
        "player": player,
    }, timeout=30)
    if out and isinstance(res.get("pos"), dict):
        p = res["pos"]
        h = math.radians(float(res.get("heading") or 0.0))
        cam_at = [round(p["x"] - math.sin(h) * 2.6, 2), round(p["y"] + math.cos(h) * 2.6, 2), round(p["z"] + 0.55, 2)]
        cam_look = [p["x"], p["y"], round(p["z"] + 0.15, 2)]
        res["shot"] = shot(server, player, out, width, at=cam_at, look=cam_look)
    return res


def record(server: Path, seconds: float, out: Path | None, edition: str) -> Path:
    """Record the server's profiler and return the JSON file it wrote."""
    ticks = max(20, int(seconds * 20))  # the main loop of the server runs 20 times a second
    rel = f"forge-{time.strftime('%Y%m%d-%H%M%S')}.json"
    made = server / ("profiler" if edition == "enhanced" else "") / rel
    start, save = (
        (f"profiler record {int(seconds)}", f"profiler save {rel}")
        if edition == "enhanced"
        else (f"profiler record {ticks}", f"profiler saveJSON {rel}")
    )
    call(server, "command", {"line": start, "seconds": seconds + 1}, timeout=seconds + 30)
    said = call(server, "command", {"line": save, "seconds": 2}, timeout=30)["lines"]
    until = time.time() + 15
    while time.time() < until:
        if made.is_file():
            try:
                json.loads(made.read_bytes())
                break
            except ValueError:
                pass  # still being written
        time.sleep(0.3)
    else:
        raise ForgeError(
            "the server wrote no recording",
            " | ".join(logs.strip(x) for x in said[-4:]) or "its console said nothing about it",
            next=f"fivemforge server logs {quote(server)}",
        )
    dest = Path(out).resolve() if out else state_dir(server) / "profiles" / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(made, dest)
    return dest
