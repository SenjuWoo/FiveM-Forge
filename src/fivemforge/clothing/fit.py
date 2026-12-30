"""Where a garment belongs: is it already on the body, how large should it be, are its arms in the pose of the game?

    k, at, said = place(points, "jbib", None, 1.0, (0, 0, 0), True)     # new point = old point * k + at
    body_map("m")                                                        # the second UV map of the real body, for skin and arms
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from functools import lru_cache

from ..util import ForgeError
from . import body, names, skeleton

# slot -> (axis that says how large it is, its size in metres, "top" or "bottom", its height, middle of the depth); medians of the game's own items
FIT = {
    "body": (2, 1.819, "bottom", -1.003, 0.0),
    "jbib": (1, 0.341, "top", 0.610, 0.010),
    "accs": (1, 0.264, "top", 0.573, -0.020),
    "task": (1, 0.335, "top", 0.559, -0.021),
    "uppr": (0, 1.186, "bottom", -0.177, 0.004),  # from fingertip to fingertip: gloves and sleeves of any kind have that in common
    "decl": (1, 0.300, "top", 0.505, 0.020),
    "teef": (1, 0.221, "top", 0.567, -0.010),
    "lowr": (1, 0.283, "top", 0.088, 0.006),
    "feet": (1, 0.320, "bottom", -1.003, -0.043),
    "hand": (2, 0.518, "top", 0.584, 0.035),
    "berd": (0, 0.200, "top", 0.827, -0.026),
    "hair": (0, 0.208, "top", 0.847, -0.002),
    "head": (0, 0.181, "top", 0.816, -0.022),
    "p_head": (0, 0.215, "top", 0.844, -0.017),
    "p_eyes": (0, 0.159, "top", 0.719, -0.046),
    "p_lwrist": (0, 0.079, "top", 0.060, 0.046),
    "p_rwrist": (0, 0.079, "top", 0.060, 0.046),
}
ASIDE = {"p_lwrist": 0.491, "p_rwrist": -0.491}
SLEEVES = {"jbib", "accs", "uppr"}
SHOULDER, DROP = (0.200, 0.049, 0.459), 57.0  # the arms of the bind pose hang 57 degrees below a T-pose
# the skull seen from above, {height: metres from its middle every 30 degrees, beginning at its left ear}: what a hat has to go around
SKULL = {
    0.735: (0.079, 0.090, 0.104, 0.108, 0.104, 0.090, 0.079, 0.082, 0.093, 0.094, 0.093, 0.082),
    0.760: (0.074, 0.086, 0.099, 0.100, 0.099, 0.086, 0.074, 0.073, 0.079, 0.081, 0.079, 0.073),
    0.780: (0.069, 0.076, 0.086, 0.086, 0.086, 0.076, 0.069, 0.062, 0.073, 0.076, 0.073, 0.062),
}
MIDDLE = (0.0, -0.02)  # where these are measured from
BRIM, BAND = 0.712, -0.013  # a tall hat sits with its brim over the brows; its middle is a little behind that of the ears
FINGERTIP = 0.948  # from the middle of the body, with the arms stretched out sideways
CLOSE = 0.03  # metres: a garment whose middle vertex lies nearer than this to the skin is where it belongs


def turns(text: str) -> list[tuple]:
    """'180' or 'x90,z180' -> rotations"""
    out = []
    for part in str(text).replace(" ", "").lower().split(",") if text else []:
        m = re.fullmatch(r"([xyz]?)(-?\d+(?:\.\d+)?)", part)
        if not m:
            raise ForgeError(f"--turn {text}: {part!r} is no rotation", "degrees about the vertical axis, or with an axis: 180 or x90,z180")
        out.append(skeleton.turn({"x": (1, 0, 0), "y": (0, 1, 0)}.get(m[1], (0, 0, 1)), float(m[2])))
    return out


def on_the_body(points: list, ped: str) -> bool | None:
    """Do the vertices lie on the skin? None without an installed game."""
    skin = [p for ms in body.parts(ped).values() for ps, _, _ in ms for p in ps]
    if not skin:
        return None
    cells = defaultdict(list)
    for p in skin:
        cells[tuple(math.floor(v / CLOSE) for v in p)].append(p)
    some = points[:: max(1, len(points) // 400)]
    near = 0
    for p in some:
        i, j, k = (math.floor(v / CLOSE) for v in p)
        near += any(math.dist(p, q) < CLOSE for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1) for q in cells.get((i + a, j + b, k + c), ()))
    return near * 2 > len(some)


def place(points: list, slot: str, like: list | None, scale: float, move: tuple, fit: bool, arms: float | None = None, ped: str = "m",
          triangles: list | None = None) -> tuple[float, tuple, str]:
    """Scale and offset that put the garment on the body, and how they were found. `like`: points of a finished item of the same kind;
    `arms`: height of the sleeves of a T-pose, a better mark than the collar."""
    lo, hi = skeleton.bounds(points)
    said, k, at = "as modelled", 1.0, [0.0, 0.0, 0.0]
    if fit and slot in FIT:
        axis, size, edge, height, depth = FIT[slot]
        if like:
            a, b = skeleton.bounds(like)
            size, height, depth = b[axis] - a[axis], b[2] if edge == "top" else a[2], (a[1] + b[1]) / 2
        have = hi[axis] - lo[axis]
        if have <= 0:
            raise ForgeError("the mesh is flat", "clothing needs a mesh with depth")
        end = hi[2] if edge == "top" else lo[2]
        if arms is not None:
            end, height = arms, SHOULDER[2]
            size = 2 * FINGERTIP if slot == "uppr" else size
        aside = ASIDE.get(slot, 0.0)
        near = abs((lo[0] + hi[0]) / 2 - aside) < 0.05 and abs((lo[1] + hi[1]) / 2 - depth) < 0.08
        fits = 0.7 < have / size < 1.4 and abs(end - height) < 0.10 and near
        if not like and not fits and arms is None and not names.is_prop(slot) and slot not in ("body", "hair"):
            fits = bool(on_the_body(points, ped))
        soles = 0.7 < have / size < 1.4 and abs(end - 1 - height) < 0.10  # modelled with the soles at 0
        if slot == "p_head" and not like:
            return _then(*_hat(points, triangles or [], fits), slot, scale, move)
        if fits and not like:
            said = "already in place"
        elif soles and not like:
            at[2], said = -1.0, "moved down 1 m: it was modelled with the soles at 0"
        else:
            k = size / have
            at = [aside - (lo[0] + hi[0]) / 2 * k, depth - (lo[1] + hi[1]) / 2 * k, height - end * k]
            mark = "sleeves" if arms is not None else edge
            said = (
                f"scaled by {k:.3g} and moved so that its {('width', 'depth', 'height')[axis]} and its {mark} match "
                f"{'the reference' if like else 'a typical item of the game'}"
            )
    return _then(k, at, said, slot, scale, move)


def _then(k: float, at, said: str, slot: str, scale: float, move: tuple) -> tuple[float, tuple, str]:
    """What the person asked for on top of the fit."""
    k *= scale
    if scale != 1:
        pivot = [ASIDE.get(slot, 0.0), FIT.get(slot, (0, 0, 0, 0, 0.0))[4], FIT[slot][3] if slot in FIT else 0.0]
        at = [p + (a - p) * scale for a, p in zip(at, pivot)]
        said += f", then scaled by {scale:g}"
    if any(move):
        said += f", then moved by {', '.join(f'{v:g}' for v in move)} m"
    return k, tuple(a + m for a, m in zip(at, move)), said


def _hat(points: list, triangles: list, fits: bool) -> tuple[float, list, str]:
    """A brim says nothing about the size of a hat. Its crown is laid over the skull, then its inside is measured all around at three heights,
    and the hat made as wide as the head needs."""
    lo, hi = skeleton.bounds(points)
    top = FIT["p_head"][3]
    if fits:
        k, middle, said = 1.0, None, "already in place"
    else:
        a, b = skeleton.bounds([p for p in points if p[2] > lo[2] + 0.55 * (hi[2] - lo[2])])
        k, middle, said = 0.185 / max(b[0] - a[0], 1e-6), ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), "scaled by {:.3g} by its crown and laid on the skull"

    def at() -> list:
        if middle is None:
            return [0.0, BAND * (1 - k), top * (1 - k)]
        tall = (hi[2] - lo[2]) * k
        return [-middle[0] * k, BAND - middle[1] * k, BRIM - lo[2] * k if tall > top - BRIM else top - hi[2] * k]

    for _ in range(8):
        here = at()
        inside = _inside([tuple(v * k + a for v, a in zip(p, here)) for p in points], triangles)
        if len(inside) < 6:  # open or very small: a tiara, a headband, horns
            break
        tight = max((SKULL[z][i] + 0.003) / r for (z, i), r in inside.items())
        if 0.97 < tight <= 1.0 or fits and tight <= 1.0:
            break
        k *= tight + 0.002
        said = "scaled by {:.3g} so that it goes around the skull"
    return k, at(), said.format(k)


def _inside(points: list, triangles: list) -> dict[tuple, float]:
    """{(height, direction in steps of 30 degrees): metres from the middle of the skull to the inside of the hat}"""
    out: dict[tuple, float] = {}
    rays = [(math.cos(math.radians(30 * i)), math.sin(math.radians(30 * i))) for i in range(12)]
    for z in SKULL:
        for t in range(0, len(triangles), 3):
            three = [points[i] for i in triangles[t : t + 3]]
            cut = []
            for a, b in ((0, 1), (1, 2), (2, 0)):
                p, q = three[a], three[b]
                if (p[2] - z) * (q[2] - z) < 0:
                    s = (z - p[2]) / (q[2] - p[2])
                    cut.append((p[0] + (q[0] - p[0]) * s - MIDDLE[0], p[1] + (q[1] - p[1]) * s - MIDDLE[1]))
            if len(cut) != 2:
                continue
            (x1, y1), (x2, y2) = cut
            for i, (c, s) in enumerate(rays):
                d1, d2 = x1 * s - y1 * c, x2 * s - y2 * c  # on which side of the ray the ends lie
                if d1 * d2 > 0 or d1 == d2:
                    continue
                w = d1 / (d1 - d2)
                r = (x1 + (x2 - x1) * w) * c + (y1 + (y2 - y1) * w) * s
                if r > 0.02:
                    out[z, i] = min(out.get((z, i), 9.0), r)
    return out


def t_pose(points: list) -> float | None:
    """The height of the sleeves when they stand out sideways, else None. Works at any size: compares with the depth of the chest."""
    lo, hi = skeleton.bounds(points)
    middle, half, depth = (lo[0] + hi[0]) / 2, (hi[0] - lo[0]) / 2, hi[1] - lo[1]
    far = sorted(p[2] for p in points if abs(p[0] - middle) > half * 0.75)
    height = far[len(far) // 2]
    return height if half > 0.85 * depth and hi[2] - height < 0.8 * depth else None


def _ramp(v: float, a: float, b: float) -> float:
    t = max(0.0, min(1.0, (v - a) / (b - a)))
    return t * t * (3 - 2 * t)


def lower_arms(points: list, normals: list) -> tuple[list, list]:
    """T-pose to the game's bind pose: everything beyond the shoulder turns about the shoulder joint."""
    out, turned = [], []
    for p, n in zip(points, normals):
        side = 1 if p[0] > 0 else -1
        s = _ramp(abs(p[0]), 0.13, 0.25) * max(_ramp(p[2], 0.33, 0.41), _ramp(abs(p[0]), 0.24, 0.30))  # the flanks below the armpit stay
        q = skeleton.turn((0, 1, 0), side * DROP * s)
        at = (SHOULDER[0] * side, SHOULDER[1], SHOULDER[2])
        out.append(tuple(a + b for a, b in zip(skeleton.rotate(q, tuple(v - a for v, a in zip(p, at))), at)))
        turned.append(skeleton.rotate(q, n))
    return out, turned


