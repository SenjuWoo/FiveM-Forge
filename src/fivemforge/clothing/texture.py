"""New looks for existing clothing: logos projected onto the garment, and its UV map as a picture to paint on.

stamp(img, model, logo, "back", 0.28)   # like a transfer print: 28 cm wide, centred on the back
template(model, 1024)                   # Image: wireframe over coloured body parts
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from ..util import ForgeError
from . import images, names, rsc, skeleton

# side -> (direction the print is looked at from, which way is right on the print, which way is up)
SIDES = {
    "front": ((0, -1, 0), (1, 0, 0), (0, 0, 1)),
    "back": ((0, 1, 0), (-1, 0, 0), (0, 0, 1)),
    "left": ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    "right": ((-1, 0, 0), (0, -1, 0), (0, 0, 1)),
    "top": ((0, 0, 1), (1, 0, 0), (0, 1, 0)),
    # the upper arm hangs 57 degrees down, so its outside looks up and sideways
    "left-arm": ((0.839, 0, 0.545), (0, 1, 0), (-0.545, 0, 0.839)),
    "right-arm": ((-0.839, 0, 0.545), (0, -1, 0), (0.545, 0, 0.839)),
}
# place -> (side, centre); left and right are the ped's own
PLACES = {
    "chest": ("front", (0, 0, 0.33)),
    "left-chest": ("front", (0.085, 0, 0.37)),
    "right-chest": ("front", (-0.085, 0, 0.37)),
    "belly": ("front", (0, 0, 0.15)),
    "back": ("back", (0, 0, 0.32)),
    "upper-back": ("back", (0, 0, 0.42)),
    "left-sleeve": ("left-arm", (0.27, 0.05, 0.35)),
    "right-sleeve": ("right-arm", (-0.27, 0.05, 0.35)),
    "left-leg": ("front", (0.11, 0, -0.30)),
    "right-leg": ("front", (-0.11, 0, -0.30)),
    "seat": ("back", (0, 0, -0.08)),
    "cap": ("front", (0, 0, 0.775)),
}
ZONES = [(70, 110, 190), (190, 170, 90), (90, 160, 90), (170, 90, 90), (90, 170, 170), (170, 100, 170)]
ZONE_NAMES = ["body", "head and neck", "left arm", "right arm", "left leg", "right leg"]


@dataclass
class Surface:
    points: list  # in ped space
    normals: list
    uvs: list
    triangles: list  # tuples
    zones: list  # body zone per vertex


def surface(model: Path) -> Surface:
    d = rsc.drawables(model)[0]
    geos = d.lods.get("high") or next(iter(d.lods.values()), [])
    n = names.parse(Path(model).stem)
    slot = n.slot if n else ""
    s = Surface([], [], [], [], [])
    for g in geos:
        m, base = g.vertices(), len(s.points)
        points, normals = m.columns["Position"], m.columns["Normal"]
        zones = [skeleton.HEAD if not g.skinned else skeleton.TORSO] * len(points)
        if g.skinned:
            zones = [
                skeleton.zone(b) if (b := g.bones[bs[ws.index(max(ws))]] if bs[ws.index(max(ws))] < len(g.bones) else 0) < 128 else 0
                for ws, bs in zip(m.columns["BlendWeights"], m.columns["BlendIndices"])
            ]
        elif slot in skeleton.PROP_BONE or not slot:
            _, _, _, at, q = skeleton.prop_bone(slot or "p_head")
            points, normals = skeleton.from_prop(slot or "p_head", points), [skeleton.rotate(q, v) for v in normals]
        s.points += points
        s.normals += normals
        s.uvs += m.columns["TexCoord0"]
        s.zones += zones
        s.triangles += [tuple(i + base for i in m.indices[t : t + 3]) for t in range(0, len(m.indices), 3)]
    return s


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def spot(text: str) -> tuple[str, tuple]:
    """'back' or 'front,0.05,0.30' (side, sideways or depth in metres, height)"""
    word, *rest = text.lower().replace(" ", "").split(",")
    if not rest and word in PLACES:
        return PLACES[word]
    try:
        across, up = map(float, rest)
        if word not in ("front", "back", "left", "right"):
            raise ValueError
    except ValueError:
        raise ForgeError(
            f"no place {text!r} for a logo", f"places: {', '.join(PLACES)}; or side,across,height in metres, for example front,0.05,0.30"
        ) from None
    return word, (across, 0, up) if word in ("front", "back") else (0, across, up)


def stamp(img: images.Image, s: Surface, logo: images.Image, where: str, width: float) -> dict:
    """Paint `logo` into `img` where the garment shows it from outside. Returns what happened, for the caller to report."""
    side, centre = spot(where)
    look, right, up = SIDES[side]
    height = width * logo.height / logo.width

    def flat(p) -> tuple[float, float, float]:
        d = tuple(a - b for a, b in zip(p, centre))
        return _dot(d, right) / width + 0.5, 0.5 - _dot(d, up) / height, _dot(p, look)

    seen = []
    for t in s.triangles:
        if sum(_dot(s.normals[i], look) for i in t) / 3 < 0.2:
            continue
        spots = [flat(s.points[i]) for i in t]
        if min(p[0] for p in spots) > 1 or max(p[0] for p in spots) < 0 or min(p[1] for p in spots) > 1 or max(p[1] for p in spots) < 0:
            continue
        seen.append((t, spots))
    if not seen:
        raise ForgeError(
            f"nothing of this garment faces {side} at {where}",
            "look at it with fivemforge clothing view and give the place as side,across,height, for example front,0,0.30",
        )
    # what lies more than 4 cm behind the outermost cloth is lining or another layer
    front = [-1e9] * 1024
    for _, spots in seen:
        for u, v, depth in _samples(spots):
            if 0 <= u < 1 and 0 <= v < 1:
                cell = int(v * 32) * 32 + int(u * 32)
                front[cell] = max(front[cell], depth)
    painted: set = set()
    shown = 0
    for t, spots in seen:
        u, v, depth = (sum(p[k] for p in spots) / 3 for k in range(3))
        if depth < front[min(31, max(0, int(v * 32))) * 32 + min(31, max(0, int(u * 32)))] - 0.04:
            continue
        for x, y, (a, b, c) in _texels([s.uvs[i] for i in t], img.width, img.height):
            lu, lv = (a * spots[0][k] + b * spots[1][k] + c * spots[2][k] for k in (0, 1))
            if not (0 <= lu < 1 and 0 <= lv < 1) or (x, y) in painted:
                continue
            r, g, bl, alpha = _sample(logo, lu, lv)
            painted.add((x, y))
            if alpha:
                shown += 1
                img.blend(x, y, (r, g, bl), alpha / 255)
    twice = _elsewhere(s, {id(t) for t, _ in seen}, painted, img.width, img.height)
    covered = sum(1 for d in front if d > -1e8) / len(front)
    return {"texels": shown, "covered": round(covered, 2), "repeated": twice}


def _samples(spots: list) -> list:
    """Points spread over a triangle, enough to fill a 32 x 32 grid."""
    n = max(1, min(32, math.ceil(max(math.dist(a[:2], b[:2]) for a, b in ((spots[0], spots[1]), (spots[1], spots[2]), (spots[2], spots[0]))) * 40)))
    return [tuple((i * a + j * b + (n - i - j) * c) / n for a, b, c in zip(*spots)) for i in range(n + 1) for j in range(n + 1 - i)]


def _texels(uv: list, width: int, height: int):
    """Texels under a triangle (a rim of one included) with their barycentric weights; coordinates wrap around."""
    p = [(u * width - 0.5, v * height - 0.5) for u, v in uv]
    area = (p[1][0] - p[0][0]) * (p[2][1] - p[0][1]) - (p[2][0] - p[0][0]) * (p[1][1] - p[0][1])
    if abs(area) < 1e-9:
        return
    longest = max(math.dist(a, b) for a, b in ((p[0], p[1]), (p[1], p[2]), (p[2], p[0])))
    rim = min(0.5, longest / abs(area))  # one texel, measured in barycentric units
    for y in range(math.floor(min(q[1] for q in p)) - 1, math.ceil(max(q[1] for q in p)) + 2):
        for x in range(math.floor(min(q[0] for q in p)) - 1, math.ceil(max(q[0] for q in p)) + 2):
            a = ((p[1][0] - x) * (p[2][1] - y) - (p[2][0] - x) * (p[1][1] - y)) / area
            b = ((p[2][0] - x) * (p[0][1] - y) - (p[0][0] - x) * (p[2][1] - y)) / area
            c = 1 - a - b
            if a >= -rim and b >= -rim and c >= -rim:
                yield x % width, y % height, (a, b, c)


def _sample(img: images.Image, u: float, v: float) -> tuple:
    """Bilinear, so that edges stay smooth."""
    x, y = u * img.width - 0.5, v * img.height - 0.5
    x0, y0 = math.floor(x), math.floor(y)
    out = [0.0] * 4
    for dx in (0, 1):
        for dy in (0, 1):
            w = abs(1 - dx - (x - x0)) * abs(1 - dy - (y - y0))
            i = (max(0, min(img.height - 1, y0 + dy)) * img.width + max(0, min(img.width - 1, x0 + dx))) * 4
            alpha = img.data[i + 3] * w
            out[3] += alpha
            for k in range(3):
                out[k] += img.data[i + k] * alpha
    return (*(round(c / out[3]) for c in out[:3]), round(out[3])) if out[3] > 0.5 else (0, 0, 0, 0)


def _elsewhere(s: Surface, own: set, painted: set, width: int, height: int) -> float:
    """Share of the painted texels that another part of the garment uses as well (mirrored or stacked UVs)."""
    hit = set()
    for t in s.triangles:
        if id(t) in own:
            continue
        uv = [s.uvs[i] for i in t]
        for a, b, c in ((1, 1, 1), (4, 1, 1), (1, 4, 1), (1, 1, 4)):
            n = a + b + c
            x, y = (
                int((uv[0][0] * a + uv[1][0] * b + uv[2][0] * c) / n * width) % width,
                int((uv[0][1] * a + uv[1][1] * b + uv[2][1] * c) / n * height) % height,
            )
            if (x, y) in painted:
                hit |= {(x // 16, y // 16)}
    cells = {(x // 16, y // 16) for x, y in painted}
    return round(len(hit) / len(cells), 2) if cells else 0.0


def template(s: Surface, size: int = 1024) -> tuple[images.Image, list[str]]:
    """The UV map to paint on: a colour per body part, darker where the surface looks to the back, with the wireframe on top."""
    img = images.blank(size, size, (24, 24, 28, 255))
    used = set()
    for t in s.triangles:
        zone = s.zones[t[0]]
        used.add(zone)
        back = sum(s.normals[i][1] for i in t) > 0
        colour = tuple(v * (0.55 if back else 1.0) for v in ZONES[zone])
        for x, y, _ in _texels([s.uvs[i] for i in t], size, size):
            i = (y * size + x) * 4
            img.data[i : i + 3] = bytes(int(v) for v in colour)
    lines = {tuple(sorted((t[a], t[b]))) for t in s.triangles for a, b in ((0, 1), (1, 2), (2, 0))}
    for a, b in lines:
        (u0, v0), (u1, v1) = s.uvs[a], s.uvs[b]
        steps = max(1, math.ceil(max(abs(u1 - u0), abs(v1 - v0)) * size))
        for k in range(steps + 1):
            x, y = int((u0 + (u1 - u0) * k / steps) * size) % size, int((v0 + (v1 - v0) * k / steps) * size) % size
            img.blend(x, y, (245, 245, 245), 0.55)
    return img, [ZONE_NAMES[z] for z in sorted(used)]
