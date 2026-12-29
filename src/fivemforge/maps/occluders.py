"""Occluders: solid shapes nobody sees, in a ymap. What stands behind one is not drawn, so none may be left in a room or before its door.

    rows = listing(m)                          # every box and model of a CMapData, in metres
    done = clear(m, [volume])                  # cuts them around the volumes; {"boxes": 1, "models": 0, "left": 3} or None
    m["boxOccluders"].append(box((0, 0, 30), (10, 4, 6), 45.0))

A box is stored in quarter metres and turned about z only; its length runs along (iSinZ, iCosZ). A model is a list of triangles with at
most 256 corners. A box that stands in the way is replaced by the parts of it beside, behind and above: a building with one open door still
hides the street behind it.
"""
from __future__ import annotations

import math
import struct

from ..util import ForgeError
from . import carve, geo, meta

QUARTER = 4
UNIT = 16384
SLIVER = 0.01  # square metres: less of a triangle than this in a volume comes from rounding
CORNERS = 256
SMALLEST = 1.0   # metres; a thinner piece hides nothing and only costs
SPARE = 0.25     # one step of the format


# ---- boxes ------------------------------------------------------------------------------------------------------------------------

def frame(b: dict) -> tuple:
    """(centre, half sizes, direction of the length) in metres."""
    centre = (b["iCenterX"] / QUARTER, b["iCenterY"] / QUARTER, b["iCenterZ"] / QUARTER)
    half = (b["iLength"] / QUARTER / 2, b["iWidth"] / QUARTER / 2, b["iHeight"] / QUARTER / 2)
    x, y = b["iSinZ"], b["iCosZ"]
    long = math.hypot(x, y) or 1.0
    return centre, half, ((x / long, y / long, 0.0) if x or y else (1.0, 0.0, 0.0))


def box(centre, size, angle: float = 0.0) -> dict:
    """A box occluder. `size` is length, width, height; the length runs `angle` degrees from east, counter-clockwise."""
    a = math.radians(angle)
    number = [round(c * QUARTER) for c in (*centre, *size)]
    if any(abs(n) > 32767 for n in number) or min(number[3:]) < 1:
        raise ForgeError(f"an occluder of {size} m at {centre} cannot be stored", "at least 0.25 m on every side, inside the map")
    return meta.new("BoxOccluder", iCenterX=number[0], iCenterY=number[1], iCenterZ=number[2], iLength=number[3], iWidth=number[4], iHeight=number[5],
                    iSinZ=round(math.cos(a) * UNIT), iCosZ=round(math.sin(a) * UNIT))


def volume(b: dict) -> carve.Volume:
    c, h, u = frame(b)
    v = (-u[1], u[0], 0.0)
    planes = []
    for n, reach in ((u, h[0]), (v, h[1]), ((0.0, 0.0, 1.0), h[2])):
        d = geo.dot(n, c)
        planes += [carve.Plane(n, d + reach), carve.Plane(geo.scale(n, -1), reach - d)]
    return carve.Volume(planes)


def meets(a: carve.Volume, b: carve.Volume) -> bool:
    """Do two convex blocks share a space? Tried with every plane of both and with the directions across their edges."""
    pa, pb = a.corners(), b.corners()
    if not pa or not pb:
        return False
    axes = [p.normal for p in (*a, *b)]
    axes += [geo.unit(x) for p in a for q in b if geo.length(x := geo.cross(p.normal, q.normal)) > 1e-6]
    for n in axes:
        da, db = [geo.dot(n, p) for p in pa], [geo.dot(n, p) for p in pb]
        if max(da) <= min(db) + 1e-3 or max(db) <= min(da) + 1e-3:
            return False
    return True


def _around(b: dict, volumes: list) -> list[dict]:
    """The parts of a box outside the space the volumes take in it."""
    c, h, u = frame(b)
    v = (-u[1], u[0], 0.0)
    points = [geo.sub(p, c) for vol in volumes for p in vol.corners()]
    lo = [min(geo.dot(p, a) for p in points) - SPARE for a in (u, v, (0, 0, 1))]
    hi = [max(geo.dot(p, a) for p in points) + SPARE for a in (u, v, (0, 0, 1))]
    lo, hi = [max(a, -s) for a, s in zip(lo, h)], [min(a, s) for a, s in zip(hi, h)]
    parts = [((-h[0], lo[0]), (-h[1], h[1]), (-h[2], h[2])), ((hi[0], h[0]), (-h[1], h[1]), (-h[2], h[2])),
             ((lo[0], hi[0]), (-h[1], lo[1]), (-h[2], h[2])), ((lo[0], hi[0]), (hi[1], h[1]), (-h[2], h[2])),
             ((lo[0], hi[0]), (lo[1], hi[1]), (hi[2], h[2]))]
    out = []
    for part in parts:
        size = [math.floor((t - s) * QUARTER) / QUARTER for s, t in part]
        if min(size) < SMALLEST:
            continue
        mid = [(s + t) / 2 for s, t in part]
        at = tuple(c[k] + u[k] * mid[0] + v[k] * mid[1] + (mid[2] if k == 2 else 0.0) for k in range(3))
        # the centre is rounded to a quarter metre as well: a box one step smaller stays within the old one
        size = [max(s - SPARE, SPARE) if s > SMALLEST else s for s in size]
        made = box(at, size)
        out.append({**made, "iSinZ": b["iSinZ"], "iCosZ": b["iCosZ"]})
    return out


