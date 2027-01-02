"""Closing the game that is on a development server, without the question "Are you sure you want to quit?".

Closing its window makes the game ask the person. Its own quit, called from inside by forge-live, does not reach any other game than the one on
that server. What does not end that way within a few seconds is ended from outside, when it is the only game on this PC.
"""
from __future__ import annotations

import csv
import re
import time
from pathlib import Path

from ..util import ForgeError, run_proc
from . import live, process, quote

GAME = re.compile(r"(?i)^FiveM_.*GTAProcess(?:\.exe)?$")
ITS_OWN = re.compile(r"(?i)^FiveM(?:\.exe$|_)")     # the starter, the pages and the helpers beside it; not FXServer


def _programs() -> list[tuple[str, int]]:
    """(name, pid) of every program of FiveM on this PC."""
    if not process.WINDOWS:
        return []
    rows = csv.reader(run_proc(["tasklist", "/FO", "CSV", "/NH"], timeout=30)["stdout"].splitlines())
    return [(r[0], int(r[1])) for r in rows if len(r) > 1 and r[1].isdigit() and ITS_OWN.match(r[0])]


def running() -> list[int]:
    return [pid for name, pid in _programs() if GAME.match(name)]


def _gone(pids: list[int], seconds: float) -> bool:
    """Has one of these games ended?"""
    until = time.time() + seconds
    while set(pids) <= set(running()):
        if time.time() > until:
            return False
        time.sleep(0.5)
    return True


def close(server: Path, player: int | None = None, force: bool = False, wait: float = 10) -> dict:
    """Close the game of a player on this server. `force`: end the one game on this PC, also when it does not answer or is on no server any more."""
    games = running()
    if not games:
        return {"ok": True, "note": "no game runs on this PC"}
    try:
        live.call(server, "quit", {"player": player}, timeout=10)
    except ForgeError as e:
        if not force:
            raise ForgeError(f"the game on this PC was not reached through this server: {e}", "--force ends it from outside; ask the person first when they may be playing "
                             "somewhere else", next=f"fivemforge live quit --force --server {quote(server)}") from None
    else:
        if _gone(games, wait):
            return {"ok": True, "closed": "by its own quit"}
    if len(games) > 1:
        raise ForgeError(f"{len(games)} games run on this PC, and nobody can tell from outside which one is meant", "the person closes it")
    for _, pid in _programs():
        process.kill_tree(pid, process.born(pid))
    return {"ok": _gone(games, 5), "closed": "from outside"}
