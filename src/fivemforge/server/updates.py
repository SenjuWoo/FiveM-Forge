"""A numbered archive of what changed on the server since the last one, for the person who works on it without git.

Somebody who edits files on the server mostly starts from a folder on his PC. When that folder is old, his next upload brings old mistakes
back. So after an upload he gets this archive, unpacks it over his folder, and deletes what `REMOVED.txt` names.
"""
from __future__ import annotations

import time
import zipfile
from pathlib import Path

from .. import leaks
from ..util import ForgeError
from . import changes, deploys, hosted, state_dir, texts

ALL_TIMES = (2026, 1, 1, 0, 0, 0)   # the same content gives the same archive


def pack(repo_dir, target: str = "", *, since: str = "", out: str | None = None, everything: bool = False,
         force: bool = False) -> dict:
    at = hosted.place(repo_dir, target, only_name=True)
    repo, key = at.repo, deploys.bookmark(at.repo, at.name)     # the main server is the same one before and after its address was saved
    notes = deploys.last_state(repo).get("packs", {}).get(key, {})
    now = deploys.commit_of(repo, deploys.since_for(repo, at.name))
    last = notes.get("commit", "")
    first = everything or not since and not deploys.commit_of(repo, last or "-")
    if first:
        names, removed, start = _all_files(repo, now), [], ""
    else:
        start = deploys.commit_of(repo, since or last)
        if not start:
            raise ForgeError(f"the project has no version {since!r}", "give a tag or a commit, or leave --since out", next="git log --oneline -10")
        ch = _between(repo, start, now)
        names, removed = [*ch[0]], [*ch[1]]
    keys = {} if force else _keys(repo, now, names)
    names = [n for n in names if n not in keys]
    number = int(notes.get("number") or 0) + 1
    if not names and not removed:
        return {"ok": True, "files": 0, "note": f"nothing changed on the server since archive {number - 1}", "next": at.command("history")}
    folder = Path(out) if out else state_dir(repo) / "packs"
    if out and folder.suffix.lower() == ".zip":
        path = folder
    else:
        path = folder / f"{deploys.slug(at.name or 'server')}-update-{number:03d}-{time.strftime('%Y-%m-%d')}.zip"
    if path.exists():
        raise ForgeError(f"{path} exists already", "name another file or folder with --out")
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
            for i in range(0, len(names), 200):
                for n, data in changes.blobs(repo, now, names[i:i + 200]).items():
                    z.writestr(zipfile.ZipInfo(n, ALL_TIMES), data, zipfile.ZIP_DEFLATED)
            if removed:
                z.writestr(zipfile.ZipInfo("REMOVED.txt", ALL_TIMES), "Delete these files, they are gone on the server:\r\n\r\n" + "\r\n".join(removed) + "\r\n")
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)
    packs = deploys.last_state(repo).get("packs", {})
    deploys.save_last_state(repo, packs={**packs, key: {"number": number, "commit": now}})
    return {"ok": True, "archive": str(path), "number": number, "files": len(names), "removed": len(removed), "bytes": path.stat().st_size,
            "holds": "everything of the project" if first else f"what changed since {since or f'archive {number - 1}'}",
            "for_them": "unpack it over your folder, let it replace files" + (", then delete what REMOVED.txt names" if removed else ""),
            **({"left_out": keys, "fix": "these files hold a key. Keys belong into secrets.cfg; --force packs them all the same"} if keys else {}),
            **({"note": "the first archive holds the whole project; from now on only the changes"} if first and not everything else {}),
            "next": at.command("history")}


def _keys(repo: Path, commit: str, names: list[str]) -> dict[str, str]:
    """An archive goes to another person, by mail or chat."""
    found = {}
    for i in range(0, len(names), 200):
        for n, data in changes.blobs(repo, commit, names[i:i + 200]).items():
            hit = next(leaks.find(data.decode("utf-8", "replace")), None) if texts.is_text(data) else None
            if hit:
                found[n] = hit[0]
    return found


def _wanted(repo: Path, names: list[str], *commits: str) -> list[str]:
    """Files of resources, as an upload would send them: no notes of the project, no server.cfg."""
    owns = changes.profile(repo).get("server_owned") or ()
    home = changes.homes(repo, {n for c in commits for n in _tree(repo, c)})
    below = "resources/" if any(n.startswith("resources/") for n in home) else ""
    return [n for n in names if n in home and n.startswith(below) and not changes.owned(n, owns)]


def _tree(repo: Path, commit: str) -> list[str]:
    return changes._names(changes.git(repo, "ls-tree", "-r", "-z", "--name-only", commit))


def _all_files(repo: Path, commit: str) -> list[str]:
    return _wanted(repo, _tree(repo, commit), commit)


def _between(repo: Path, start: str, end: str) -> tuple[list[str], list[str]]:
    got = changes._names(changes.git(repo, "diff", "--name-status", "--no-renames", "--relative", "-z", start, end, "--", "."))
    rows = list(zip(got[::2], got[1::2]))
    return (_wanted(repo, [n for st, n in rows if st[:1] != "D"], start, end), _wanted(repo, [n for st, n in rows if st[:1] == "D"], start, end))
