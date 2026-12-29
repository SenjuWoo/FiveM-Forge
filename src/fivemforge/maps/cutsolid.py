"""Cuts volumes out of collision: a ybn, or the bounds inside a model, in the XML of the converter.

    root = ET.parse("block.ybn.xml").getroot()
    done = cut(root, [Job(hole, back=plane)])     # {"triangles": 12, "solids": 3, "area": 9.1} or None when nothing was there

Much of what is solid in the game is no surface but a body: a box, a cylinder, a capsule. A hole cannot be cut into a body, and whoever
walks into the building would stand inside of it. So every body that a volume touches becomes the triangles of its skin, with its
material, and is cut like the rest. The other bodies stay what they are.
"""
from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET

from ..util import ForgeError
from . import bounds, carve, geo
from .cutmodel import Job, lining, take_rims

ROUND = 10  # sides of a cylinder that becomes triangles
FLOATS = re.compile(r"[-+0-9.eE]+")


# ---- bodies as triangles ----------------------------------------------------------------------------------------------------------

def box(corners: list) -> list[tuple]:
    """Skin of a box whose corners come in the order of geo.corners."""
    return [t for a, b, c, d in bounds._BOX_FACES for t in ((corners[a], corners[b], corners[c]), (corners[a], corners[c], corners[d]))]


def tube(a, b, radius: float, dome: bool) -> list[tuple]:
    """Skin of a cylinder between two points, with half balls at the ends when it is a capsule."""
    axis = geo.sub(b, a)
    up = geo.unit(axis) if geo.length(axis) > 1e-6 else (0.0, 0.0, 1.0)
    u = geo.unit(geo.cross(up, (1.0, 0.0, 0.0) if abs(up[0]) < 0.9 else (0.0, 1.0, 0.0)))
    v = geo.cross(up, u)

    def ring(middle, r):
        return [geo.add(middle, geo.add(geo.scale(u, r * math.cos(2 * math.pi * k / ROUND)), geo.scale(v, r * math.sin(2 * math.pi * k / ROUND))))
                for k in range(ROUND)]
    steps = (0.0, math.pi / 6, math.pi / 3) if dome else (0.0,)
    rings = [ring(geo.sub(a, geo.scale(up, radius * math.sin(s))), radius * math.cos(s)) for s in reversed(steps)]
    rings += [ring(geo.add(b, geo.scale(up, radius * math.sin(s))), radius * math.cos(s)) for s in steps]
    tips = (geo.sub(a, geo.scale(up, radius)), geo.add(b, geo.scale(up, radius))) if dome else (a, b)
    out = []
    for low, high in zip(rings, rings[1:]):
        for k in range(ROUND):
            n = (k + 1) % ROUND
            out += [(low[k], low[n], high[n]), (low[k], high[n], high[k])]
    for k in range(ROUND):
        n = (k + 1) % ROUND
        out += [(tips[0], rings[0][n], rings[0][k]), (tips[1], rings[-1][k], rings[-1][n])]
    return out


def _inside(skin: list, p) -> bool:
    """Is a point in a body? All of them are convex."""
    return all(geo.dot(geo.normal(t), geo.sub(p, t[0])) <= 1e-9 for t in skin)


def _in_the_way(skin: list, jobs: list[Job]) -> bool:
    lo, hi = geo.bounds(p for t in skin for p in t)
    for job in jobs:
        blo, bhi = job.volume.box()
        if any(lo[i] > bhi[i] or hi[i] < blo[i] for i in range(3)):
            continue
        middle = geo.scale(geo.add(blo, bhi), 0.5)
        if _inside(skin, middle) or any(carve.subtract(list(t), job.volume)[1] for t in skin):
            return True
    return False


# ---- one part ---------------------------------------------------------------------------------------------------------------------

def _rows(e: ET.Element) -> tuple | None:
    """(turn as three rows, place) of a part, or None when it stands as it is."""
    t = [float(x) for x in FLOATS.findall(e.findtext("CompositeTransform") or "")]
    if len(t) != 16 or t == [float(i % 5 == 0) for i in range(16)]:
        return None
    return [t[0:3], t[4:7], t[8:11]], tuple(t[12:15])


