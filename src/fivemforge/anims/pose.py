"""Moves an animation from any human skeleton onto the ped: whole-body poses, where the feet stand, travel, and loops.

Space of the results: the ped's own, as in Rockstar's clips. Metres, Z up, front towards +Y, ground at z = -1. The ped model
is stored with its front towards -Y; in a clip SKEL_ROOT stands turned by half a circle against it.
"""
from __future__ import annotations

import math

from ..clothing.skeleton import bones, chain, index, inverse, rotate, turn
from ..util import ForgeError
from .rigs import FINGERS
from .ycd import FPS, MOVER, MOVER_ROTATION, POSITION, ROTATION, Motion, error

NONE = (0.0, 0.0, 0.0, 1.0)
UP = (0.0, 0.0, 1.0)
HALF = (0.0, 0.0, 1.0, 0.0)
GROUND = -1.0
# How far the skin of a lying, sitting or standing ped is from the bone inside, in metres.
SKIN = {"SKEL_L_Foot": 0.092, "SKEL_R_Foot": 0.092, "SKEL_L_Toe0": 0.042, "SKEL_R_Toe0": 0.042, "SKEL_L_Calf": 0.06, "SKEL_R_Calf": 0.06, "SKEL_Pelvis": 0.12,
        "SKEL_L_Hand": 0.03, "SKEL_R_Hand": 0.03, "SKEL_L_Forearm": 0.045, "SKEL_R_Forearm": 0.045, "SKEL_Spine3": 0.13, "SKEL_Head": 0.08}
# Bones Rockstar's clips give a place: props and the game's hand and foot correction read them.
HELPERS = ["PH_L_Hand", "PH_R_Hand", "IK_L_Hand", "IK_R_Hand", "IK_L_Foot", "IK_R_Foot"]


def slerp(a, b, t: float) -> tuple:
    dot = sum(x * y for x, y in zip(a, b))
    if dot < 0:
        b, dot = tuple(-x for x in b), -dot
    if dot > 0.9995:
        q = tuple(x + (y - x) * t for x, y in zip(a, b))
    else:
        angle = math.acos(dot)
        wa, wb = math.sin(angle * (1 - t)) / math.sin(angle), math.sin(angle * t) / math.sin(angle)
        q = tuple(x * wa + y * wb for x, y in zip(a, b))
    n = math.sqrt(sum(x * x for x in q))
    return tuple(x / n for x in q)


def _lerp(a, b, t: float) -> tuple:
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def _minus(a, b) -> tuple:
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def _cross(a, b) -> tuple:
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def _unit(v) -> tuple:
    n = math.hypot(*v) or 1.0
    return v[0] / n, v[1] / n, v[2] / n


def between(a, b) -> tuple:
    """The smallest rotation that turns direction a into direction b."""
    a, b = _unit(a), _unit(b)
    dot = max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b))))
    axis = _cross(a, b)
    if math.hypot(*axis) < 1e-6:
        return NONE if dot > 0 else turn(_cross(a, (1.0, 0.0, 0.0) if abs(a[0]) < 0.9 else (0.0, 1.0, 0.0)), 180)
    return turn(axis, math.degrees(math.acos(dot)))


def heading(q) -> float:
    """Degrees a rotation turns the front to the left."""
    x, y, _ = rotate(q, (0.0, 1.0, 0.0))
    return math.degrees(math.atan2(-x, y))


# ---- the ped ---------------------------------------------------------------------------------------------------------------

def _bind() -> list[tuple]:
    """Place and rotation of every bone at rest, with the front towards +Y."""
    return [(rotate(HALF, b[3]), chain(HALF, b[4])) for b in bones()]


BIND = _bind()


def _local(i: int) -> tuple:
    parent = bones()[i][2]
    if parent < 0:
        return BIND[i]
    back = inverse(BIND[parent][1])
    return rotate(back, _minus(BIND[i][0], BIND[parent][0])), chain(back, BIND[i][1])


LOCAL = [_local(i) for i in range(len(bones()))]


def world(pose: dict) -> list[tuple]:
    """Place and rotation of all ped bones for {(bone tag, track): value}; what a clip leaves out stays at rest."""
    out: list = []
    for i, (_, tag, parent, *_rest) in enumerate(bones()):
        place = pose.get((tag, POSITION), LOCAL[i][0])
        spin = pose.get((tag, ROTATION), LOCAL[i][1])
        if parent < 0:
            out.append((tuple(place[:3]), spin))
        else:
            at, base = out[parent]
            moved = rotate(base, place)
            out.append(((at[0] + moved[0], at[1] + moved[1], at[2] + moved[2]), chain(base, spin)))
    return out


