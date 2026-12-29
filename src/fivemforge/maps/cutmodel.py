"""Cuts volumes out of the models in a ydr or ydd, in the XML of the converter: shaders, vertex formats, lamps and every detail level stay
as they are, only the triangles in the way go.

    root = ET.parse("shop.ydr.xml").getroot()
    done = cut(root, [Job(hole, back=plane)])      # {"triangles": 41, "area": 6.2, "levels": {"High": 41}} or None when nothing was there

The wall of a building of the game has no thickness. `back` closes the gap between its surface and the opening behind it: from the rim of
the hole faces run inward to that plane, with the picture the wall has at its rim.
"""
from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace

from ..util import ForgeError
from . import carve, geo
from .meta import name_hash

LEVELS = ("High", "Medium", "Low", "VeryLow")
MOST = 65535          # vertices an index of a model can name
SIDES = (0, 1, 2, 3)  # left, right, below, above in the order of Frame.block


@dataclass
class Job:
    """One volume to take away, in the space of the file. With `back` the sides of the hole are closed up to that plane, which looks outward."""
    volume: carve.Volume
    back: carve.Plane | None = None
    sides: tuple = SIDES

    def within(self, position, turn, scale=(1.0, 1.0, 1.0)) -> Job:
        return replace(self, volume=self.volume.within(position, turn, scale), back=self.back and self.back.within(position, turn, scale))


def take_rims(rims: dict, gone: list, job: Job, what) -> None:
    """Remembers where a surface that looks out of the building ends at the sides of the hole."""
    if job.back and geo.dot(geo.unit(geo.normal([p[:3] for p in gone])), job.back.normal) > 0.2:
        for side in job.sides:
            rims.setdefault(side, []).extend((a, b, what) for a, b in carve.rim(gone, job.volume, side))


def lining(rims: dict, job: Job) -> list[tuple]:
    """[(four corners, where they look, what)] of the faces that close the sides of a hole. `rims` holds {side: [(a, b, what)]}."""
    out = []
    n = job.back.normal
    for side, edges in rims.items():
        inward = geo.scale(job.volume[side].normal, -1)
        for a, b, what in carve.outermost(edges, geo.unit(geo.cross(n, inward)), n):
            deep = [max(job.back.side(p), 0.0) for p in (a, b)]
            if max(deep) < 1e-3:
                continue
            c, d = (tuple(x - k * s for x, k in zip(p[:3], n)) + tuple(p[3:]) for p, s in ((b, deep[1]), (a, deep[0])))
            quad = [a, b, c, d]
            if geo.dot(geo.normal([p[:3] for p in quad]), inward) < 0:
                quad.reverse()
            out.append((quad, inward, what))
    return out


# ---- the numbers of one part of a model -----------------------------------------------------------------------------------------