# ---- models -----------------------------------------------------------------------------------------------------------------------

def triangles(model: dict) -> list[tuple]:
    raw = bytes.fromhex("".join((model.get("verts") or "").split()))
    n = int(model["numVertsInBytes"])
    points = [struct.unpack_from("<3f", raw, i) for i in range(0, n - 11, 12)]
    index = raw[n:]
    return [tuple(points[k] for k in index[i:i + 3]) for i in range(0, len(index) - 2, 3) if max(index[i:i + 3]) < len(points)]


def model(rows: list, flags: int = 0) -> dict:
    """An occluder of triangles, each three points in the world."""
    points: dict = {}
    index = [points.setdefault(tuple(round(c, 3) for c in p), len(points)) for t in rows for p in t]
    if len(points) > CORNERS:
        raise ForgeError(f"{len(points)} corners in one occluder, the format ends at {CORNERS}", "make several smaller ones")
    data = b"".join(struct.pack("<3f", *p) for p in points) + bytes(index)
    lo, hi = geo.bounds(points)
    return {"_type": "OccludeModel", "bmin": lo, "bmax": hi, "dataSize": len(data), "verts": data.hex(" ").upper(), "numVertsInBytes": 12 * len(points),
            "numTris": 0x8000 | len(rows), "flags": flags}


def _models(rows: list, flags: int) -> list[dict]:
    """One model, or several when the corners of one would not be enough."""
    out, part, points = [], [], set()
    for t in rows:
        new = {tuple(round(c, 3) for c in p) for p in t}
        if len(points | new) > CORNERS:
            out.append(model(part, flags))
            part, points = [], set()
        part.append(t)
        points |= new
    return [*out, model(part, flags)] if part else out


# ---- a whole map -----------------------------------------------------------------------------------------------------------------

def _hit_triangles(m: dict, volumes: list) -> list[int]:
    if m.get("flags", 0) & 1:  # hides only water
        return []
    boxes = [v.box() for v in volumes]
    if not any(all(m["bmin"][k] <= b[1][k] and m["bmax"][k] >= b[0][k] for k in range(3)) for b in boxes):
        return []
    return [i for i, t in enumerate(triangles(m)) if any((part := carve.subtract(list(t), v)[1]) and carve.area(part) > SLIVER for v in volumes)]


def found(m: dict, volumes: list) -> tuple[list[int], list[int]]:
    """(numbers of the boxes, numbers of the models) of a map that stand in one of the volumes."""
    boxes = []
    for i, b in enumerate(m["boxOccluders"]):
        c, h, _ = frame(b)
        r = math.hypot(h[0], h[1])
        near = [v for v in volumes if _near(v, c, r, h[2])]
        if near and any(meets(volume(b), v) for v in near):
            boxes.append(i)
    return boxes, [i for i, x in enumerate(m["occludeModels"]) if _hit_triangles(x, volumes)]


def _near(v: carve.Volume, c, r: float, up: float) -> bool:
    lo, hi = v.box()
    return lo[0] - r <= c[0] <= hi[0] + r and lo[1] - r <= c[1] <= hi[1] + r and lo[2] - up <= c[2] <= hi[2] + up


def clear(m: dict, volumes: list) -> dict | None:
    """Takes the volumes out of every occluder of a map read with merge.read. None when none was in the way."""
    boxes, hit = found(m, volumes)
    if not boxes and not hit:
        return None
    rows, left = [], 0
    for i, b in enumerate(m["boxOccluders"]):
        if i not in boxes:
            rows.append(b)
            continue
        solid = volume(b)
        parts = [p for p in _around(b, [v for v in volumes if meets(solid, v)]) if not any(meets(volume(p), v) for v in volumes)]
        left += len(parts)
        rows += parts
    m["boxOccluders"] = rows
    kept = []
    for i, x in enumerate(m["occludeModels"]):
        if i not in hit:
            kept.append(x)
            continue
        whole = [list(t) for t in triangles(x)]
        for v in volumes:
            whole = [list(t) for piece in whole for part in carve.subtract(piece, v)[0] for t in carve.triangles(part)]
        kept += _models([t for t in whole if carve.area(t) > 0.05], x.get("flags", 0))
    m["occludeModels"] = kept
    return {"boxes": len(boxes), "models": len(hit), "left": left}


def listing(m: dict) -> list[dict]:
    """Every occluder of a map in words and metres."""
    out = []
    for i, b in enumerate(m["boxOccluders"]):
        c, h, u = frame(b)
        out.append({"box": i, "at": [round(x, 2) for x in c], "size": [round(2 * x, 2) for x in h], "angle": round(math.degrees(math.atan2(u[1], u[0])) % 180, 1)})
    for i, x in enumerate(m["occludeModels"]):
        out.append({"model": i, "from": [round(c, 1) for c in x["bmin"]], "to": [round(c, 1) for c in x["bmax"]], "triangles": x["numTris"] & 0x7FFF,
                    **({"only": "water"} if x.get("flags", 0) & 1 else {})})
    return out
