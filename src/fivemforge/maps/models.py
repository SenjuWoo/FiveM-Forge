"""What the game's own models are: size, LOD distance and kind of every prop, and the names of all other archetypes as hashes.

    models.find("prop_bench_01a")   # {"name", "lo", "hi", "lod", "kind"} or None
    models.known(0x6BA514AC)        # is there an archetype with that hash

Measured from the game's ytyp files (Legacy, build 3889): facts such as a box in centimetres, no game content. A map needs them for
exact extents, for a plan drawn to scale, and to tell a typo from a model that exists. After `fivemforge vanilla index` the installed game
answers for what these tables do not hold.
"""
from __future__ import annotations

import gzip
import zlib
from functools import lru_cache

from .. import vanilla as game
from ..util import KNOWLEDGE, ForgeError, joaat
from .meta import is_hash, name_hash

BUILD = 3889
KINDS = {"d": "door", "m": "movable", "p": "prop", "t": "timed", "i": "interior"}
_PROPS = KNOWLEDGE / "data" / "map_props.txt.gz"
_FILES = KNOWLEDGE / "data" / "map_files.txt.gz"
_HASHES = KNOWLEDGE / "data" / "map_archetypes.bin"
_LIGHT = KNOWLEDGE / "data" / "map_timecycles.txt"


@lru_cache(maxsize=1)
def props() -> dict[int, tuple]:
    out = {}
    for line in gzip.decompress(_PROPS.read_bytes()).decode().splitlines():
        name, kind, lod, *box = line.split(" ")
        out[joaat(name)] = (name, kind, int(lod), tuple(int(c) / 100 for c in box))
    return out


@lru_cache(maxsize=1)
def names() -> dict[int, str]:
    return {h: row[0] for h, row in props().items()}


@lru_cache(maxsize=1)
def timecycles() -> dict[int, str]:
    """Timecycle modifiers that rooms of the game's interiors use."""
    return {joaat(n): n for n in _LIGHT.read_text(encoding="utf-8").split()}


def timecycle_notes(wanted) -> list[str]:
    import difflib
    out = []
    for t in sorted({w for w in wanted if w and joaat(w) not in timecycles()}):
        close = difflib.get_close_matches(t.lower(), {n.lower(): n for n in timecycles().values()}, 3, 0.7)
        out.append(f"timecycle {t}: no interior of the game uses it" + (f", close names: {', '.join(close)}" if close
                                                                        else "") + f". `fivemforge data timecycles {t}` says whether it exists")
    return out


@lru_cache(maxsize=1)
def _hashes() -> frozenset:
    raw, out, last, shift, value = zlib.decompress(_HASHES.read_bytes()), [], 0, 0, 0
    for b in raw:
        value |= (b & 127) << shift
        shift += 7
        if b < 128:
            last += value
            out.append(last)
            shift = value = 0
    return frozenset(out)


def find(model) -> dict | None:
    h = model if isinstance(model, int) else name_hash(str(model))
    row = props().get(h)
    if not row:
        a = game.archetype(h)
        return {"name": a["name"], "lo": tuple(a["lo"]), "hi": tuple(a["hi"]), "lod": round(a["lod"]),
                "kind": KINDS[_kind(("base", "time", "mlo").index(a["kind"]), a["flags"])]} if a else None
    return {"name": row[0], "lo": row[3][:3], "hi": row[3][3:], "lod": row[2], "kind": KINDS[row[1]]}


def title(name: str) -> str:
    """The name of a model or map, also when the file holds only its number."""
    if not is_hash(name):
        return name
    row = find(name)
    return row["name"] if row else next((r["name"] for r in game.names(name_hash(name))), name)


def known(model) -> bool:
    h = model if isinstance(model, int) else name_hash(str(model))
    return h in props() or h in _hashes() or game.archetype(h) is not None


@lru_cache(maxsize=1)
def _files() -> frozenset:
    return frozenset(gzip.decompress(_FILES.read_bytes()).decode().split("\n"))


def vanilla(ext: str, name: str) -> bool:
    """Does the game ship a map file (ymap, ytyp, ybn) of this name?"""
    return f"{ext} {name.lower()}" in _files() or game.has(ext, name)


def near(text: str, n: int = 6) -> list[str]:
    """Names close to a misspelled one."""
    import difflib
    names = [r[0] for r in props().values()]
    text = text.lower()
    return ([x for x in names if text in x][:n] or difflib.get_close_matches(text, names, n, 0.75))


def _kind(kind: int, flags: int) -> str:
    return "i" if kind == 2 else "d" if flags & 1 << 26 else "m" if flags & 1 << 17 and not flags & 32 else "t" if kind == 1 else "p"


def pack(rows, folder=_PROPS.parent):
    """Write the two data files from rows of (hash, name, archetype kind 0 base 1 time 2 mlo, flags, lod, box of six, is a prop)."""
    lines, rest = [], []
    for h, name, kind, flags, lod, box, prop in rows:
        if name and joaat(name) != h:
            raise ForgeError(f"{name} does not hash to {h:08X}", "check the rows")
        if prop and name:
            lines.append(" ".join([name, _kind(kind, flags), str(round(lod)), *(str(round(c * 100)) for c in box)]))
        else:
            rest.append(h)
    out, last = bytearray(), 0
    for h in sorted(rest):
        d, last = h - last, h
        while d > 127:
            out.append(d & 127 | 128)
            d >>= 7
        out.append(d)
    (folder / _PROPS.name).write_bytes(gzip.compress("\n".join(sorted(lines)).encode(), 9, mtime=0))
    (folder / _HASHES.name).write_bytes(zlib.compress(bytes(out), 9))
    return len(lines), len(rest)
