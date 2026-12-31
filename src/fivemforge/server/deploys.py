"""What was uploaded, when, and what lay on the server before: kept in the git repository of the project, with git's own means.

    live                       tag: exactly what lies on the server now. `live..HEAD` is what waits for an upload
    forge/live/<connection>    the same for every further server, a test server for example
    forge/deploy/<n>           annotated tag, one per upload or rollback; its text says what it did
    forge/server/<connection>  branch with the files of the server as they were before each upload, and as `host sync` found them

Nothing here touches the files of the work copy or the index of the user.
"""
from __future__ import annotations

import json
import re
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..util import ForgeError, clip, load_json, save_json
from . import changes, connections, load_state, state_dir, texts

TAG = "forge/deploy/"
KEPT = "refs/heads/forge/server/"
PENDING = "sync-pending.json"
WHO = {"GIT_AUTHOR_NAME": "FiveM-Forge", "GIT_AUTHOR_EMAIL": "forge@localhost", "GIT_COMMITTER_NAME": "FiveM-Forge", "GIT_COMMITTER_EMAIL": "forge@localhost"}


@dataclass
class Record:
    n: int
    connection: str
    before: str                 # commits: the server before and after
    after: str
    kind: str = "push"          # push, live-push, rollback
    state: str = "untested"     # untested, ok, bad, unfinished
    files: list[str] = field(default_factory=list)
    new: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    resources: list[str] = field(default_factory=list)
    bookmark: str = "live"
    root: str = ""              # "resources/" when the names here begin with it and those on the server do not
    aside: str = ""             # where removed files went on the server
    folder: str = ""            # the part of the repository, when the project is one
    time: str = ""
    note: str = ""

    def shown(self) -> dict:
        out = {"n": self.n, "at": self.time, "what": self.kind, "to": self.connection, "state": self.state, "files": len(self.files),
               "resources": clip(self.resources, 8)["items"], "version": self.after[:10]}
        out.update({k: len(getattr(self, k)) for k in ("new", "removed") if getattr(self, k)})
        return {**out, **({"note": self.note} if self.note else {})}


def _prefix(repo: Path) -> str:
    return changes.git(repo, "rev-parse", "--show-prefix").decode("utf-8", "surrogateescape").strip("\n")


