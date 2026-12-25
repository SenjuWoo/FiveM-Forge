"""The freemode skeleton: bone table, prop frames, body zones, skin weights without a reference model, test poses.

Both freemode peds share the 128 bones and, within 8 mm, their places. Points are in ped space: metres, Z up, front towards
-Y, left is +X, soles at z = -1.
"""

from __future__ import annotations

import math
from collections import Counter
from functools import lru_cache

from ..util import KNOWLEDGE, ForgeError, load_json
from . import names

# anchor -> the bone its props are modelled on; measured for these five, others have no item in the game to measure
PROP_BONE = {"p_head": "SKEL_Head", "p_eyes": "SKEL_Head", "p_ears": "SKEL_Head", "p_lwrist": "RB_L_ForeArmRoll", "p_rwrist": "RB_R_ForeArmRoll"}
# slot -> (lowest z, highest z, widest |x|) over Rockstar's items
REACH = {
    "head": (0.48, 0.90, 0.16),
    "berd": (0.02, 0.92, 0.42),
    "hair": (0.15, 1.00, 0.25),
    "uppr": (-0.20, 0.62, 0.64),
    "lowr": (-1.02, 0.25, 0.45),
    "hand": (-0.25, 0.65, 0.45),
    "feet": (-1.10, -0.40, 0.32),
    "teef": (-0.10, 0.90, 0.60),
    "accs": (-0.25, 0.68, 0.62),
    "task": (-0.25, 0.65, 0.45),
    "decl": (-0.95, 0.90, 0.62),
    "jbib": (-0.98, 0.80, 0.68),
}
HEELS = {"SKEL_L_Foot": "EO_L_Foot", "SKEL_L_Toe0": "EO_L_Toe", "SKEL_R_Foot": "EO_R_Foot", "SKEL_R_Toe0": "EO_R_Toe"}


@lru_cache(None)
def bones() -> list:
    return load_json(KNOWLEDGE / "data" / "ped_skeleton.json")["bones"]


@lru_cache(None)
def index() -> dict:
    out = {b[0]: i for i, b in enumerate(bones())}
    out.update({n.replace("_045", "_000"): i for n, i in list(out.items())})  # the female model's spelling of facial bones
    return out


def name(bone: int) -> str:
    return bones()[bone][0] if 0 <= bone < len(bones()) else f"bone {bone}"


# ---- rotations -------------------------------------------------------------------------------------------------------------


def rotate(q, v) -> tuple:
    x, y, z, w = q
    a, b, c = 2 * (y * v[2] - z * v[1]), 2 * (z * v[0] - x * v[2]), 2 * (x * v[1] - y * v[0])
    return v[0] + w * a + y * c - z * b, v[1] + w * b + z * a - x * c, v[2] + w * c + x * b - y * a


def inverse(q) -> tuple:
    return -q[0], -q[1], -q[2], q[3]


def turn(axis, degrees: float) -> tuple:
    s, n = math.sin(math.radians(degrees) / 2), math.hypot(*axis)
    return axis[0] / n * s, axis[1] / n * s, axis[2] / n * s, math.cos(math.radians(degrees) / 2)


