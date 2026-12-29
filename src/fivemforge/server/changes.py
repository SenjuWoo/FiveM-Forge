"""What changed in a git work copy of a server, sorted for the server it runs on. `deploy-plan` and `push` both read it from here.

    profile(repo)              -> dict           .fivemforge.json; a broken one is an error, for it says which files nobody may overwrite
    owned(rel, patterns)       -> bool           a `server_owned` pattern names this file
    read(repo, since)          -> Changes        paths relative to the given folder, also when it is a part of a repository
    blobs(repo, rev, names)    -> {name: bytes}  committed content, not what lies in the work copy
"""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from ..util import NO_WINDOW, ForgeError, clip, read_text, which

MANIFESTS = ("fxmanifest.lua", "__resource.lua")


def profile(repo: Path) -> dict:
    p = repo / ".fivemforge.json"
    if not p.is_file():
        return {}
    try:
        d = json.loads(read_text(p))
    except ValueError as e:
        raise ForgeError(f".fivemforge.json cannot be read: {e}", "repair it first: it names the files on the server that must not be overwritten") from e
    if not isinstance(d, dict):
        raise ForgeError(".fivemforge.json holds no object", 'it looks like {"server_owned": ["*/data/live.json"]}')
    for key in ("server_owned", "full_restart_resources"):
        if key in d and not (isinstance(d[key], list) and all(isinstance(x, str) for x in d[key])):
            raise ForgeError(f'"{key}" in .fivemforge.json is no list of texts', f'"{key}": ["*/data/live.json"]')
    if "co_dependents" in d:
        cd = d["co_dependents"]
        if not isinstance(cd, dict) or not all(
            isinstance(k, str) and isinstance(v, list) and all(isinstance(x, str) for x in v)
            for k, v in cd.items()
        ):
            raise ForgeError(
                '"co_dependents" in .fivemforge.json must map resource names to lists of resource names',
                '"co_dependents": {"ox_inventory": ["my_shops"]}',
            )
    if "include_untracked" in d and not isinstance(d["include_untracked"], bool):
        raise ForgeError('"include_untracked" in .fivemforge.json must be true or false', '"include_untracked": true')
    return d


def co_dependents_for(repo: Path, resources: list[str], *, settings: dict | None = None) -> list[str]:
    """Follow runtime dependencies by layer, without repeating a resource through cycles or aliases."""
    raw = (profile(repo) if settings is None else settings).get("co_dependents") or {}
    if not raw or not resources:
        return []
    edges: dict[str, list[str]] = {}
    for key, deps in raw.items():
        edges.setdefault(key.lower(), []).extend(deps)
    layer = {r.lower() for r in resources}
    seen = set(layer)
    out = []
    while layer:
        following = {}
        for name in sorted(layer):
            for dep in edges.get(name, ()):
                if dep and dep.lower() not in seen:
                    following.setdefault(dep.lower(), dep)
        layer = set(following)
        seen.update(layer)
        out.extend(following[k] for k in sorted(layer))
    return out


def owned(rel: str, patterns) -> bool:
    """`*` matches everything, also `/`; `[category]` is meant as it stands; a folder protects what is in it."""
    rel = rel.replace("\\", "/")
    for p in patterns:
        p = p.replace("\\", "/").removeprefix("./").rstrip("/")
        rx = "".join(".*" if c == "*" else "." if c == "?" else re.escape(c) for c in p)
        if p and re.fullmatch(rf"{rx}(?:/.*)?", rel if "/" in p else rel.rsplit("/", 1)[-1], re.IGNORECASE | re.DOTALL):
            return True
        if p and "/" not in p and re.search(rf"(?:^|/){rx}/", rel, re.IGNORECASE | re.DOTALL) and "*" not in p:
            return True
    return False


