"""The same game on a test server as on the live one.

FiveM restarts the game of a player who joins a server with another game build, another level of file checking or other pool sizes. Somebody who
goes to and fro between the live server and a test server waits for that each time. So a server of this PC takes these settings from the
server.cfg of the live one: from the project it lies in, or from the one it was made for.
"""
from __future__ import annotations

from pathlib import Path

from ..util import read_text, write_text
from . import cfg, devcopy, save_settings, settings

CONVARS = ("sv_enforceGameBuild", "sv_pureLevel", "sv_replaceExeToSwitchBuilds")
POOL = "increase_pool_size"
BEGIN = "# ---- the same game as the live server: FiveM does not restart between the two; written by the forge ----"
END = "# ---- end of the same game ----"


def _has(folder: Path) -> bool:
    return (folder / "server.cfg").is_file() and not (folder / devcopy.MADE).is_file()


def live_of(server: Path, here: Path | None = None) -> Path | None:
    """The folder whose server.cfg is that of the live server: the one named when this was made, else the project it lies in. `here`: where one
    stands while making it."""
    named = settings(server).get("live")
    if named and _has(Path(named)):
        return Path(named)
    around = [*server.resolve().parents, *((here.resolve(), *here.resolve().parents) if here else ())]
    return next((d for d in around if d != server.resolve() and _has(d)), None)


def _asked(parsed: cfg.Cfg, skip: set[int] = frozenset()) -> dict[str, str]:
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


def match(server: Path, here: Path | None = None) -> dict:
    """Write the settings of the live server into the server.cfg of this one. What somebody set here otherwise stays and is named."""
    file = server / "server.cfg"
    if settings(server)["edition"] != "legacy" or not file.is_file() or (server / devcopy.MADE).is_file() or cfg.is_public(cfg.parse(server)):
        return {}       # Enhanced runs the newest build only, and a copy has the settings of its original
    live = live_of(server, here)
    if live is None:
        return {}
    text = read_text(file)
    rows = text.split("\n")
    block = range(rows.index(BEGIN), rows.index(END) + 1) if BEGIN in rows and END in rows else range(0)
    want, own = _asked(cfg.parse(live)), _asked(cfg.parse(server), {n + 1 for n in block})
    lines = [_line(k, v) for k, v in want.items() if k not in own]
    rest = [x for n, x in enumerate(rows) if n not in block]
    new = "\n".join([BEGIN, *lines, END, *rest] if lines else rest)
    if new != text:
        write_text(file, new)
    if settings(server).get("live") != str(live):
        save_settings(server, live=str(live))
    other = [f"{k} is {own[k]} here and {want.get(k) or 'not set'} on the live server" for k in own if own[k] != want.get(k)]
    return {**({"same_game": {"from": str(live / "server.cfg"), "set": lines}} if lines else {}),
            **({"restarts_the_game": other, "restarts_fix": "FiveM restarts when one goes from one to the other; take the lines out of this server.cfg unless they are wanted"}
               if other else {})}
