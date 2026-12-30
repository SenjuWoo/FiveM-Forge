"""Pictures of tattoos: on the body of the installed game through its own body map, or on a plain body measured from it."""

from __future__ import annotations

import json
import math
import tempfile
from itertools import pairwise
from pathlib import Path

from .. import blend, pictures
from ..util import ForgeError
from . import body, images, look, skeleton
from .tattoo import METRES, ZONES


# A plain body from the measured map: (v, height above the pelvis, half width, front, back) for torso and head, (v, z, radius) for limbs.

TORSO = [
    (0.15, 0.07, 0.150, 0.113, 0.109),
    (0.2, 0.11, 0.144, 0.111, 0.110),
    (0.3, 0.185, 0.147, 0.119, 0.123),
    (0.4, 0.272, 0.164, 0.116, 0.139),
    (0.5, 0.354, 0.160, 0.113, 0.151),
    (0.6, 0.425, 0.160, 0.090, 0.145),
    (0.7, 0.500, 0.150, 0.055, 0.118),
    (0.8, 0.550, 0.110, 0.020, 0.080),
]
HEAD = [
    (0.2, 0.545, 0.062, 0.030, 0.085),
    (0.35, 0.590, 0.060, 0.060, 0.080),
    (0.45, 0.620, 0.066, 0.095, 0.080),
    (0.55, 0.660, 0.070, 0.105, 0.085),
    (0.65, 0.700, 0.074, 0.105, 0.095),
    (0.75, 0.740, 0.074, 0.100, 0.098),
    (0.85, 0.780, 0.062, 0.080, 0.085),
    (0.95, 0.810, 0.035, 0.045, 0.045),
]
ARM = [
    (0.2, -0.06, 0.036),
    (0.3, -0.005, 0.030),
    (0.35, 0.02, 0.033),
    (0.45, 0.09, 0.040),
    (0.55, 0.16, 0.050),
    (0.65, 0.23, 0.050),
    (0.75, 0.31, 0.056),
    (0.85, 0.38, 0.062),
    (0.95, 0.47, 0.060),
]
LEG = [
    (0.1, -0.93, 0.045),
    (0.25, -0.79, 0.048),
    (0.35, -0.69, 0.062),
    (0.45, -0.58, 0.063),
    (0.55, -0.49, 0.068),
    (0.65, -0.39, 0.080),
    (0.75, -0.30, 0.088),
    (0.85, -0.20, 0.098),
    (0.95, -0.10, 0.108),
]


def _between(table: list, v: float) -> list:
    v = max(table[0][0], min(table[-1][0], v))
    a, b = next((a, b) for a, b in pairwise(table) if v <= b[0])
    t = (v - a[0]) / (b[0] - a[0])
    return [x + (y - x) * t for x, y in zip(a, b)]


def _skin(zone: str, angle: float, v: float, lift: float = 0.0) -> tuple[tuple, float]:
    """Point on the body and the radius there. angle: 0 front, 90 the ped's left, in degrees."""
    s, c = math.sin(math.radians(angle)), math.cos(math.radians(angle))
    if zone in ("ZONE_TORSO", "ZONE_HEAD"):
        _, z, wide, front, back = _between(TORSO if zone == "ZONE_TORSO" else HEAD, v)
        deep = front if c > 0 else back
        return (s * (wide + lift), -c * (deep + lift), z), (wide + (front + back) / 2) / 2
    left = 1 if "LEFT" in zone else -1
    _, z, r = _between(ARM if "ARM" in zone else LEG, v)
    line = skeleton.ARM if "ARM" in zone else skeleton.LEG
    x, y = skeleton._centre(line, z)[:2]
    a, b = line[0], line[-1]
    tilt = (b[0] - a[0]) / (b[2] - a[2])  # the ring lies across the limb, not flat
    out = s * (r + lift) * left  # towards the outside of the limb
    return ((x + out) * left, y - c * (r + lift), z - tilt * out), r


