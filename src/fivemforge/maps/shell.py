"""The building of an interior: rooms, walls with real thickness, openings with frames, stairs, the outside, as meshes and collision.

Every flat face is made the same way: a rectangle is cut along lines (outline, openings, shading) and the pieces that belong to the
face are kept. All cuts run right through, so neighbouring pieces always share their corners.

A wall has a middle line, which is where the rooms of the plan touch. Each room owns its side of the wall and half the depth of every
opening; the portal lies in the middle, where the two halves meet.
"""
from __future__ import annotations

import math

from . import bounds, geo
from .drawable import INDOOR, Drawable, Mesh

SKIRTING, SKIRTING_DEPTH = 0.09, 0.014
TRIM, TRIM_DEPTH = 0.07, 0.018
SHADE = (0.12, 0.45)      # where the light in a corner changes, metres from it
STEP = 1.6                # largest piece of a shaded face
TREAD, RISER, HEADROOM = 0.28, 0.18, 2.05
RAIL = 0.95
LOWER = 1.1               # height of a second material on the lower part of a wall


# ---- the plane ------------------------------------------------------------------------------------------------------------

def area(poly) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, [*poly[1:], poly[0]])) / 2


def centre(poly) -> tuple:
    return (sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly))


def inside(poly, p) -> bool:
    hit = False
    for (ax, ay), (bx, by) in zip(poly, [*poly[1:], poly[0]]):
        if (ay > p[1]) != (by > p[1]) and p[0] < (bx - ax) * (p[1] - ay) / (by - ay) + ax:
            hit = not hit
    return hit


def edges(poly) -> list:
    return list(zip(poly, [*poly[1:], poly[0]]))


def direction(a, b) -> tuple:
    n = math.dist(a, b)
    return ((b[0] - a[0]) / n, (b[1] - a[1]) / n)


def offset(poly, d: float) -> list:
    """A counter-clockwise outline grown by d, with mitred corners. Negative d shrinks it."""
    out = []
    for before, p, after in zip([poly[-1], *poly[:-1]], poly, [*poly[1:], poly[0]]):
        a, b = direction(before, p), direction(p, after)
        k = d / max(1 + a[0] * b[0] + a[1] * b[1], 0.1)
        out.append((p[0] + (a[1] + b[1]) * k, p[1] - (a[0] + b[0]) * k))
    return out


def simplify(poly) -> list:
    """Without repeated points and points on a straight line."""
    poly = [p for i, p in enumerate(poly) if math.dist(p, poly[i - 1]) > 1e-4]
    out = []
    for before, p, after in zip([poly[-1], *poly[:-1]], poly, [*poly[1:], poly[0]]):
        a, b = direction(before, p), direction(p, after)
        if abs(a[0] * b[1] - a[1] * b[0]) > 1e-5 or a[0] * b[0] + a[1] * b[1] < 0:
            out.append(p)
    return out


def cut(poly, line) -> tuple:
    """A convex polygon in the part left of the line and the part right of it, either may be None."""
    (px, py), (dx, dy) = line
    side = [dx * (y - py) - dy * (x - px) for x, y in poly]
    if min(side) > -1e-6:
        return poly, None
    if max(side) < 1e-6:
        return None, poly
    left, right = [], []
    for i, p in enumerate(poly):
        q, s, t = poly[(i + 1) % len(poly)], side[i], side[(i + 1) % len(poly)]
        if s > -1e-6:
            left.append(p)
        if s < 1e-6:
            right.append(p)
        if s > 1e-6 and t < -1e-6 or s < -1e-6 and t > 1e-6:
            f = s / (s - t)
            x = (p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f)
            left.append(x)
            right.append(x)
    return left, right


def cells(poly, holes=(), shade=(), keep=None) -> list:
    """Convex pieces of a polygon with holes. `shade` holds lines that may be cut as well, and are left out where a harder one is near."""
    lines = [(a, direction(a, b)) for p in (poly, *holes) for a, b in edges(p)]
    for (x, y), d in shade:
        if not any(abs(d[0] * e[1] - d[1] * e[0]) < 1e-4 and abs(d[0] * (q[1] - y) - d[1] * (q[0] - x)) < 0.06 for q, e in lines):
            lines.append(((x, y), d))
    (x0, y0), (x1, y1) = geo.bounds(poly)
    parts = [[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]]
    for line in lines:
        parts = [half for p in parts for half in cut(p, line) if half]
    out = []
    for p in parts:
        c = centre(p)
        if inside(poly, c) and not any(inside(h, c) for h in holes) and (keep is None or keep(c)) and abs(area(p)) > 1e-7:
            out.append(p)
    return out