def chain(a, b) -> tuple:
    """The rotation b first, then a."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    )


# ---- props -----------------------------------------------------------------------------------------------------------------


def prop_bone(slot: str) -> list:
    if slot not in PROP_BONE:
        raise ForgeError(f"the frame of {slot} props is not known", f"no item in the game uses this anchor; measured are {', '.join(PROP_BONE)}")
    return bones()[index()[PROP_BONE[slot]]]


def to_prop(slot: str, points: list, normals: list) -> tuple[list, list]:
    """Ped space to the space of the bone the prop hangs on."""
    _, _, _, at, q = prop_bone(slot)
    q = inverse(q)
    return [rotate(q, (p[0] - at[0], p[1] - at[1], p[2] - at[2])) for p in points], [rotate(q, n) for n in normals]


def from_prop(slot: str, points: list) -> list:
    _, _, _, at, q = prop_bone(slot)
    return [tuple(a + b for a, b in zip(rotate(q, p), at)) for p in points]


# ---- place -----------------------------------------------------------------------------------------------------------------


def bounds(points: list) -> tuple[list, list]:
    return [min(p[k] for p in points) for k in range(3)], [max(p[k] for p in points) for k in range(3)]


def misplaced(slot: str, points: list) -> str:
    """'' or what is wrong with where the model sits."""
    lo, hi = bounds(points)
    size = max(b - a for a, b in zip(lo, hi))
    if names.is_prop(slot):
        far = max(max(map(abs, lo)), max(map(abs, hi)))
        if size > 3:
            return f"{size:.0f} m large: the model is in another unit than metres"
        if far > 0.6:
            return f"{far:.2f} m away from the bone the prop hangs on; it was probably exported in ped space"
        return ""
    if slot not in REACH:
        return ""
    low, high, wide = REACH[slot]
    if size > 5:
        return f"{size:.0f} m large: the model is in another unit than metres"
    if size < 0.005:
        return f"only {size * 1000:.1f} mm large: the model is in another unit than metres"
    where = f"z {lo[2]:.2f} to {hi[2]:.2f}, x {lo[0]:.2f} to {hi[0]:.2f}; {names.LABELS[slot]} sit within z {low:.2f} to {high:.2f}"
    for shift in (1.0, -1.0):  # exports with the soles at 0
        outside = max(low - lo[2], hi[2] - high)
        if outside > 0.12 and max(low - lo[2] - shift, hi[2] + shift - high) < 0.05:
            return f"about 1 m too {'low' if shift > 0 else 'high'} ({where})"
    if lo[2] < low - 0.12 or hi[2] > high + 0.12 or max(-lo[0], hi[0]) > wide + 0.15:
        return where
    return ""


# ---- body zones: the second UV set, which places blood, dirt and tattoos -------------------------------------------------

ARM = [(0.490, 0.042, 0.012), (0.349, 0.056, 0.229), (0.200, 0.049, 0.459)]  # wrist, elbow, shoulder of the left arm
LEG = [(0.159, 0.059, -0.908), (0.127, 0.024, -0.497), (0.096, 0.007, -0.092)]
TORSO, HEAD, ARMS, LEGS = 0, 1, (2, 3), (4, 5)
_ZONE = {}


def zone(bone: int) -> int:
    if not _ZONE:
        for i, b in enumerate(bones()):
            n, side = b[0], 0 if "_L_" in b[0] else 1
            if any(x in n for x in ("Arm", "Forearm", "Hand", "Finger", "Elbow")):
                _ZONE[i] = ARMS[side]
            elif any(x in n for x in ("Thigh", "Calf", "Foot", "Toe", "Knee")):
                _ZONE[i] = LEGS[side]
            else:
                _ZONE[i] = HEAD if any(x in n for x in ("Head", "Neck", "Hair", "FB_", "FACIAL")) else TORSO
    return _ZONE[bone]


def _centre(line: list, z: float) -> tuple:
    a, b = (line[0], line[1]) if z < line[1][2] else (line[1], line[2])
    k = max(0.0, min(1.0, (z - a[2]) / (b[2] - a[2])))
    return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k


def zone_uv(p, where: int) -> tuple[float, float]:
    """The place on the body map: a strip per zone, u around the limb, v along it. Fitted to the game's own clothing."""
    x, y, z = p
    if where in ARMS:
        side = 1 if where == ARMS[0] else -1
        x *= side
        along = sum((p_ - w) * (s - w) for p_, w, s in zip((x, y, z), ARM[0], ARM[2])) / math.dist(ARM[0], ARM[2])  # from the wrist
        t = 0.21 + 1.2 * z if along > 0.04 else 0.284 + along * 1.39
        cx, cy = _centre(ARM, z)
        a = math.degrees(math.atan2((x - cx) * 0.84, cy - y))
        u = 0.21 + a / 360 if side > 0 else 0.79 - a / 360
    elif where in LEGS:
        side = 1 if where == LEGS[0] else -1
        cx, cy = _centre(LEG, z)
        t = 1.043 + 1.003 * z
        u = (0.53 if side > 0 else 0.95) + math.degrees(math.atan2(y - cy, x - side * cx)) / 360
    elif where == HEAD:
        t, u = 2.6 * z - 1.19, 0.81 + math.degrees(math.atan2(y, x)) / 360
    else:
        t, u = 0.299 + 1.007 * z, 0.99 + math.degrees(math.atan2(y - 0.01, x)) / 360
    return 1 + u % 1.0, -(2 * where + max(0.0, min(1.0, t)))


