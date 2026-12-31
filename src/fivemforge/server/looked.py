"""When somebody last looked at what lies on the server, so that work does not begin on an old copy, and what that look found.

`host sync` writes it down, every command in a project with a server reads it:

    server_first     something is to do before work begins: nobody looked, the look is old, changes of others are not taken in (`run` does it),
                     or an --apply left files that only a person can decide (`do` says how; no command is named, for none may be run over them)
    new_on_server    files that lie only there: named for some hours by the commands that begin work, with nothing to run

Only records are read here: nothing is sent, nothing is made, and nothing is held back. Every command passes through here, so what reads
connections is loaded only in a project that has a server.

    .fivemforge/looked.json        {server: {"when", "waiting": [files to take in], "undecided": {file: how the --apply left it}, "unlisted": why the
                                   server gave no list, "new": [{"when", "count", "files"}]}}
    .fivemforge/server-only.json   {server: {file only there: a mark that changes with it}}; read by `host sync` alone, it can be long
"""
from __future__ import annotations

import re
import time
import zlib
from pathlib import Path

from ..util import read_text, save_json, shell_word, short
from . import load_state, state_dir

STALE_HOURS = 4
NAME, THERE = "looked", "server-only"
UP = 6      # folders above the given one that are searched for the project
KEPT = 10   # names of one look that are written down
ABOUT_THE_FORGE = {"host", "capabilities", "doctor", "setup", "install", "sync"}
BEGINNING = {"plan", "next", "survey", "project"}     # their `next` is the look
FOLDERS = {"server", "start", "into", "parent", "inside", "folder"}     # options that name the project; every word without an option can, too
FIRST = "before you change anything, look at what lies on the server: others may work on it"
ONCE = "once per person, with an account of your own"
NEW = ("they lie only on the server: not in git here, and not compared. Find out what they are, or ask who made them, before you build the same thing. "
       "What the server writes itself belongs under `server_owned` in .fivemforge.json")
LOOK, CONNECT = "fivemforge host sync", "fivemforge host connect"


def decide(command: str) -> str:
    """What to do about files that an --apply could not put together. Never the same --apply again."""
    return ("open each of them, keep what is right, delete the marks, then git add and git commit. To keep your own version as it was: "
            f"{command} --keep <file>; to take the one of the server: --accept <file>")


# ---- written by `host sync` -------------------------------------------------------------------------------------------------


def record(repo: Path, server: str, look, *, whole: bool, waiting: list[str], undecided: list[str]) -> dict:
    """`look`: serverfiles.Look, after it read. `whole`: it saw everything; else an --apply that only settled the files it compared.
    Returns what is to be said about files that lie only on the server."""
    kept = load_state(repo, NAME)
    kept = kept if isinstance(kept, dict) else {}
    old, now, compared = _row(kept.get(server)), time.time(), set(look.names)
    left = {n: _bytes(repo / n) for n in undecided}
    if whole:
        fresh = [n for n in _arrived(repo, server, look) if n not in compared]
        new = [*_still(old["new"], compared | set(look.under_root)), *([{"when": now, "count": len(fresh), "files": fresh[:KEPT]}] if fresh else [])]
        # A server that gives no list twice in a row gives none: then this look is the best there is.
        row = {"when": now if look.known or old["unlisted"] else 0, "waiting": waiting, "undecided": left, "new": new,
               "unlisted": "" if look.known else short(look.list_error or "no answer", 120)}
    else:
        row = {**old, "waiting": [n for n in old["waiting"] if n not in compared],
               "undecided": {**{n: was for n, was in old["undecided"].items() if n not in compared}, **left}}
    kept[server] = row
    save_json(state_dir(repo) / f"{NAME}.json", kept)
    return _news(row)


def _bytes(file: Path) -> int | None:
    return zlib.crc32(file.read_bytes()) if file.is_file() else None


def _still(new: list[dict], here: set[str]) -> list[dict]:
    """What earlier looks saw for the first time, without the files that are in the project by now."""
    out = []
    for row in new:
        files = [n for n in row["files"] if n not in here]
        count = row["count"] - len(row["files"]) + len(files)
        if count > 0 and _recent(row["when"]):
            out.append({**row, "count": count, "files": files})
    return out


def _arrived(repo: Path, server: str, look) -> list[str]:
    """Files only on the server that no look has seen before, or not like this. A list names all of them; the log only what was written since,
    with the time instead of a size."""
    kept = load_state(repo, THERE)
    kept = kept if isinstance(kept, dict) else {}
    known: dict = kept[server] if isinstance(kept.get(server), dict) else {}
    if look.mode == "incremental":
        fresh = [n for n, mark in look.there.items() if known.get(n) != mark]
        now = {**known, **look.there}
    else:
        fresh = [n for n, mark in look.there.items() if n not in known or known[n] != mark and not str(known[n]).startswith("log ")]
        now = look.there if look.known else known
    if now != known:
        kept[server] = now
        save_json(state_dir(repo) / f"{THERE}.json", kept)
    return fresh


