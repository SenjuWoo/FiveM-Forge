"""crash: what a crash dump or a log of the game or the server says, in words.

    minidump.py    the .dmp file: exception, module, offset
    meaning.py     from there to a sentence and to whose thing it is
    logs.py        the .gamelog beside a dump, and the client log of that time
"""
from __future__ import annotations

import json
import math
import os
import re
import tempfile
import time
import zipfile
from pathlib import Path

from ..util import ForgeError
from . import logs, meaning, minidump

LARGEST = 512 * 1024 * 1024  # of one file in a zip somebody sent
NEAR = 60           # metres around the player
SIDES = {"player": "one player: his PC, his drivers, his plugins. Nothing to repair on the server",
         "server": "the server, when it happens to more than one player at the same action or place",
         "any": "open: the log says more than the place in the program"}


def client_folder() -> Path | None:
    base = os.environ.get("LOCALAPPDATA")
    p = Path(base) / "FiveM" / "FiveM.app" if base else None
    return p if p and p.is_dir() else None


def dumps(folder: Path) -> list[Path]:
    return sorted((p for p in folder.glob("*.dmp") if p.stat().st_size), key=lambda p: -p.stat().st_mtime)


def newest() -> Path:
    client = client_folder()
    found = dumps(client / "crashes") if client else []
    if not found:
        raise ForgeError("no crash dump of FiveM on this PC", "name the file: a .dmp, a client log (CitizenFX_log_*.log) or a server log. "
                         "On the PC of the player they lie in %LOCALAPPDATA%\\FiveM\\FiveM.app, folders crashes and logs", next="fivemforge guide debugging the-game-crashes")
    return found[0]


def listed() -> dict:
    """Every dump here; the same place more than once is worth more than a single one."""
    client = client_folder()
    rows = []
    for p in dumps(client / "crashes")[:40] if client else []:
        try:
            d = minidump.read(p)
        except ForgeError:
            continue
        rows.append({"file": p.name, "time": _clock(d.time), "at": d.place, "kind": meaning.kind(d.code, d.parameters, d.module.name if d.module else "")[0]})
    return {"folder": str(client / "crashes") if client else None, "crashes": rows, **({"next": f'fivemforge crash "{client / "crashes" / rows[0]["file"]}"'} if rows else {})}


def _clock(seconds: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(seconds))


def of_dump(path: Path, server: Path | None = None, log: Path | None = None) -> dict:
    d = minidump.read(path)
    module = d.module.name if d.module else ""
    name, sentence = meaning.kind(d.code, d.parameters, module)
    whose = meaning.of_module(module)
    out: dict = {"file": str(path), "time": _clock(d.time), "kind": name, "says": sentence, "at": d.place or f"0x{d.address:X}", "program": d.program}
    if whose:
        out["place"] = {"is": whose["what"], "do": whose["fix"], **({"sure": "reported"} if whose["sure"] != "source" else {})}
    if again := _same_place(path, d):
        out["same_place"] = again
    beside = path.with_name(path.name + ".gamelog")
    game = logs.gamelog(beside) if beside.is_file() else {}
    full = game.pop("full", [])
    if game:
        out["game"] = game
    said, log = _client_words(path, d, log)
    out |= {"log": str(log) if log else None, **said}
    out["suspects"] = _suspects(out, full, whose, d, _maps_at(server, game.get("position")))
    out["whose"] = SIDES["server" if full or said.get("problems") and _names_a_resource(said) else whose.get("side", "any")]
    out |= _go_on(out, server)
    return {k: v for k, v in out.items() if v not in (None, [], {})}