# ---- the foreign skeleton --------------------------------------------------------------------------------------------------

class Source:
    """A rig from anim_source.py, turned upright and with its front towards +Y."""

    def __init__(self, data: dict, parts: dict):
        self.names = [b["name"] for b in data["bones"]]
        self.rest = [(tuple(b["rest"][:3]), tuple(b["rest"][3:])) for b in data["bones"]]
        self.parts = parts
        hips, head = self.rest[parts["hips"]][0], self.rest[parts["head"]][0]
        up = _minus(head, hips)
        axis = max(range(3), key=lambda k: abs(up[k]))
        stand = between(tuple(math.copysign(1.0, up[k]) if k == axis else 0.0 for k in range(3)), UP)
        left = rotate(stand, _minus(self.rest[parts["L"]["thigh"]][0], self.rest[parts["R"]["thigh"]][0]))
        self.align = chain(turn(UP, -math.degrees(math.atan2(left[1], left[0])) + 180), stand)
        self.height = max(math.hypot(*up), 1e-6)

    def at_rest(self, i: int) -> tuple:
        return rotate(self.align, self.rest[i][0])

    def delta(self, frame: list, i: int) -> tuple:
        """How far a bone has turned since the rest pose, seen in the space of the ped."""
        return chain(self.align, chain(chain(tuple(frame[i][3:]), inverse(self.rest[i][1])), inverse(self.align)))

    def place(self, frame: list, i: int) -> tuple:
        return rotate(self.align, frame[i][:3])


def _plan(src: Source) -> list[tuple]:
    """(ped bone, source of its turning, correction) for every bone the clip will move.

    The correction puts the ped into the rest pose of the source first: a T-pose source would otherwise spread the arms of the
    ped, which rests with its arms down, far too high.
    """
    name, parts = index(), src.parts
    plan: list[tuple] = []

    def own(ped: str, i: int, carry: tuple, towards: tuple[str, int] | None) -> tuple:
        fix = carry
        if towards:
            mine = rotate(carry, _minus(BIND[name[towards[0]]][0], BIND[name[ped]][0]))
            fix = chain(between(mine, _minus(src.at_rest(towards[1]), src.at_rest(i))), carry)
        plan.append((ped, i, fix))
        return fix

    for side in "LR":
        p = parts[side]
        bone = f"SKEL_{side}_"
        if "clavicle" in p:
            own(bone + "Clavicle", p["clavicle"], NONE, None)
        fix = own(bone + "UpperArm", p["upperarm"], NONE, (bone + "Forearm", p["forearm"]))
        fix = own(bone + "Forearm", p["forearm"], fix, (bone + "Hand", p["hand"]))
        fingers = p["fingers"]
        knuckles = {f: i[0] for f, i in fingers.items()}
        middle = next((f for f in ("middle", "ring", "index") if f in knuckles), None)
        fix = own(bone + "Hand", p["hand"], fix, (f"{bone}Finger{FINGERS.index(middle)}0", knuckles[middle]) if middle else None)
        if "index" in knuckles and ("pinky" in knuckles or "ring" in knuckles):
            # Two directions fix a hand completely: along the fingers, and across the knuckles.
            last = "pinky" if "pinky" in knuckles else "ring"
            along = _unit(rotate(fix, _minus(BIND[name[f"{bone}Finger20"]][0], BIND[name[bone + "Hand"]][0])))
            flat = []
            for across in (rotate(fix, _minus(BIND[name[f"{bone}Finger{FINGERS.index(last)}0"]][0], BIND[name[bone + "Finger10"]][0])),
                           _minus(src.at_rest(knuckles[last]), src.at_rest(knuckles["index"]))):
                on = sum(a * b for a, b in zip(across, along))
                flat.append(tuple(a - b * on for a, b in zip(across, along)))
            fix = chain(between(*flat), fix)
            plan[-1] = (bone + "Hand", p["hand"], fix)
        for finger, joints in fingers.items():
            carry = fix
            for k, i in enumerate(joints):
                ped = f"{bone}Finger{FINGERS.index(finger)}{k}"
                carry = own(ped, i, carry, (ped[:-1] + str(k + 1), joints[k + 1]) if k + 1 < len(joints) else None)
        fix = own(bone + "Thigh", p["thigh"], NONE, (bone + "Calf", p["calf"]))
        own(bone + "Calf", p["calf"], fix, (bone + "Foot", p["foot"]))
        if "toe" in p:
            # Both rest poses stand flat, so only the direction on the ground may differ.
            mine, other = _minus(BIND[name[bone + "Toe0"]][0], BIND[name[bone + "Foot"]][0]), _minus(src.at_rest(p["toe"]), src.at_rest(p["foot"]))
            fix = between((mine[0], mine[1], 0.0), (other[0], other[1], 0.0))
            own(bone + "Toe0", p["toe"], fix, None)
            own(bone + "Foot", p["foot"], fix, None)
        else:
            own(bone + "Foot", p["foot"], NONE, None)
    return plan