def _local(job: Job, rows) -> Job:
    if rows is None:
        return job
    turn, at = rows

    def plane(p: carve.Plane) -> carve.Plane:
        n = tuple(geo.dot(p.normal, r) for r in turn)
        return carve.Plane(n, p.distance - geo.dot(p.normal, at))
    return Job(carve.Volume([plane(p) for p in job.volume], job.volume.name), job.back and plane(job.back), job.sides)


class Mesh:
    """A <Geometry> or <GeometryBVH>: points in the space of the part, and its polygons with their material."""

    def __init__(self, e: ET.Element):
        self.e, self.centre = e, bounds._vec(e, "GeometryCenter")
        f = [float(x) for x in FLOATS.findall(e.findtext("Vertices") or "")]
        c = self.centre
        self.points = [(f[i] + c[0], f[i + 1] + c[1], f[i + 2] + c[2]) for i in range(0, len(f) - 2, 3)]
        colours = [r.strip() for r in (e.findtext("VertexColours") or "").splitlines() if r.strip()]
        self.colours = colours if len(colours) == len(self.points) and colours else None
        self.polygons = e.find("Polygons") if e.find("Polygons") is not None else ET.SubElement(e, "Polygons")

    def skin(self, p: ET.Element) -> list[tuple]:
        ids = [int(p.get(k)) for k in ("v1", "v2", "v3", "v4", "v") if p.get(k) is not None]
        at = [self.points[i] for i in ids]
        if p.tag == "Box" and len(at) == 4:
            return box(bounds._polygon_box(at))
        r = float(p.get("radius", 0))
        return tube(at[0], at[-1], r, p.tag != "Cylinder") if at and r > 0 else []

    def shape(self, p: ET.Element) -> list[tuple]:
        """The triangles of any polygon."""
        return [tuple(self.points[int(p.get(k))] for k in ("v1", "v2", "v3"))] if p.tag == "Triangle" else self.skin(p)

    def write(self, kept: list, new: list) -> None:
        """`kept` are elements that stay as they are, `new` holds (three points, material, a point beside them that lends its colour)."""
        used: dict = {}
        points, colours = [], []

        def number(p, colour) -> int:
            key = tuple(round(c, 4) for c in p)
            if key not in used:
                used[key] = len(points)
                points.append(p)
                colours.append(colour)
            return used[key]
        out = ET.Element("Polygons")
        for p in kept:
            for k in ("v1", "v2", "v3", "v4", "v"):
                if p.get(k) is not None:
                    i = int(p.get(k))
                    p.set(k, str(number(self.points[i], self.colours[i] if self.colours else None)))
            out.append(p)
        for t, material, near in new:
            ids = [number(p, self.colours[near] if self.colours and near is not None else self.colours[0] if self.colours else None) for p in t]
            if len(set(ids)) == 3:
                ET.SubElement(out, "Triangle", {"m": str(material), **{f"v{k + 1}": str(i) for k, i in enumerate(ids)}, "f1": "0", "f2": "0", "f3": "0"})
        if len(points) > bounds.VERTEX_LIMIT:
            raise ForgeError(f"{len(points)} corners in one collision mesh, the format ends at {bounds.VERTEX_LIMIT}", "a smaller opening")
        self.e.remove(self.polygons)
        self.e.append(out)
        self.polygons = out
        self._materials()
        c = self.centre
        self.e.find("Vertices").text = "\n" + "\n".join(", ".join(f"{v - m:.8g}" for v, m in zip(p, c)) for p in points) + "\n"
        if self.colours:
            self.e.find("VertexColours").text = "\n" + "\n".join(colours) + "\n"

    def _materials(self) -> None:
        """A material whose last polygon went goes too: the converter writes only the ones in use, and the numbers would point beside them."""
        items = self.e.find("Materials")
        if items is None:
            return
        used = {int(p.get("m", 0)) for p in self.polygons}
        for i, item in enumerate(list(items)):
            if i not in used:
                items.remove(item)
        number = {old: new for new, old in enumerate(sorted(used))}
        for p in self.polygons:
            p.set("m", str(number[int(p.get("m", 0))]))