# ---- weights ----------------------------------------------------------------------------------------------------------------


def _mirror(n: str) -> str:
    return n.replace("_L_", "_?_").replace("_R_", "_L_").replace("_?_", "_R_")


@lru_cache(None)
def _field() -> tuple:
    d = load_json(KNOWLEDGE / "data" / "ped_weights.json")
    return (
        d["cell"],
        d["fine"],
        [
            {tuple(map(int, k.split())): [(d["bones"][b], w) for b, w in zip(v[::2], v[1::2])] for k, v in d[grid].items()}
            for grid in ("body", "hands")
        ],
    )


def _is_hand(x: float, z: float) -> bool:
    return x > 0.44 and z < 0.08


def field_weights(p) -> dict:
    """Bone name -> weight at a point, from how weight is spread over the body on average (see ped_weights.json)."""
    cell, fine, (body, hands) = _field()
    x, y, z = abs(p[0]), p[1], p[2]
    grid, size = (hands, fine) if _is_hand(x, z) else (body, cell)
    at = [v / size for v in (x, y, z)]
    base = [math.floor(v) for v in at]
    for reach in (1, 2, 3, 5, 8, 14):
        near = []
        for i in range(base[0] - reach, base[0] + reach + 1):
            for j in range(base[1] - reach, base[1] + reach + 1):
                for k in range(base[2] - reach, base[2] + reach + 1):
                    hit = grid.get((abs(i) - (i < 0), j, k))
                    if hit:
                        near.append((math.dist(at, (i + 0.5, j + 0.5, k + 0.5)), i < 0, hit))
        if len(near) >= 3:
            break
    out: Counter = Counter()
    if not near:
        raise ForgeError("the model lies far away from the body", "place it on the ped first; fivemforge clothing model fits it")
    near.sort(key=lambda c: c[0])
    for d, flipped, hit in near[:8]:
        share = 1 / (d + 0.05) ** 3
        for bone, w in hit:
            out[_mirror(bone) if flipped != (p[0] < 0) else bone] += share * w
    total = sum(out.values())
    return {b: w / total for b, w in out.items()}


def weights(slot: str, points: list, triangles: list, heels: bool = False, smooth: int = 2) -> list:
    """[(bone index, weight)] per vertex for a component without weights of its own."""
    ix = index()
    if slot in ("berd", "head"):
        rows = [{"SKEL_Head": 1.0} if p[2] > 0.56 else field_weights(p) if p[2] < 0.50 else {"SKEL_Head": 0.5, "SKEL_Neck_1": 0.5} for p in points]
    elif slot == "hair":  # the crown follows hats that press hair down; long hair follows the back
        rows = [{"MH_Hair_Crown": 1.0} if p[2] > 0.80 else {"SKEL_Head": 1.0} if p[2] > 0.58 else field_weights(p) for p in points]
    else:
        rows = [field_weights(p) for p in points]
    rows = _smooth(rows, points, triangles, smooth if slot != "feet" else 1)
    out = []
    for r in rows:
        if heels:
            r = {HEELS.get(b, b): w for b, w in r.items()}
        best = sorted(((w, b) for b, w in r.items()), reverse=True)[:4]
        best = [(w, b) for w, b in best if w > 0.02] or best[:1]
        total = sum(w for w, _ in best)
        out.append([(ix[b], w / total) for w, b in best])
    return out