def rectangle(x0, y0, x1, y1) -> list:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def corner(p) -> tuple:
    return round(p[0], 3), round(p[1], 3)


def border(pieces) -> list:
    """The outer sides of pieces that came out of one cut."""
    sides = {(corner(a), corner(b)): (a, b) for p in pieces for a, b in edges(p) if corner(a) != corner(b)}
    return [s for (a, b), s in sides.items() if (b, a) not in sides]


def outlines(polys) -> list:
    """The outer lines of a group of polygons that touch or overlap; holes run clockwise."""
    if not polys:
        return []
    lines = {(round(a[0], 4), round(a[1], 4), round(d[0], 4), round(d[1], 4)): (a, d) for p in polys for a, b in edges(p) for d in [direction(a, b)]}
    lo, hi = geo.bounds(p for poly in polys for p in poly)
    parts = [rectangle(lo[0] - 1, lo[1] - 1, hi[0] + 1, hi[1] + 1)]
    for line in lines.values():
        parts = [half for p in parts for half in cut(p, line) if half]

    ahead: dict = {}
    for a, b in border([p for p in parts if any(inside(poly, centre(p)) for poly in polys)]):
        ahead.setdefault(corner(a), []).append((corner(b), a))
    out = []
    while ahead:
        start = at = next(iter(ahead))
        loop, back = [], None
        while at in ahead:
            choices = ahead[at]
            if len(choices) > 1 and back:  # two corners touch: turn left to stay on this outline
                d = direction(back, at)
                choices.sort(key=lambda c: -math.atan2(d[0] * (c[0][1] - at[1]) - d[1] * (c[0][0] - at[0]),
                                                       d[0] * (c[0][0] - at[0]) + d[1] * (c[0][1] - at[1])))
            following, p = choices.pop(0)
            if not choices:
                del ahead[at]
            loop.append(p)
            back, at = at, following
            if at == start:
                break
        out.append(simplify(loop))
    return out


# ---- faces ----------------------------------------------------------------------------------------------------------------

def axes(n) -> tuple:
    """Directions of the texture on a face: right and up as seen by whoever looks at it."""
    up = (0.0, 0.0, 1.0) if abs(n[2]) < 0.7 else (0.0, math.copysign(1.0, n[2]), 0.0)
    return geo.unit(geo.cross(up, n)), up


def face(mesh: Mesh, points, look, n, shade, upright: bool = False):
    """One convex piece, turned toward n, with the texture in metres and light from shade(point, normal). `upright` turns the texture."""
    if geo.dot(geo.normal(points), n) < 0:
        points = points[::-1]
    right, up = axes(n)
    if upright:
        right, up = up, geo.scale(right, -1)
    uv = [(geo.dot(p, right) / look.size[0], -geo.dot(p, up) / look.size[1]) for p in points]
    mesh.looks.add(look)
    mesh.polygon(points, uv, look.shader, [shade(p, n) for p in points], n)


def solid(mesh: bounds.Mesh, points, look, n, room: int = 0, flags=()):
    if geo.dot(geo.normal(points), n) < 0:
        points = points[::-1]
    mesh.polygon(points, bounds.Surface(look.collision, room, tuple(flags)))


def block(mesh: Mesh, lo, hi, look, shade, q=geo.IDENTITY, at=(0.0, 0.0, 0.0), skip="", collision: bounds.Mesh | None = None, room: int = 0):
    """A closed box between two corners, turned by q and moved to `at`. `skip` names sides nobody can see, as in "-x+z"."""
    (x0, y0, z0), (x1, y1, z1) = geo.bounds((lo, hi))
    upright = look.recipe == "wood" and z1 - z0 > 1.5 * max(x1 - x0, y1 - y0)  # wood grain runs along the piece
    for side, n, pts in (("-x", (-1, 0, 0), ((x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1))),
                         ("+x", (1, 0, 0), ((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1))),
                         ("-y", (0, -1, 0), ((x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1))),
                         ("+y", (0, 1, 0), ((x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1))),
                         ("-z", (0, 0, -1), ((x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0))),
                         ("+z", (0, 0, 1), ((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)))):
        if side in skip:
            continue
        turned, placed = geo.rotate(q, n), [geo.add(at, geo.rotate(q, p)) for p in pts]
        face(mesh, placed, look, turned, shade, upright)
        if collision is not None:
            solid(collision, placed, look, turned, room)


