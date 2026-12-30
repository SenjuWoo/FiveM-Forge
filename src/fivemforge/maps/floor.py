"""Free floor of a room: what stands where, which spots are left, and whether people still get from every door to every other."""
from __future__ import annotations

import math

from . import geo, models, shell
from .shell import direction, edges, inside

BODY = 0.27     # half the width of a person
CELL = 0.15


def corners(x: float, y: float, turn: float, w: float, d: float) -> list:
    """Rectangle of a group whose back middle is at x, y and whose x axis points to `turn` degrees."""
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    return [(x + c * u - s * v, y + s * u + c * v) for u, v in ((-w / 2, 0), (w / 2, 0), (w / 2, d), (-w / 2, d))]


def meet(a: list, b: list, slack: float = 1e-3) -> bool:
    """Do two convex shapes share more than an edge?"""
    for poly in (a, b):
        for p, q in edges(poly):
            n = (q[1] - p[1], p[0] - q[0])
            long = math.hypot(*n) or 1
            u, v = ([(n[0] * x + n[1] * y) / long for x, y in shape] for shape in (a, b))
            if max(u) <= min(v) + slack or max(v) <= min(u) + slack:
                return False
    return True


def away(p, a, b) -> float:
    d = direction(a, b)
    t = min(max(shell.direction_length(a, d, p), 0), math.dist(a, b))
    return math.dist(p, (a[0] + d[0] * t, a[1] + d[1] * t))