class Part:
    """One <Geometries> item: rows of numbers per vertex, and triangles as numbers of rows."""

    def __init__(self, element: ET.Element, opaque: bool):
        self.element, self.opaque, self.touched = element, opaque, False
        layout = element.find("VertexBuffer/Layout")
        data, index = element.find("VertexBuffer/Data"), element.find("IndexBuffer/Data")
        if layout is None or data is None or index is None:
            raise ForgeError("a part of the model has no vertices", "export the model again")
        lines = [r for r in (data.text or "").splitlines() if r.strip()]
        self.fields, start = [], 0  # (name, first number, count)
        for name, text in zip(layout, lines[0].strip().split("   ") if lines else ()):
            n = len(text.split())
            self.fields.append((name.tag, start, n))
            start += n
        self.rows = [tuple(map(float, r.split())) for r in lines]
        numbers = list(map(int, (index.text or "").split()))
        self.triangles = list(zip(numbers[::3], numbers[1::3], numbers[2::3]))
        self.box = geo.bounds(r[:3] for r in self.rows) if self.rows else None

    def meets(self, box) -> bool:
        return bool(self.box) and all(self.box[0][i] <= box[1][i] and self.box[1][i] >= box[0][i] for i in range(3))

    def write(self) -> None:
        """Puts triangles whose corners are rows back into the XML."""
        used: dict = {}
        index = [used.setdefault(self._tidy(r), len(used)) for t in self.triangles for r in t]
        if len(used) > MOST:
            raise ForgeError(f"{len(used)} corners in one part of the model, the format ends at {MOST}", "a smaller opening, or split the model in Blender")
        whole = {k for name, start, n in self.fields if name.startswith(("Colour", "Blend")) for k in range(start, start + n)}
        rows = []
        for r in used:
            text = [str(round(v)) if k in whole else f"{v:.8g}" for k, v in enumerate(r)]
            rows.append("   ".join(" ".join(text[s:s + n]) for _, s, n in self.fields))
        self.element.find("VertexBuffer/Data").text = "\n" + "\n".join(rows) + "\n"
        self.element.find("IndexBuffer/Data").text = "\n" + "\n".join(" ".join(map(str, index[i:i + 24])) for i in range(0, len(index), 24)) + "\n"
        lo, hi = geo.bounds(r[:3] for r in used)
        for tag, p in (("BoundingBoxMin", lo), ("BoundingBoxMax", hi)):
            e = self.element.find(tag)
            if e is not None:
                e.attrib.update({**{a: f"{c:.8g}" for a, c in zip("xyz", p)}, **({"w": f"{p[0]:.8g}"} if "w" in e.attrib else {})})

    def _tidy(self, r) -> tuple:
        """Directions of a point between two others get their length back, whole numbers stay whole."""
        out = [float(v) for v in r]
        for name, s, n in self.fields:
            if name.startswith(("Normal", "Tangent", "Binormal")):
                long = math.sqrt(sum(v * v for v in out[s:s + 3]))
                if long > 1e-6 and abs(long - 1) > 0.02:
                    out[s:s + 3] = [v / long for v in out[s:s + 3]]
            elif name.startswith(("Colour", "Blend")):
                out[s:s + n] = [float(round(v)) for v in out[s:s + n]]
        return tuple(out)

    def face(self, quad: list, normal) -> None:
        """A new flat face whose corners take everything but their direction from the wall beside it."""
        s = next((s for name, s, _ in self.fields if name.startswith("Normal")), None)
        rows = [p if s is None else (*p[:s], *normal, *p[s + 3:]) for p in quad]
        self.triangles += carve.triangles(rows)
        self.touched = True


def _key(p) -> tuple:
    return tuple(round(c, 4) for c in p[:3])


def _level(parts: list[Part], jobs: list[Job]) -> tuple[int, float]:
    """(triangles that went or were cut, area taken away) of one detail level. Leaves rows instead of numbers in the triangles."""
    for p in parts:
        p.triangles = [tuple(p.rows[i] for i in t) for t in p.triangles]
    count, area = 0, 0.0
    for job in jobs:
        rims, ends, box = {}, {}, job.volume.box()
        for part in (p for p in parts if p.meets(box)):
            kept, hit = [], []
            for t in part.triangles:
                if any(max(p[k] for p in t) < box[0][k] or min(p[k] for p in t) > box[1][k] for k in range(3)):
                    kept.append(t)
                    continue
                pieces, gone = carve.subtract(list(t), job.volume)
                if not gone or carve.area(gone) < 1e-7:
                    kept.append(t)
                    continue
                hit.append((t, carve.join(pieces)))
                area += carve.area(gone)
                if part.opaque:
                    take_rims(rims, gone, job, part)
            if hit:
                part.touched, count = True, count + len(hit)
                for t, pieces in hit:
                    kept += [x for piece in pieces for x in carve.triangles(piece)]
                    _split_edges(t, pieces, ends)
            part.triangles = kept
        for part in parts if ends else ():
            _follow(part, ends)
        for quad, normal, part in lining(rims, job) if rims else ():
            part.face(quad, normal)
    return count, area


def _split_edges(t, pieces, ends: dict) -> None:
    """Remembers where the edges of a triangle that was cut have got new points."""
    points = {_key(p): p for piece in pieces for p in piece}
    for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
        ka, kb = _key(a), _key(b)
        if ka > kb:
            a, b, ka, kb = b, a, kb, ka
        found = {round(s, 6) for p in points.values() if (s := carve.on_edge(p, a, b)) is not None}
        if found:
            ends.setdefault((ka, kb), set()).update(found)


def _follow(part: Part, ends: dict) -> None:
    """Gives the neighbours of cut triangles the same points on the edge they share: else a line of single pixels shines through."""
    out = []
    for t in part.triangles:
        whole, more = [], False
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            ka, kb = _key(a), _key(b)
            at = ends.get((ka, kb) if ka <= kb else (kb, ka))
            whole.append(a)
            if at:
                more = True
                whole += [carve.between(a, b, s) for s in sorted(at if ka <= kb else {1 - s for s in at})]
        if more:
            out += carve.triangles(whole)
            part.touched = True
        else:
            out.append(t)
    part.triangles = out