# ---- read by every command -----------------------------------------------------------------------------------------------------


def project(start: Path) -> Path | None:
    """The project that `start` lies in, when it knows a server."""
    start = start.resolve()
    start = start if start.is_dir() else start.parent
    for folder in [start, *start.parents[:UP]]:
        shared = folder / ".fivemforge.json"
        if (folder / ".fivemforge" / "connections.json").is_file() or (shared.is_file() and '"sftp"' in read_text(shared)):
            return folder
    return None


def due(folder: Path, here: Path | None = None) -> dict:
    """What is to do on the server before work begins; {} when nothing is. `here`: where the command will be typed."""
    repo = _project(folder)
    if not repo:
        return {}
    tail, extra = _where(repo, here or Path.cwd())
    try:
        got = next((x for s in _servers(repo) if (x := _asks(repo, s, tail))), {})
    except Exception as e:  # noqa: BLE001 - whatever is wrong with these files must not stop the command
        got = {"why": f"never looked, as far as can be read: {short(str(e), 160)}",
               "do": "repair .fivemforge/connections.json, or the `sftp` part of .fivemforge.json; or delete the first and save the address again "
                     f"with `{CONNECT}`. Then look: `{LOOK} --all`"}
    if not got:
        return {}
    return {"first": FIRST, **got, **(extra if "run" in got else {}), **({"password": "when sftp asks for one, the person runs it"} if "run" in got else {})}


def news(folder: Path) -> dict:
    """What the last looks saw that lies only on the server; {} when there is nothing to say."""
    repo = _project(folder)
    try:
        rows = _rows(repo) if repo else {}
        return next((got for s in (_servers(repo) if repo and rows else ()) if (got := _news(_row(rows.get(s["key"]))))), {})
    except Exception:  # noqa: BLE001 - `due` says what is wrong
        return {}


def _project(folder: Path) -> Path | None:
    try:
        return project(Path(folder))
    except (OSError, ValueError):
        return None


def _rows(repo: Path) -> dict:
    kept = load_state(repo, NAME)
    return kept if isinstance(kept, dict) else {}


def _row(raw) -> dict:
    """One record. What is damaged in it counts as never seen."""
    raw = raw if isinstance(raw, dict) else {}
    when, waiting, undecided, new = (raw.get(k) for k in ("when", "waiting", "undecided", "new"))
    return {"when": when if isinstance(when, (int, float)) and when > 0 else 0,
            "waiting": [n for n in waiting if isinstance(n, str)] if isinstance(waiting, list) else [],
            "undecided": undecided if isinstance(undecided, dict) else {},
            "unlisted": str(raw.get("unlisted") or ""),
            "new": [x for x in new if isinstance(x, dict) and x.keys() >= {"when", "count", "files"}] if isinstance(new, list) else []}


def _recent(when: float) -> bool:
    return 0 <= time.time() - when < STALE_HOURS * 3600


def _news(row: dict) -> dict:
    if not _recent(row["when"]):
        return {}
    rows = [x for x in row["new"] if _recent(x["when"])]
    said = {"count": sum(x["count"] for x in rows), "files": [n for x in rows for n in x["files"]][:KEPT], "note": NEW} if rows else {}
    if row["unlisted"]:
        said["note"] = f"the server gives no list of its files ({row['unlisted']}): files that others add there are not seen. A panel key can list them"
    return said


def _servers(repo: Path) -> list[dict]:
    """The servers that can be meant: the default one; without one, each. `word` names it in a command, `key` in the records."""
    from . import connections

    data = connections.read(repo)
    saved, profiles = data["connections"], connections._shared(repo)[1]
    one = data.get("active") in saved or len(saved) == 1 or not (saved or profiles)
    found = [(w, connections.resolve(repo, w, allow_missing=True)) for w in ([""] if one else sorted(saved or profiles))]
    found = [(w, cfg) for w, cfg in found if cfg["name"] or cfg["target"] or cfg.get("panel")]
    which = f" <{'|'.join(w for w, _ in found)}>" if len(found) > 1 else ""
    account = " --user <your SFTP account>" if any(cfg["host"] and not cfg["user_known"] for _, cfg in found) else ""
    connect = "" if saved else f"{CONNECT}{which}{account}"
    only = (f"`{connect}` makes one of them the only one that counts" if connect else
            'work on one of them only: write its name behind "active" in .fivemforge/connections.json') if which else ""
    return [{"word": w, "key": cfg["name"] or cfg["target"], "connect": connect, "only": only} for w, cfg in found]


