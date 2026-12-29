"""Files that lie on a hosted server for a try only: `dev --host` sends them without a commit, and takes them back at the end.

A try is open from the first file until it was taken back, also when the PC or the watcher died in between: .fivemforge/trial.json names every
file with the hash of what was sent, before it is sent, and a commit in git holds what lay there. As long as it is open no upload, sync or
rollback touches that server; they would take the tried version for one that somebody made there.
"""
from __future__ import annotations

import hashlib
import time
from pathlib import Path

from ..util import ForgeError, clip, load_json, save_json
from . import changes, deploys, hosted, quote, state_dir, texts, transfer
from .sftp import Remote

FILE = "trial.json"


def _hash(data: bytes | None) -> str | None:
    return None if data is None else hashlib.sha256(data).hexdigest()


def _key(name: str, test_dir) -> str:
    return str(Path(test_dir).resolve()) if test_dir else name


def read(repo: Path) -> dict:
    try:
        return load_json(Path(repo) / ".fivemforge" / FILE)
    except (OSError, ValueError):
        return {}


def _write(repo: Path, trial: dict) -> None:
    save_json(state_dir(repo) / FILE, trial, indent=1)


def need_none(repo: Path, name: str, test_dir=None) -> None:
    """For everything else that writes to this server or compares it."""
    trial = read(repo)
    if trial and trial["server"] == _key(name, test_dir):
        raise ForgeError(f"a try with `dev --host` is open: {len(trial['files'])} files on the server come from no upload",
                         "end it first. The server gets its own files back, your work here stays; then commit and upload it",
                         next=f"fivemforge dev stop --server {quote(repo)}")


def begin(at: hosted.Place, start: str, root: str) -> dict:
    """The open try of this server, or a new one. One project tries on one server at a time."""
    trial = read(at.repo)
    if trial and trial["server"] != _key(at.name, at.test_dir):
        raise ForgeError(f"a try on another server is open: {trial['server']}", "end it first", next=f"fivemforge dev stop --server {quote(at.repo)}")
    return trial or {"server": _key(at.name, at.test_dir), "target": at.cfg["name"] or at.cfg["target"], "base": at.base, "test_dir": str(at.test_dir) if at.test_dir else None,
                     "start": start, "root": root, "originals": start, "since": time.strftime("%Y-%m-%d %H:%M"), "files": {}}


def send(remote: Remote, at: hosted.Place, trial: dict, want: dict[str, bytes | None]) -> dict:
    """Put these files on the server. {} when all is as wanted, else what stands against it; then nothing was written, or it says so."""
    far = {n: at.far(n, trial["root"]) for n in want}
    there, strange = remote.fetch(far, sum(len(d) for d in want.values() if d))
    if strange:
        return {"error": "NOTHING SENT: the server could not be read", "sftp_said": strange[:5]}
    held = set(changes._names(changes.git(at.repo, "ls-tree", "-r", "-z", "--name-only", trial["start"])))
    known = trial["files"]
    fresh = [n for n in want if n not in known]
    before = changes.blobs(at.repo, trial["start"], [n for n in fresh if n in held])
    foreign = [n for n in fresh if not texts.same(there[n], before.get(n)) and not texts.same(there[n], want[n])]
    foreign += [n for n in want if n in known and _hash(there[n]) not in known[n]["sent"] and there[n] != want[n]]
    if foreign:
        return {"error": f"NOTHING SENT: {', '.join(foreign[:5])} was changed on the server by somebody else",
                "fix": "take that in first with `host sync`" + (", after the end of this try" if known else ""),
                "next": f"fivemforge dev stop --server {quote(at.repo)}" if known else at.command("sync")}
    if fresh:
        trial["originals"] = deploys.snapshot(at.repo, trial["originals"], {n: there[n] for n in fresh}, f"Before a try on {at.name or 'a copy'}\n", [trial["originals"]])
        changes.git(at.repo, "update-ref", "refs/forge/trial", trial["originals"])
    for n, data in want.items():
        row = known.setdefault(n, {"was": there[n] is not None, "sent": []})
        row["sent"] = [*row["sent"], _hash(data)]
    _write(at.repo, trial)      # before the first byte: whoever comes later knows what may lie there
    aside = transfer.aside_folder(at.base, f"dev-{int(time.time())}") if any(want[n] is None and there[n] is not None for n in want) else ""
    wrong = transfer.carry_out(remote, transfer.Job(at.base, far, {}, want, aside), there)
    if wrong:
        return {"error": f"{len(wrong)} files did not arrive as they are here: {', '.join(wrong[:5])}", "sftp_said": [x for x in remote.run.said if x][-3:]}
    for n, data in want.items():
        known[n]["sent"] = [_hash(data)]
    _write(at.repo, trial)
    return {}


def take_back(remote: Remote, at: hosted.Place) -> dict:
    """The server as it was before the try. Files somebody changed there in the meantime stay as they are and are named."""
    trial = read(at.repo)
    if not trial:
        return {"taken_back": 0}
    files = trial["files"]
    far = {n: at.far(n, trial["root"]) for n in files}
    there, strange = remote.fetch(far)
    if strange:
        raise ForgeError("the server could not be read, so nothing was taken back", "run it again when the server can be reached",
                         next=f"fivemforge dev stop --server {quote(at.repo)}", sftp_said=strange[:5])
    old = changes.blobs(at.repo, trial["originals"], [n for n, row in files.items() if row["was"]])
    theirs = [n for n, row in files.items() if _hash(there[n]) not in row["sent"] and there[n] != old.get(n)]
    want = {n: old.get(n) for n in files if n not in theirs}
    stays, aside = [], ""
    if any(data is None and there[n] is not None for n, data in want.items()):
        try:
            aside = transfer.aside_folder(at.base, f"dev-{int(time.time())}")
        except ForgeError:      # there is no place beside the resources: a file that was new stays, and is named
            stays = [n for n, data in want.items() if data is None and there[n] is not None]
            want = {n: data for n, data in want.items() if n not in stays}
    wrong = transfer.carry_out(remote, transfer.Job(at.base, {n: far[n] for n in want}, {}, want, aside), there)
    out = {"taken_back": len(want) - len(wrong), **({"changed_by_others": clip(theirs, 10)["items"]} if theirs else {}),
           **({"still_on_the_server": clip(stays, 10)["items"]} if stays else {}), **({"new_files_lie_in": aside} if aside else {})}
    if wrong:
        return {**out, "ok": False, "error": f"{len(wrong)} files are not back: {', '.join(wrong[:5])}", "next": f"fivemforge dev stop --server {quote(at.repo)}"}
    (at.repo / ".fivemforge" / FILE).unlink(missing_ok=True)
    changes.git(at.repo, "update-ref", "-d", "refs/forge/trial")
    return out


def place_of(repo: Path) -> hosted.Place | None:
    """The server of the open try."""
    trial = read(repo)
    return hosted.place(repo, trial["target"], base=trial["base"], test_dir=trial["test_dir"]) if trial else None