def of_zip(path: Path, server: Path | None = None) -> dict:
    """What "Save information" of the crash window writes: a dump, the client log and crashometry.json. Read in a folder that goes away again."""
    try:
        with zipfile.ZipFile(path) as z, tempfile.TemporaryDirectory(prefix="forge-crash-") as d:
            there: dict[str, Path] = {}
            for row in z.infolist():
                name = Path(row.filename.replace("\\", "/")).name  # only the name: a zip of a stranger decides no folder
                kind = Path(name).suffix.lower()
                if row.is_dir() or kind not in (".dmp", ".log", ".json", ".gamelog") or row.file_size > LARGEST or kind in there:
                    continue
                there[kind] = Path(d) / (f"crash.dmp{kind}" if kind == ".gamelog" else name)
                there[kind].write_bytes(z.read(row))
            if ".dmp" in there and ".gamelog" in there:
                there[".gamelog"].replace(there[".dmp"].with_name(there[".dmp"].name + ".gamelog"))
            if ".dmp" not in there and ".log" not in there:
                raise ForgeError(f"{path.name} holds no crash dump and no log", "the zip of the crash window is named CfxCrashDump_<date>.zip")
            out = of_dump(there[".dmp"], server, there.get(".log")) if ".dmp" in there else of_log(there[".log"], server)
            facts = _measured(there.get(".json"))
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as e:
        raise ForgeError(f"{path.name} cannot be opened: {e}", "ask for the file once more") from None
    out["file"] = str(path)
    if out.get("log"):
        out["log"] = f"{Path(out['log']).name}, in the zip"
    if d in str(out.get("next", "")):
        out["next"] = f'fivemforge crash "{path}" --server <server folder>'
    return {**out, **facts}


def _measured(path: Path | None) -> dict:
    """crashometry.json: the name of the crash the forum and the support ask for, and the graphics card"""
    try:
        d = json.loads(path.read_text(encoding="utf8", errors="replace")) if path else {}
    except ValueError:
        d = {}
    rows = {"name": d.get("crash_hash_key"), "card": d.get("crashometry_gpu_name"), "server_version": d.get("crashometry_last_server_ver")} if isinstance(d, dict) else {}
    return {"crash": found} if (found := {k: v for k, v in rows.items() if v}) else {}


def _same_place(path: Path, d: minidump.Dump) -> str:
    """The same offset in other dumps of this folder: it is no accident then."""
    others = [p for p in dumps(path.parent)[:40] if p != path]
    same = 0
    for p in others:
        try:
            same += minidump.read(p).place == d.place
        except ForgeError:
            continue
    return f"{same} of the {len(others)} other dumps in this folder crashed at exactly this place" if same and d.place else ""


def _client_words(path: Path, d: minidump.Dump, log: Path | None) -> tuple[dict, Path | None]:
    if not log:
        folder = path.parent.parent / "logs"
        log = logs.client_log(folder, d.time) if folder.is_dir() else None
    if not log:
        return {"log_missing": "no client log of that time is here; it says more than the dump. Give it with --log <CitizenFX_log_....log>"}, None
    lines = logs.last_lines(log, d.time)
    return logs.said(lines), log


def _names_a_resource(said: dict) -> list[str]:
    found = [m[1] for r in said.get("problems", ()) for m in [re.search(r"@([\w\-\[\]]+)/", r["text"]) or re.search(r"resource[: ]+['\"]?([\w\-]+)", r["text"], re.I)] if m]
    return list(dict.fromkeys(found))


def _suspects(out: dict, full: list[str], whose: dict, d: minidump.Dump, maps: list[str]) -> list[dict]:
    """What to look at, the likeliest first, each with its reason."""
    rows = [{"what": f"the table {n} of the game is full", "why": "nothing more fits in: fewer files of that kind, or `increase_pool_size` in server.cfg"} for n in full[:3]]
    if out.get("game", {}).get("out_of_memory"):
        rows.append({"what": "too many or too large textures and models at this place", "why": "the game had no memory left for streamed files"})
    rows += [{"what": f"the resource {n}", "why": "the log names it just before the crash"} for n in _names_a_resource(out)[:3]]
    if plugins := [m.name for m in d.modules if m.name.lower().endswith(".asi")]:
        rows.append({"what": f"plugins of the player: {', '.join(plugins[:4])}", "why": "they run inside the game; start once without them"})
    if whose.get("side") == "player":
        rows.insert(0, {"what": whose["what"], "why": "the crash happened in its code"})
    rows += [{"what": f"the map {n}", "why": "it places something where the player stood"} for n in maps[:5]]
    return rows


