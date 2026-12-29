"""Taking a volume out of surfaces: the geometry under every opening that is cut into a building.

    frame = Frame((465.6, -1879.1, 25.0), 132.0)          # the foot of an opening and the way it looks, in the world
    hole = frame.block(-0.7, 0.7, -1.0, 0.4, 0.0, 2.3)     # along the wall, behind and in front of it, up
    pieces, gone = subtract(triangle, hole)                # what stays, and the part that was inside

A volume is a list of planes, so it may stand at any angle and have any convex shape. A point is a tuple that starts with x, y, z; what
follows (normal, colour, texture place) is carried along to every new point. Nothing here knows a file format.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from . import geo

EPS = 1e-4  # closer to a plane than this is on it: a floor that ends where the opening begins is not cut


@dataclass(frozen=True)
class Plane:
    """Inside is where normal . point <= distance."""
    normal: tuple
    distance: float

    def side(self, p) -> float:
        n = self.normal
        return n[0] * p[0] + n[1] * p[1] + n[2] * p[2] - self.distance

    def within(self, position, turn, scale=(1.0, 1.0, 1.0)) -> Plane:
        """The same plane in the space of a model that stands at `position`, turned and scaled."""
        n = self.normal
        local = [c * s for c, s in zip(geo.rotate(geo.conj(turn), n), scale)]
        long = math.sqrt(sum(c * c for c in local))
        return Plane(tuple(c / long for c in local), (self.distance - geo.dot(n, position)) / long)


class Volume(list):
    """The planes around a convex block."""

    def __init__(self, planes, name: str = ""):
        super().__init__(planes)
        self.name = name

    def within(self, position, turn, scale=(1.0, 1.0, 1.0)) -> Volume:
        return Volume([p.within(position, turn, scale) for p in self], self.name)

    def corners(self) -> list[tuple]:
        """Every point where three of its planes meet."""
        out = []
        for i, a in enumerate(self):
            for j, b in enumerate(self[i + 1:], i + 1):
                for c in self[j + 1:]:
                    p = _meet(a, b, c)
                    if p and all(q.side(p) < 1e-6 for q in self) and not any(math.dist(p, o) < 1e-6 for o in out):
                        out.append(p)
        return out

    def box(self) -> tuple:
        return geo.bounds(self.corners())

    def holds(self, p, spare: float = 0.0) -> bool:
        return all(q.side(p) <= spare for q in self)

    def faces(self) -> list[list[tuple]]:
        """Its sides as polygons that look outward."""
        points, out = self.corners(), []
        for plane in self:
            on = [p for p in points if abs(plane.side(p)) < 1e-6]
            if len(on) > 2:
                mid = tuple(sum(p[k] for p in on) / len(on) for k in range(3))
                u = geo.unit(geo.sub(on[0], mid))
                v = geo.cross(plane.normal, u)
                on.sort(key=lambda p: math.atan2(geo.dot(geo.sub(p, mid), v), geo.dot(geo.sub(p, mid), u)))
                out.append(on)
        return out


def _meet(a: Plane, b: Plane, c: Plane):
    bc = geo.cross(b.normal, c.normal)
    d = geo.dot(a.normal, bc)
    if abs(d) < 1e-9:
        return None
    ca, ab = geo.cross(c.normal, a.normal), geo.cross(a.normal, b.normal)
    return tuple((a.distance * bc[k] + b.distance * ca[k] + c.distance * ab[k]) / d for k in range(3))


class Frame:
    """The place of an opening. x runs along the wall, to the right for somebody who stands in front of it and looks at it; y points out of
    the building; z is up. `heading` is where somebody looks who walks out."""

    def __init__(self, foot, heading: float):
        self.foot, self.heading = tuple(float(c) for c in foot), heading % 360.0
        a = math.radians(self.heading)
        self.out = (-math.sin(a), math.cos(a), 0.0)
        self.right = (-self.out[1], self.out[0], 0.0)

    def world(self, x: float, y: float, z: float) -> tuple:
        f, r, o = self.foot, self.right, self.out
        return (f[0] + r[0] * x + o[0] * y, f[1] + r[1] * x + o[1] * y, f[2] + z)

    def local(self, p) -> tuple:
        d = geo.sub(p[:3], self.foot)
        return (geo.dot(d, self.right), geo.dot(d, self.out), d[2])

    def block(self, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, name: str = "") -> Volume:
        """The planes come in the order left, right, below, above, front, back; the first four are the sides of a hole in a wall."""
        def plane(n, at):
            return Plane(n, geo.dot(n, at))
        lo, hi, r, o = self.world(x0, y0, z0), self.world(x1, y1, z1), self.right, self.out
        return Volume([plane(geo.scale(r, -1), lo), plane(r, hi), plane((0.0, 0.0, -1.0), lo), plane((0.0, 0.0, 1.0), hi), plane(o, hi),
                       plane(geo.scale(o, -1), lo)], name)


def prism(outline, z0: float, z1: float, name: str = "") -> Volume:
    """The block over a convex outline, a list of (x, y) in the world."""
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(outline, [*outline[1:], outline[0]]))
    points = list(outline) if area > 0 else list(outline)[::-1]
    out = [Plane((0.0, 0.0, -1.0), -z0), Plane((0.0, 0.0, 1.0), z1)]
    for a, b in zip(points, [*points[1:], points[0]]):
        long = math.dist(a, b)
        n = ((b[1] - a[1]) / long, -(b[0] - a[0]) / long, 0.0)
        out.append(Plane(n, n[0] * a[0] + n[1] * a[1]))
    return Volume(out, name)


# ---- cutting ----------------------------------------------------------------------------------------------------------------

def between(a: tuple, b: tuple, t: float) -> tuple:
    return tuple(p + (q - p) * t for p, q in zip(a, b))


def split(poly: list, plane: Plane) -> tuple[list, list]:
    """(the part outside, the part inside) of a convex polygon; a part without area is empty."""
    side = [plane.side(p) for p in poly]
    if max(side) <= EPS:
        return [], poly
    if min(side) >= -EPS:
        return poly, []
    outside, inside = [], []
    for i, p in enumerate(poly):
        q, s, t = poly[(i + 1) % len(poly)], side[i], side[(i + 1) % len(poly)]
        if s >= -EPS:
            outside.append(p)
        if s <= EPS:
            inside.append(p)
        if s > EPS and t < -EPS or s < -EPS and t > EPS:
            # always from the same end, so that both neighbours of an edge get exactly the same point
            new = between(p, q, s / (s - t)) if p[:3] < q[:3] else between(q, p, t / (t - s))
            outside.append(new)
            inside.append(new)
    return outside, inside


def subtract(poly: list, volume) -> tuple[list[list], list]:
    """(pieces that stay, the part that was inside the volume). A polygon that does not reach into it comes back whole."""
    pieces, left = [], poly
    for plane in volume:
        outside, left = split(left, plane)
        if not left:
            return [poly], []
        if outside:
            pieces.append(outside)
    return pieces, left


def area(poly: list) -> float:
    n = [0.0, 0.0, 0.0]
    a = poly[0]
    for b, c in zip(poly[1:], poly[2:]):
        x = geo.cross(geo.sub(b[:3], a[:3]), geo.sub(c[:3], a[:3]))
        n = [p + q for p, q in zip(n, x)]
    return math.sqrt(sum(c * c for c in n)) / 2


def on_edge(p, a, b) -> float | None:
    """How far along the edge a..b a point lies, 0 to 1, when it is on it and not at an end."""
    d = geo.sub(b[:3], a[:3])
    long = geo.dot(d, d)
    if long < 1e-12:
        return None
    t = geo.dot(geo.sub(p[:3], a[:3]), d) / long
    if not 1e-6 < t < 1 - 1e-6 or math.dist(p[:3], between(a[:3], b[:3], t)) > 1e-4:
        return None
    return t


def join(pieces: list[list]) -> list[list]:
    """The same pieces, with the corners of the others added where they lie on an edge: no gap of a pixel opens between them."""
    corners = [p for piece in pieces for p in piece]
    out = []
    for piece in pieces:
        whole = []
        for a, b in zip(piece, [*piece[1:], piece[0]]):
            found = sorted({round(t, 6): p for p in corners if (t := on_edge(p, a, b)) is not None}.items())
            whole += [a, *(p for _, p in found)]
        out.append(whole)
    return out


def triangles(poly: list) -> list[tuple]:
    """A convex polygon as triangles that all have an area, also when some of its corners lie on a straight line."""
    poly, out = list(poly), []
    while len(poly) > 3:
        def worth(i):
            return area([poly[i - 1], poly[i], poly[(i + 1) % len(poly)]])
        ears = [i for i in range(len(poly)) if worth(i) > 1e-9 and _still_flat(poly, i)]
        i = max(ears or range(len(poly)), key=worth)
        out.append((poly[i - 1], poly[i], poly[(i + 1) % len(poly)]))
        del poly[i]
    if len(poly) == 3:
        out.append(tuple(poly))
    return [t for t in out if area(list(t)) > 1e-9]


def _still_flat(poly: list, i: int) -> bool:
    """Is there an area left when this corner goes?"""
    rest = [p for k, p in enumerate(poly) if k != i]
    return area(rest) > 1e-9


# ---- the sides of a hole ----------------------------------------------------------------------------------------------------

def rim(gone: list, volume, plane: int) -> list[tuple]:
    """The edges of a part that was taken out which lie on one side of the volume: there the surface around the hole ends."""
    p = volume[plane]
    return [(a, b) for a, b in zip(gone, [*gone[1:], gone[0]]) if abs(p.side(a)) < 2 * EPS and abs(p.side(b)) < 2 * EPS and math.dist(a[:3], b[:3]) > 1e-3]


def outermost(edges: list[tuple], along, out) -> list[tuple]:
    """Of the edges in one side of a hole those that lie farthest out, cut where they change. `edges` holds (a, b, what); the answer too."""
    rows = []
    for a, b, what in edges:
        s, t = geo.dot(a[:3], along), geo.dot(b[:3], along)
        if abs(t - s) > 1e-3:
            rows.append((s, t, a, b, what) if s < t else (t, s, b, a, what))
    marks = sorted({round(m, 5) for r in rows for m in r[:2]})
    found = []
    for lo, hi in zip(marks, marks[1:]):
        if hi - lo < 1e-3:
            continue
        best = None
        for s, t, a, b, what in rows:
            if s <= lo + 1e-4 and t >= hi - 1e-4:
                p, q = between(a, b, max(0.0, (lo - s) / (t - s))), between(a, b, min(1.0, (hi - s) / (t - s)))
                far = geo.dot(p[:3], out) + geo.dot(q[:3], out)
                if best is None or far > best[0]:
                    best = (far, p, q, what)
        if best:
            found.append(best[1:])
    return found
