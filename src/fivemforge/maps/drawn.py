"""What a ydr holds, read straight from the binary: triangles, how many, and its lamps. No converter, so a whole interior takes a moment.

    d = load("shop.ydr")
    d.triangles, d.lights, d.shadows        # numbers of the finest detail level
    for corners, opaque in d.surfaces(): ... # the triangles themselves, in the space of the model

Only the layout of GTA V Legacy is read; for anything else `load` answers None and the caller has the converter. Offsets as in CodeWalker
(Drawable.cs, 2026-12) and compared with the XML of its converter.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

from ..util import ForgeError
from . import geo, meta

LEGACY = 165
SHADOWS = 64 | 128 | 256   # light flags: casts shadows, static, dynamic (table light-flags)
LEVELS = {"High": 0x50, "Medium": 0x58, "Low": 0x60, "VeryLow": 0x68}


@dataclass
class _Part:
    count: int
    opaque: bool
    points: tuple    # (where the vertices start, bytes of one, how many)
    numbers: int     # where the indices start


class Drawn:
    def __init__(self, system: bytes, graphics: bytes):
        self._segments = {5: system, 6: graphics}
        self._levels = {name: self._parts(at) for name, at in LEVELS.items()}
        pointer, count = self._unpack("QH", 0x500000B0)
        self._lamps = [self._unpack("I", pointer + 168 * i + 0x20)[0] for i in range(count)] if pointer else []

    def _unpack(self, form: str, pointer: int) -> tuple:
        return struct.unpack_from("<" + form, self._segments[pointer >> 28], pointer & 0x0FFFFFFF)

    def _parts(self, at: int) -> list[_Part]:
        out = []
        head, = self._unpack("Q", 0x50000000 + at)
        if not head:
            return out
        group, = self._unpack("Q", 0x50000010)
        buckets = []
        if group:
            shaders, count = self._unpack("QH", group + 0x10)
            for p in self._unpack(f"{count}Q", shaders):
                buckets.append(self._unpack("B", p + 0x11)[0])
        rows, count = self._unpack("QH", head)
        for model in self._unpack(f"{count}Q", rows):
            geometries, n = self._unpack("QH", model + 8)
            mapping, = self._unpack("Q", model + 0x20)
            which = self._unpack(f"{n}H", mapping) if mapping else (0,) * n
            for g, shader in zip(self._unpack(f"{n}Q", geometries), which):
                index, = self._unpack("Q", g + 0x38)
                triangles, vertices = self._unpack("IH", g + 0x5C)
                stride, = self._unpack("H", g + 0x70)
                data, = self._unpack("Q", g + 0x78)
                out.append(_Part(triangles, shader >= len(buckets) or buckets[shader] == 0, (data, stride, vertices), self._unpack("Q", index + 0x10)[0]))
        return out

    def _count(self, level: str) -> int:
        return sum(p.count for p in self._levels[level])

    @property
    def triangles(self) -> int:
        return self._count("High")

    @property
    def lights(self) -> int:
        return len(self._lamps)

    @property
    def shadows(self) -> int:
        """Lamps that throw shadows: each of them costs far more than one that does not."""
        return sum(bool(f & SHADOWS) for f in self._lamps)

    def surfaces(self, level: str = "High"):
        """(three corners, is it opaque) of every triangle of one detail level."""
        for p in self._levels[level]:
            data, stride, n = p.points
            points = [self._unpack("3f", data + stride * i) for i in range(n)]
            numbers = self._unpack(f"{p.count * 3}H", p.numbers)
            for i in range(0, len(numbers), 3):
                yield (points[numbers[i]], points[numbers[i + 1]], points[numbers[i + 2]]), p.opaque


def placed(a: dict, of, doors: bool = True) -> list[tuple]:
    """[(three corners in the space of the interior, opaque)] of everything an interior (CMloArchetypeDef) is made of. `of` answers with the
    Drawn of an entity or None; without `doors` what hangs in the portals is left out."""
    hung = set() if doors else {i for p in a["portals"] for i in p["attachedObjects"]}
    out = []
    for i, e in enumerate(a["entities"]):
        d = None if i in hung else of(e)
        if d:
            turn, s = geo.world(e["rotation"]), (e["scaleXY"], e["scaleXY"], e["scaleZ"])
            out += [(tuple(geo.add(e["position"], geo.rotate(turn, tuple(c * k for c, k in zip(p, s)))) for p in t), o) for t, o in d.surfaces()]
    return out


def load(path) -> Drawn | None:
    """The content of a ydr, or None for a file of another kind (Enhanced, encrypted, damaged)."""
    try:
        version, system, graphics = meta.inflate(Path(path).read_bytes())
        return Drawn(system, graphics) if version == LEGACY else None
    except (ForgeError, struct.error, KeyError):
        return None