def _maps_at(server: Path | None, at: list | None) -> list[str]:
    """Resources that place something near this point, the nearest first."""
    if not server or not at:
        return []
    from ..maps import meta
    from ..resources import find_resources
    from ..server.scope import without_ignored
    found: dict[str, float] = {}
    for res in without_ignored(server, find_resources(server / "resources" if (server / "resources").is_dir() else server))[0]:
        for p in res.path.rglob("*.ymap"):
            try:
                m = meta.load(p)
                lo, hi = m["entitiesExtentsMin"], m["entitiesExtentsMax"]
                inside = all(a - NEAR <= x <= b + NEAR for a, x, b in zip(lo, at, hi, strict=True))
                away = min((math.dist(e["position"], at) for e in m["entities"]), default=NEAR + 1) if inside else NEAR + 1
            except (ForgeError, OSError, KeyError, ValueError, TypeError):
                continue
            if away <= NEAR:
                found[res.name] = min(away, found.get(res.name, NEAR))
    return [f"{n}, {away:.0f} m away" for n, away in sorted(found.items(), key=lambda x: x[1])]


def _go_on(out: dict, server: Path | None) -> dict:
    if named := _names_a_resource(out):
        return {"next": f"fivemforge check {named[0]}" if not server else f'fivemforge check "{_home(server, named[0])}"'}
    if "position" in out.get("game", {}) and not server:
        return {"next": f'fivemforge crash "{out["file"]}" --server <server folder>', "then": "names the maps at the place where the player stood"}
    return {"next": "fivemforge guide debugging the-game-crashes", "then": "take half of the asset resources out, do the same again, go on with the half that crashes"}


def _home(server: Path, name: str) -> str:
    from ..resources import find_resources
    return next((r.path.as_posix() for r in find_resources(server / "resources") if r.name == name), name)


def of_log(path: Path, server: Path | None = None) -> dict:
    """A log without a dump: its last 30 seconds, or its last lines when it carries no time."""
    lines = logs.last_lines(path, None)
    said = logs.said(lines)
    out = {"log": str(path), "looked_at": f"the last {len(lines)} lines", **said}
    named = _names_a_resource(said)
    out["suspects"] = [{"what": f"the resource {n}", "why": "the log names it just before the end"} for n in named[:3]]
    if not said.get("problems"):
        out["note"] = "the log ends without an error. A program that ends so was ended from outside, ran out of memory, or crashed: look for a .dmp, and in txAdmin or the panel for the reason of the stop"
    return {**out, **_go_on(out, server)}


def of_server(server: Path) -> dict:
    """The server program: how it ended, and what its log says at the end."""
    from ..server import process, quote
    s = process.state(server)
    log = server / ".fivemforge" / "server.log"
    if not log.is_file():
        raise ForgeError(f"no log of a server in {server}", "give the log file: in txData under default/logs/fxserver.log, or saved from the panel's console",
                         next="fivemforge crash <server.log>")
    if s.get("running"):
        return {"running": True, "note": "this server runs", "next": f"fivemforge server logs {quote(server)}"}
    out = of_log(log, server)
    if s.get("code") not in (None, 0):
        code = s["code"] & 0xFFFFFFFF
        out = {"exit_code": f"0x{code:08X}" if code > 255 else code, **({"says": f"The program crashed: {meaning.CODES[code]}."} if code in meaning.CODES else {}), **out}
    elif s.get("code") == 0:
        out = {"exit_code": 0, "says": "The server program ended in order: `quit`, a stop, or a txAdmin restart.", **out}
    return out
