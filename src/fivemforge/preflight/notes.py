"""What was proven for exactly these files. Kept in .fivemforge/preflight.json of the project, which git ignores.

    {"server": folder of the test server, "resources": {name: {"files": mark, "needs": {name: mark}, "proofs": {check: when}, "state", "when", ..}}}

A mark is made of the names and the bytes of everything the game can load: one changed byte in there, or in a resource it depends on, makes the
note old. A changed README does not.
"""
from __future__ import annotations

import hashlib
import time
from pathlib import Path

from ..dev.files import is_paper
from ..resources import Resource
from ..server import load_state, startup, state_dir
from ..util import save_json

FILE = "preflight"
STATES = ("untested", "offline", "ran on a server", "seen by a person")


def mark(res: Resource) -> str:
    whole = hashlib.sha256()
    for f in res.files:
        if is_paper(f):
            continue
        with open(res.path / f, "rb") as data:
            whole.update(f"{f}\0{hashlib.file_digest(data, 'sha256').hexdigest()}\n".encode())
    return whole.hexdigest()[:24]


def needed(res: Resource, known: dict[str, Resource]) -> list[Resource]:
    """What it declares as a dependency, and what that declares, as far as the project has it."""
    out, todo = {}, startup.declared(res)
    while todo:
        name = todo.pop()
        if name in known and name not in out and name != res.name:
            out[name] = known[name]
            todo += startup.declared(known[name])
    return [out[n] for n in sorted(out)]


def read(project: Path) -> dict:
    kept = load_state(project, FILE)
    kept = kept if isinstance(kept, dict) else {}
    for k in ("loaded_as", "testing", "asked", "log"):
        if k in kept and not isinstance(kept[k], dict):
            kept[k] = {}
    if not isinstance(kept.get("server", ""), str):
        del kept["server"]
    if not isinstance(kept.get("began", 0), (int, float)):
        del kept["began"]
    rows = kept.get("resources")
    return {**kept, "resources": {k: v for k, v in rows.items() if isinstance(v, dict)} if isinstance(rows, dict) else {}}


def remember(project: Path, **values) -> None:
    save_json(state_dir(project) / f"{FILE}.json", {**read(project), **values}, indent=1)


def write(project: Path, res: Resource, known: dict[str, Resource], state: str, **more) -> dict:
    """A new result for the files as they are now. What was proven for the same files before stays, and the state never falls."""
    old = current(project, res, known)
    marks = {"files": mark(res), "needs": {r.name: mark(r) for r in needed(res, known)}}
    fresh = old.get("files") != marks["files"] or old.get("stale")
    if not fresh and STATES.index(old["state"]) > STATES.index(state):
        state = old["state"]
    proofs = {**({} if fresh else old.get("proofs", {})), **more.pop("proofs", {})}
    kept = {} if fresh else {k: v for k, v in old.items() if k != "stale"}
    failed = sorted(k for k, v in proofs.items() if v == "failed")
    row = {**kept, **marks, "state": state, "when": time.strftime("%Y-%m-%d %H:%M"), "proofs": proofs, "failed": failed, **more}
    rows = read(project)["resources"]
    rows[res.name] = row
    remember(project, resources=rows)
    return row


def current(project: Path, res: Resource, known: dict[str, Resource]) -> dict:
    """The note as it counts now: {"state": "untested"} without one, and with {"stale": why, "was": state} when something changed since."""
    row = read(project)["resources"].get(res.name)
    if not row or row.get("state") not in STATES:
        return {"state": "untested"}
    now = {r.name: mark(r) for r in needed(res, known)}
    other = sorted(k for k in now.keys() | row.get("needs", {}).keys() if now.get(k) != row.get("needs", {}).get(k))
    if row.get("files") != mark(res):
        why = "its files changed since"
    elif other:
        why = f"{', '.join(other[:4])} changed since, which it depends on"
    else:
        return row
    return {"state": "untested", "stale": why, "was": f"{row['state']}, {row.get('when', '?')}"}


def good(row: dict, level: str) -> bool:
    """Is that state enough for what the change needs?"""
    want = {"none": 0, "offline": 1, "server": 2, "game": 3, "players": 3}[level]
    unseen = row.get("not_looked_at") and STATES.index(row["state"]) < 3      # a page nobody and nothing has looked at
    return not row.get("failed") and not (unseen and want) and STATES.index(row["state"]) >= want and (level != "players" or bool(row.get("two_players")))