def flat(*_):
    return INDOOR


def outdoors(p, n):
    """Full daylight; a face that looks down gets less of the sky."""
    return (150 if n[2] < -0.5 else 255, 0, 0, 255)


# ---- one room -------------------------------------------------------------------------------------------------------------

class Shell:
    """Mesh and collision of one room, in the space of the interior."""

    def __init__(self, room, plan):
        self.room, self.plan = room, plan
        self.mesh, self.hit = Mesh(), bounds.Mesh()
        self.stairs = bounds.Mesh(bounds.STAIRS)
        self.ramp = bounds.Mesh(bounds.STAIR_RAMP)
        self.outline = offset(room.outline, -plan.wall / 2)
        self.openings = [o for o in plan.openings if room in (o.a, o.b)]
        self.daylight = [o for o in self.openings if o.b is None]
        self.top = room.z + room.height

    # -- light
    def shade(self, p, n):
        near = [abs(p[2] - self.room.z) if abs(n[2]) < 0.9 else 9, abs(p[2] - self.top) if abs(n[2]) < 0.9 else 9]
        for a, b in edges(self.outline):
            d = direction(a, b)
            if abs(n[0] * -d[1] + n[1] * d[0]) > 0.99 and abs(d[0] * (p[1] - a[1]) - d[1] * (p[0] - a[0])) < 0.05:
                continue  # its own wall
            along = min(max(d[0] * (p[0] - a[0]) + d[1] * (p[1] - a[1]), 0), math.dist(a, b))
            near.append(math.dist(p[:2], (a[0] + d[0] * along, a[1] + d[1] * along)))
        light = 1.0
        for d in near:
            if d < 1.2:
                light *= 1 - 0.36 * math.exp(-max(d, 0) / 0.22)
        light = max(light, 0.42)
        day = sum(min(1.0, o.width * (o.top - o.bottom) / 2) * math.exp(-math.dist(p, (*o.at, (o.top + o.bottom) / 2)) / 1.7) for o in self.daylight)
        return (round(min(day, 1.0) * 190 * light), round(INDOOR[1] * light), round(INDOOR[2] * light), 255)

    def surface(self, pieces, place, look, n, collide=None):
        for p in pieces:
            face(self.mesh, [place(q) for q in p], look, n, self.shade)
        for p in collide if collide is not None else pieces:
            solid(self.hit, [place(q) for q in p], look, n, self.room.index)

    def build(self) -> Shell:
        r, looks = self.room, self.room.looks
        rows = [((x, y), d) for a, b in edges(self.outline) for d in [direction(a, b)] for s in SHADE
                for x, y in [(a[0] - d[1] * s, a[1] + d[0] * s)]]
        (x0, y0), (x1, y1) = geo.bounds(self.outline)
        rows += [((x0 + (x1 - x0) * i / n, y0), (0.0, 1.0)) for n in [math.ceil((x1 - x0) / STEP)] for i in range(1, n)]
        rows += [((x0, y0 + (y1 - y0) * i / n), (1.0, 0.0)) for n in [math.ceil((y1 - y0) / STEP)] for i in range(1, n)]
        up = [s.hole for s in self.plan.stairs if s.high is r]
        down = [s.hole for s in self.plan.stairs if s.low is r]
        self.surface(cells(self.outline, up, rows), lambda p: (*p, r.z), looks["floor"], (0, 0, 1), cells(self.outline, up))
        self.surface(cells(self.outline, down, rows), lambda p: (*p, self.top), looks["ceiling"], (0, 0, -1), cells(self.outline, down))
        for i, (a, b) in enumerate(edges(self.outline)):
            self._wall(a, b, looks["walls"].get(self.plan.side(a, b), looks["wall"]), i)
        for o in self.openings:
            self._opening(o)
        for s in self.plan.stairs:
            if s.high is r or s.low is r:
                self._hole(s)
            if s.low is r:
                self._stair(s)
            elif s.high is r and s.rail:
                self._guard(s)
        for b in r.blocks:
            block(self.mesh, b["lo"], b["hi"], b["look"], self.shade, skip="-z" if abs(b["lo"][2] - r.z) < 1e-3 else "", collision=self.hit,
                  room=r.index)
        return self

    def _wall(self, a, b, look, i):
        d, wide, z, h = direction(a, b), math.dist(a, b), self.room.z, self.room.height
        n = (-d[1], d[0], 0.0)

        def place(p):
            return (a[0] + d[0] * p[0], a[1] + d[1] * p[0], z + p[1])
        mine = [o for o in self.openings if o.on(a, b, self.plan.wall)]
        spans = [(o, o.along(a, d) - o.width / 2, o.along(a, d) + o.width / 2) for o in mine]
        holes = [rectangle(u, max(o.bottom - z, 0.0), v, o.top - z) for o, u, v in spans]
        whole = rectangle(0, 0, wide, h)
        rows = [((s, 0.0), (0.0, 1.0)) for s in (*SHADE, wide - SHADE[0], wide - SHADE[1]) if 0.05 < s < wide - 0.05]
        rows += [((0.0, s), (1.0, 0.0)) for s in (*SHADE, h - SHADE[1], h - SHADE[0], h / 2)]
        rows += [((wide * k / n_, 0.0), (0.0, 1.0)) for n_ in [math.ceil(wide / STEP)] for k in range(1, n_)]
        low = self.room.looks.get("lower")
        if low:
            pieces = cells(whole, holes, [*rows, ((0.0, LOWER), (1.0, 0.0)), ((0.0, LOWER + 0.05), (1.0, 0.0))])
            for look_, part in ((low, [p for p in pieces if centre(p)[1] < LOWER]), (look, [p for p in pieces if centre(p)[1] > LOWER + 0.05]),
                                (self.room.looks["skirting"], [p for p in pieces if LOWER < centre(p)[1] < LOWER + 0.05])):
                self.surface(part, place, look_, n)
        else:
            self.surface(cells(whole, holes, rows), place, look, n, cells(whole, holes))
        if not self.room.skirting:
            return
        # a strip along the floor that stops at every opening that reaches it; the corners are mitred by the inner outline
        ring = edges(offset(self.outline, -SKIRTING_DEPTH))[i]
        ends = [direction_length(a, d, p) for p in ring]
        trim = TRIM if self.room.trim else 0.0
        stops = sorted((u - trim, v + trim) for o, u, v in spans if o.bottom - z < 0.01)
        at, runs = (0.0, ends[0]), []
        for u, v in stops:
            runs.append((at, (u, u)))
            at = (v, v)
        runs.append((at, (wide, ends[1])))
        look = self.room.looks["skirting"]
        for (back0, front0), (back1, front1) in runs:
            if back1 - back0 < 0.02:
                continue

            def strip(u, depth, v):
                x, y = a[0] + d[0] * u + n[0] * depth, a[1] + d[1] * u + n[1] * depth
                return (x, y, z + v)
            f, t = SKIRTING_DEPTH, SKIRTING
            face(self.mesh, [strip(front0, f, 0), strip(front1, f, 0), strip(front1, f, t), strip(front0, f, t)], look, n, self.shade)
            face(self.mesh, [strip(front0, f, t), strip(front1, f, t), strip(back1, 0, t), strip(back0, 0, t)], look, (0, 0, 1), self.shade)
            for u, fr, way in ((back0, front0, -1), (back1, front1, 1)):
                if abs(u - fr) < 1e-6:
                    face(self.mesh, [strip(u, 0, 0), strip(u, f, 0), strip(u, f, t), strip(u, 0, t)], look, (d[0] * way, d[1] * way, 0.0), self.shade)

    def _opening(self, o):
        """Half the depth of the opening, its trim, and the window itself in the room the portal starts from."""
        inward = o.normal if o.b is self.room else (-o.normal[0], -o.normal[1])
        depth, looks = self.plan.wall / 2, self.room.looks
        reveal(self, o, inward, depth, looks["frame"], looks["floor"] if o.kind != "window" else looks["frame"], self.room.index, self.shade)
        if self.room.trim:
            trim(self.mesh, o, inward, depth, looks["frame"], self.shade, sill=o.kind == "window")
        if o.kind == "window" and o.a is self.room:
            window(self.mesh, self.hit, o, self.plan, looks["frame"], self.shade, self.room.index)

    def _hole(self, s):
        """The edge of the floor around a stair opening: the lower room shows the lower half of it."""
        mid = (s.low.z + s.low.height + s.high.z) / 2
        z0, z1 = (self.top, mid) if s.low is self.room else (mid, s.high.z)
        for a, b in edges(s.hole):
            d = direction(a, b)
            pts = [(*a, z0), (*b, z0), (*b, z1), (*a, z1)]
            face(self.mesh, pts, self.room.looks["wall"], (-d[1], d[0], 0.0), self.shade)
            solid(self.hit, pts, self.room.looks["wall"], (-d[1], d[0], 0.0), self.room.index)

    def _stair(self, s):
        look, r = s.look, self.room
        d, side = s.direction, (-s.direction[1], s.direction[0])

        def at(run, across, height):
            return (s.at[0] + d[0] * run + side[0] * across, s.at[1] + d[1] * run + side[1] * across, r.z + height)

        def under(i):
            return max(0.0, i * s.riser - 0.22)
        half, n3, back = s.width / 2, (*d, 0.0), (-d[0], -d[1], 0.0)

        def put(points, n, mesh=self.stairs):
            face(self.mesh, points, look, n, self.shade)
            solid(mesh, points, look, n, r.index)
        for i in range(s.steps):
            x0, x1, z0, z1 = i * TREAD, (i + 1) * TREAD, i * s.riser, (i + 1) * s.riser
            put([at(x0, -half, z0), at(x0, half, z0), at(x0, half, z1), at(x0, -half, z1)], back)
            put([at(x0, -half, z1), at(x1, -half, z1), at(x1, half, z1), at(x0, half, z1)], (0, 0, 1))
            slope = geo.unit(geo.normal([at(x0, half, under(i)), at(x1, half, under(i + 1)), at(x1, -half, under(i + 1))]))
            put([at(x0, half, under(i)), at(x1, half, under(i + 1)), at(x1, -half, under(i + 1)), at(x0, -half, under(i))],
                geo.scale(slope, -1 if slope[2] > 0 else 1))
            for across, way in ((half, 1), (-half, -1)):
                put([at(x0, across, under(i)), at(x1, across, under(i + 1)), at(x1, across, z1), at(x0, across, z1)],
                    (side[0] * way, side[1] * way, 0.0))
        end, top = s.steps * TREAD, s.steps * s.riser
        put([at(end, -half, under(s.steps)), at(end, half, under(s.steps)), at(end, half, top), at(end, -half, top)], n3)
        # feet and wheels follow a plane over the edges of the steps, from the floor below to the floor above
        a, b = at(-TREAD, -half, 0), at(end, -half, top + s.riser)
        c, e = at(end, half, top + s.riser), at(-TREAD, half, 0)
        solid(self.ramp, [a, b, c, e], look, geo.unit(geo.normal([a, b, c])), r.index, ("STAIRS",))
        if s.rail:
            slope = math.atan2(s.riser, TREAD)
            q = geo.mul(geo.from_euler(0, 0, math.degrees(math.atan2(d[1], d[0]))), geo.from_euler(0, -math.degrees(slope), 0))
            long = math.hypot(end, top)
            for across in (half - 0.04, -half + 0.04):
                if self._beside_wall(at(end / 2, across, 0)):
                    continue
                for k in range(0, s.steps, 3):
                    foot = at((k + 0.5) * TREAD, across, (k + 1) * s.riser)
                    block(self.mesh, (-0.016, -0.016, 0), (0.016, 0.016, RAIL - s.riser * 0.5), s.rail, self.shade, at=foot, skip="-z+z")
                block(self.mesh, (0, -0.025, -0.02), (long, 0.025, 0.025), s.rail, self.shade, q, at(0, across, RAIL + s.riser * 0.5))
                pts = [at(0, across, s.riser), at(end, across, top), at(end, across, top + RAIL), at(0, across, s.riser + RAIL)]
                for way in (1, -1):
                    solid(self.hit, pts, s.rail, (side[0] * way, side[1] * way, 0.0), r.index)

    def _guard(self, s):
        """A rail on the upper floor around the hole, open where the stair arrives and left out along walls."""
        for i, (a, b) in enumerate(edges(s.hole)):
            d, wide = direction(a, b), math.dist(a, b)
            mid = ((a[0] + b[0]) / 2 + d[1] * 0.05, (a[1] + b[1]) / 2 - d[0] * 0.05)
            if i == s.exit or self._beside_wall((*mid, 0)):
                continue
            q, foot = geo.from_euler(0, 0, math.degrees(math.atan2(d[1], d[0]))), (a[0] + d[1] * 0.05, a[1] - d[0] * 0.05, s.high.z)
            n = max(1, round(wide / 0.9))
            for k in range(n + 1):
                x = min(max(wide * k / n, 0.02), wide - 0.02)
                block(self.mesh, (x - 0.018, -0.018, 0), (x + 0.018, 0.018, RAIL), s.rail, self.shade, q, foot, "-z+z")
            for z in (0.18, 0.55):
                block(self.mesh, (0, -0.01, z), (wide, 0.01, z + 0.02), s.rail, self.shade, q, foot)
            block(self.mesh, (-0.02, -0.025, RAIL), (wide + 0.02, 0.025, RAIL + 0.045), s.rail, self.shade, q, foot)
            block(Mesh(), (0, -0.02, 0), (wide, 0.02, RAIL + 0.045), s.rail, flat, q, foot, collision=self.hit, room=self.room.index)

    def _beside_wall(self, p) -> bool:
        for a, b in edges(self.outline):
            d = direction(a, b)
            along = d[0] * (p[0] - a[0]) + d[1] * (p[1] - a[1])
            if 0 <= along <= math.dist(a, b) and abs(d[0] * (p[1] - a[1]) - d[1] * (p[0] - a[0])) < 0.16:
                return True
        return False


