"""When somebody last looked at what lies on the server, so that work does not begin on an old copy.

`host sync --all` writes it down. Every command that runs in a project with a server says what is missing, until the look is recent and everything it
found is taken in. Only records are read here: nothing is sent, nothing is made, and nothing is held back.
"""
from __future__ import annotations

import time
from pathlib import Path

from ..util import ForgeError, save_json
from . import connections, load_state, quote, state_dir

STALE_HOURS = 4
NAME = "looked"
UP = 6      # folders above the given one that are searched for the project
ABOUT_THE_FORGE = {"host", "capabilities", "doctor", "setup", "install", "sync"}
BEGINNING = {"plan", "next", "survey", "project"}     # their `next` is the look
GIVEN = ("start", "folder", "path", "server", "action", "into")     # where a command can name the folder it works in
FIRST = "before you change anything, look at what lies on the server: others may work on it"


def record(repo: Path, server: str, open_files: int) -> None:
    """`open_files`: changes of others that the look found and that are not in the project."""
    kept = load_state(repo, NAME)
    kept[server] = {"when": time.time(), "open": open_files}
    save_json(state_dir(repo) / f"{NAME}.json", kept)


def project(start: Path) -> Path | None:
    """The project that `start` lies in, when it knows a server."""
    start = start.resolve()
    start = start if start.is_dir() else start.parent
    for folder in [start, *start.parents[:UP]]:
        if (folder / connections.FILE).is_file() or (folder / ".fivemforge.json").is_file():
            return folder
    return None


def due(folder: Path) -> dict:
    """Empty: no server here, or the last look is good enough."""
    try:
        repo = project(Path(folder))
        if not repo:
            return {}
        cfg = connections.resolve(repo, allow_missing=True)
    except (ForgeError, OSError):
        return {}       # the command that needs the connection says what is wrong with it
    server = cfg["name"] or cfg["target"]
    if not server:
        return {}
    row = load_state(repo, NAME).get(server)
    apply = ""
    if not row:
        why = "never looked from this project"
    elif row.get("open"):
        why, apply = f"the last look found {row['open']} file(s) changed there that are not taken in", " --apply"
    elif (hours := (time.time() - row.get("when", 0)) / 3600) >= STALE_HOURS:
        why = f"the last look was {int(hours)} hours ago"
    else:
        return {}
    where = "" if repo == Path.cwd().resolve() else f" --server {quote(repo)}"
    return {"first": FIRST, "why": why, "run": f"fivemforge host sync --all{apply}{where}", "password": "when sftp asks for one, the person runs it"}


def remind(name: str, call, result):
    """The answer of any command, with the look in front of it when it is due."""
    if not isinstance(result, dict) or name in ABOUT_THE_FORGE:
        return result
    said = [getattr(call, k, None) for k in GIVEN]
    for folder in [*(Path(x) for x in said if isinstance(x, str) and x and len(x) < 250 and Path(x).exists()), Path.cwd()]:
        if got := due(folder):
            out = {"server_first": got, **result}
            if name in BEGINNING:
                out["next"] = got["run"]
            return out
    return result
