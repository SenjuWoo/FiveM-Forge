"""Animations from nothing: poses in plain words at moments of time, turned into the motion of a ped.

    {"seconds": 2.4, "loop": false, "base": "stand", "keys": [
        {"at": 0.5, "right_hand": {"to": "mouth", "with": "fist"}, "right_fingers": "grip", "head": {"nod": -10}, "hold": 0.6},
        {"at": 1.8, "pose": "stand"}],
     "cues": [{"at": 0.6, "sound": "gulp"}]}

A key says only what it changes. What it names moves there from the key before that named it; `hold` keeps it for some seconds.
Hands and feet are told where to be, and arms and legs follow; so a squat is `hips` going down, and the feet stay where they are.

Space: the ped's own. Right, front, up in metres; angles in degrees, turning to its left counts up, as headings do in the game.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from functools import lru_cache

from ..clothing.skeleton import bones, chain, index, inverse, rotate, turn
from ..util import KNOWLEDGE, ForgeError, empty_value, load_json
from . import pose
from .pose import BIND, GROUND, LOCAL, NONE, UP, between, slerp
from .ycd import FPS, POSITION, ROTATION, Motion

SIDES = {"left": ("L", -1.0), "right": ("R", 1.0)}
RIGHT, FRONT = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)
DIRECTIONS = {"front": (0, 1, 0), "back": (0, -1, 0), "up": (0, 0, 1), "down": (0, 0, -1), "left": (-1, 0, 0), "right": (1, 0, 0)}
LONGEST = 60.0

# Places on the body: bone, point and the way out of the body, both as the ped stands at rest. The side of `ear` and the like follows the hand.
PLACES = {
    "mouth": ("SKEL_Head", (0, 0.125, 0.638), (0, 1, 0)), "nose": ("SKEL_Head", (0, 0.135, 0.672), (0, 1, 0)), "chin": ("SKEL_Head", (0, 0.105, 0.6), (0, 0.7, -0.7)),
    "eyes": ("SKEL_Head", (0.033, 0.11, 0.702), (0, 1, 0)), "forehead": ("SKEL_Head", (0.045, 0.105, 0.755), (0.2, 1, 0.2)), "cheek": ("SKEL_Head", (0.062, 0.08, 0.655), (0.7, 0.7, 0)),
    "ear": ("SKEL_Head", (0.09, 0.01, 0.69), (1, 0, 0)), "temple": ("SKEL_Head", (0.085, 0.05, 0.74), (1, 0.3, 0)), "top_of_head": ("SKEL_Head", (0, 0, 0.85), (0, 0, 1)),
    "behind_head": ("SKEL_Head", (0.03, -0.11, 0.71), (0, -1, 0)), "neck": ("SKEL_Neck_1", (0.03, 0.075, 0.56), (0, 1, 0)), "nape": ("SKEL_Neck_1", (0.0, -0.085, 0.57), (0, -1, 0)),
    "chest": ("SKEL_Spine3", (0.02, 0.15, 0.38), (0, 1, 0)), "heart": ("SKEL_Spine3", (-0.08, 0.15, 0.36), (0, 1, 0)), "belly": ("SKEL_Spine1", (0.02, 0.145, 0.12), (0, 1, 0)),
    "hip": ("SKEL_Pelvis", (0.175, 0.03, 0.03), (1, 0.25, 0)), "crotch": ("SKEL_Pelvis", (0, 0.13, -0.08), (0, 1, 0)), "pocket": ("SKEL_Pelvis", (0.165, 0.07, -0.06), (1, 0.5, 0)),
    "back": ("SKEL_Spine1", (0.03, -0.125, 0.06), (0, -1, 0)), "butt": ("SKEL_Pelvis", (0.09, -0.15, -0.06), (0, -1, 0)), "armpit": ("SKEL_Spine3", (-0.16, 0.09, 0.33), (-1, 0.5, 0)),
    "other_shoulder": ("SKEL_L_Clavicle", (-0.17, 0.05, 0.53), (0, 0.6, 0.8)), "shoulder": ("SKEL_R_Clavicle", (0.17, 0.05, 0.53), (0, 0.6, 0.8)),
    "thigh": ("SKEL_R_Thigh", (0.125, 0.085, -0.33), (0, 1, 0)), "knee": ("SKEL_R_Thigh", (0.127, 0.075, -0.46), (0, 1, 0.2)), "shin": ("SKEL_R_Calf", (0.14, 0.05, -0.68), (0, 1, 0)),
    "foot": ("SKEL_R_Foot", (0.16, 0.08, -0.91), (0, 0.3, 1)),
}
HANDS = ("other_hand", "other_wrist", "other_elbow")
FINGERS = ("thumb", "index", "middle", "ring", "pinky")
# Degrees each of the three joints is bent, from the flat hand of the resting ped.
_FIST, _THUMB = (72, 88, 50), (24, 38, 38)
SHAPES = {
    "relaxed": ((6, 8, 8), (14, 20, 12), (17, 22, 13), (20, 24, 14), (22, 26, 15)), "flat": ((0, 0, 0),) * 5, "open": ((-14, -6, 0), (-4, 0, 0), (-4, 0, 0), (-4, 0, 0), (-4, 0, 0)),
    "fist": (_THUMB, _FIST, _FIST, _FIST, _FIST), "point": (_THUMB, (2, 4, 2), _FIST, _FIST, _FIST), "thumb_up": ((-20, -12, -8), _FIST, _FIST, _FIST, _FIST),
    "grip": ((14, 24, 18), (44, 48, 26), (46, 50, 28), (48, 52, 30), (50, 54, 32)), "pinch": ((16, 20, 14), (48, 42, 18), (30, 34, 18), (26, 30, 16), (24, 28, 14)),
    "peace": (_THUMB, (-2, 2, 0), (-2, 2, 0), _FIST, _FIST), "claw": ((4, 14, 24), (18, 46, 34), (18, 46, 34), (18, 46, 34), (18, 46, 34)), "phone": ((10, 18, 10), (34, 40, 24), (36, 42, 26), (38, 44, 28), (40, 46, 30)),
}
EASES = {"smooth": lambda t: t * t * (3 - 2 * t), "hit": lambda t: t ** 2.4, "soft": lambda t: 1 - (1 - t) ** 2.4, "linear": lambda t: t}
WITH = ("palm", "fingers", "fist", "wrist", "grip")

BODY = {"hips": [0.0, 0.0, 0.0], "turn": 0.0, "lean": 0.0, "tilt": 0.0, "bend": 0.0, "side": 0.0, "twist": 0.0, "shrug": 0.0}
HEAD = {"nod": 0.0, "turn": 0.0, "tilt": 0.0}
HAND_KEYS = {"to": f"a place ({', '.join(PLACES)}, {', '.join(HANDS)}, rest), other.<place> on the partner, or [right, front, up from the ground]", "offset": "[right, front, up] added to it",
             "from": "for coordinates: ground, or a bone they go along with: hips, chest, head", "with": ", ".join(WITH), "palm": "where the palm looks", "fingers": "where the fingers point", "elbow": "where the elbow points"}
FOOT_KEYS = {"to": "[right, front, up from the ground] of the heel", "turn": "degrees outwards", "pitch": "degrees the toes point down", "knee": "where the knee points", "from": "ground, or body: it goes along when the ped lies"}
KEY = ["at", "hold", "ease", "pose", *BODY, "head", "left_hand", "right_hand", "hands", "left_fingers", "right_fingers", "fingers", "left_foot", "right_foot", "feet", "note"]
TOP = ["name", "about", "words", "seconds", "loop", "base", "keys", "cues", "prop", "partner", "alive", "flag", "note", "label"]


@lru_cache(None)
def library() -> dict:
    return load_json(KNOWLEDGE / "data" / "ped_motions.json")


def _bad(where: str, what: str, fix: str) -> ForgeError:
    return ForgeError(f"{where}: {what}", fix, next="fivemforge anim make drink --show")


# ---- reading what was written ----------------------------------------------------------------------------------------------

def _vector(v, where: str, key: str, most: float = 3.0) -> list:
    if not isinstance(v, list) or len(v) != 3 or any(isinstance(x, bool) or not isinstance(x, (int, float)) or abs(x) > most for x in v):
        raise _bad(where, f"{key} is {v!r}", f"three numbers: right, front, up, in metres, at most {most:g}")
    return [float(x) for x in v]


def _angle(v, where: str, key: str, most: float = 360.0) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or abs(v) > most:
        raise _bad(where, f"{key} is {v!r}", f"degrees, from -{most:g} to {most:g}")
    return float(v)


def _way(v, where: str, key: str, side: float) -> tuple:
    """A direction by name or as three numbers. `in` and `out` depend on the side."""
    if isinstance(v, list):
        return pose._unit(_vector(v, where, key))
    total = [0.0, 0.0, 0.0]
    for word in str(v).split("-"):
        d = {"in": (-side, 0, 0), "out": (side, 0, 0)}.get(word) or DIRECTIONS.get(word)
        if not d:
            raise _bad(where, f"{key} is {v!r}", f"{', '.join(DIRECTIONS)}, in, out, two joined like front-up, or three numbers")
        total = [a + b for a, b in zip(total, d)]
    return pose._unit(total)


def _only(row: dict, known, where: str, what: str) -> None:
    if not isinstance(row, dict):
        raise _bad(where, f"{what} is {row!r}", "an object with " + ", ".join(known))
    odd = [k for k in row if k not in known]
    if odd:
        raise _bad(where, f"{what} has no {odd[0]!r}", "it takes " + ("; ".join(f"{k}: {v}" for k, v in known.items()) if isinstance(known, dict) else ", ".join(known)))


def _hand(v, side: float, where: str, key: str, two: bool) -> dict:
    v = {"to": v} if not isinstance(v, dict) else v
    _only(v, HAND_KEYS, where, key)
    out = {"to": v.get("to", "rest"), "offset": tuple(_vector(v.get("offset", [0, 0, 0]), where, f"{key}.offset")), "from": v.get("from", "ground"), "with": v.get("with")}
    if isinstance(out["to"], list):
        out["to"] = tuple(_vector(out["to"], where, f"{key}.to"))
    else:
        name = str(out["to"])
        place = name.removeprefix("other.")
        if place not in PLACES and place not in HANDS and name != "rest" and place not in ("left_hand", "right_hand"):
            raise _bad(where, f"{key}: no place {name!r}", f"{', '.join(PLACES)}, {', '.join(HANDS)}, rest, or [right, front, up]")
        if name.startswith("other.") and not two or place in ("left_hand", "right_hand") and not name.startswith("other."):
            raise _bad(where, f"{key}: {name!r} needs a partner", "a motion for two has \"partner\"; the own other hand is other_hand")
    if out["from"] not in ("ground", "hips", "chest", "head"):
        raise _bad(where, f"{key}.from is {out['from']!r}", "ground, hips, chest or head")
    if out["with"] not in (None, *WITH):
        raise _bad(where, f"{key}.with is {out['with']!r}", ", ".join(WITH))
    for k in ("palm", "fingers", "elbow"):
        out[k] = _way(v[k], where, f"{key}.{k}", side) if k in v else None
    return out


def _foot(v, where: str, key: str, before: dict) -> dict:
    _only(v, FOOT_KEYS, where, key)
    out = {**before, **v}
    out["to"] = tuple(_vector(list(out["to"]) if isinstance(out["to"], tuple) else out["to"], where, f"{key}.to"))
    for k in ("turn", "pitch"):
        out[k] = _angle(out[k], where, f"{key}.{k}", 180)
    if out["from"] not in ("ground", "body"):
        raise _bad(where, f"{key}.from is {out['from']!r}", "ground or body")
    return out


def _shape(v, where: str, key: str) -> tuple:
    if not isinstance(v, str) or v not in SHAPES:
        raise _bad(where, f"{key} is {v!r}", ", ".join(SHAPES))
    return SHAPES[v]


def _mirrored(v):
    """What is written for the right side, for the left one."""
    if not isinstance(v, dict):
        return [-v[0], *v[1:]] if isinstance(v, list) and len(v) == 3 else v
    swap = {"left": "right", "right": "left"}
    out = {}
    for k, x in v.items():
        if k in ("to", "offset", "palm", "fingers", "elbow", "knee") and isinstance(x, list) and len(x) == 3:
            x = [-x[0], *x[1:]]
        elif k in ("palm", "fingers", "elbow", "knee") and isinstance(x, str):
            x = "-".join(swap.get(w, w) for w in x.split("-"))
        elif k == "to" and isinstance(x, str):
            x = {"other.left_hand": "other.right_hand", "other.right_hand": "other.left_hand"}.get(x, x)
        out[k] = x
    return out


FEET = {"right": {"to": (0.115, 0.0, 0.0), "turn": 9.0, "pitch": 0.0, "knee": None, "from": "ground"}, "left": {"to": (-0.115, 0.0, 0.0), "turn": 9.0, "pitch": 0.0, "knee": None, "from": "ground"}}


def _spread(key: dict, where: str, two: bool, feet: dict) -> dict:
    """{channel: value} of one key, checked. The names for both sides are taken apart, and a pose is put below what the key says itself."""
    _only(key, dict.fromkeys(KEY, "") if False else KEY, where, "a key")
    out: dict = {}
    if "pose" in key:
        poses = library()["poses"]
        if not isinstance(key["pose"], str) or key["pose"] not in poses:
            raise _bad(where, f"no pose {key['pose']!r}", f"poses: {', '.join(poses)}")
        feet.update({s: dict(v) for s, v in FEET.items()})
        out = {**{k: v if not isinstance(v, list) else tuple(v) for k, v in BODY.items()}, "head": dict(HEAD), **{f"{s}_hand": _hand("rest", SIDES[s][1], where, "", two) for s in SIDES},
               **{f"{s}_fingers": SHAPES["relaxed"] for s in SIDES}, **{f"{s}_foot": dict(v) for s, v in FEET.items()}}
        out.update(_spread({k: v for k, v in poses[key["pose"]].items() if k != "about"}, f"pose {key['pose']}", two, feet))
    for k in BODY:
        if k in key:
            out[k] = tuple(_vector(key[k], where, k)) if k == "hips" else _angle(key[k], where, k)
    if "head" in key:
        _only(key["head"], list(HEAD), where, "head")
        out["head"] = {**HEAD, **{k: _angle(v, where, f"head.{k}", 120) for k, v in key["head"].items()}}
    for both, one in (("hands", "hand"), ("fingers", "fingers"), ("feet", "foot")):
        for side, (_, sign) in SIDES.items():
            name = f"{side}_{one}"
            v = key.get(name, None if both not in key else key[both] if side == "right" else _mirrored(key[both]))
            if v is None:
                continue
            if one == "foot":
                feet[side] = _foot(v, where, name, feet[side])
                if feet[side]["knee"] is not None and not isinstance(feet[side]["knee"], tuple):
                    feet[side]["knee"] = _way(feet[side]["knee"], where, f"{name}.knee", sign)
                out[name] = dict(feet[side])
            else:
                out[name] = _hand(v, sign, where, name, two) if one == "hand" else _shape(v, where, name)
    return out


def _tracks(person: dict, seconds: float, loop: bool, where: str, two: bool) -> dict[str, list]:
    """{channel: [(second, value, ease)]}, every channel with a value at the start and at the end."""
    keys = person.get("keys")
    if not isinstance(keys, list) or not keys:
        raise _bad(where, "it has no keys", '{"seconds": 2, "keys": [{"at": 0.5, "right_hand": "mouth"}]}')
    feet: dict = {}
    first = _spread({"pose": person.get("base", "stand")}, where, two, feet)
    out: dict[str, list] = {k: [(0.0, v, "smooth")] for k, v in first.items()}
    last = -1.0
    for n, key in enumerate(keys, 1):
        name = f"{where}, key {n}"
        at = key.get("at") if isinstance(key, dict) else None
        if isinstance(at, bool) or not isinstance(at, (int, float)) or not 0 <= at <= seconds + 1e-6:
            raise _bad(name, f"at is {at!r}", f"a second from 0 to {seconds:g}")
        if at < last:
            raise _bad(name, f"it stands at {at:g} s, before the key above it", "write the keys in the order of time")
        last = at
        hold = key.get("hold", 0)
        if isinstance(hold, bool) or not isinstance(hold, (int, float)) or hold < 0 or at + hold > seconds + 1e-6:
            raise _bad(name, f"hold is {hold!r}", f"seconds; at + hold may not pass the end at {seconds:g} s")
        ease = key.get("ease", "smooth")
        if not isinstance(ease, str) or ease not in EASES:
            raise _bad(name, f"ease is {ease!r}", "smooth; hit (fast at the end); soft (fast at the start); linear")
        for k, v in _spread(key, name, two, feet).items():
            row = out[k]
            if at <= row[-1][0] + 1e-6 and len(row) == 1:
                row[:] = [(0.0, v, "smooth")]
            else:
                row.append((float(at), v, ease))
            if hold:
                row.append((float(at + hold), v, "linear"))
    for row in out.values():
        if loop and row[-1][0] < seconds - 1e-6:
            row.append((seconds, row[0][1], "smooth"))
        elif loop:
            row[-1] = (seconds, row[0][1], row[-1][2])
    return out


def _at(row: list, t: float) -> tuple:
    """(value before, value after, how far between them)."""
    for (t0, a, _), (t1, b, ease) in zip(row, row[1:]):
        if t <= t1:
            return (a, b, EASES[ease](max(0.0, min(1.0, (t - t0) / (t1 - t0))))) if t1 > t0 else (b, b, 1.0)
    return row[-1][1], row[-1][1], 1.0


def _number(row: list, t: float) -> float:
    a, b, w = _at(row, t)
    return a + (b - a) * w


def _numbers(row: list, t: float) -> tuple:
    a, b, w = _at(row, t)
    return tuple(x + (y - x) * w for x, y in zip(a, b))


# ---- the body ---------------------------------------------------------------------------------------------------------------

def _add(a, b) -> tuple:
    return a[0] + b[0], a[1] + b[1], a[2] + b[2]


def _by(a, k: float) -> tuple:
    return a[0] * k, a[1] * k, a[2] * k


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _across(v, along) -> tuple:
    """What is left of v without its part along a direction, as a direction."""
    return pose._unit(pose._minus(v, _by(along, _dot(v, along))))


def _bowed(bend: float, side: float, twist: float) -> tuple:
    """Bent forwards, to the right, and turned to the left."""
    return chain(turn(UP, twist), chain(turn(FRONT, side), turn(RIGHT, -bend)))


def _frame(x, y) -> tuple:
    """The rotation whose own X is x and whose Y is as near to y as that allows."""
    x = pose._unit(x)
    y = _across(y, x)
    first = between(RIGHT, x)
    now = rotate(first, FRONT)
    angle = math.degrees(math.atan2(_dot(pose._cross(now, y), x), _dot(now, y)))
    return chain(turn(x, angle), first)


N = index()


def _rest(bone: str) -> tuple:
    return BIND[N[bone]][0]


@dataclass
class Body:
    """Turnings against the resting ped (delta) and places, filled from the hips outwards."""
    delta: dict = field(default_factory=dict)
    place: dict = field(default_factory=dict)

    def set(self, bone: str, delta: tuple, place: tuple | None = None) -> None:
        i = N[bone]
        parent = bones()[i][2]
        if place is None:
            above = bones()[parent][0]
            place = _add(self.place[above], rotate(self.delta[above], pose._minus(BIND[i][0], BIND[parent][0])))
        self.delta[bone], self.place[bone] = delta, place

    def point(self, bone: str, rest: tuple) -> tuple:
        """A point fixed to a bone, given where it is while the ped rests."""
        return _add(self.place[bone], rotate(self.delta[bone], pose._minus(rest, _rest(bone))))


def _trunk(ch: dict, t: float, alive: float, seconds: float, loop: bool) -> Body:
    body = Body()
    breaths = max(1, round(seconds / 3.4)) if loop else seconds / 3.4
    breath = math.sin(2 * math.pi * breaths * t / seconds) * alive
    sway = math.sin(2 * math.pi * max(1, round(seconds / 5)) * t / seconds + 0.9) - math.sin(0.9) if loop else math.sin(2 * math.pi * t / 5.3)
    h = _numbers(ch["hips"], t)
    lean, tilt, yaw = (_number(ch[k], t) for k in ("lean", "tilt", "turn"))
    facing = turn(UP, yaw)
    root = chain(facing, _bowed(lean, tilt, 0))
    hips = _add(rotate(facing, (h[0] + 0.006 * sway * alive, h[1], h[2])), _rest("SKEL_ROOT"))
    for bone in ("SKEL_ROOT", "SKEL_Pelvis", "SKEL_Spine_Root"):
        body.set(bone, root, hips)
    bend, side, twist = (_number(ch[k], t) for k in ("bend", "side", "twist"))
    for k, share in enumerate((0.18, 0.42, 0.72, 1.0)):
        body.set(f"SKEL_Spine{k}", chain(root, _bowed(bend * share - 0.9 * breath * share, side * share, twist * share)))
    chest = body.delta["SKEL_Spine3"]
    a, b, w = _at(ch["head"], t)
    nod, look, tip = (a[k] + (b[k] - a[k]) * w for k in ("nod", "turn", "tilt"))
    nod += 0.7 * breath + 0.8 * alive * sway
    body.set("SKEL_Neck_1", chain(chest, _bowed(nod * 0.4, tip * 0.45, look * 0.4)))
    body.set("SKEL_Head", chain(chest, _bowed(nod, tip, look)))
    lift = _number(ch["shrug"], t)
    for letter, sign in SIDES.values():
        body.set(f"SKEL_{letter}_Clavicle", chain(chest, turn(FRONT, -sign * lift)))
    body.facing = facing  # type: ignore[attr-defined]
    return body


def _bent(a: tuple, b: tuple, upper: float, lower: float, pole: tuple) -> tuple[tuple, tuple, float]:
    """(joint in the middle, end, how much the target is out of reach) of an arm or a leg from a to b."""
    way = pose._minus(b, a)
    far = math.hypot(*way) or 1e-6
    along = _by(way, 1 / far)
    d = min(max(far, abs(upper - lower) + 0.02), (upper + lower) * 0.9985)
    x = (upper * upper - lower * lower + d * d) / (2 * d)
    out = _across(pole, along)
    return _add(a, _add(_by(along, x), _by(out, math.sqrt(max(0.0, upper * upper - x * x))))), _add(a, _by(along, d)), max(0.0, far - d)


def _limb(body: Body, upper: str, lower: str, end: str, goal: tuple, pole: tuple, rest_pole: tuple) -> float:
    """Turns two bones so that the end reaches the goal; returns the metres that are missing."""
    a = body.place[upper]
    lengths = math.dist(_rest(upper), _rest(lower)), math.dist(_rest(lower), _rest(end))
    middle, reached, missing = _bent(a, goal, *lengths, pole)
    line = pose._minus(reached, a)
    out = pose._minus(middle, _add(a, _by(line, _dot(pose._minus(middle, a), line) / (_dot(line, line) or 1))))
    if math.hypot(*out) < 0.004:
        out = _across(pole, pose._unit(line))
    for bone, start, stop, child in ((upper, a, middle, lower), (lower, middle, reached, end)):
        was = _frame(pose._minus(_rest(child), _rest(bone)), rest_pole)
        body.delta[bone] = chain(_frame(pose._minus(stop, start), out), inverse(was))
        body.place[child] = stop
    return missing


# ---- hands and feet ----------------------------------------------------------------------------------------------------------

def _palm(sign: float) -> tuple[tuple, tuple]:
    """Where fingers and palm of the resting hand point."""
    letter = "R" if sign > 0 else "L"
    along = pose._unit(pose._minus(_rest(f"SKEL_{letter}_Finger20"), _rest(f"SKEL_{letter}_Hand")))
    return along, _across((-sign, 0.0, 0.0), along)


# Where a touch happens, in metres along the fingers and out of the palm.
TOUCH = {"palm": (0.085, 0.028), "fingers": (0.185, 0.02), "fist": (0.1, 0.0), "wrist": (0.0, 0.0), "grip": (0.075, 0.045)}


@dataclass
class Other:
    """The partner: its body and where it stands, seen from this ped."""
    body: Body
    place: tuple
    spin: tuple
    before: Body | None = None  # the partner when the key that is being left ended: a hand that lets go does not follow it

    def point(self, p: tuple) -> tuple:
        return _add(rotate(self.spin, p), self.place)


def _goal(body: Body, hand: dict, sign: float, other: Other | None) -> tuple[tuple, tuple | None, str]:
    """(point to touch, way out of the surface there or None, touched with what)."""
    to, facing = hand["to"], body.facing  # type: ignore[attr-defined]
    letter, across = ("R", "L") if sign > 0 else ("L", "R")
    if isinstance(to, tuple):
        if hand["from"] == "ground":
            p = rotate(facing, (to[0], to[1], to[2]))
            p = (p[0], p[1], p[2] + GROUND)
        else:
            bone = {"hips": "SKEL_Pelvis", "chest": "SKEL_Spine3", "head": "SKEL_Head"}[hand["from"]]
            p = _add(body.place[bone], rotate(body.delta[bone], to))
        return _add(p, rotate(facing, hand["offset"])), None, hand["with"] or "grip"
    if to == "rest":
        p = _add(body.place[f"SKEL_{letter}_UpperArm"], rotate(body.delta["SKEL_ROOT"], (0.085 * sign, 0.035, -0.505)))
        return _add(p, rotate(facing, hand["offset"])), None, "wrist"
    host, name = (other.body, to[6:]) if to.startswith("other.") and other else (body, to)
    if name in ("left_hand", "right_hand"):
        name, across = "other_hand", SIDES[name.split("_")[0]][0]
    if name in HANDS:
        if f"SKEL_{across}_Hand" not in host.delta:
            raise ForgeError(f"{to}: that hand is not placed yet", "the partner may take the hand of the first one, not the other way round; of the own hands only one can follow the other")
        s = 1.0 if across == "R" else -1.0
        along, flat = _palm(s)
        spin = host.delta[f"SKEL_{across}_Hand"]
        if name == "other_hand":
            out = rotate(spin, flat)
            p = _add(host.place[f"SKEL_{across}_Hand"], _add(rotate(spin, _by(along, 0.085)), _by(out, 0.022)))
        else:
            bone = f"SKEL_{across}_Hand" if name == "other_wrist" else f"SKEL_{across}_Forearm"
            out = _across((0.0, 0.3, 1.0), pose._unit(pose._minus(host.place[f"SKEL_{across}_Hand"], host.place[f"SKEL_{across}_Forearm"])))
            p = _add(host.place[bone], _by(out, 0.04))
    else:
        bone, p, out = PLACES[name]
        mine = sign if host is body or p[0] == 0 else -sign  # face to face the right hand is before the left side of the other one
        if mine < 0:
            bone, p, out = bone.replace("_L_", "_?_").replace("_R_", "_L_").replace("_?_", "_R_"), (-p[0], p[1], p[2]), (-out[0], out[1], out[2])
        spin = host.delta[bone]
        p, out = host.point(bone, p), rotate(spin, pose._unit(out))
    if host is not body and other:
        p, out = other.point(p), rotate(other.spin, out)
    return _add(p, rotate(facing, hand["offset"])), out, hand["with"] or ("fingers" if name in ("mouth", "nose", "chin", "eyes", "forehead", "temple", "ear", "cheek") else "palm")


def _reach(body: Body, hand: dict, sign: float, other: Other | None) -> tuple[tuple, tuple, tuple]:
    """(place of the wrist, turning of the hand, pole of the elbow) for one wish."""
    letter = "R" if sign > 0 else "L"
    root, chest = body.delta["SKEL_ROOT"], body.delta["SKEL_Spine3"]
    point, out, how = _goal(body, hand, sign, other)
    rest_along, rest_flat = _palm(sign)
    was = _frame(rest_along, rest_flat)
    default = (0.5 * sign, -0.35, -1.0) if hand["to"] != "rest" else (0.15 * sign, -1.0, 0.0)
    facing = body.facing  # type: ignore[attr-defined]  # down is down, also for somebody who lies
    pole = rotate(facing, hand["elbow"]) if hand["elbow"] else rotate(chest, default)
    flat = rotate(facing, hand["palm"]) if hand["palm"] else _by(out, -1) if out and how != "fist" else None
    if hand["to"] == "rest" and not flat:
        flat = rotate(root, (-sign, 0.1, 0.0))
    wrist, spin = point, NONE
    trial = Body({**body.delta}, {**body.place})
    trial.facing = facing  # type: ignore[attr-defined]
    upper, lower, end = (f"SKEL_{letter}_{b}" for b in ("UpperArm", "Forearm", "Hand"))
    forward, side = TOUCH[how]
    for _ in range(6):
        _limb(trial, upper, lower, end, wrist, pole, (0.0, -1.0, 0.0))
        line = pose._unit(pose._minus(trial.place[end], trial.place[lower]))
        if hand["fingers"]:
            along = rotate(facing, hand["fingers"])
        elif flat:  # as straight on from the forearm as a palm on that surface allows
            along = _across(line, flat) if abs(_dot(line, flat)) < 0.985 else _across(rotate(chest, UP), flat)
        else:
            along = line
        palm = _across(flat, along) if flat and abs(_dot(flat, along)) < 0.995 else rotate(trial.delta[lower], rest_flat)
        spin = chain(_frame(along, palm), inverse(was)) if hand["fingers"] or flat else trial.delta[lower]
        touch = _add(_by(rotate(spin, rest_along), forward), _by(rotate(spin, rest_flat), side))
        wrist = pose._minus(point, touch)
    return wrist, spin, pole


def _around(a: tuple, b: tuple, w: float, centre: tuple, front: tuple) -> tuple:
    """From a to b on an arc around the shoulder, not straight through the chest."""
    va, vb = pose._minus(a, centre), pose._minus(b, centre)
    la, lb = math.hypot(*va) or 1e-6, math.hypot(*vb) or 1e-6
    ua, ub = _by(va, 1 / la), _by(vb, 1 / lb)

    def part(x, y, k):
        return rotate(slerp(NONE, between(x, y), k), x)
    way = part(ua, ub, w) if _dot(ua, ub) > -0.8 else part(part(ua, front, w), part(front, ub, w), w)
    return _add(centre, _by(way, la + (lb - la) * w))


def _arm(body: Body, row: list, t: float, side: str, other: Other | None, notes: list) -> None:
    letter, sign = SIDES[side]
    upper, lower, end = (f"SKEL_{letter}_{b}" for b in ("UpperArm", "Forearm", "Hand"))
    chest = body.delta["SKEL_Spine3"]
    collar = body.delta[f"SKEL_{letter}_Clavicle"]
    body.set(upper, chest)
    a, b, w = _at(row, t)
    one = _reach(body, a, sign, Other(other.before, other.place, other.spin) if other and other.before and b is not a else other)
    wrist, spin, pole = one
    if b is not a and w > 0:
        two = _reach(body, b, sign, other)
        front = rotate(chest, pose._unit((0.45 * sign, 1.0, -0.1)))
        wrist = _around(one[0], two[0], w, body.place[upper], front) if w < 1 else two[0]
        spin, pole = slerp(one[1], two[1], w), tuple(x + (y - x) * w for x, y in zip(pose._unit(one[2]), pose._unit(two[2])))
    # The shoulder goes along with an arm that reaches up or far.
    way = rotate(inverse(chest), pose._minus(wrist, body.place[upper]))
    far = math.hypot(*way) or 1e-6
    up, ahead = max(0.0, way[2] / far + 0.15), max(0.0, way[1] / far) * max(0.0, min(1.0, (far - 0.3) / 0.22))
    body.set(f"SKEL_{letter}_Clavicle", chain(chain(chest, chain(turn(FRONT, -sign * 24 * up), turn(UP, sign * 14 * ahead))), chain(inverse(chest), collar)))
    body.set(upper, chest)
    missing = _limb(body, upper, lower, end, wrist, pole, (0.0, -1.0, 0.0))
    line = pose._unit(pose._minus(body.place[end], body.place[lower]))
    along, flat = (rotate(spin, v) for v in _palm(sign))
    neutral = rotate(body.delta[lower], _palm(sign)[1])
    flat = _across(flat, line) if abs(_dot(flat, line)) < 0.95 else neutral
    neutral = _across(neutral, line)
    twist = math.degrees(math.atan2(_dot(pose._cross(neutral, flat), line), _dot(neutral, flat)))
    body.delta[lower] = chain(turn(line, twist * 0.55), body.delta[lower])  # the forearm turns with the hand, or the wrist looks wrung
    body.delta[end] = spin
    if 0.03 < w < 0.97:
        return  # on the way; what counts is where it goes to
    if missing > 0.02:
        notes.append(("reach", side, t, missing * 100))
    bent = math.degrees(math.acos(max(-1.0, min(1.0, _dot(along, line)))))
    if bent > 88:
        notes.append(("wrist", side, t, bent))
    if abs(twist) > 125:
        notes.append(("twist", side, t, abs(twist)))


def _leg(body: Body, row: list, t: float, side: str, notes: list) -> None:
    letter, sign = SIDES[side]
    upper, lower, end, toe = (f"SKEL_{letter}_{b}" for b in ("Thigh", "Calf", "Foot", "Toe0"))
    root, facing = body.delta["SKEL_ROOT"], body.facing  # type: ignore[attr-defined]
    body.set(upper, root)

    def goal(foot: dict) -> tuple[tuple, tuple, tuple, tuple]:
        """The ankle, the turning of foot and toes, the pole of the knee."""
        out = turn(UP, -sign * foot["turn"])
        flat = chain(out, turn(RIGHT, -foot["pitch"]))
        ball = pose._minus(_rest(toe), _rest(end))  # the foot rolls over the ball, not over the ankle
        lift = pose._minus(rotate(out, ball), rotate(flat, ball)) if foot["pitch"] > 0 and foot["from"] == "ground" else (0.0, 0.0, 0.0)
        ankle = _add((foot["to"][0], foot["to"][1] - 0.03, foot["to"][2] + _rest(end)[2]), lift)
        knee = foot["knee"] or rotate(out, (0.12 * sign, 1.0, 0.35))
        toes = out if foot["pitch"] > 0 and foot["to"][2] < 0.03 else flat
        if foot["from"] == "body":
            return _add(body.place["SKEL_ROOT"], rotate(root, pose._minus(ankle, _rest("SKEL_ROOT")))), chain(root, flat), chain(root, flat), rotate(root, knee)
        return rotate(facing, ankle), chain(facing, flat), chain(facing, toes), rotate(facing, knee)
    a, b, w = _at(row, t)
    ankle, spin, tip, pole = goal(a)
    if b is not a and w > 0:
        two = goal(b)
        lift = 0.0
        if a["from"] == b["from"] == "ground" and max(a["to"][2], b["to"][2]) < 0.02 and math.dist(a["to"], b["to"]) > 0.04:
            lift = 0.07 * math.sin(math.pi * w)  # a foot that changes its place is lifted
        ankle = _add(tuple(x + (y - x) * w for x, y in zip(ankle, two[0])), (0.0, 0.0, lift))
        spin, tip, pole = slerp(spin, two[1], w), slerp(tip, two[2], w), tuple(x + (y - x) * w for x, y in zip(pole, two[3]))
    if a["from"] == b["from"] == "ground":
        ball = rotate(spin, pose._minus(_rest(toe), _rest(end)))
        ankle = (ankle[0], ankle[1], max(ankle[2], GROUND + 0.045, GROUND + 0.03 - ball[2]))
    missing = _limb(body, upper, lower, end, ankle, pole, FRONT)
    body.delta[end] = spin
    body.set(toe, tip)
    if missing > 0.02:
        notes.append(("leg", side, t, missing * 100))


def _finger(body: Body, row: list, t: float, side: str) -> None:
    letter, sign = SIDES[side]
    a, b, w = _at(row, t)
    hand = body.delta[f"SKEL_{letter}_Hand"]
    along, flat = _palm(sign)
    to_pinky = _across(pose._minus(_rest(f"SKEL_{letter}_Finger40"), _rest(f"SKEL_{letter}_Finger10")), along)
    for f in range(5):
        bent = 0.0
        names = [f"SKEL_{letter}_Finger{f}{k}" for k in range(3)]
        line = pose._unit(pose._minus(_rest(names[1]), _rest(names[0])))
        inwards = pose._unit(_add(_by(flat, 0.75), _by(to_pinky, 0.65))) if f == 0 else flat
        axis = pose._cross(line, inwards)
        for k, bone in enumerate(names):
            bent += a[f][k] + (b[f][k] - a[f][k]) * w
            body.set(bone, chain(hand, turn(axis, bent)))


def _solve(ch: dict, t: float, trunk: Body, other: Other | None, notes: list) -> Body:
    body = Body(dict(trunk.delta), dict(trunk.place))
    body.facing = trunk.facing  # type: ignore[attr-defined]
    for side in SIDES:
        _leg(body, ch[f"{side}_foot"], t, side, notes)
    follows = {side: any(isinstance(h["to"], str) and h["to"] in HANDS for _, h, _ in ch[f"{side}_hand"]) for side in SIDES}
    order = sorted(SIDES, key=lambda s: (follows[s], s == "left"))
    if all(follows.values()):  # a clap: the right hand is asked first and finds the left one where it was on its own
        order = ["left", "right"]
        body.set("SKEL_R_UpperArm", body.delta["SKEL_Spine3"])
    for side in order:
        _arm(body, ch[f"{side}_hand"], t, side, other, notes)
        _finger(body, ch[f"{side}_fingers"], t, side)
    return body


def _write(frames: list[Body]) -> dict:
    """Tracks as a clip has them: every bone against the one it hangs on."""
    order = sorted((b for b in frames[0].delta if b.startswith("SKEL_")), key=lambda b: N[b])
    table = bones()
    tracks: dict = {(table[N[b]][1], ROTATION): [] for b in order}
    for body in frames:
        whole: list = []
        for i, (bone, tag, parent, *_rest_) in enumerate(table):
            base = whole[parent] if parent >= 0 else NONE
            spin = chain(body.delta[bone], BIND[i][1]) if bone in body.delta else chain(base, LOCAL[i][1])
            whole.append(spin)
            if bone in body.delta:
                tracks[(tag, ROTATION)].append(chain(inverse(base), spin))
    tracks[(0, POSITION)] = [b.place["SKEL_ROOT"] for b in frames]
    for n in pose.HELPERS:
        tracks[(table[N[n]][1], POSITION)] = [LOCAL[N[n]][0]]
    return tracks


# ---- what is wrong with it ---------------------------------------------------------------------------------------------------

def _inside(body: Body) -> list[tuple[str, str, float]]:
    """Parts of the arms that are inside chest, belly or head, and how deep in cm."""
    out = []
    for side, (letter, _) in SIDES.items():
        elbow, wrist = body.place[f"SKEL_{letter}_Forearm"], body.place[f"SKEL_{letter}_Hand"]
        knuckle = body.point(f"SKEL_{letter}_Hand", _rest(f"SKEL_{letter}_Finger20"))
        for what, p in (("forearm", _by(_add(elbow, wrist), 0.5)), ("wrist", wrist), ("hand", _by(_add(wrist, knuckle), 0.5))):
            for bone, middle, size in (("SKEL_Spine3", (0, 0, 0.36), (0.165, 0.125, 0.16)), ("SKEL_Spine1", (0, 0, 0.1), (0.15, 0.115, 0.17)), ("SKEL_Head", (0, 0.01, 0.72), (0.085, 0.105, 0.125))):
                local = pose._minus(rotate(inverse(body.delta[bone]), pose._minus(p, body.place[bone])), pose._minus(middle, _rest(bone)))
                k = math.hypot(*(v / s for v, s in zip(local, size)))
                deep = (1 - k) * min(size)
                if deep > 0.03:
                    out.append((side, f"{what} inside the {'head' if 'Head' in bone else 'body'}", deep * 100))
    return out


def _problems(frames: list[Body], notes: list) -> list[dict]:
    """One line per fault, at its worst moment."""
    worst: dict = {}
    for kind, side, t, size in notes:
        if size > worst.get((kind, side), (0, 0))[0]:
            worst[(kind, side)] = (size, t)
    for i, body in enumerate(frames):
        for side, what, deep in _inside(body):
            if deep > worst.get((what, side), (0, 0))[0]:
                worst[(what, side)] = (deep, i / FPS)
        for side, (letter, _) in SIDES.items():
            for what, bone, size in (("hand", "Finger20", 0.0), ("elbow", "Forearm", 0.0), ("knee", "Calf", 0.0), ("foot", "Foot", 0.0)):
                deep = GROUND + size - body.place[f"SKEL_{letter}_{bone}"][2]
                if deep > max(0.01, worst.get((f"{what} is below the ground", side), (0, 0))[0] / 100):
                    worst[(f"{what} is below the ground", side)] = (deep * 100, i / FPS)
            if i:
                speed = math.dist(body.place[f"SKEL_{letter}_Hand"], frames[i - 1].place[f"SKEL_{letter}_Hand"]) * FPS
                if speed > 9 and speed > worst.get(("fast", side), (0, 0))[0]:
                    worst[("fast", side)] = (speed, i / FPS)
    text = {"reach": ("the {s} hand stays {n:.0f} cm short of its target", "bring the target nearer, or bend, twist or lean the body towards it"),
            "leg": ("the {s} leg is {n:.0f} cm too short", "lower the hips, or bring the foot nearer"),
            "wrist": ("the {s} wrist is bent by {n:.0f} degrees", "another direction for fingers or elbow"),
            "twist": ("the {s} forearm is wrung by {n:.0f} degrees", "another direction for palm or elbow"),
            "fast": ("the {s} hand moves at {n:.0f} m/s", "more time between the two keys")}
    out = []
    for (kind, side), (size, t) in sorted(worst.items(), key=lambda x: x[1][1]):
        what, fix = text.get(kind, (f"the {{s}} {kind}, {{n:.0f}} cm deep", "raise the hips or the target" if "ground" in kind else "another elbow, or an offset away from the body"))
        out.append({"at": round(t, 2), "what": what.format(s=side, n=size), "fix": fix})
    return out


# ---- the whole motion --------------------------------------------------------------------------------------------------------

@dataclass
class Made:
    name: str
    motion: Motion
    problems: list
    cues: list


def make(data: dict, name: str = "clip") -> list[Made]:
    """The clip, and the one of the partner when there is one."""
    where = name
    _only(data, TOP, where, "a motion")
    nothing = empty_value(data)
    if nothing:
        raise _bad(where, f"{nothing} is empty", "leave the key out, or give it a value")
    seconds, loop = data.get("seconds"), bool(data.get("loop"))
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not 0.2 <= seconds <= LONGEST:
        raise _bad(where, f"seconds is {seconds!r}", f"how long it lasts: a number from 0.2 to {LONGEST:g}")
    count = round(seconds * FPS) + 1
    seconds = (count - 1) / FPS
    alive = data.get("alive", 0.5)
    if isinstance(alive, bool) or not isinstance(alive, (int, float)) or not 0 <= alive <= 3:
        raise _bad(where, f"alive is {alive!r}", "0 stands like a statue, 0.5 breathes, 2 is out of breath")
    cues = data.get("cues", [])
    for c in cues if isinstance(cues, list) else [cues]:
        if not isinstance(c, dict) or not isinstance(c.get("at"), (int, float)) or not 0 <= c["at"] <= seconds + 0.02 or not (c.get("sound") or c.get("fx")):
            raise _bad(where, f"cues: {c!r}", '[{"at": 0.6, "sound": "gulp"}], with seconds of this clip')
        if not isinstance(c.get("sound", ""), str) or not re.fullmatch(r"[A-Za-z0-9_-]{0,40}", c.get("sound", "")):
            raise _bad(where, f"cues: no sound can be called {c['sound']!r}", "a name of letters, digits, - and _, as audio make writes it")
        level = c.get("level", 0)
        if isinstance(level, bool) or not isinstance(level, (int, float)) or not -60 <= level <= 20:
            raise _bad(where, f"cues: level is {level!r}", "dB, from -60 to 20; 0 leaves the sound as it is")
    second = data.get("partner")
    people = [data]
    if second is not None:
        _only(second, ["right", "front", "heading", "base", "keys", "note"], where, "partner")
        for k, most in (("right", 3), ("front", 3), ("heading", 360)):
            if k == "heading" and k in second:
                _angle(second[k], where, "partner.heading", most)
            elif k in second and (isinstance(second[k], bool) or not isinstance(second[k], (int, float)) or abs(second[k]) > most):
                raise _bad(where, f"partner.{k} is {second[k]!r}", f"metres, from -{most} to {most}")
        people.append(second)
    channels = [_tracks(p, seconds, loop, where + (", partner" if i else ""), second is not None) for i, p in enumerate(people)]
    times = [i / FPS for i in range(count)]
    trunks = [[_trunk(ch, t, alive, seconds, loop) for t in times] for ch in channels]
    views: list = [None, None]
    if second is not None:
        stands = (float(second.get("right", 0.0)), float(second.get("front", 1.1)), 0.0)
        spin = turn(UP, float(second.get("heading", 180.0)))
        back = inverse(spin)
        views = [(stands, spin), (_by(rotate(back, stands), -1), back)]
    def left(ch: dict, k: int) -> int:
        """The frame in which the keys of the hands that are being left ended."""
        t = times[k]
        ends = [t0 for side in SIDES for (t0, _, _), (t1, _, _) in zip(ch[f"{side}_hand"], ch[f"{side}_hand"][1:]) if t0 < t <= t1]
        return round(max(ends) * FPS) if ends else k
    out, first = [], None
    for i, ch in enumerate(channels):
        notes, frames = [], []
        for k, t in enumerate(times):
            whole = first if i else trunks[-1]
            seen = Other(whole[k], *views[i], whole[left(ch, k)]) if second is not None else None
            frames.append(_solve(ch, t, trunks[i][k], seen, notes))
        first = first or frames
        if loop:
            frames[-1] = frames[0]
        motion = Motion(count, seconds, _write(frames))
        out.append(Made(name if i == 0 else f"{name}_2", motion, _problems(frames, notes), [dict(c, phase=round(c["at"] / seconds, 4)) for c in cues] if i == 0 else []))
    return out


def ready() -> dict[str, dict]:
    return library()["motions"]


def matching(words: list[str]) -> list[str]:
    asked = [w for w in re.findall(r"[a-z0-9]+", " ".join(words).lower()) if len(w) > 1]
    if not asked:
        return list(ready())
    scored = []
    for name, m in ready().items():
        have = set(re.findall(r"[a-z0-9]+", f"{name} {m.get('about', '')} {m.get('words', '')}".lower()))
        scored.append((sum(2 if w in have else 1 if len(w) > 3 and any(h.startswith(w[:4]) for h in have) else 0 for w in asked), name))
    return [n for k, n in sorted(scored, key=lambda x: -x[0]) if k]
