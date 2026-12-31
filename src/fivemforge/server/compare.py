"""Three versions of every file, here, on the server and at the last upload, sorted into what to do about them. Touches nothing."""
from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field

from . import oldcopy, texts

MEANS = {
    "server_changed": "only the server changed these: --apply takes them",
    "merged_clean": "both changed these, in different lines: --apply puts both together",
    "conflicts": "both changed the same lines, or it is no text: --apply writes marks, or lays the version of the server beside; you decide",
    "old_copy": "somebody worked on an older version of these and uploaded it: only his own lines are taken, the repairs made since stay",
    "reverted": "the server holds an older version of these, line for line: yours stays and the next upload brings it back; --accept takes the old one",
    "missing_on_server": "not on the server any more: yours stays and the next upload brings it back; --accept removes it here too",
    "local_changed": "only the project changed these: they wait for the next upload",
    "only_local": "new in the project: they wait for the next upload",
    "removed_here": "deleted in the project, still on the server: the next upload puts them aside there",
}


@dataclass
class Verdicts:
    groups: dict[str, list[str]] = field(default_factory=dict)
    write: dict[str, bytes | None] = field(default_factory=dict)       # what --apply puts into the project
    kinds: dict[str, str] = field(default_factory=dict)                # why it is a conflict
    old: dict[str, oldcopy.Origin] = field(default_factory=dict)       # he started from an older version, and changed it

    def put(self, group: str, name: str) -> None:
        self.groups.setdefault(group, []).append(name)

    def __getitem__(self, group: str) -> list[str]:
        return self.groups.get(group, [])


def classify(names: list[str], mine: dict, theirs: dict, before: dict, old: dict[str, oldcopy.Origin], accept: set[str] = frozenset(),
             keep: set[str] = frozenset(), marked: Collection[str] = ()) -> Verdicts:
    """None: the file is not there. `marked`: it holds the marks of an earlier --apply, which nothing is written over."""
    out = Verdicts(old={n: o for n, o in old.items() if not o.exact})
    for n in names:
        a, b, was = mine.get(n), theirs.get(n), before.get(n)
        if n in accept or n in keep:
            out.put("accepted" if n in accept else "kept", n)
            if n in accept and not texts.same(a, b):
                out.write[n] = b
        elif texts.same(a, b):
            if a is not None:
                out.put("same", n)
        elif n in marked:
            out.put("conflicts", n)
            out.kinds[n] = "the marks of the last --apply are still in it"
        elif b is None:
            out.put("missing_on_server" if was is not None else "only_local", n)
        elif a is None:
            _gone_here(out, n, b, was)
        elif was is not None and texts.same(b, was):
            out.put("local_changed", n)
        elif n in old and old[n].exact:
            out.put("local_changed" if old[n].version.newer else "reverted", n)
        elif n not in old and was is not None and texts.same(a, was):
            out.put("server_changed", n)
            out.write[n] = texts.like(b, a)
        else:
            _both(out, n, a, b, old[n].data if n in old else was)
    return out


def _gone_here(out: Verdicts, n: str, b: bytes, was: bytes | None) -> None:
    if was is None:
        out.put("server_changed", n)
        out.write[n] = b
    elif texts.same(b, was):
        out.put("removed_here", n)
    else:
        out.put("conflicts", n)
        out.kinds[n] = "deleted here, changed there"


def _both(out: Verdicts, n: str, a: bytes, b: bytes, base: bytes | None) -> None:
    if n in out.old:
        out.put("old_copy", n)
    if base is None:
        out.put("conflicts", n)
        out.kinds[n] = "both_added"
        return
    merged, count, problem = texts.merge(base, a, b)
    if merged is None or count:
        out.put("conflicts", n)
        out.kinds[n] = problem or f"markers ({count})"
        if merged is not None:
            out.write[n] = merged
    elif texts.same(merged, a):
        out.put("local_changed", n)  # everything of his is in ours already
    else:
        out.put("merged_clean", n)
        out.write[n] = merged
