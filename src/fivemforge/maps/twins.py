"""The newer copies the game has of its own map files.

    copies("ymap", "sc1_14")        # ["sc1_14", "hei_sc1_14", "lr_sc1_14"], the newest last
    missing("ymap", {"sc1_14"})     # {"sc1_14": ["hei_sc1_14", "lr_sc1_14"]}: the change has to be made there

Packs of the game replace a map file with a copy that has a prefix. An edit of one copy alone leaves the others as they were, so what
was taken away there still stands there. The prefixes are the table `map-twins`, in the order their packs came out.
"""
from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache

from ..util import KNOWLEDGE, load_json
from . import models


@lru_cache(maxsize=1)
def prefixes() -> tuple[str, ...]:
    return tuple(r[0] for r in load_json(KNOWLEDGE / "data" / "map-twins.json")["rows"])


def split(name: str) -> tuple[str, str]:
    """("hei_", "vb_38") of hei_vb_38, ("", "vb_38") of vb_38. The mark of a detail level stays with the name: hi@hei_x is a copy of hi@x."""
    detail, at, low = name.lower().rpartition("@")
    prefix = next((p for p in prefixes() if low.startswith(p)), "")
    return prefix, detail + at + low[len(prefix):]


def join(prefix: str, plain: str) -> str:
    detail, at, low = plain.rpartition("@")
    return detail + at + prefix + low


def copies(kind: str, name: str, there: Callable[[str], bool] | None = None) -> list[str]:
    """Every copy of a map file that the game has, the oldest first. `kind` is ymap or ybn; `there` answers for a name of its own index."""
    there = there or (lambda n: models.vanilla(kind, n))
    _, plain = split(name)
    return [n for p in ("", *prefixes()) if there(n := join(p, plain))]


def newest(kind: str, names) -> list[str]:
    """These names without the ones a newer copy takes the place of."""
    every = set(names)
    order = ("", *prefixes())
    best: dict[str, str] = {}
    for n in sorted(every, key=lambda n: order.index(split(n)[0])):
        best[split(n)[1]] = n
    return sorted(best.values())


def missing(kind: str, streamed) -> dict[str, list[str]]:
    """{a streamed file of the game: its newer copies, when the newest is not streamed}. One row however many copies are streamed."""
    have = {n.lower() for n in streamed}
    out: dict[str, list[str]] = {}
    for n in sorted(have):
        every = copies(kind, n)
        newer = every[every.index(n) + 1:] if n in every else []
        if newer and not have & set(newer):
            out[n] = newer
    return out