def direction_length(a, d, p) -> float:
    return d[0] * (p[0] - a[0]) + d[1] * (p[1] - a[1])


# ---- openings, used from both sides of a wall -------------------------------------------------------------------------------

def reveal(target, o, inward, depth: float, look, floor, room: int, shade):
    """The four faces between a side of the wall and its middle."""
    (x, y), d, half = o.at, o.direction, o.width / 2
    ax, ay, bx, by = x - d[0] * half, y - d[1] * half, x + d[0] * half, y + d[1] * half
    ix, iy = inward[0] * depth, inward[1] * depth
    faces = [([(ax, ay, o.bottom), (bx, by, o.bottom), (bx + ix, by + iy, o.bottom), (ax + ix, ay + iy, o.bottom)], (0.0, 0.0, 1.0), floor),
             ([(ax, ay, o.top), (bx, by, o.top), (bx + ix, by + iy, o.top), (ax + ix, ay + iy, o.top)], (0.0, 0.0, -1.0), look),
             ([(ax, ay, o.bottom), (ax + ix, ay + iy, o.bottom), (ax + ix, ay + iy, o.top), (ax, ay, o.top)], (d[0], d[1], 0.0), look),
             ([(bx, by, o.bottom), (bx + ix, by + iy, o.bottom), (bx + ix, by + iy, o.top), (bx, by, o.top)], (-d[0], -d[1], 0.0), look)]
    for pts, n, material in faces:
        face(target.mesh, pts, material, n, shade)
        solid(target.hit, pts, material, n, room)


