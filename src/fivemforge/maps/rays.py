"""What a straight line meets first among many triangles.

    tree = Tree([((a, b, c), "wall"), ...])
    hit = tree.first(eye, (0, 1, 0), 50.0)       # Hit(distance, normal, "wall") or None; behind: hit.normal . direction > 0

A tree of boxes, built once, so that a few thousand looks into a building of the game take a second and not an hour.
"""
from __future__ import annotations

import math
from typing import NamedTuple

from . import geo

LEAF = 6  # triangles in the smallest box


class Hit(NamedTuple):
    distance: float
    normal: tuple
    what: object


class Tree:
    def __init__(self, triangles):
        rows = []
        for t, what in triangles:
            n = geo.normal(t)
            size = geo.length(n)
            if size > 1e-10:
                rows.append((t[0], geo.sub(t[1], t[0]), geo.sub(t[2], t[0]), geo.scale(n, 1 / size), what, geo.bounds(t)))
        self.count = len(rows)
        self.root = self._build(rows) if rows else None

    def _build(self, rows: list):
        lo = tuple(min(r[5][0][k] for r in rows) for k in range(3))
        hi = tuple(max(r[5][1][k] for r in rows) for k in range(3))
        if len(rows) <= LEAF:
            return lo, hi, rows, None, None
        axis = max(range(3), key=lambda k: hi[k] - lo[k])
        rows.sort(key=lambda r: r[5][0][axis] + r[5][1][axis])
        half = len(rows) // 2
        return lo, hi, None, self._build(rows[:half]), self._build(rows[half:])

    def all(self, start, way, most: float = 1e9) -> list[Hit]:
        """Everything on the line, the nearest first. `way` has the length 1."""
        out: list[Hit] = []
        if self.root is None:
            return out
        inverse = tuple(1 / c if abs(c) > 1e-12 else math.copysign(1e12, c or 1.0) for c in way)
        todo = [self.root]
        while todo:
            lo, hi, rows, left, right = todo.pop()
            near, far = 0.0, most
            for k in range(3):
                a, b = (lo[k] - start[k]) * inverse[k], (hi[k] - start[k]) * inverse[k]
                if a > b:
                    a, b = b, a
                near, far = a if a > near else near, b if b < far else far
            if near > far + 1e-9:
                continue
            if rows is None:
                todo += (left, right)
                continue
            for a, e1, e2, n, what, _ in rows:
                p = geo.cross(way, e2)
                d = geo.dot(e1, p)
                if -1e-12 < d < 1e-12:
                    continue
                s = geo.sub(start, a)
                u = geo.dot(s, p) / d
                if u < -1e-9 or u > 1 + 1e-9:
                    continue
                q = geo.cross(s, e1)
                v = geo.dot(way, q) / d
                if v < -1e-9 or u + v > 1 + 1e-9:
                    continue
                t = geo.dot(e2, q) / d
                if 1e-6 < t <= most:
                    out.append(Hit(t, n, what))
        out.sort(key=lambda h: h.distance)
        return out

    def first(self, start, way, most: float = 1e9) -> Hit | None:
        found = self.all(start, way, most)
        return found[0] if found else None

    def between(self, a, b) -> Hit | None:
        """What stands between two points."""
        d = geo.sub(b, a)
        long = geo.length(d)
        return self.first(a, geo.scale(d, 1 / long), long - 1e-4) if long > 1e-3 else None
