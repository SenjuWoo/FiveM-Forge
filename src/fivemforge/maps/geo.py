"""Rotations and boxes. Quaternions are (x, y, z, w); angles are degrees; X east, Y north, Z up.

Heading 0 looks north (+Y) and grows counter-clockwise, as GetEntityHeading does. The game stores the rotation of a prop
(CEntityDef, in a ymap or inside an MLO) inverted and that of an interior (CMloInstanceDef) as it is, so nothing outside this
module writes a quaternion by hand.
"""
from __future__ import annotations

import math

IDENTITY = (0.0, 0.0, 0.0, 1.0)


def conj(q):
    return (-q[0] + 0.0, -q[1] + 0.0, -q[2] + 0.0, q[3])


def mul(a, b):
    """a after b."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def rotate(q, v):
    x, y, z, w = q
    tx, ty, tz = 2 * (y * v[2] - z * v[1]), 2 * (z * v[0] - x * v[2]), 2 * (x * v[1] - y * v[0])
    return (v[0] + w * tx + y * tz - z * ty, v[1] + w * ty + z * tx - x * tz, v[2] + w * tz + x * ty - y * tx)


def norm(q):
    n = math.sqrt(sum(c * c for c in q))
    return tuple(c / n for c in q) if n > 1e-9 else IDENTITY


def from_euler(pitch: float, roll: float, yaw: float):
    """World rotation from GetEntityRotation(entity, 2): turn by yaw about Z, pitch about X, roll about Y (all local)."""
    def axis(i, deg):
        q = [0.0, 0.0, 0.0, math.cos(math.radians(deg) / 2)]
        q[i] = math.sin(math.radians(deg) / 2)
        return tuple(q)
    return mul(mul(axis(2, yaw), axis(0, pitch)), axis(1, roll))


def to_euler(q):
    """(pitch, roll, yaw) of a world rotation, the reverse of from_euler."""
    x, y, z, w = norm(q)
    s = max(-1.0, min(1.0, 2 * (y * z + x * w)))
    pitch = math.asin(s)
    if abs(s) > 0.999999:  # looking straight up or down: roll and yaw are the same turn
        return math.degrees(pitch), 0.0, math.degrees(math.atan2(2 * (x * y + z * w), 1 - 2 * (y * y + z * z)))
    yaw = math.atan2(-2 * (x * y - z * w), 1 - 2 * (x * x + z * z))
    roll = math.atan2(-2 * (x * z - y * w), 1 - 2 * (x * x + y * y))
    return math.degrees(pitch), math.degrees(roll), math.degrees(yaw)


def heading(q) -> float:
    """Where the entity's front points, 0 to 360."""
    f = rotate(q, (0.0, 1.0, 0.0))
    return round(math.degrees(math.atan2(-f[0], f[1])) % 360, 3) % 360


def stored(world, mlo: bool = False):
    """The quaternion the file holds for a world rotation."""
    q = norm(world)
    q = q if mlo else conj(q)
    return q if q[3] >= 0 else tuple(-c for c in q)


def world(stored_q, mlo: bool = False):
    """The world rotation behind a stored quaternion."""
    return tuple(stored_q) if mlo else conj(stored_q)


def add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def scale(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def length(a):
    return math.sqrt(dot(a, a))


def unit(a):
    n = length(a)
    return scale(a, 1 / n) if n > 1e-12 else (0.0, 0.0, 0.0)


def bounds(points):
    points = list(points)
    return tuple(map(min, zip(*points))), tuple(map(max, zip(*points)))


def grow(lo, hi, by):
    return tuple(c - by for c in lo), tuple(c + by for c in hi)


def corners(lo, hi):
    return [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]


def world_box(lo, hi, pos, q, scale_xy: float = 1.0, scale_z: float = 1.0):
    """Axis-aligned world box of a model box placed at pos with a world rotation."""
    return bounds(add(pos, rotate(q, (p[0] * scale_xy, p[1] * scale_xy, p[2] * scale_z))) for p in corners(lo, hi))


def normal(points):
    """Area-weighted normal of a polygon (right-hand rule); its length is twice the area."""
    n = (0.0, 0.0, 0.0)
    for i in range(1, len(points) - 1):
        n = add(n, cross(sub(points[i], points[0]), sub(points[i + 1], points[0])))
    return n