def frame_space(o, inward):
    """Rotation that puts x along the opening, y toward the viewer, and the middle of the opening at the origin."""
    yaw = math.degrees(math.atan2(-inward[0], inward[1]))
    return geo.from_euler(0, 0, yaw), (*o.at, 0.0)


def trim(mesh, o, inward, depth, look, shade, sill: bool):
    """The boards around an opening."""
    q, at = frame_space(o, inward)
    w, y0, y1 = o.width / 2, depth, depth + TRIM_DEPTH
    low = o.bottom - (TRIM if sill else 0)
    for x0, x1 in ((-w - TRIM, -w), (w, w + TRIM)):
        block(mesh, (x0, y0, low), (x1, y1, o.top + TRIM), look, shade, q, at, "-y" if sill else "-y-z")
    block(mesh, (-w, y0, o.top), (w, y1, o.top + TRIM), look, shade, q, at, "-y-x+x")
    if sill:
        block(mesh, (-w, y0, low), (w, y1, o.bottom - 0.03), look, shade, q, at, "-y-x+x+z")
        block(mesh, (-w - TRIM - 0.02, y0, o.bottom - 0.03), (w + TRIM + 0.02, y1 + 0.03, o.bottom), look, shade, q, at, "-y")


def window(mesh, hit, o, plan, look, shade, room: int):
    """Frame, bars and a pane in the middle of the wall."""
    q, at = frame_space(o, (-o.normal[0], -o.normal[1]))
    w, bar, deep = o.width / 2, 0.05, 0.03
    for x0, x1 in ((-w, -w + bar), (w - bar, w)):
        block(mesh, (x0, -deep, o.bottom), (x1, deep, o.top), look, shade, q, at, "-z+z" + ("-x" if x0 < 0 else "+x"))
    for z0, z1, hidden in ((o.bottom, o.bottom + bar, "-z"), (o.top - bar, o.top, "+z")):
        block(mesh, (-w + bar, -deep, z0), (w - bar, deep, z1), look, shade, q, at, "-x+x" + hidden)
    n = max(1, round(o.width / 1.0))
    for k in range(1, n):
        x = -w + o.width * k / n
        block(mesh, (x - 0.02, -deep, o.bottom + bar), (x + 0.02, deep, o.top - bar), look, shade, q, at, "-z+z")
    for y in (0.004, -0.004):
        pts = [geo.add(at, geo.rotate(q, p)) for p in ((-w, y, o.bottom), (w, y, o.bottom), (w, y, o.top), (-w, y, o.top))]
        turned = geo.rotate(q, (0.0, math.copysign(1.0, y), 0.0))
        face(mesh, pts, plan.glass, turned, shade)
        solid(hit, pts, plan.glass, turned, room)