def _asks(repo: Path, server: dict, tail: str) -> dict:
    """{why, run or do} for one server; both speak of the same one."""
    kept = _rows(repo).get(server["key"])
    row, of = _row(kept), f"{server['word']}: " if server["word"] else ""
    sync = f"{LOOK}{' ' + shell_word(server['word']) if server['word'] else ''} --all"
    choice = {"or": server["only"]} if server["only"] else {}
    if left := [n for n, was in row["undecided"].items() if _undecided(repo / n, was)]:
        return {"why": f"{of}both you and somebody else changed {_files(left)}, and nobody has decided yet", "do": decide(f"{sync} --apply{tail}")}
    if row["waiting"]:      # after a decision only a new look knows whether --apply would undo it
        return {"why": f"{of}the last look found changes that are not taken in: {_files(row['waiting'])}",
                "run": sync + ("" if row["undecided"] else " --apply") + tail, **choice}
    if _recent(row["when"]):
        return {}
    if row["when"]:
        return {"why": f"{of}the last look was {(time.time() - row['when']) / 3600:.0f} hours ago", "run": sync + tail, **choice}
    if row["unlisted"]:
        return {"why": f"{of}the last look got no list of the files there ({row['unlisted']}), so new files of others were not seen", "run": sync + tail, **choice}
    if server["connect"] and not isinstance(kept, dict):
        return {"why": f"{of}never looked from this project, and no connection of yours is saved here", "run": server["connect"] + tail}
    return {"why": f"{of}never looked from this project", "run": sync + tail, **choice}


def _files(names: list[str]) -> str:
    return f"{len(names)} file{'s' * (len(names) > 1)} ({', '.join(short(n, 120) for n in names[:3])}{', ..' if len(names) > 3 else ''})"


def _undecided(file: Path, was) -> bool:
    """Nobody touched it since the --apply, or the marks are still in it."""
    from .texts import has_markers

    data = file.read_bytes() if file.is_file() else None
    return (None if data is None else zlib.crc32(data)) == was or data is not None and has_markers(data)


def _where(repo: Path, here: Path) -> tuple[str, dict]:
    """(what a command needs to mean this project, or else where to type it)."""
    if repo == here.resolve():
        return "", {}
    text = repo.as_posix()
    if not re.search(r"[$`]", text):
        return f" --server {shell_word(text)}", {}
    if "'" in text:     # no way to write it that every shell reads
        return "", {"in": text}
    return f" --server '{text}'", {}    # between double quotes both shells would fill in what stands behind these


# ---- where it is said -------------------------------------------------------------------------------------------------------------


def begin(folder: Path, steps: list[dict]) -> list[dict]:
    """The steps of a new job, with the look in front of them."""
    repo = _project(folder)
    if not repo:
        return steps
    got = due(folder, folder)
    n = next((i for i, s in enumerate(steps) if not s.get("run", "").startswith(CONNECT)), len(steps))
    connecting, rest = steps[:n], [dict(s) for s in steps[n:]]
    if (repo / ".fivemforge" / "connections.json").is_file():
        connecting = []     # this person has done it
    if not got:
        return [*connecting, *rest]
    if "run" not in got:
        return [{"do": got["do"], "why": got["why"]}, *rest]
    first = got["run"]
    tail = _where(repo, folder)[0]
    if first.startswith(CONNECT):       # it makes that server the default, so nothing behind it has to name one
        connecting, first = [{"run": first, "why": ONCE}], f"{LOOK} --all{tail}"
    named = first.partition(" --all")[0]
    for s in rest:
        if s.get("run", "").startswith(LOOK):
            s["run"] = named + s["run"].removeprefix(LOOK) + tail
    look = [] if rest and rest[0].get("run", "").startswith(LOOK) else [{"run": first, "why": FIRST}]
    return [*connecting, *look, *rest]


def _named(c, call) -> list[Path]:
    """The folders and files a call works on: every word without an option that exists, and what the options for a folder say."""
    said = []
    for a in c.args:
        if not a.option or a.dest in FOLDERS:
            value = getattr(call, a.dest, None)
            said += value[:6] if isinstance(value, list) else [value]
    return [p for x in said if isinstance(x, str) and 0 < len(x) < 250 and (p := _there(x))]


def _there(text: str) -> Path | None:
    try:
        return Path(text) if Path(text).exists() else None
    except (OSError, ValueError):
        return None


def remind(c, call, result):
    """The answer of any command, with what is to know about the server."""
    if not isinstance(result, dict) or c.name in ABOUT_THE_FORGE:
        return result
    folders = _named(c, call) or [Path.cwd()]
    first = next((got for f in folders if (got := due(f))), {})
    out = {"server_first": first, **result} if first else result
    if c.name in BEGINNING:
        if "run" in first:
            out["next"] = first["run"]
        if seen := next((got for f in folders if (got := news(f))), {}):
            out["new_on_server"] = seen
    return out
