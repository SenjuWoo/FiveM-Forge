"""Closing the game that is on a development server, without the question "Are you sure you want to quit?".

Closing its window makes the game ask the person. Its own quit, called from inside by forge-live, does not. `live` drives only servers that listen on
this PC and nowhere else, so whoever is on that server plays here: with one game on this PC it is that one, and it may be ended from outside when it
does not react. Ended are that game and the FiveM.exe that started it, nothing else with a similar name.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from ..util import ForgeError
from . import live, process, quote

GAME = re.compile(r"(?i)^FiveM_(?:b\d+_)?GTAProcess(?:\.exe)?$")
Row = tuple[str, int, int]


def _everything() -> list[Row]:
    """(name, pid, parent) of what runs on Windows, out of a snapshot: `tasklist` came back empty on a busy PC, and "nothing runs" would have been wrong."""
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t), ("module", wintypes.DWORD),
                    ("threads", wintypes.DWORD), ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD), ("name", wintypes.WCHAR * 260)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    shot = wintypes.HANDLE(k.CreateToolhelp32Snapshot(2, 0))      # TH32CS_SNAPPROCESS
    row, out = Entry(), []
    row.size = ctypes.sizeof(Entry)
    try:
        more = k.Process32FirstW(shot, ctypes.byref(row))
        while more:
            out.append((row.name, row.pid, row.parent))
            more = k.Process32NextW(shot, ctypes.byref(row))
    finally:
        k.CloseHandle(shot)
    if not out:
        raise ForgeError("Windows did not say which programs run", "try again")
    return out


def running() -> list[list[tuple[int, int | None]]]:
    """Each game on this PC as [(pid, when it was created)]: the FiveM.exe that started it, when it is still there, and the game itself."""
    if not process.WINDOWS:
        return []
    rows = _everything()
    names, out = {pid: name for name, pid, _ in rows}, []
    for name, pid, parent in rows:
        since = process.born(pid) if GAME.match(name) else None
        if since is None:
            continue
        starter = process.born(parent) if names.get(parent, "").lower() == "fivem.exe" else None
        out.append([*([(parent, starter)] if starter is not None and starter <= since else []), (pid, since)])
    return out


def _gone(games: list, seconds: float) -> bool:
    """Has one of these games ended?"""
    until = time.time() + seconds
    while all(process.born(pid) == since for pid, since in (g[-1] for g in games)):
        if time.time() > until:
            return False
        time.sleep(0.5)
    return True


def _is_on(server: Path, player: int | None) -> str:
    """Why this player is not on the server, or nothing."""
    try:
        there = [p["id"] for p in live.call(server, "players").get("players") or []]
    except ForgeError as e:
        return str(e)
    return "" if (player in there if player is not None else there) else "nobody is on it" if player is None else f"player {player} is not on it"


def close(server: Path, player: int | None = None, force: bool = False, wait: float = 10) -> dict:
    """Close the game of a player on this server. `force`: end the one game on this PC, whatever server it is on."""
    games = running()
    if not games:
        return {"ok": True, "note": "no game runs on this PC"}
    elsewhere = _is_on(server, player)
    if elsewhere and not force:
        raise ForgeError(f"the game on this PC is not on this server: {elsewhere}", "--force ends it all the same; ask the person first, they may be playing "
                         "somewhere else", next=f"fivemforge live quit --force --server {quote(server)}")
    if not elsewhere:
        try:
            live.call(server, "quit", {"player": player})
        except ForgeError:
            wait = 0        # it hangs, or it was gone before the answer
        if _gone(games, wait):
            return {"ok": True, "closed": "by its own quit"}
    if len(games) > 1:
        raise ForgeError(f"{len(games)} games run on this PC, and nobody can tell from outside which one is meant", "the person closes it")
    for pid, since in games[0]:
        process.kill_tree(pid, since)
    return {"ok": _gone(games, 5), "closed": "from outside"}