def _cut_mesh(e: ET.Element, jobs: list[Job]) -> dict | None:
    mesh = Mesh(e)
    kept, new, solids = [], [], 0
    for p in list(mesh.polygons):
        if p.tag == "Triangle":
            continue
        skin = mesh.skin(p)
        if skin and _in_the_way(skin, jobs):
            solids += 1
            new += [(t, int(p.get("m", 0)), None) for t in skin]
        else:
            kept.append(p)
    n, area = 0, 0.0
    flat = [((*(mesh.points[int(p.get(k))] for k in ("v1", "v2", "v3")),), int(p.get("m", 0)), int(p.get("v1")), p) for p in mesh.polygons
            if p.tag == "Triangle"] + [(*r, None) for r in new]
    new = []
    for job in jobs:
        rims, rest, box_ = {}, [], job.volume.box()
        for t, material, near, p in flat:
            if any(max(q[k] for q in t) < box_[0][k] or min(q[k] for q in t) > box_[1][k] for k in range(3)):
                rest.append((t, material, near, p))
                continue
            pieces, gone = carve.subtract(list(t), job.volume)
            if not gone or carve.area(gone) < 1e-6:
                rest.append((t, material, near, p))
                continue
            n, area = n + 1, area + carve.area(gone)
            take_rims(rims, gone, job, (material, near))
            rest += [(x, material, near, None) for piece in pieces for x in carve.triangles(piece) if carve.area(list(x)) > 1e-5]
        for quad, _, (material, near) in lining(rims, job) if rims else ():
            rest += [(x, material, near, None) for x in carve.triangles(quad)]
        flat = rest
    if not n and not solids:
        return None
    kept += [p for *_, p in flat if p is not None]
    mesh.write(kept, [r[:3] for r in flat if r[3] is None])
    return {"triangles": n, "solids": solids, "area": area}


BODIES = ("Box", "Sphere", "Capsule", "Cylinder", "Disc")


def _body_skin(e: ET.Element) -> list[tuple]:
    """Skin of a part that is a body itself. Round ones stand along y."""
    lo, hi = bounds._vec(e, "BoxMin"), bounds._vec(e, "BoxMax")
    if e.get("type") == "Box":
        return box(geo.corners(lo, hi))
    mid, r = geo.scale(geo.add(lo, hi), 0.5), (hi[0] - lo[0]) / 2
    if e.get("type") in ("Sphere", "Capsule"):
        half = max((hi[1] - lo[1]) / 2 - r, 0.0)
        return tube((mid[0], mid[1] - half, mid[2]), (mid[0], mid[1] + half, mid[2]), r, True)
    return tube((mid[0], lo[1], mid[2]), (mid[0], hi[1], mid[2]), max(r, (hi[2] - lo[2]) / 2), False)


def _to_mesh(e: ET.Element, skin: list) -> None:
    """Turns a part that is a body into a mesh with its material."""
    def value(tag):
        c = e.find(tag)
        return int(float(c.get("value", 0))) if c is not None else 0
    names = [n for i, n in enumerate(bounds.MATERIAL_FLAGS) if (value("UnkFlags") | value("PolyFlags") << 8) >> i & 1]
    lo, hi = geo.bounds(p for t in skin for p in t)
    mid = geo.scale(geo.add(lo, hi), 0.5)
    e.set("type", "GeometryBVH")
    ET.SubElement(e, "GeometryCenter", {a: f"{c:.8g}" for a, c in zip("xyz", mid)})
    for tag in ("UnkFloat1", "UnkFloat2"):
        ET.SubElement(e, tag, {"value": "0"})
    item = ET.SubElement(ET.SubElement(e, "Materials"), "Item")
    for tag, v in (("Type", value("MaterialIndex")), ("ProceduralID", value("ProceduralID")), ("RoomID", value("RoomID")), ("PedDensity", value("PedDensity"))):
        ET.SubElement(item, tag, {"value": str(v)})
    ET.SubElement(item, "Flags").text = ", ".join("FLAG_" + n for n in names) or "NONE"
    for tag in ("MaterialColourIndex", "Unk"):
        ET.SubElement(item, tag, {"value": "0"})
    points: dict = {}
    rows = [[points.setdefault(tuple(round(c, 5) for c in p), len(points)) for p in t] for t in skin]
    ET.SubElement(e, "Vertices").text = "\n".join(", ".join(f"{v - m:.8g}" for v, m in zip(p, mid)) for p in points)
    polygons = ET.SubElement(e, "Polygons")
    for ids in rows:
        ET.SubElement(polygons, "Triangle", {"m": "0", **{f"v{k + 1}": str(i) for k, i in enumerate(ids)}, "f1": "0", "f2": "0", "f3": "0"})