def _spine(src: Source, frame: list) -> dict[str, tuple]:
    """The four spine bones of the ped, spread evenly over however many the source has."""
    hips = src.delta(frame, src.parts["hips"])
    turns = [hips] + [src.delta(frame, i) for i in src.parts["spine"]]
    out = {"SKEL_ROOT": hips, "SKEL_Head": src.delta(frame, src.parts["head"])}
    for k in range(4):
        at = (k + 1) / 4 * (len(turns) - 1)
        low = min(int(at), len(turns) - 1)
        out[f"SKEL_Spine{k}"] = slerp(turns[low], turns[min(low + 1, len(turns) - 1)], at - low)
    neck = src.parts["neck"]
    out["SKEL_Neck_1"] = src.delta(frame, neck[0]) if neck else slerp(out["SKEL_Spine3"], out["SKEL_Head"], 0.5)
    return out


def retarget(data: dict, frames: list, parts: dict) -> dict:
    """{(bone tag, track): one value per frame} for the ped, still where the source stands and as high as the source has it."""
    src = Source(data, parts)
    name, table = index(), bones()
    plan = _plan(src)
    order = sorted({"SKEL_ROOT", "SKEL_Head", "SKEL_Neck_1", *(f"SKEL_Spine{k}" for k in range(4)), *(p for p, *_ in plan)}, key=lambda n: name[n])

    def leg(at, thigh, calf, foot):
        return math.dist(at(thigh), at(calf)) + math.dist(at(calf), at(foot))
    mine = leg(lambda n: BIND[name[n]][0], "SKEL_L_Thigh", "SKEL_L_Calf", "SKEL_L_Foot")
    size = mine / max(leg(lambda i: src.rest[i][0], *(parts["L"][p] for p in ("thigh", "calf", "foot"))), 1e-6)

    tracks: dict = {(table[name[n]][1], ROTATION): [] for n in order}
    places = tracks[(0, POSITION)] = []
    for frame in frames:
        turns = _spine(src, frame)
        spins = {n: chain(q, BIND[name[n]][1]) for n, q in turns.items()}
        for ped, i, fix in plan:
            spins[ped] = chain(chain(src.delta(frame, i), fix), BIND[name[ped]][1])
        whole: list = []
        for i, (bone, tag, parent, *_rest) in enumerate(table):
            base = whole[parent] if parent >= 0 else NONE
            if bone in spins:
                whole.append(spins[bone])
                tracks[(tag, ROTATION)].append(chain(inverse(base), spins[bone]))
            else:
                whole.append(chain(base, LOCAL[i][1]))
        places.append(tuple(v * size for v in src.place(frame, parts["hips"])))
    for n in HELPERS:
        tracks[(table[name[n]][1], POSITION)] = [LOCAL[name[n]][0]]
    tracks[(table[name["SKEL_Pelvis"]][1], ROTATION)] = [LOCAL[name["SKEL_Pelvis"]][1]]
    tracks[(table[name["SKEL_Spine_Root"]][1], ROTATION)] = [LOCAL[name["SKEL_Spine_Root"]][1]]
    return tracks


# ---- standing, travelling, looping -----------------------------------------------------------------------------------------

def _frames(tracks: dict) -> int:
    return len(tracks[(0, POSITION)])


def at(tracks: dict, frame: int) -> dict:
    return {k: v[min(frame, len(v) - 1)] for k, v in tracks.items()}


def lowest(tracks: dict) -> float:
    """How high the lowest part of the body is above the ground at the lowest moment, in metres; a few stray frames do not count."""
    name = index()
    low = []
    for f in range(_frames(tracks)):
        pose = world(at(tracks, f))
        low.append(min(pose[name[n]][0][2] - GROUND - skin for n, skin in SKIN.items()))
    return sorted(low)[int(len(low) * 0.02)]


