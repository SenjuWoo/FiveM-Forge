"""Which version of a file somebody worked on, when he edits on the server or uploads from a folder that is weeks old.

Compared with the last upload, such a file looks as if he had taken every later repair out again, and a merge would believe it. The history of
the project knows better: the version his file is closest to is the one he started from. Merged with that one, only his own lines count.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import changes, texts

MOST_VERSIONS = 80      # of one file, newest first
BIGGEST = 3_000_000     # bytes: larger files are compared as a whole, not line by line


@dataclass(frozen=True)
class Version:
    commit: str
    date: str
    subject: str
    blob: str
    newer: bool = False     # committed after what lies on the server

    def shown(self) -> str:
        return f"{self.commit[:10]} of {self.date}: {self.subject[:80]}"


def versions(repo: Path, names: list[str], rev: str, since: str) -> dict[str, list[Version]]:
    """Every committed version of these files, newest first, read in one go."""
    later = set(changes.git(repo, "rev-list", f"{since}..{rev}").decode().split())
    out: dict[str, list[Version]] = {n: [] for n in names}
    for part in (names[i:i + 150] for i in range(0, len(names), 150)):
        raw = changes.git(repo, "log", "--raw", "--no-abbrev", "--no-renames", "--relative", "-z", "--format=%x01%H%x02%cs%x02%s%x02", rev, "--",
                          *(f":(literal){n}" for n in part), timeout=600).decode("utf-8", "surrogateescape")
        for block in raw.split("\x01")[1:]:
            commit, date, subject, rest = block.split("\x02", 3)
            fields = [x for x in rest.replace("\n", "\0").split("\0") if x]
            for head, name in zip(fields[::2], fields[1::2]):
                blob = head.split()[3]
                if name in out and blob.strip("0") and len(out[name]) < MOST_VERSIONS and all(v.blob != blob for v in out[name]):
                    out[name].append(Version(commit, date, subject, blob, commit in later))
    return out


def contents(repo: Path, blobs: list[str]) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    for part in (blobs[i:i + 200] for i in range(0, len(blobs), 200)):
        raw, at = changes.git(repo, "cat-file", "--batch", data="".join(f"{b}\n" for b in part).encode(), timeout=600), 0
        for blob in part:
            end = raw.index(b"\n", at)
            size = int(raw[at:end].split()[2])
            out[blob] = raw[end + 1:end + 1 + size]
            at = end + 1 + size + 1
    return out


@dataclass(frozen=True)
class Origin:
    version: Version
    data: bytes
    exact: bool     # his file is this version, line for line


def origins(repo: Path, theirs: dict[str, bytes], before: dict[str, bytes | None], rev: str, since: str) -> dict[str, Origin]:
    """{name: the version he started from}, only where that is another one than `before`, the version of the last upload.

    A tie goes to the last upload: that somebody has the present version is the ordinary case.
    """
    found: dict[str, Origin] = {}
    for name, all_versions in versions(repo, list(theirs), rev, since).items():
        his, last = theirs[name], before.get(name)
        lines = texts.is_text(his) and len(his) <= BIGGEST
        best, least = None, texts.distance(his, last) if last is not None and lines else None
        held = contents(repo, [v.blob for v in all_versions])
        for v in all_versions:
            data = held[v.blob]
            if texts.same(data, his):
                best = Origin(v, data, True)
                break
            if not lines or v.newer or not texts.is_text(data) or len(data) > BIGGEST:
                continue
            far = texts.distance(his, data)
            # without a last version (both sides added the file) a version only counts when most of his file comes from it
            if far < (least if least is not None else max(4, his.count(b"\n"))):
                best, least = Origin(v, data, False), far
        if best and not (best.exact and last is not None and texts.same(best.data, last)):
            found[name] = best
    return found