def git(repo: Path, *args: str, data: bytes | None = None, timeout: float = 120) -> bytes:
    exe = which("git")
    if not exe:
        raise ForgeError("git is not installed or not on PATH", "install git first")
    try:
        r = subprocess.run([exe, "-C", str(repo), *args], input=data if data is not None else b"", capture_output=True,
                           check=False, timeout=timeout, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired as e:
        raise ForgeError(f"git {args[0]} took longer than {timeout:g} s", "run it by hand to see what it waits for") from e
    if r.returncode:
        raise ForgeError(f"git {' '.join(args[:2])} failed: {r.stderr.decode('utf-8', 'replace').strip()[:300]}",
                         "is this folder a git repository, and does the ref after --since exist?", next=f'git -C "{repo}" log --oneline -5')
    return r.stdout


def _names(raw: bytes) -> list[str]:
    return [x for x in raw.decode("utf-8", "surrogateescape").split("\0") if x]


@dataclass
class Changes:
    repo: Path
    since: str
    root: str                                           # "resources/" when the folder holds one, else ""
    files: list[str] = field(default_factory=list)      # belong to a resource and are there
    new: set[str] = field(default_factory=set)
    deleted: list[str] = field(default_factory=list)    # belong or belonged to a resource
    blocked: list[str] = field(default_factory=list)
    others: list[str] = field(default_factory=list)     # docs, tests of the repository, tools
    resource: dict[str, str] = field(default_factory=dict)  # file -> name of its resource
    total: int = 0
    uncommitted: list[str] = field(default_factory=list)    # changed resource files that this comparison does not hold
    base_commit: str = ""
    head_commit: str = ""

    def resources(self) -> list[str]:
        return sorted({self.resource[f] for f in (*self.files, *self.deleted)})

    def listed(self, full: bool, most: int = 30) -> dict:
        """The lists as an answer prints them: whole when asked for, else short with their total."""
        rows = {"safe_files": self.files, "new_files": sorted(self.new), "deleted": self.deleted, "blocked_server_owned": self.blocked,
                "not_for_the_server": self.others, "not_committed": self.uncommitted}
        out: dict = {}
        cut = []
        for k, v in rows.items():
            out[k] = v if full else clip(v, most)["items"]
            if len(out[k]) < len(v):
                cut.append(f"{len(v) - len(out[k])} of {k}")
        if not self.uncommitted:
            del out["not_committed"]
        if cut:
            out["not_shown"] = f"{', '.join(cut)}: --full"
        return out


def _status(repo: Path) -> list[tuple[str, str]]:
    prefix = git(repo, "rev-parse", "--show-prefix").decode("utf-8", "surrogateescape").strip("\n")
    rows = []
    for entry in _names(git(repo, "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames", "--", ".")):
        st, path = entry[:2], entry[3:]
        path = path.removeprefix(prefix)
        rows.append(("D" if "D" in st else "A" if "?" in st or "A" in st else "M", path))
    return rows


def read(repo: Path, since: str) -> Changes:
    """`since`: a ref, compared with HEAD, or `working`: what is not committed yet."""
    if not repo.is_dir():
        raise ForgeError(f"no folder {repo}", "give a git repository folder")
    if not since or since.startswith("-") or any(c in since for c in "\n\r\x00"):
        raise ForgeError(f"{since!r} is no git ref", "--since live, --since HEAD~1 or --since working")
    def commit(ref: str) -> str:
        return git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode("ascii").strip()

    base = head = "HEAD"
    dirty = _status(repo)
    if since == "working":
        rows = dirty
    else:
        # A deployment can last minutes. Snapshot the two revisions once so a concurrent commit
        # or an updated tag cannot change the bytes after they have been classified.
        head = commit("HEAD")
        base = head if since == "HEAD" else commit(since)
        got = _names(git(repo, "diff", "--name-status", "--no-renames", "--relative", "-z", base, head, "--", "."))
        rows = [(st[:1], rel) for st, rel in zip(got[::2], got[1::2])]
    try:
        before = _names(git(repo, "ls-tree", "-r", "-z", "--name-only", base))
    except ForgeError:
        if since != "working":
            raise
        before = []  # nothing is committed yet
    now = _names(git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard") if since == "working"
                 else git(repo, "ls-tree", "-r", "-z", "--name-only", head))
    manifests = {f for f in (*now, *before) if f.rsplit("/", 1)[-1] in MANIFESTS}
    folders = sorted({m.rpartition("/")[0] + "/" for m in manifests if "/" in m},
                     key=len, reverse=True)
    single = bool(manifests.intersection(MANIFESTS))
    if single:
        folders.append("")
    owns = profile(repo).get("server_owned") or ()
    server = (repo / "resources").is_dir() or any(m.startswith("resources/") for m in manifests)
    out = Changes(repo, since, "resources/" if server and not single else "")
    if since != "working":
        out.head_commit, out.base_commit = head, base

    def home(rel: str) -> str | None:
        f = next((f for f in folders if rel.startswith(f)), None)
        return None if f is None else f.rstrip("/").rsplit("/", 1)[-1] or repo.name

    for rel, st in {rel: st for st, rel in rows}.items():
        out.total += 1
        if owned(rel, owns):
            out.blocked.append(rel)
            continue
        name = home(rel)
        if name is None or out.root and not rel.startswith(out.root):
            out.others.append(rel)
            continue
        out.resource[rel] = name
        if st == "D":
            out.deleted.append(rel)
            continue
        out.files.append(rel)
        if st == "A":
            out.new.add(rel)
    if since != "working":
        dirty_roots = {rel.rpartition("/")[0] + "/" for _, rel in dirty if rel.rsplit("/", 1)[-1] in MANIFESTS}
        out.uncommitted = [rel for _, rel in dirty if (home(rel) is not None or any(rel.startswith(p) for p in dirty_roots))
                           and not owned(rel, owns) and rel.startswith(out.root)]
    return out


def blobs(repo: Path, rev: str, names: list[str]) -> dict[str, bytes]:
    if any("\n" in n for n in names):
        raise ForgeError("a file name holds a line break", "rename it")
    out: dict[str, bytes] = {}
    for part in (names[i:i + 100] for i in range(0, len(names), 100)):
        raw = git(repo, "cat-file", "--batch", data="".join(f"{rev}:./{n}\n" for n in part).encode("utf-8", "surrogateescape"), timeout=600)
        at = 0
        for n in part:
            end = raw.index(b"\n", at)
            head = raw[at:end].split()
            if len(head) != 3 or head[1] != b"blob":
                raise ForgeError(f"{rev} holds no file {n}", "check the ref after --since")
            size = int(head[2])
            out[n] = raw[end + 1:end + 1 + size]
            at = end + 1 + size + 1
            if out[n].startswith(b"version https://git-lfs.github.com/"):
                raise ForgeError(f"{n} is kept in Git LFS, the commit only holds a pointer to it", "upload this file by hand")
    return out