# ---- the outside ------------------------------------------------------------------------------------------------------------

class Outside:
    """The building around the rooms: stacked floors with walls, roof, parapet and the outer half of every opening. From far away the
    openings are closed with panels, because the interior behind them is not loaded there."""

    def __init__(self, plan):
        self.plan, self.mesh, self.far, self.hit = plan, Mesh(), Mesh(), bounds.Mesh()
        self.t = plan.wall / 2
        self.openings = [o for o in plan.openings if o.b is None]

    def build(self) -> Outside:
        plan, looks = self.plan, self.plan.outside
        spans = []
        for r in plan.rooms:
            above = [s.z for s in plan.rooms if s.z >= r.z + r.height - 1e-6 and overlap(s.outline, r.outline)]
            below = any(s.z < r.z and overlap(s.outline, r.outline) for s in plan.rooms)
            spans.append((r, r.z if below else r.z - looks["base"], min([r.z + r.height + plan.slab, *above])))
        levels = sorted({round(z, 4) for _, a, b in spans for z in (a, b)})
        bands = []
        for z0, z1 in zip(levels, levels[1:]):
            loops = [offset(p, self.t) for p in outlines([r.outline for r, a, b in spans if a < z0 + 1e-3 and b > z1 - 1e-3])]
            bands.append((z0, z1, loops))
        for i, (z0, z1, loops) in enumerate(bands):
            above = bands[i + 1][2] if i + 1 < len(bands) else []
            below = bands[i - 1][2] if i else []
            for loop in loops:
                for a, b in edges(loop):
                    self._wall(a, b, z0, z1)
            self._level(loops, above, z1, looks["roof"], (0.0, 0.0, 1.0), looks["parapet"])
            self._level(loops, below, z0 - (0.02 if i else 0), looks["wall"], (0.0, 0.0, -1.0), 0.0)
        for o in self.openings:
            reveal(self, o, o.normal, self.t, looks["trim"], looks["trim"], 0, outdoors)
            trim(self.mesh, o, o.normal, self.t, looks["trim"], outdoors, sill=o.kind == "window")
            self._panel(o)
        return self

    def _wall(self, a, b, z0, z1):
        d, wide, look = direction(a, b), math.dist(a, b), self.plan.outside["wall"]

        def place(p):
            return (a[0] + d[0] * p[0], a[1] + d[1] * p[0], p[1])
        holes = []
        for o in self.openings:
            if o.on(a, b, self.plan.wall) and o.top > z0 and o.bottom < z1:
                u = direction_length(a, d, o.at)
                holes.append(rectangle(u - o.width / 2, max(o.bottom, z0), u + o.width / 2, min(o.top, z1)))
        n = (d[1], -d[0], 0.0)
        for p in cells(rectangle(0, z0, wide, z1), holes):
            self._put([place(q) for q in p], look, n)

    def _put(self, pts, look, n):
        face(self.mesh, pts, look, n, outdoors)
        face(self.far, pts, look, n, outdoors)
        solid(self.hit, pts, look, n)

    def _level(self, loops, other, z, look, n, parapet: float):
        """The horizontal faces between two bands: what this one covers and the other does not, with a low wall along open roof edges."""
        looks = self.plan.outside
        for outer in [p for p in loops if area(p) > 0]:
            holes = [p for p in loops if area(p) < 0 and inside(outer, p[0])]
            taken = holes + [q for q in other if area(q) > 0 and overlap(outer, q)]
            rings = [offset(p, -self.t * 2) for p in (outer, *holes)] if parapet else []
            pieces = cells(outer, taken, [(a, direction(a, b)) for p in rings for a, b in edges(p)])
            low = [p for p in pieces if not rings or inside(rings[0], centre(p)) and not any(inside(h, centre(p)) for h in rings[1:])]
            for p in low:
                self._put([(*q, z) for q in p], look, n)
            wall = [p for p in pieces if p not in low]
            for p in wall:
                self._put([(*q, z + parapet) for q in p], looks["trim"], n)
            for a, b in border(wall):
                d = direction(a, b)
                mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                facade = any(abs(e[0] * (mid[1] - p[1]) - e[1] * (mid[0] - p[0])) < 1e-3 for loop in (outer, *holes)
                             for p, q in edges(loop) for e in [direction(p, q)])
                self._put([(*a, z), (*b, z), (*b, z + parapet), (*a, z + parapet)], looks["wall"] if facade else looks["trim"], (d[1], -d[0], 0.0))

    def _panel(self, o):
        d, half, n = o.direction, o.width / 2, (*o.normal, 0.0)
        a, b = (o.at[0] - d[0] * half, o.at[1] - d[1] * half), (o.at[0] + d[0] * half, o.at[1] + d[1] * half)
        reveal(_Far(self.far), o, o.normal, self.t, self.plan.outside["trim"], self.plan.outside["trim"], 0, outdoors)
        face(self.far, [(*a, o.bottom), (*b, o.bottom), (*b, o.top), (*a, o.top)], self.plan.outside["panel"], n, outdoors)