# ---- a whole file -----------------------------------------------------------------------------------------------------------------

def _drawables(root: ET.Element, only: str | None):
    """The models of the file: the one of a ydr, those of a ydd that are called `only`, or all of them."""
    if root.tag != "DrawableDictionary":
        yield root
        return
    for item in root.findall("Item"):
        if only is None or name_hash((item.findtext("Name") or "").strip().lower().split(".#")[0]) == name_hash(only):
            yield item


def parts_of(drawable: ET.Element, level: str) -> list[Part]:
    buckets = [int(s.find("RenderBucket").get("value")) for s in drawable.findall("ShaderGroup/Shaders/Item")]
    out = []
    for g in drawable.findall(f"DrawableModels{level}/Item/Geometries/Item"):
        shader = int(g.find("ShaderIndex").get("value"))
        out.append(Part(g, shader < len(buckets) and buckets[shader] == 0))
    return out


def cut(root: ET.Element, jobs: list[Job], only: str | None = None) -> dict | None:
    """Takes the volumes out of every detail level and out of the collision a model carries. None when nothing was in them."""
    from . import cutsolid
    levels, area, solid = {}, 0.0, None
    boxes = [j.volume.box() for j in jobs]
    for drawable in _drawables(root, only):
        for level in LEVELS:
            parts = parts_of(drawable, level)
            if not any(p.meets(b) for p in parts for b in boxes):
                continue
            n, taken = _level(parts, jobs)
            for p in parts:
                if p.touched and p.triangles:
                    p.write()
                elif p.touched:
                    _remove(drawable, level, p.element)
            if n:
                levels[level] = levels.get(level, 0) + n
                area = max(area, taken)
        bounds = drawable.find("Bounds")
        if bounds is not None:
            solid = cutsolid.cut(bounds, jobs) or solid
    if not levels and not solid:
        return None
    return {"triangles": sum(levels.values()), "area": round(area, 2), "levels": levels, **({"solid": solid} if solid else {})}


def drop(root: ET.Element, test, only: str | None = None) -> int:
    """Takes whole triangles away for which `test` says yes; it gets the three corners in the space of the file. Every detail level keeps at
    least one point, because the format knows no empty model. Returns how many went from the finest level that lost any."""
    from . import cutsolid
    counts = {}
    for drawable in _drawables(root, only):
        for level in LEVELS:
            parts, emptied = parts_of(drawable, level), []
            for p in parts:
                kept = [t for t in p.triangles if not test([p.rows[i][:3] for i in t])]
                if len(kept) == len(p.triangles):
                    continue
                counts[level] = counts.get(level, 0) + len(p.triangles) - len(kept)
                first = p.rows[p.triangles[0][0]]
                p.triangles = [tuple(p.rows[i] for i in t) for t in kept]
                if not kept:
                    emptied.append((p, first))
                else:
                    p.write()
            for p, first in emptied:
                if len(emptied) == len(parts) and p is emptied[-1][0]:
                    p.triangles = [(first, first, first)]
                    p.write()
                else:
                    _remove(drawable, level, p.element)
        bounds = drawable.find("Bounds")
        if bounds is not None and cutsolid.drop(bounds, lambda skin: sum(map(test, skin)) * 2 > len(skin)):
            counts.setdefault("solid", 1)
    return next(iter(counts.values()), 0)


def _remove(drawable: ET.Element, level: str, geometry: ET.Element) -> None:
    """Takes out a part of which nothing is left: the converter wants no empty one. A model without parts goes too."""
    models = drawable.find(f"DrawableModels{level}")
    for item in list(models):
        parts = item.find("Geometries")
        if geometry in list(parts):
            parts.remove(geometry)
            if not len(parts):
                models.remove(item)
    if not len(models):
        raise ForgeError("the volume holds the whole model", "take the object out of the map instead: `remove` in a map spec")


def surfaces(root: ET.Element, only: str | None = None, level: str = "High"):
    """(three corners, is it opaque) of every triangle of one detail level."""
    for drawable in _drawables(root, only):
        for part in parts_of(drawable, level):
            for t in part.triangles:
                yield tuple(part.rows[i][:3] for i in t), part.opaque