def angle(zone: str, u: float) -> float:
    if zone == "ZONE_TORSO":
        return (u - 0.735) * 360
    if zone == "ZONE_HEAD":
        return (u - 0.5) * 360
    return ((0.75 if "LEFT" in zone else 0.25) - u) * 360


def _body(zone: str) -> dict:
    table = {"ZONE_TORSO": TORSO, "ZONE_HEAD": HEAD}.get(zone, ARM if "ARM" in zone else LEG)
    points, triangles, around = [], [], 28
    rows = [table[0][0] + (table[-1][0] - table[0][0]) * i / 24 for i in range(25)]
    for v in rows:
        points += [_skin(zone, 360 * i / around, v)[0] for i in range(around)]
    for r in range(len(rows) - 1):
        for i in range(around):
            a, b = r * around + i, r * around + (i + 1) % around
            triangles += [a, b, a + around, b, b + around, a + around]
    return {"positions": points, "uvs": [(0, 0)] * len(points), "triangles": triangles, "texture": "", "alpha": False}


def _patch(zone: str, uv: list, scale: list, rotation: float, texture: str) -> dict:
    n, metres, turn = 16, METRES[zone], math.radians(rotation)
    s, c = math.sin(turn), math.cos(turn)
    middle, points, uvs, triangles = angle(zone, uv[0]), [], [], []
    for j in range(n + 1):
        for i in range(n + 1):
            x, y = (i / n * 2 - 1) * abs(scale[0]) * metres, (1 - j / n * 2) * abs(scale[1]) * metres
            x, y = x * c + y * s, y * c - x * s
            v = uv[1] + y / metres
            radius = _skin(zone, middle, v)[1]
            points.append(_skin(zone, middle + math.degrees(x / radius), v, 0.004)[0])
            uvs.append((i / n, j / n))
    for j in range(n):
        for i in range(n):
            a = j * (n + 1) + i
            triangles += [a, a + n + 1, a + 1, a + 1, a + n + 1, a + n + 2]
    return {"positions": points, "uvs": uvs, "triangles": triangles, "texture": texture, "alpha": True}


def _metre(corners: list, uvs: list) -> tuple[float, float] | None:
    """Metres that one unit of the map is long, across and along the limb, in this triangle."""
    (ax, ay), (bx, by), (cx, cy) = uvs
    d = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
    if abs(d) < 1e-9:
        return None
    e, f = ([q - p for p, q in zip(corners[0], corners[i])] for i in (1, 2))
    across = [(x * (cy - ay) - y * (by - ay)) / d for x, y in zip(e, f)]
    along = [(y * (bx - ax) - x * (cx - ax)) / d for x, y in zip(e, f)]
    return math.hypot(*across), math.hypot(*along)


def _inside(p, corners: list) -> bool:
    (ax, ay), (bx, by), (cx, cy) = corners
    sides = [(bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax), (cx - bx) * (p[1] - by) - (cy - by) * (p[0] - bx),
             (ax - cx) * (p[1] - cy) - (ay - cy) * (p[0] - cx)]
    return min(sides) >= -1e-9 or max(sides) <= 1e-9