def _smooth(rows: list, points: list, triangles: list, rounds: int) -> list:
    """Average with the neighbours on the surface; vertices at the same place count as one, so seams stay closed."""
    place, ids = {}, []
    for p in points:
        ids.append(place.setdefault(tuple(round(v, 4) for v in p), len(place)))
    shared: list = [None] * len(place)
    for i, r in zip(ids, rows):
        shared[i] = shared[i] or r
    near: list[set] = [set() for _ in place]
    for t in range(0, len(triangles), 3):
        a, b, c = (ids[v] for v in triangles[t : t + 3])
        near[a] |= {b, c}
        near[b] |= {a, c}
        near[c] |= {a, b}
    for _ in range(rounds):
        done = []
        for i, r in enumerate(shared):
            around = near[i] - {i}
            total: Counter = Counter({b: w * 0.5 for b, w in r.items()}) if around else Counter(r)
            for j in around:
                for b, w in shared[j].items():
                    total[b] += w * 0.5 / len(around)
            done.append(total)
        shared = done
    return [shared[i] for i in ids]


# ---- poses: does it bend in the right places? ----------------------------------------------------------------------------

# bone -> (axis, degrees): arms forward and bent, one leg up with a bent knee, body turned
POSES = {
    "arms": {
        "SKEL_L_UpperArm": ((0, 1, 0), -55),
        "SKEL_R_UpperArm": ((0, 1, 0), 55),
        "SKEL_L_Forearm": ((1, 0, 0), -70),
        "SKEL_R_Forearm": ((1, 0, 0), -70),
        "SKEL_L_Hand": ((1, 0, 0), 25),
        "SKEL_R_Hand": ((1, 0, 0), 25),
    },
    "step": {
        "SKEL_L_Thigh": ((1, 0, 0), -60),
        "SKEL_L_Calf": ((1, 0, 0), 75),
        "SKEL_R_Thigh": ((1, 0, 0), 20),
        "SKEL_R_Calf": ((1, 0, 0), 25),
        "SKEL_L_Foot": ((1, 0, 0), 15),
        "SKEL_R_Foot": ((1, 0, 0), 20),
        "SKEL_R_Toe0": ((1, 0, 0), -30),
        "SKEL_Spine0": ((1, 0, 0), -10),
        "SKEL_Spine2": ((0, 0, 1), 20),
        "SKEL_L_UpperArm": ((1, 0, 0), 35),
        "SKEL_R_UpperArm": ((1, 0, 0), -45),
    },
}
# roll bones take part of the turn of the limb they sit in; the game computes this from expressions
FOLLOW = {"RB_L_ThighRoll": "SKEL_L_Thigh", "RB_R_ThighRoll": "SKEL_R_Thigh"}


def posed(pose: dict) -> list:
    """Per bone (rotation, offset) that carries a bind pose point into the pose."""
    out, table = [], bones()
    for name_, _, parent, at, _ in table:
        q, move = out[parent] if parent >= 0 else ((0.0, 0.0, 0.0, 1.0), (0.0, 0.0, 0.0))
        axis, degrees = (
            pose.get(name_) or (pose[FOLLOW[name_]][0], pose[FOLLOW[name_]][1] / 2) if name_ in pose or FOLLOW.get(name_) in pose else ((1, 0, 0), 0)
        )
        joint = tuple(a + b for a, b in zip(rotate(q, at), move))
        q = chain(q, turn(axis, degrees)) if degrees else q
        out.append((q, tuple(a - b for a, b in zip(joint, rotate(q, at)))))
    return out


def skin(points: list, weights_: list, pose: dict) -> list:
    moves, out = posed(pose), []
    for p, row in zip(points, weights_):
        x = y = z = total = 0.0
        for bone, w in row:
            q, move = moves[bone]
            r = rotate(q, p)
            x, y, z, total = x + w * (r[0] + move[0]), y + w * (r[1] + move[1]), z + w * (r[2] + move[2]), total + w
        out.append((x / total, y / total, z / total))
    return out
