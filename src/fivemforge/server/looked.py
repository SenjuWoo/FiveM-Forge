"""When somebody last looked at what lies on the server, so that work does not begin on an old copy.

`host sync --all` writes it down. Every command that runs in a project with a server says what is missing, until the look is recent and everything it
found is taken in. Only records are read here: nothing is sent, nothing is made, and nothing is held back. Every command passes through here, so
what reads connections is loaded only in a project that has a server.
"""
from __future__ import annotations

import time
from pathlib import Path

from ..util import read_text, save_json, shell_word
from . import load_state, state_dir

STALE_HOURS = 4
NAME = "looked"
UP = 6      # folders above the given one that are searched for the project
SCRIPTS = {".lua", ".js", ".ts", ".cfg", ".sql"}     # new files of these kinds on the server are work of somebody
ABOUT_THE_FORGE = {"host", "capabilities", "doctor", "setup", "install", "sync"}
BEGINNING = {"plan", "next", "survey", "project"}     # their `next` is the look
GIVEN = ("start", "folder", "path", "server", "into")     # where a command can name the folder it works in
FIRST = "before you change anything, look at what lies on the server: others may work on it"


def record(repo: Path, server: str, open_files: int, unread: list[str] | None = None, compared: list[str] | None = None) -> None:
    """`open_files`: changes of others that are not in the project. `unread`: files only on the server that the look did not open.
    `compared`: files outside git that it did open."""
    kept = load_state(repo, NAME)
    kept = kept if isinstance(kept, dict) else {}
    row = kept.get(server)
    seen = set(row.get("seen") or ()) if isinstance(row, dict) else set()
    if not open_files:
        seen |= set(compared or ())
    new = [n for n in unread or () if Path(n).suffix.lower() in SCRIPTS and n not in seen]
    kept[server] = {"when": time.time(), "open": open_files, "new": len(new), "outside_git": bool(new or (open_files and compared)), "seen": sorted(seen)}
    save_json(state_dir(repo) / f"{NAME}.json", kept)


def project(start: Path) -> Path | None:
    """The project that `start` lies in, when it knows a server."""
    start = start.resolve()
    start = start if start.is_dir() else start.parent
    for folder in [start, *start.parents[:UP]]:
        shared = folder / ".fivemforge.json"
        if (folder / ".fivemforge" / "connections.json").is_file() or (shared.is_file() and '"sftp"' in read_text(shared)):
            return folder
    return None


def _servers(repo: Path) -> list[tuple[str, str]]:
    """(the word that names it in a command, the name its record has). The default server; without one, each that could be meant."""
    from . import connections

    data = connections.read(repo)
    saved, profiles = data["connections"], connections._shared(repo)[1]
    if data.get("active") in saved or len(saved) == 1:
        words = [""]
    else:
        words = sorted(saved or profiles) or [""]
    found = [(w, connections.resolve(repo, w, allow_missing=True)) for w in words]
    return [(w, cfg["name"] or cfg["target"]) for w, cfg in found if cfg["name"] or cfg["target"]]


def _state(repo: Path) -> tuple[str, str, str]:
    """(word of the server, why a look is due, its options); why is empty when nothing is due."""
    servers = _servers(repo)
    if not servers:
        return "", "", ""
    kept = load_state(repo, NAME)
    rows = [(word, kept.get(key)) for word, key in servers]
    for word, row in rows:
        if row and (row.get("open") or row.get("new")):
            why = (f"the last look found {row['open']} file(s) changed there that are not taken in" if row.get("open")
                   else f"the last look saw {row['new']} script file(s) on the server that are not in git and did not open them")
            return word, why, (" --apply" if row.get("open") else "") + (" --include-untracked" if row.get("outside_git") else "")
    ages = [(time.time() - row["when"]) / 3600 for _, row in rows if row]
    if not ages:
        return rows[0][0], "never looked from this project", ""
    return (rows[0][0], f"the last look was {int(min(ages))} hours ago", "") if min(ages) >= STALE_HOURS else ("", "", "")


def _word(path: Path) -> str:
    text = path.as_posix()
    return f"'{text}'" if "$" in text and "'" not in text else shell_word(text)     # both shells fill in $ between double quotes


def due(folder: Path) -> dict:
    """Empty: no server here, or the last look is good enough."""
    try:
        repo = project(Path(folder))
        word, why, options = _state(repo) if repo else ("", "", "")
        if not repo or not why:
            return {}
        where = "" if repo == Path.cwd().resolve() else f" --server {_word(repo)}"
    except Exception:  # noqa: BLE001 - a damaged record must not stop the command; what needs the connection says what is wrong with it
        return {}
    run = f"fivemforge host sync{' ' + shell_word(word) if word else ''} --all{options}{where}"
    return {"first": FIRST, "why": why, "run": run, "password": "when sftp asks for one, the person runs it"}


def _named(name: str, call) -> list[Path]:
    """The folders and files a call names that exist."""
    said = [getattr(call, k, None) for k in GIVEN]
    if name == "project":
        said += [getattr(call, "action", None), *(getattr(call, "words", None) or [])[:1]]
    return [Path(x) for x in said if isinstance(x, str) and x and len(x) < 250 and Path(x).exists()]


def remind(name: str, call, result):
    """The answer of any command, with the look in front of it when it is due."""
    if not isinstance(result, dict) or name in ABOUT_THE_FORGE:
        return result
    for folder in _named(name, call) or [Path.cwd()]:
        if got := due(folder):
            out = {"server_first": got, **result}
            if name in BEGINNING:
                out["next"] = got["run"]
            return out
    return result