class _Far:
    def __init__(self, mesh):
        self.mesh, self.hit = mesh, bounds.Mesh()


def overlap(a, b) -> bool:
    """Do two outlines share an area, not just an edge?"""
    alo, ahi = geo.bounds(a)
    blo, bhi = geo.bounds(b)
    if min(ahi[0], bhi[0]) - max(alo[0], blo[0]) < 1e-3 or min(ahi[1], bhi[1]) - max(alo[1], blo[1]) < 1e-3:
        return False
    a, b = (p if area(p) > 0 else p[::-1] for p in (a, b))
    return any(inside(b, centre(p)) and abs(area(p)) > 1e-3 for p in cells(a, [], [(q, direction(q, r)) for q, r in edges(b)]))


# ---- a door leaf -------------------------------------------------------------------------------------------------------------

def door(name: str, width: float, height: float, look, metal) -> Drawable:
    """A leaf with its origin at the foot of the hinge side, reaching along +x, as the game's swing doors are built."""
    out = Drawable(name)
    mesh, t = out.mesh(), 0.022
    shade = flat
    block(mesh, (0.0, -t, 0.0), (width, t, height), look, shade)
    # two raised panels per side, and a lever handle on a plate
    m, split_ = 0.12, height * 0.42
    for z0, z1 in ((m, split_ - m / 2), (split_ + m / 2, height - m)):
        for y0, y1, hidden in ((t, t + 0.008, "-y"), (-t - 0.008, -t, "+y")):
            block(mesh, (m, y0, z0), (width - m, y1, z1), look, shade, skip=hidden)
    x = width - 0.065
    for side in (1, -1):
        y = side * t
        hidden = "-y" if side > 0 else "+y"
        block(mesh, (x - 0.02, y, 0.95), (x + 0.02, y + side * 0.006, 1.13), metal, shade, skip=hidden)
        block(mesh, (x - 0.008, y + side * 0.006, 1.04), (x + 0.008, y + side * 0.05, 1.056), metal, shade, skip=hidden)
        block(mesh, (x - 0.12, y + side * 0.038, 1.036), (x + 0.012, y + side * 0.054, 1.06), metal, shade)
    out.collision = [bounds.Box((0.0, -t, 0.0), (width, t, height), bounds.Surface(look.collision))]
    return out
