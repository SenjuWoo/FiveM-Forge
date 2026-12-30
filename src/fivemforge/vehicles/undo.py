"""The way back for changes to a vehicle resource: the files as they were lie in the data folder of the forge, never inside the resource.

with keep(res) as step:       # nothing is stored when the body fails
    ...
step.changed                  # the files that are different now
back(res)                     # the state before the last change
"""

from __future__ import annotations

import hashlib
import shutil
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from ..resources import Resource
from ..util import ForgeError, data_dir, load_json, save_json, sha256

MOST = 10  # changes that are kept per resource


def _home(res: Resource) -> Path:
    place = str(res.path.resolve()).lower()
    return data_dir() / "vehicle-undo" / f"{res.name}-{hashlib.sha256(place.encode()).hexdigest()[:10]}"


def _files(res: Resource, only: tuple = ()) -> dict[str, Path]:
    if only:
        return {Path(p).relative_to(res.path).as_posix(): Path(p) for p in only if Path(p).is_file()}
    return {
        p.relative_to(res.path).as_posix(): p
        for p in sorted(res.path.rglob("*"))
        if p.is_file() and p.relative_to(res.path).parts[0] not in (".git", "node_modules")
    }


@contextmanager
def keep(res: Resource, only: tuple = ()):
    """`only` = the files that can change, when that is known: a pack of a gigabyte is not copied for one number."""
    home = _home(res)
    steps = sorted((int(p.name) for p in home.glob("[0-9]*")), reverse=True) if home.is_dir() else []
    now = home / str(steps[0] + 1 if steps else 1)
    before = _files(res, only)
    marks = {}
    for rel, p in before.items():
        (now / "files" / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, now / "files" / rel)
        marks[rel] = sha256(p)
    step = SimpleNamespace(changed=[])
    try:
        yield step
    except BaseException:
        after = _files(res, only)
        for rel in after.keys() - before.keys():
            after[rel].unlink()
        for rel, mark in marks.items():
            if rel not in after or sha256(after[rel]) != mark:
                (res.path / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(now / "files" / rel, res.path / rel)
        shutil.rmtree(now, ignore_errors=True)
        raise
    after = _files(res, only)
    same = {rel for rel, mark in marks.items() if rel in after and sha256(after[rel]) == mark}
    step.changed = sorted((after.keys() | marks.keys()) - same)
    if not step.changed:
        shutil.rmtree(now, ignore_errors=True)
        return
    for rel in same:
        (now / "files" / rel).unlink()
    save_json(
        now / "step.json", {"new": sorted(after.keys() - marks.keys()), "after": {rel: sha256(after[rel]) for rel in step.changed if rel in after}}
    )
    for old in steps[MOST - 1 :]:
        shutil.rmtree(home / str(old), ignore_errors=True)


def back(res: Resource, force: bool = False) -> dict:
    home = _home(res)
    steps = sorted((int(p.name) for p in home.glob("[0-9]*")), reverse=True) if home.is_dir() else []
    if not steps:
        raise ForgeError(
            f"nothing to undo in {res.name}",
            "the forge keeps the files from before its own last ten changes to a vehicle, in the place where it stands now",
        )
    last = home / str(steps[0])
    row, files = load_json(last / "step.json"), sorted(p for p in (last / "files").rglob("*") if p.is_file())
    touched = [rel for rel, mark in row["after"].items() if not (res.path / rel).is_file() or sha256(res.path / rel) != mark]
    if touched and not force:
        raise ForgeError(f"changed by somebody else since: {', '.join(touched[:5])}", "--force puts the older version there anyway")
    for rel in row["new"]:
        (res.path / rel).unlink(missing_ok=True)
    for p in files:
        rel = p.relative_to(last / "files")
        (res.path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, res.path / rel)
    shutil.rmtree(last)
    return {
        "resource": str(res.path),
        "put_back": [p.relative_to(last / "files").as_posix() for p in files],
        **({"removed": row["new"]} if row["new"] else {}),
        "older_steps": len(steps) - 1,
    }