def _printed(ped: str, zone: str, uv: list, scale: list, rotation: float, texture: str) -> dict | None:
    """The triangles of the real body under the design, laid out as the game's body map says; None when that place is not on the map."""
    where, tall = 2 * ZONES.index(zone), METRES[zone]
    s, c = math.sin(math.radians(rotation)), math.cos(math.radians(rotation))
    out: dict = {"positions": [], "uvs": [], "triangles": [], "texture": texture, "alpha": True, "clip": True}
    every, wide = [], 0.0
    for points, normals, spots, triangles in body.mapped(ped):
        for t in range(0, len(triangles), 3):
            corner = triangles[t : t + 3]
            here = [(spots[i][0] - 1, -spots[i][1] - where) for i in corner]
            if not all(-0.01 <= v <= 1.01 and -0.01 <= u <= 1.01 for u, v in here):
                continue
            every.append((corner, here, points, normals))
            if not wide and _inside(uv, here):
                wide = (_metre([points[i] for i in corner], here) or (0.0, 0.0))[0]
    if not wide:
        return None
    half = [max(abs(x) * tall, 1e-4) for x in scale]
    reach = math.hypot(*half)
    for corner, here, points, normals in every:
        flat = []
        for u, v in here:
            x, y = ((u - uv[0] + 0.5) % 1.0 - 0.5) * wide, (v - uv[1]) * tall  # the strip closes around the limb
            flat.append((x * c - y * s, x * s + y * c))
        if min(math.hypot(*p) for p in flat) > reach + 0.05 or max(p[0] for p in flat) - min(p[0] for p in flat) > wide / 2:
            continue
        for i, (x, y) in zip(corner, flat):
            out["triangles"].append(len(out["positions"]))
            out["positions"].append([p + n * 0.0015 for p, n in zip(points[i], normals[i])])
            out["uvs"].append((0.5 + x / half[0] / 2, 0.5 - y / half[1] / 2))
    return out


def draw(rows: list[tuple], out: Path, height: int = 900, force: bool = False, ped: str = "m") -> dict:
    """rows: (zone, uvPos, scale, rotation, image or .ytd). Four sides of the body with the designs on it: {picture, on}."""
    out = pictures.claim(Path(out), force)
    with tempfile.TemporaryDirectory(prefix="forge-look-") as td:
        real = [{"positions": p, "uvs": [(0, 0)] * len(p), "triangles": t, "texture": "", "alpha": False} for ms in body.parts(ped).values() for p, _, t in ms]
        meshes = list(real) or [_body(z) for z in ZONES]
        for i, (zone, uv, scale, rotation, picture) in enumerate(rows):
            img = images.load(picture, (512, 512))
            if zone == "ZONE_HEAD" and images.is_hair_mask(img) and max(img.channel(0)) < 8:  # a hair fade: shown in brown
                for c, value in enumerate((62, 44, 32)):
                    img.data[c::4] = bytes([value]) * (img.width * img.height)
            png = str(img.save(Path(td) / f"{i}.png"))
            meshes.append((_printed(ped, zone, uv, scale, rotation, png) if real else None) or _patch(zone, uv, scale, rotation, png))
        ends = [d for d, (a, *_) in zip(look._dummy({}), look.LIMBS) if a.endswith(("_Hand", "_Foot"))]
        ends += [[(x, 0.02, 0.51), (x * 1.45, 0.045, 0.47), 0.05] for x in (0.12, -0.12)] + [[(-0.07, 0, 0.02), (0.07, 0, 0.02), 0.1]]
        ends = [] if real else ends
        used = {z for z, *_ in rows}
        low, high = (-1.02, 0.86) if any("LEG" in z for z in used) else (-0.2, 0.86) if used != {"ZONE_HEAD"} else (0.4, 0.86)
        step = 1.25 if used != {"ZONE_HEAD"} else 0.5
        figures = [
            {"label": label, "turn": turn, "meshes": meshes, "dummy": ends}
            for label, turn in (("front", 0), ("left", -90), ("back", 180), ("right", 90))
        ]
        scene = Path(td) / "scene.json"
        scene.write_text(json.dumps({"height": height, "low": low, "high": high, "step": step, "figures": figures}), encoding="utf-8")
        out.parent.mkdir(parents=True, exist_ok=True)
        blend.run("clothing_render.py", {"scene": str(scene), "out": str(out.resolve())}, need=False)
    if not out.is_file():
        raise ForgeError("Blender drew no picture", "fivemforge doctor")
    return {
        "picture": pictures.sign(out),
        "on": f"the {'female' if ped == 'f' else 'male'} body of the installed game" if real else look.NO_BODY,
    }