def _cut_part(e: ET.Element, jobs: list[Job]) -> dict | None:
    rows = _rows(e)
    jobs = [_local(j, rows) for j in jobs]
    lo, hi = bounds._vec(e, "BoxMin"), bounds._vec(e, "BoxMax")
    boxes = [j.volume.box() for j in jobs]
    if not any(all(lo[i] <= b[1][i] + 0.1 and hi[i] >= b[0][i] - 0.1 for i in range(3)) for b in boxes):
        return None
    if e.get("type") == "Composite":
        return _cut_children(e, jobs)
    if e.get("type") in BODIES:
        skin = _body_skin(e)
        if not _in_the_way(skin, jobs):
            return None
        _to_mesh(e, skin)
        done = _cut_mesh(e, jobs) or {"triangles": 0, "solids": 0, "area": 0.0}
        return {**done, "solids": done["solids"] + 1}
    return _cut_mesh(e, jobs) if e.find("Vertices") is not None else None


def _cut_children(e: ET.Element, jobs: list[Job]) -> dict | None:
    done = {"triangles": 0, "solids": 0, "area": 0.0}
    children = e.find("Children")
    for child in list(children) if children is not None else ():
        r = _cut_part(child, jobs)
        if r:
            done = {k: done[k] + r[k] for k in done}
            if child.find("Polygons") is not None and not len(child.find("Polygons")):
                children.remove(child)
    return done if done["triangles"] or done["solids"] else None


def cut(root: ET.Element, jobs: list[Job]) -> dict | None:
    """Takes the volumes out of a <BoundsFile>, or of the <Bounds> of a model. None when nothing solid was in them."""
    top = root if root.tag == "Bounds" else root.find("Bounds")
    if top is None:
        raise ForgeError(f"<{root.tag}> holds no <Bounds>", "expected the CodeWalker XML of a .ybn")
    done = _cut_children(top, jobs) if top.get("type") == "Composite" else _cut_part(top, jobs)
    return done and {**done, "area": round(done["area"], 2)}


def drop(root: ET.Element, test) -> int:
    """Takes away every part for which `test` says yes. It gets the skin of the part: triangles, three corners each in the space of the file.
    Returns how many went."""
    top = root if root.tag == "Bounds" else root.find("Bounds")
    children = top.find("Children") if top.get("type") == "Composite" else None
    count = 0
    for e in list(children) if children is not None else [top]:
        rows = _rows(e)
        if e.get("type") in BODIES:
            if children is not None and test([tuple(_place(p, rows) for p in t) for t in _body_skin(e)]):
                children.remove(e)
                count += 1
        elif e.find("Vertices") is not None:
            mesh = Mesh(e)
            kept = [p for p in list(mesh.polygons) if not (skin := mesh.shape(p)) or not test([tuple(_place(q, rows) for q in t) for t in skin])]
            if len(kept) < len(mesh.polygons):
                count += len(mesh.polygons) - len(kept)
                if kept:
                    mesh.write(kept, [])
                elif children is not None:
                    children.remove(e)
    return count


def _place(p, rows) -> tuple:
    """A point of a part, in the space of the file."""
    return tuple(p) if rows is None else tuple(sum(p[r] * rows[0][r][i] for r in range(3)) + rows[1][i] for i in range(3))


def skins(root: ET.Element):
    """(three corners, material number) of everything solid in the file, bodies as their skin."""
    top = root if root.tag == "Bounds" else root.find("Bounds")
    for e in top.iter("Item") if top.get("type") == "Composite" else [top]:
        if e.get("type") in (None, "Composite"):
            continue
        rows = _rows(e)
        if e.get("type") in BODIES:
            for t in _body_skin(e):
                yield tuple(_place(p, rows) for p in t), bounds._val(e, "MaterialIndex")
        elif e.find("Vertices") is not None:
            mesh = Mesh(e)
            types = [bounds._val(m, "Type") for m in e.findall("Materials/Item")]
            for p in mesh.polygons:
                m = int(p.get("m", 0))
                for t in mesh.shape(p):
                    yield tuple(_place(q, rows) for q in t), types[m] if m < len(types) else 0
