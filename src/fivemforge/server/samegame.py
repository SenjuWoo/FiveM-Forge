"""The same game on a test server as on the live one.

FiveM restarts the game of a player who joins a server with another game build, another level of file checking or other pool sizes. Somebody who
goes to and fro between the live server and a test server waits for that each time. So a server of this PC takes these settings from the
server.cfg of the live one: from the project it lies in, or from the one it was made for.
"""
from __future__ import annotations

import re
from pathlib import Path

from ..util import ForgeError, save_json, write_bytes
from . import cfg, devcopy, load_state, settings, state_dir

CONVARS = ("sv_enforceGameBuild", "sv_pureLevel", "sv_replaceExeToSwitchBuilds")
POOL = "increase_pool_size"
BEGIN = "# ---- the same game as the live server: FiveM does not restart between the two; written by the forge ----"
END = "# ---- end of the same game ----"


def _has(folder: Path) -> bool:
    return (folder / "server.cfg").is_file() and not (folder / devcopy.MADE).is_file()


def need(live: str | Path) -> None:
    if not _has(Path(live)):
        raise ForgeError(f"{live} is no live server", "--live takes the folder that holds its server.cfg, not a copy made for tests")


def name_live(server: Path, live: str | Path) -> None:
    """`--live <folder>`. It is kept beside the state of the server and not in .fivemforge.json, which others get with the project."""
    need(live)
    save_json(state_dir(server) / "live.json", {"folder": str(Path(live).resolve())})


def live_of(server: Path) -> Path | None:
    """The folder whose server.cfg is that of the live server: the one somebody named, else the project this lies in."""
    named = load_state(server, "live").get("folder")
    if named and _has(Path(named)):
        return Path(named)
    return next((d for d in server.resolve().parents if _has(d)), None)


def _asked(parsed: cfg.Cfg, skip: frozenset[int] | set[int] = frozenset()) -> dict[str, str]:
    """{setting: value} of what decides about the game; a pool is called `increase_pool_size <name>`."""
    out = {}
    for x in parsed.lines:
        if x.file.lower() == "server.cfg" and x.line in skip:
            continue
        if x.convar and (name := next((c for c in CONVARS if c.lower() == x.convar[0].lower()), None)):
            out[name] = x.convar[1]
        elif x.name.lower() == POOL and len(x.args) == 2:
            out[f"{POOL} {x.args[0]}"] = x.args[1]
    return out


def _line(name: str, value: str) -> str:
    return f'{POOL} "{name.split(" ", 1)[1]}" {value}' if name.startswith(POOL) else f"set {name} {value}"


OURS = re.compile(rf"(?i)^(?:set (?:{'|'.join(CONVARS)}) |{POOL} )")


def _write(file: Path, text: str, end: str) -> str:
    """Empty, or why it could not be written: a server starts without this, too."""
    try:
        write_bytes(file, text.replace("\n", end).encode("utf-8", "surrogateescape"))
    except OSError as e:
        return f"{file.name} could not be written ({e.strerror}): FiveM may restart between this server and the live one"
    return ""


def _block(rows: list[str]) -> set[int]:
    """The places of the lines the forge wrote. A line of somebody else between them is not among them."""
    if BEGIN not in rows or END not in rows[rows.index(BEGIN):]:
        return set()
    first = rows.index(BEGIN)
    return {n for n in range(first, rows.index(END, first) + 1) if rows[n] in (BEGIN, END) or OURS.match(rows[n])}


def _equal(name: str, here: str, live: str | None) -> bool:
    """3717 and 3751 are one build, and no level of file checking is level 0."""
    if name == CONVARS[0]:
        return here == live or live is not None and cfg.game_build(here) == cfg.game_build(live)
    return here == (live or ("0" if name == CONVARS[1] else None))


def match(server: Path) -> dict:
    """Write the settings of the live server into the server.cfg of this one. What somebody set here otherwise stays and is named."""
    file = server / "server.cfg"
    if settings(server)["edition"] != "legacy" or not file.is_file() or (server / devcopy.MADE).is_file() or cfg.is_public(cfg.parse(server)):
        return {}       # Enhanced runs the newest build only, and a copy has the settings of its original
    live = live_of(server)
    if live is None:
        return {}
    raw = file.read_bytes().decode("utf-8", "surrogateescape")
    end = "\r\n" if raw.count("\r\n") * 2 > raw.count("\n") else "\n"
    mark, raw = ("\ufeff", raw[1:]) if raw.startswith("\ufeff") else ("", raw)       # Windows PowerShell 5 writes one; it has to stay in front
    rows = raw.replace("\r\n", "\n").split("\n")
    mine = _block(rows)
    want, own = _asked(cfg.parse(live)), _asked(cfg.parse(server), {n + 1 for n in mine})
    lines = [_line(k, v) for k, v in want.items() if k not in own]
    rest = [x for n, x in enumerate(rows) if n not in mine]
    new = [BEGIN, *lines, END, *rest] if lines else rest
    failed = _write(file, mark + "\n".join(new), end) if new != rows else ""
    other = [f"{k} is {own[k]} here and {want.get(k) or 'not set'} on the live server" for k in own if not _equal(k, own[k], want.get(k))]
    out = {"same_game_failed": failed} if failed else {"same_game": {"from": str(live / "server.cfg"), "set": lines}} if lines else {}
    if other:
        out |= {"restarts_the_game": other,
                "restarts_fix": "FiveM restarts when one goes from one to the other; take the lines out of this server.cfg unless they are wanted"}
    return out