class Space:
    def __init__(self, plan, room):
        self.plan, self.room = plan, room
        gap = plan.wall / 2 + (shell.SKIRTING_DEPTH if room.skirting else 0) + 0.005
        self.outline = shell.offset(room.outline, -gap)
        self.taken = []                     # (corners, lowest, highest)
        self.doors, self.windows = [], []   # a step inside every doorway; (middle, direction, width) of every window
        self.entry = None                   # number of the door people come in by, one to the street before all others
        for o in plan.openings:
            if room not in (o.a, o.b):
                continue
            way = -1 if o.a is room else 1
            n = (o.normal[0] * way, o.normal[1] * way)
            edge = (o.at[0] + n[0] * gap, o.at[1] + n[1] * gap)
            turn = math.degrees(math.atan2(-n[0], n[1]))
            if o.kind == "window" or o.bottom - room.z > 0.5:
                self.windows.append((edge, turn, o.width))
                self.taken.append((corners(*edge, turn, o.width, 0.25), o.bottom - room.z - 0.02, o.top - room.z))
                continue
            if self.entry is None or o.b is None:
                self.entry = len(self.doors)
            self.doors.append((edge[0] + n[0] * 0.45, edge[1] + n[1] * 0.45))
            self.taken.append((corners(*edge, turn, o.width + 0.25, max(1.15, o.width * 0.6)), 0.0, o.top - room.z))
        for s in plan.stairs:
            for body, mine in ((s.foot, s.low is room), (s.hole, s.high is room)):
                if mine:
                    self.taken.append((shell.offset(body if shell.area(body) > 0 else body[::-1], 0.75), 0.0, room.height))
        for stops in plan.lifts:
            self.taken += [(shell.rectangle(x - 0.6, y - 0.6, x + 0.6, y + 0.6), 0.0, 2.0) for _, r, (x, y) in stops if r is room]
        for b in room.blocks:
            (x0, y0, z0), (x1, y1, z1) = b["lo"], b["hi"]
            self.taken.append(([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0 - room.z, z1 - room.z))
        self.look = self._look()
        self.lo, hi = geo.bounds(self.outline)
        self.nx, self.ny = (max(1, math.ceil((hi[k] - self.lo[k]) / CELL)) for k in (0, 1))
        walls = edges(self.outline)
        self.free = {(i, j) for j in range(self.ny) for i in range(self.nx) for p in [self._cell(i, j)]
                     if inside(self.outline, p) and min(away(p, a, b) for a, b in walls) > BODY - 0.03}
        for b, low, high in self.taken[-len(room.blocks):] if room.blocks else ():
            if low < 1.7 and high > 0.25:
                self.free -= set(self._under(b))
        self.seeds = [min(self.free, key=lambda c: math.dist(self._cell(*c), p)) for p in self.doors if self.free]

    def _cell(self, i: int, j: int) -> tuple:
        return self.lo[0] + (i + 0.5) * CELL, self.lo[1] + (j + 0.5) * CELL

    def _look(self) -> float:
        """Direction of the x axis for things in the middle of the room whose front looks to the door."""
        if self.entry is None:
            return 0.0
        (cx, cy), p = shell.centre(self.outline), self.doors[self.entry]
        return round((math.degrees(math.atan2(p[1] - cy, p[0] - cx)) - 90) / 90) * 90.0

    # ---- taking a place
    def reserve(self, o: dict):
        """An object that is already in the description."""
        at, d = o.get("at"), models.find(o.get("model", ""))
        if not d or not isinstance(at, (list, tuple)) or len(at) < 2:
            return
        lo, hi = geo.world_box(d["lo"], d["hi"], (at[0], at[1], 0.0), geo.from_euler(0, 0, float(o.get("heading") or 0)))
        z = at[2] + d["lo"][2] if len(at) == 3 else 0.0
        self._keep([(lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1])], z, z + hi[2] - lo[2])

    def take(self, shape: list, low: float, high: float, walk: bool) -> bool:
        """Keep this place for something, unless something is there or it closes a way."""
        if high > self.room.height + 0.02:
            return False
        middle = shell.centre(shape)
        for x, y in (*shape, *(((p[0] + q[0]) / 2, (p[1] + q[1]) / 2) for p, q in edges(shape))):
            if not inside(self.outline, (x + (middle[0] - x) * 0.02, y + (middle[1] - y) * 0.02)):
                return False
        if any(low < b - 1e-3 and high > a + 1e-3 and meet(shape, other) for other, a, b in self.taken):
            return False
        if any(inside(shape, p) for p in self.outline) or walk and high > 0.25 and not self._open_with(shape):
            return False
        self._keep(shape, low, high)
        return True

    def _keep(self, shape, low, high):
        self.taken.append((shape, low, high))
        if low < 1.7 and high > 0.25:
            self.free -= set(self._under(shape))

    def _under(self, shape):
        """Cells a person cannot stand in because of this shape."""
        lo, hi = geo.bounds(shape)
        spans = [range(max(0, int((lo[k] - BODY - self.lo[k]) / CELL)), min(n, int((hi[k] + BODY - self.lo[k]) / CELL) + 1))
                 for k, n in ((0, self.nx), (1, self.ny))]
        for j in spans[1]:
            for i in spans[0]:
                p = self._cell(i, j)
                if inside(shape, p) or min(away(p, a, b) for a, b in edges(shape)) < BODY:
                    yield i, j

    def _open_with(self, shape) -> bool:
        """Does every door still reach the others, and is no big part of the floor walled in?"""
        free = self.free - set(self._under(shape))
        if not self.seeds:
            return True
        if any(s not in free for s in self.seeds):
            return False
        seen, stack = {self.seeds[0]}, [self.seeds[0]]
        while stack:
            i, j = stack.pop()
            for n in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                if n in free and n not in seen:
                    seen.add(n)
                    stack.append(n)
        return all(s in seen for s in self.seeds) and len(seen) > len(free) * 0.8

    # ---- spots
    def spots(self, place: str, w: float, d: float, luck) -> list:
        """(x, y, turn) to try, the best first. The back of a thing is at x, y and its front looks into the room."""
        if place in ("middle", "top"):
            (cx, cy), out = shell.centre(self.outline), []
            steps = (0, 0.4, -0.4, 0.8, -0.8, 1.3, -1.3)
            for turn in (self.look, self.look + 90):
                s, c = math.sin(math.radians(turn)), math.cos(math.radians(turn))
                out += [(cx + dx + s * d / 2, cy + dy - c * d / 2, turn) for dx in steps for dy in steps]
            return out
        rows, door = [], self.doors[self.entry] if self.entry is not None else None
        for a, b in edges(self.outline):
            along, long = direction(a, b), math.dist(a, b)
            if long < w - 1e-3:
                continue
            # the outline has the room on its left, and so has the x axis of a group its front
            turn, steps = math.degrees(math.atan2(along[1], along[0])), max(1, math.ceil((long - w) / 0.1))
            for k in range(steps + 1):
                t = w / 2 + (long - w) * k / steps
                p = (a[0] + along[0] * t, a[1] + along[1] * t)
                score = self._score(place, p, t, long, w, along, door, luck)
                if score is not None:
                    rows.append((score, *p, turn))
        return [r[1:] for r in sorted(rows)]

    def _score(self, place, p, t, long, w, along, door, luck):
        middle, end = abs(t - long / 2), min(t, long - t) - w / 2
        gone = math.dist(p, door) if door else 0
        if place == "long":
            return middle - long * 10
        if place == "far":
            return middle - 10 * ((door[1] - p[1]) * along[0] - (door[0] - p[0]) * along[1] if door else 0)
        if place == "entry":
            return gone
        if place == "corner":
            return end * 10 - gone * 0.2 if end < 0.12 else None
        if place == "window":
            near = min((math.dist(p, q) for q, _, _ in self.windows), default=9)
            return near if near < 1.2 else None
        if place == "hang":
            others = [math.dist(p, shell.centre(s)) for s, low, _ in self.taken if low > 0.9]
            return luck.random() * 0.4 + middle * 0.15 - min([*others, 3.0])
        return luck.random() + (0.3 if gone < 2 else 0)

    def rows(self, w: float, d: float, turn: float, gap: float) -> list:
        """Spots in even rows over the floor, the ones in the middle first."""
        sx, sy = (d, w) if round(turn / 90) % 2 else (w, d)
        lo, hi = geo.bounds(self.outline)
        margin = min(gap, 0.9)
        wide, deep = hi[0] - lo[0] - 2 * margin, hi[1] - lo[1] - 2 * margin
        nx, ny = int((wide + gap) / (sx + gap) + 1e-6), int((deep + gap) / (sy + gap) + 1e-6)
        if nx < 1 or ny < 1:
            return []
        s, c = math.sin(math.radians(turn)), math.cos(math.radians(turn))
        mid = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2)
        px = min((wide - sx) / (nx - 1), sx + gap * 1.8) if nx > 1 else 0
        py = min((deep - sy) / (ny - 1), sy + gap * 1.8) if ny > 1 else 0
        spots = [(mid[0] + (i - (nx - 1) / 2) * px, mid[1] + (j - (ny - 1) / 2) * py) for i in range(nx) for j in range(ny)]
        return [(x + s * d / 2, y - c * d / 2, turn) for x, y in sorted(spots, key=lambda p: (round(math.dist(p, mid), 3), p))]

    def open_above(self, p) -> bool:
        """Is there ceiling for a lamp?"""
        return (inside(self.outline, p) and min(away(p, a, b) for a, b in edges(self.outline)) > 0.3
                and not any(inside(shell.offset(s.hole, 0.35), p) for s in self.plan.stairs if s.low is self.room))