# ---- the body map ----------------------------------------------------------------------------------------------------------------


class BodyMap:
    """Where a point lies on the map of the body that tattoos, dirt and blood are drawn with: that of the nearest skin in the same zone."""

    def __init__(self, ped: str):
        self.zones: dict[int, dict] = defaultdict(lambda: defaultdict(list))
        for points, _, spots, _ in body.mapped(ped):
            for p, uv in zip(points, spots):
                if 1.0 <= uv[0] <= 2.0 and uv[1] <= 0:
                    self.zones[int(-uv[1] / 2)][self._cell(p)].append((p, uv))

    @staticmethod
    def _cell(p) -> tuple:
        return tuple(math.floor(v / 0.02) for v in p)

    def at(self, p, zone: int) -> tuple[float, float]:
        cells, (i, j, k), near = self.zones.get(zone, {}), self._cell(p), []
        for a in range(-2, 3):
            for b in range(-2, 3):
                for c in range(-2, 3):
                    near += [(math.dist(p, q), uv) for q, uv in cells.get((i + a, j + b, k + c), ())]
        if not near:
            return skeleton.zone_uv(p, zone)
        near.sort(key=lambda x: x[0])
        base, total, u, v = near[0][1], 0.0, 0.0, 0.0
        for d, uv in near[:3]:
            if abs(uv[0] - base[0]) > 0.5 or d > 3 * near[0][0] + 0.005:
                continue  # the other side of the seam, or much further away
            w = 1 / (d + 0.0005) ** 2
            total, u, v = total + w, u + uv[0] * w, v + uv[1] * w
        return u / total, v / total


@lru_cache(maxsize=2)
def body_map(ped: str) -> BodyMap | None:
    """None without an installed game: then the formula of skeleton.zone_uv has to do."""
    made = BodyMap(ped)
    return made if made.zones else None