def face_forward(tracks: dict, degrees: float | None) -> float:
    """Turns the whole clip; without an angle only when it starts more than 30 degrees off the front. Returns what it did."""
    if degrees is None:
        off = heading(tracks[(0, ROTATION)][0])
        degrees = -off if abs(off) > 30 else 0.0
    if degrees:
        q = turn(UP, degrees)
        tracks[(0, ROTATION)] = [chain(q, r) for r in tracks[(0, ROTATION)]]
        tracks[(0, POSITION)] = [rotate(q, p) for p in tracks[(0, POSITION)]]
    return degrees


def stand(tracks: dict, keep: bool) -> float:
    """Puts the lowest moment on the ground (or the source's floor at z = 0 with `keep`) and the start over the ped's own place."""
    x, y, _ = tracks[(0, POSITION)][0]
    tracks[(0, POSITION)] = [(p[0] - x, p[1] - y, p[2] + GROUND) for p in tracks[(0, POSITION)]]
    shift = 0.0 if keep else -lowest(tracks)
    tracks[(0, POSITION)] = [(p[0], p[1], p[2] + shift) for p in tracks[(0, POSITION)]]
    return shift


def _smooth(values: list[float], reach: int) -> list[float]:
    """Moving average that stays exact at both ends."""
    n = len(values)
    out = []
    for i in range(n):
        r = min(reach, i, n - 1 - i)
        out.append(sum(values[i - r:i + r + 1]) / (2 * r + 1))
    return out


def travel(tracks: dict, move: bool) -> tuple[float, float]:
    """`move` hands the way and the turning of the clip to the mover, which carries the ped along in the world. Without it the
    ped stays on the spot. Returns metres and degrees between start and end."""
    places, spins = tracks[(0, POSITION)], tracks[(0, ROTATION)]
    n = len(places)
    yaw = [heading(spins[0])]
    for q in spins[1:]:
        yaw.append(yaw[-1] + (heading(q) - yaw[-1] + 180) % 360 - 180)
    way = math.dist(places[0][:2], places[-1][:2])
    turned = yaw[-1] - yaw[0]
    if not move:
        dx, dy = places[-1][0] - places[0][0], places[-1][1] - places[0][1]
        tracks[(0, POSITION)] = [(p[0] - dx * i / (n - 1), p[1] - dy * i / (n - 1), p[2]) for i, p in enumerate(places)]
        return way, turned
    reach = FPS // 2
    x, y = _smooth([p[0] for p in places], reach), _smooth([p[1] for p in places], reach)
    lead = _smooth([v - yaw[0] for v in yaw], reach)
    mover, facing = [], []
    for i, (p, q) in enumerate(zip(places, spins)):
        back = turn(UP, -lead[i])
        tracks[(0, POSITION)][i] = rotate(back, (p[0] - x[i], p[1] - y[i], p[2]))
        spins[i] = chain(back, q)
        mover.append((x[i], y[i], 1.0))
        facing.append(turn(UP, lead[i]))
    tracks[(0, MOVER)], tracks[(0, MOVER_ROTATION)] = mover, facing
    return way, turned


def seam(tracks: dict) -> tuple[float, float]:
    """How far the last frame is from the first: the largest angle of a bone, and centimetres of the root."""
    angle = max(error(v[0], v[-1]) for (_, t), v in tracks.items() if t == ROTATION)
    root = tracks[(0, POSITION)]
    return angle, math.dist(root[0], root[-1]) * 100


def loop(tracks: dict) -> dict:
    """Makes the clip run into its own beginning. A clip that does so already stays as it is; else the end is mixed into the start."""
    angle, off = seam(tracks)
    n = _frames(tracks)
    moving = {k for k, v in tracks.items() if len(v) > 1}
    if angle < 4 and off < 1.5:
        for k in moving:
            if k[1] not in (MOVER, MOVER_ROTATION):
                tracks[k][-1] = tracks[k][0]
        return {"seam_degrees": round(angle, 1), "mixed_frames": 0}
    mix = min(FPS // 2, n // 4)
    if mix < 3:
        raise ForgeError("the clip is too short to loop", "give at least half a second, or leave --loop away")
    end = n - mix
    for k in moving:
        v = tracks[k]
        if k[1] in (MOVER, MOVER_ROTATION):
            tracks[k] = v[:end + 1]
            continue
        blend = slerp if k[1] == ROTATION else _lerp
        head = [blend(v[end + i], v[i], (3 - 2 * i / mix) * (i / mix) ** 2) for i in range(mix)]
        tracks[k] = head + v[mix:end] + [head[0]]
    return {"seam_degrees": round(angle, 1), "mixed_frames": mix}


def motion(tracks: dict) -> Motion:
    n = _frames(tracks)
    return Motion(n, (n - 1) / FPS, tracks)
