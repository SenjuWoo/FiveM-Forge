"""The result of a run, kept as long as nothing it read has changed: check, optimize, audit and `check --next` then ask once and read four times.

    k = key(resources, others, edition, root)
    recall(k)            -> what store() was given, or None
    store(k, data)

The key holds path, size and time of every file of the resources and of the files around them, the forge itself and the day: what comes from
outside, like the installed game, is asked again tomorrow.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from functools import cache
from pathlib import Path

from ..util import home, load_json, write_text

WORTH = 1.5  # seconds a run has to take before its result is kept
KEEP = 40
AROUND = (".cfg", ".json", ".sql", ".lua")
SKIP = {".git", "node_modules", ".forge", ".fivemforge", "cache"}


def _files(folder: str, deep: bool = True, suffixes: tuple = ()) -> list[str]:
    out, todo = [], [folder]
    while todo:
        try:
            rows = list(os.scandir(todo.pop()))
        except OSError:
            continue
        for e in rows:
            if e.is_dir(follow_symlinks=False):
                if deep and e.name not in SKIP:
                    todo.append(e.path)
            elif not suffixes or e.name.lower().endswith(suffixes):
                s = e.stat()
                out.append(f"{e.path}|{s.st_size}|{s.st_mtime_ns}")
    return sorted(out)


@cache
def _forge() -> str:
    return hashlib.sha256("\n".join(_files(str(Path(__file__).resolve().parents[1]), suffixes=(".py", ".json", ".lua"))).encode()).hexdigest()


def _around(root: Path) -> list[Path]:
    """The folder that was asked for, and those above it up to the server that holds `resources`."""
    up = [root, *root.parents]
    at = next((i for i, p in enumerate(up) if p.name == "resources"), None)
    return up[:1] if at is None else up[: at + 2]


def key(resources: list, others: list, edition: str, root: Path | None) -> str:
    known = hashlib.sha256("\n".join([_forge(), edition, str(root), time.strftime("%Y-%m-%d"), str(home())]).encode("utf-8", "replace"))
    mine = {str(r.path) for r in resources}
    for path in sorted(mine | {str(r.path) for r in others}):
        known.update(f"\n{path in mine} {path}\n".encode("utf-8", "replace"))
        known.update("\n".join(_files(path)).encode("utf-8", "replace"))
    for folder in _around(root) if root else ():
        rows = _files(str(folder), False, AROUND)
        for sub in os.scandir(folder) if folder.is_dir() else ():
            if sub.is_dir(follow_symlinks=False):
                rows += _files(sub.path, False, (".cfg",))
        known.update("\n".join(rows).encode("utf-8", "replace"))
    return known.hexdigest()


def _place(k: str) -> Path:
    return home() / "cache" / "lint" / f"{k}.json"


def recall(k: str) -> dict | None:
    try:
        return load_json(_place(k))
    except (OSError, ValueError):
        return None


def store(k: str, data: dict) -> None:
    """Keeps the newest results. A full disk or a folder that is not ours is no reason to fail a check."""
    try:
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        if json.loads(text) != data:  # something that JSON changes, like a tuple: better asked again
            return
        now = _place(k)
        write_text(now, text)
        # The clock of a file has steps: what was just written comes first also when others have the same time
        for old in sorted(now.parent.glob("*.json"), key=lambda p: (p != now, -p.stat().st_mtime_ns))[KEEP:]:
            old.unlink(missing_ok=True)
    except (OSError, TypeError, ValueError):
        return