def slug(connection: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", connection).strip("-") or "server"


def commit_of(repo: Path, ref: str) -> str:
    """The commit a ref names, "" when there is none."""
    try:
        return changes.git(repo, "rev-parse", "--verify", "--quiet", "--end-of-options", ref + "^{commit}").decode("ascii", "replace").strip()
    except ForgeError:
        return ""


def _identity(repo: Path) -> dict:
    """Git refuses to write a commit without a name; whoever has none gets a neutral one, for these commits only."""
    try:
        changes.git(repo, "var", "GIT_COMMITTER_IDENT")
        return {}
    except ForgeError:
        return WHO


def snapshot(repo: Path, base: str, files: dict[str, bytes | None], message: str, parents: list[str]) -> str:
    """A commit with the tree of `base` and these files as given, None = not there."""
    prefix = _prefix(repo)
    with tempfile.TemporaryDirectory(prefix="forge-commit-") as td:
        there = {n: data for n, data in files.items() if data is not None}
        paths = []
        for i, data in enumerate(there.values()):
            paths.append(Path(td) / f"{i:05d}")
            paths[-1].write_bytes(data)
        ids = changes.git(repo, "hash-object", "-w", "--no-filters", "--stdin-paths", data="".join(f"{p.as_posix()}\n" for p in paths).encode(),
                          timeout=600).decode().split() if paths else []
        rows = [f"100644 {blob}\t{prefix}{n}\0" for n, blob in zip(there, ids, strict=True)]
        rows += [f"0 {'0' * 40}\t{prefix}{n}\0" for n, data in files.items() if data is None]
        own = {"GIT_INDEX_FILE": str(Path(td) / "index")}
        changes.git(repo, "read-tree", base, env=own)
        if rows:
            changes.git(repo, "update-index", "-z", "--add", "--index-info", data="".join(rows).encode("utf-8", "surrogateescape"), env=own, timeout=600)
        tree = changes.git(repo, "write-tree", env=own).decode().strip()
    args = [x for p in dict.fromkeys(parents) if p for x in ("-p", p)]
    return changes.git(repo, "commit-tree", tree, *args, data=message.encode("utf-8"), env=_identity(repo)).decode().strip()


def keep(repo: Path, connection: str, base: str, files: dict[str, bytes | None], message: str) -> str:
    """Put the files of the server on its branch. Returns the commit, whose tree is the server as far as the project knows it."""
    ref = KEPT + slug(connection)
    commit = snapshot(repo, base, files, message, [commit_of(repo, ref), base])
    changes.git(repo, "update-ref", "-m", "fivemforge host", ref, commit)
    return commit


# ---- records -------------------------------------------------------------------------------------------------------------


def _all(repo: Path) -> list[Record]:
    raw = changes.git(repo, "for-each-ref", "--format=%(refname)%00%(contents:body)%00%01", "refs/tags/" + TAG).decode("utf-8", "replace")
    out = []
    for row in raw.split("\x01"):
        name, _, body = row.strip("\n").partition("\0")
        try:
            data = json.loads(body.rstrip("\0\n "))
            out.append(Record(**{k: v for k, v in data.items() if k in Record.__dataclass_fields__}))
        except (ValueError, TypeError):
            continue  # a tag somebody made by hand
    return sorted(out, key=lambda r: -r.n)


def history(repo: Path, connection: str | None = None) -> list[Record]:
    """Newest first; of one connection, or of all."""
    here = _prefix(repo)
    return [r for r in _all(repo) if r.folder == here and connection in (None, r.connection)]


def next_number(repo: Path) -> int:
    return max((r.n for r in _all(repo)), default=0) + 1


def write(repo: Path, record: Record, *, again: bool = False) -> Record:
    if not again:
        record.n = next_number(repo)
        record.folder, record.time = _prefix(repo), time.strftime("%Y-%m-%d %H:%M")
    title = f"{record.kind} {record.n} to {record.connection or 'the server'}: {len(record.files)} files, {record.state}"
    text = f"{title}\n\n{json.dumps(asdict(record), ensure_ascii=False)}\n"
    changes.git(repo, "tag", "-a", "-f", "--cleanup=verbatim", "-F", "-", f"{TAG}{record.n}", record.after, data=text.encode("utf-8"), env=_identity(repo))
    return record


# ---- the bookmark: what lies on the server ---------------------------------------------------------------------------------


def bookmark(repo: Path, connection: str) -> str:
    """The tag that says what lies on this server. `live` belongs to the server that was uploaded to first, else to the active connection."""
    owner = next((r.connection for r in history(repo) if r.bookmark == "live"), None)
    if owner is None:
        data = connections.read(repo)
        known = data["connections"]
        owner = connection if connection not in known or len(known) == 1 or data.get("active") == connection else data.get("active")
    return "live" if owner == connection else f"forge/live/{slug(connection)}"


def since_for(repo: Path, connection: str, given: str = "") -> str:
    """The version an upload is compared with: what was named, else the bookmark of this server, else `live` as the best guess."""
    if given:
        return given
    own = bookmark(repo, connection)
    if commit_of(repo, own):
        return own
    if own != "live" and commit_of(repo, "live"):
        return "live"
    raise ForgeError("the project has no tag `live`: nothing says which version lies on the server",
                     "`host sync` compares the server with your last commit and sets the tag when both are the same; "
                     "or set it yourself: git tag live <commit that was uploaded>", next="fivemforge host sync --apply")


def move(repo: Path, connection: str, start: str, to: str) -> str:
    """Move the bookmark to `to`, when the upload began at it or before it. The name of the bookmark, "" when it stays."""
    name = bookmark(repo, connection)
    now = commit_of(repo, name)
    if now and now != start:
        try:
            changes.git(repo, "merge-base", "--is-ancestor", start, now)
        except ForgeError:
            return ""  # what lies between the bookmark and the start was not compared
    changes.git(repo, "tag", "-f", name, to)
    return name


# ---- what `host sync` brought here and nobody has committed yet ---------------------------------------------------------------


def set_pending(repo: Path, connection: str, server: str, files: dict[str, str]) -> None:
    """`files`: name -> merge, take, keep or delete. The bookmark follows when the project holds the result."""
    head = commit_of(repo, "HEAD")
    save_json(state_dir(repo) / PENDING, {"connection": connection, "server": server, "head": head, "files": files}, indent=1)


def settle(repo: Path, connection: str, *, act: bool = True) -> str:
    """After a sync the server is compared with what the sync read there. Returns that commit when it counts now, "" when there was no sync.

    It counts only when the commits here hold what the sync wrote. Else an upload would take the changes of the other person away again,
    without a word, because the server looks just as expected.
    """
    p = load_state(repo, PENDING.removesuffix(".json"))
    if not p or p.get("connection") != connection or not commit_of(repo, p.get("server", "")):
        return ""
    head = commit_of(repo, "HEAD")
    now = set(changes._names(changes.git(repo, "ls-tree", "-r", "-z", "--name-only", head)))
    then = set(changes._names(changes.git(repo, "ls-tree", "-r", "-z", "--name-only", p["head"])))
    changed = [n for n, how in p["files"].items() if how in ("merge", "take")]
    a, b = changes.blobs(repo, p["head"], [n for n in changed if n in then]), changes.blobs(repo, head, [n for n in changed if n in now])
    left = [n for n in changed if n not in b or b[n] == a.get(n)]
    left += [n for n, how in p["files"].items() if how == "delete" and n in now]
    marked = [n for n in b if n not in left and texts.has_markers(b[n])]
    if left or marked:
        names = " ".join(f'":(literal){n}"' for n in [*left, *marked][:6])
        raise ForgeError(
            f"the last sync is not finished: {len(left)} files are not committed, {len(marked)} still hold conflict marks",
            "repair the marked files, then commit all of them; an upload now would take the changes from the server away again. To keep your own "
            "version of a file as it was: fivemforge host sync --apply --keep <file>",
            next=f"git add -- {names}" + (" and the others" if len(left) + len(marked) > 6 else ""),
            not_committed=left[:10], with_marks=marked[:10])
    if act:
        changes.git(repo, "tag", "-f", bookmark(repo, connection), p["server"])
        (state_dir(repo) / PENDING).unlink(missing_ok=True)
    return p["server"]


def brought(repo: Path, connection: str) -> dict[str, tuple[str, bytes | None, bytes | None]]:
    """What the last `host sync --apply` left to commit: {name: (merge, take, keep or delete, the file it read on the server, the file here before)}."""
    p = load_state(repo, PENDING.removesuffix(".json"))
    if not p or p.get("connection") != connection or not all(commit_of(repo, p.get(k) or "") for k in ("server", "head")):
        return {}

    def at(rev: str) -> dict[str, bytes]:
        held = set(changes._names(changes.git(repo, "ls-tree", "-r", "-z", "--name-only", rev)))
        return changes.blobs(repo, rev, [n for n in p["files"] if n in held])

    there, here = at(p["server"]), at(p["head"])
    return {n: (how, there.get(n), here.get(n)) for n, how in p["files"].items()}


def forget_pending(repo: Path) -> None:
    f = repo / ".fivemforge" / PENDING
    if f.is_file():
        f.unlink()


def last_state(repo: Path) -> dict:
    """The notes of `host pack` and others; a broken file counts as none."""
    try:
        return load_json(repo / ".fivemforge" / "host.json")
    except (OSError, ValueError):
        return {}


def save_last_state(repo: Path, **values) -> None:
    save_json(state_dir(repo) / "host.json", {**last_state(repo), **values}, indent=1)
