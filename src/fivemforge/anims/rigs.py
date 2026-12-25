"""Finds the parts of a human in a foreign skeleton by the names of its bones: Mixamo, Unreal, Rigify, VRM, 3ds Max, SMPL, BVH.

`parts(bones)` returns {"hips": i, "spine": [i, ...], "neck": [i, ...], "head": i, "L": {...}, "R": {...}} with bone indices;
a side has clavicle, upperarm, forearm, hand, thigh, calf, foot, toe, and fingers {"thumb": [i, i, i], "index": ...}.
"""
from __future__ import annotations

import re

from ..util import ForgeError

FINGERS = ["thumb", "index", "middle", "ring", "pinky"]
SIDE_PARTS = {
    "clavicle": {"clavicle", "collar", "collarbone", "shoulder"},
    "upperarm": {"upperarm", "uparm", "arm", "shoulder"},
    "forearm": {"forearm", "lowerarm", "elbow", "lowarm"},
    "hand": {"hand", "wrist"},
    "thigh": {"thigh", "upleg", "upperleg", "hip"},
    "calf": {"calf", "leg", "shin", "lowerleg", "knee", "lowleg"},
    "foot": {"foot", "ankle"},
    "toe": {"toe", "toebase", "ball", "toes"},
}
CENTRE = {"hips": {"hips", "hip", "pelvis"}, "head": {"head"}}
SPINE = re.compile(r"spine|chest|lowerback|torso|abdomen|upperbody")
NOISE = {"mixamorig", "def", "bip01", "bip001", "bip", "j", "skel", "bone", "jnt", "bind", "valvebiped", "character", "c", "cc", "base", "sk", "rig"}
NEEDED = ["upperarm", "forearm", "hand", "thigh", "calf", "foot"]
# The game's finger numbers: SKEL_L_Finger12 is the last joint of the index finger.
OWN_FINGER = re.compile(r"^skel_([lr])_finger(\d)(\d)$")
SKIP = re.compile(r"twist|roll|helper|pole|target|^ik|_ik|^mch|^org|^vis|tweak|^rb_|^mh_|^sm_|^ph_|^eo_|^fb_|^spr_|end$|nub$|top_end", re.I)


def _words(name: str) -> list[str]:
    name = name.rsplit(":", 1)[-1].rsplit("|", 1)[-1]
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", name)
    return [w for w in re.split(r"[^a-z0-9]+", name.lower()) if w]


def _describe(name: str) -> tuple[str, str, int | None]:
    """Side ("L", "R" or ""), what it is in one word, and its number."""
    words = _words(name)
    side = "L" if {"l", "left"} & set(words) else "R" if {"r", "right"} & set(words) else ""
    words = [w for w in words if w not in ("l", "r", "left", "right") and w not in NOISE]
    text = "".join(words)
    joint = {"proximal": 1, "intermediate": 2, "distal": 3, "metacarpal": 0}
    number = next((joint[w] for w in words if w in joint), None)
    digits = re.search(r"(\d+)$", re.sub(r"end$", "", text))
    if number is None and digits:
        number = int(digits[1])
    return side, re.sub(r"\d+$", "", text), number


def parts(bones: list[dict], given: dict[str, str] | None = None) -> dict:
    """bones: [{"name", "parent", ...}]. `given` sets parts by hand: {"L.hand": "wrist_custom", "hips": "root"}."""
    names = [b["name"] for b in bones]
    depth = []
    for b in bones:
        depth.append(0 if b["parent"] < 0 else depth[b["parent"]] + 1)
    # A Rigify rig has every bone three times; the DEF ones carry the mesh and follow the rest.
    deform = [i for i, n in enumerate(names) if n.upper().startswith("DEF-")]
    usable = deform or [i for i, n in enumerate(names) if not SKIP.search(n.rsplit(":", 1)[-1])]
    said = {i: _describe(names[i]) for i in usable}
    out: dict = {"spine": [], "neck": [], "L": {}, "R": {}}

    for part, words in CENTRE.items():
        found = [i for i, (side, what, _) in said.items() if not side and what in words]
        if found:
            out[part] = min(found, key=lambda i: depth[i])
    chain = sorted((i for i, (side, what, _) in said.items() if not side and SPINE.search(what) and what != "spineroot"), key=lambda i: depth[i])
    out["spine"] = chain
    out["neck"] = sorted((i for i, (side, what, _) in said.items() if not side and what == "neck"), key=lambda i: depth[i])
    if deform and "hips" not in out and out["spine"]:
        out["hips"] = out["spine"].pop(0)  # Rigify: DEF-spine is the pelvis, and the last ones are neck and head
        if "head" not in out and len(out["spine"]) > 4:
            out["head"] = out["spine"].pop()
            out["neck"], out["spine"] = out["spine"][3:], out["spine"][:3]

    for side in "LR":
        mine = {i: (what, n) for i, (s, what, n) in said.items() if s == side}
        has = {what for what, _ in mine.values()}
        arm_is_shoulder = "shoulder" in has and not has & {"arm", "upperarm", "uparm"}
        for part, words in SIDE_PARTS.items():
            words = set(words)
            if part == "clavicle" and arm_is_shoulder or part == "upperarm" and not arm_is_shoulder:
                words.discard("shoulder")
            if part == "calf" and has & {"calf", "shin", "lowerleg", "lowleg", "knee"}:
                words.discard("leg")
            if part == "thigh" and has & {"thigh", "upleg", "upperleg"}:
                words.discard("hip")
            if {"ankle", "foot"} <= has and not has & SIDE_PARTS["toe"]:
                words = {"foot": {"ankle"}, "toe": {"foot"}}.get(part, words)  # SMPL: the foot begins at the ankle, "foot" is the ball
            found = [i for i, (what, _) in mine.items() if what in words]
            if found:
                out[side][part] = min(found, key=lambda i: depth[i])
        fingers: dict[str, list] = {}
        for i, (what, n) in mine.items():
            own = OWN_FINGER.match(names[i].lower())
            finger = FINGERS[int(own[2])] if own and int(own[2]) < 5 else next((f for f in FINGERS if f in what.replace("little", "pinky")), None)
            if finger and (own or n != 0 or "metacarpal" not in names[i].lower()) and "palm" not in what:
                fingers.setdefault(finger, []).append(i)
        out[side]["fingers"] = {f: sorted(i, key=lambda x: depth[x])[:3] for f, i in fingers.items() if len(i) >= 2}

    for key, bone in (given or {}).items():
        if bone not in names:
            raise ForgeError(f"--map {key}={bone}: the skeleton has no bone {bone}", f"bones: {', '.join(names[:30])}")
        side, _, part = key.rpartition(".")
        if side in ("L", "R") and part in SIDE_PARTS:
            out[side][part] = names.index(bone)
        elif not side and part in CENTRE:
            out[part] = names.index(bone)
        else:
            raise ForgeError(f"--map {key}: unknown part", f"use hips, head, or L. and R. with {', '.join(SIDE_PARTS)}")

    missing = [p for p in ("hips", "head") if p not in out] + [f"{s}.{p}" for s in "LR" for p in NEEDED if p not in out[s]]
    if missing:
        raise ForgeError(f"cannot find {', '.join(missing)} among the bone names", f"name them: --map {missing[0]}=<bone>; bones: {', '.join(names[:40])}")
    return out
