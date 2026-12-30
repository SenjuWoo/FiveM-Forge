"""The body that clothing has to fit: joints and measures of the freemode peds, and their bare skin out of the installed game.

    joints()                          -> {"elbow": [x, y, z], ...} in metres, left side
    parts("m", 1)                     -> {"uppr": [(points, rows, triangles)], "lowr": ...} with arms 1, {} without an indexed game
    write("f", Path("body_f.obj"))    -> a mesh to model on, in the place where `clothing model` expects the garment

The skin stays in the forge's cache and in files a person asks for; it is the game's and never part of a pack.
"""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

from .. import place, vanilla
from ..util import write_text
from . import names, rsc, skeleton

# the barest variant of each part in the base game, looked at one by one; feet come with sandals
BARE = {"m": {"head": 0, "uppr": 15, "lowr": 14, "feet": 5}, "f": {"head": 21, "uppr": 15, "lowr": 15, "feet": 5}}
# numbers of slot 3 by the skin they show, measured from the 16 variants of the base game; the first one shows the least beside the sleeve
ARMS = {
    "m": {"long sleeves": [4, 1, 12, 14, 6], "short sleeves": [0, 11, 8], "no sleeves": [2, 5], "bare": [15]},
    "f": {"long sleeves": [3, 1, 5, 6], "short sleeves": [14, 2, 0], "no sleeves": [4, 11, 12], "bare": [15]},
}
JOINTS = {
    "neck": "SKEL_Neck_1",
    "shoulder": "SKEL_L_UpperArm",
    "elbow": "SKEL_L_Forearm",
    "wrist": "SKEL_L_Hand",
    "waist": "SKEL_Spine1",
    "hip": "SKEL_L_Thigh",
    "knee": "SKEL_L_Calf",
    "ankle": "SKEL_L_Foot",
}
LIMBS = {
    "upper arm": ("shoulder", "elbow", 0.5),
    "forearm": ("elbow", "wrist", 0.4),
    "wrist": ("elbow", "wrist", 0.9),
    "thigh": ("hip", "knee", 0.4),
    "calf": ("knee", "ankle", 0.35),
}
HEIGHTS = {"chest": 0.36, "waist": 0.17, "hips": -0.03}


def joints() -> dict:
    ix, table = skeleton.index(), skeleton.bones()
    return {k: [round(v, 3) for v in table[ix[b]][3]] for k, b in JOINTS.items()}


def rows_of(geometry, mesh) -> list | None:
    """Per vertex [(bone, weight)], None for a mesh without weights."""
    if "BlendWeights" not in mesh.columns:
        return None
    bones = geometry.bones
    return [
        [(bones[b] if b < len(bones) else b, w) for w, b in zip(ws, bs) if w]
        for ws, bs in zip(mesh.columns["BlendWeights"], mesh.columns["BlendIndices"])
    ]


@lru_cache(maxsize=4)
def parts(ped: str, arms: int = 15) -> dict:
    if not vanilla.ready():
        return {}
    where = {
        slot: vanilla.file(f"{names.PEDS[ped]}^{names.model(slot, arms if slot == 'uppr' else n, True)}", "ydd") for slot, n in BARE[ped].items()
    }
    got = place.fetch([f["at"] for f in where.values() if f])
    out = {}
    for slot, f in where.items():
        if f and f["at"] in got:
            d = rsc.drawables(got[f["at"]])[0]
            out[slot] = [(m.columns["Position"], rows_of(g, m), list(m.indices)) for g in d.lods["high"] for m in [g.vertices()]]
    return out


@lru_cache(maxsize=2)
def mapped(ped: str) -> list[tuple]:
    """The bare body with its second UV map, the one tattoos, dirt and blood are drawn with: (points, normals, spots, triangles).
    A spot is (1 + u, -(2 * zone + v))."""
    if not vanilla.ready():
        return []
    where = [vanilla.file(f"{names.PEDS[ped]}^{names.model(slot, n, True)}", "ydd") for slot, n in BARE[ped].items()]
    out = []
    for path in place.fetch([f["at"] for f in where if f]).values():
        for g in rsc.drawables(path)[0].lods["high"]:
            m = g.vertices()
            if "TexCoord1" in m.columns:
                out.append((m.columns["Position"], m.columns["Normal"], m.columns["TexCoord1"], list(m.indices)))
    return out


def measures(ped: str) -> dict:
    """Width and depth of the trunk, thickness of the limbs, in metres. {} without the game."""
    body = parts(ped)
    if not body:
        return {}
    at, out = joints(), {}
    every = [(p, max(row, key=lambda x: x[1])[0]) for slot in ("uppr", "lowr") for points, rows, _ in body.get(slot, ())
             for p, row in zip(points, rows)]
    trunk = [p for p, bone in every if skeleton.zone(bone) not in skeleton.ARMS]
    for k, z in HEIGHTS.items():
        ring = [p for p in trunk if abs(p[2] - z) < 0.03]
        if ring:
            lo, hi = skeleton.bounds(ring)
            out[k] = {"height": z, "width": round(hi[0] - lo[0], 3), "depth": round(hi[1] - lo[1], 3)}
    for k, (a, b, share) in LIMBS.items():
        a, b = at[a], at[b]
        long = math.dist(a, b)
        axis = [(y - x) / long for x, y in zip(a, b)]
        near = []
        for p, _ in every:
            v = [x - y for x, y in zip(p, a)]
            along = sum(x * y for x, y in zip(v, axis))
            off = math.sqrt(max(0.0, sum(x * x for x in v) - along * along))
            if abs(along / long - share) < 0.1 and off < 0.12:
                near.append(off)
        if near:
            out[k] = {"thickness": round(2 * sorted(near)[len(near) // 2], 3)}
    return out


def write(ped: str, out: Path) -> dict:
    """One object per part, Y up as .obj files are, so that Blender puts the feet on -1 and the front towards -Y."""
    lines, base, count = ["# body of the game to model on; not for a pack"], 1, 0
    for slot, meshes in parts(ped).items():
        lines.append(f"o body_{slot}")
        for points, _, triangles in meshes:
            lines += [f"v {x:.5f} {z:.5f} {-y:.5f}" for x, y, z in points]
            lines += [f"f {triangles[i] + base} {triangles[i + 1] + base} {triangles[i + 2] + base}" for i in range(0, len(triangles), 3)]
            base, count = base + len(points), count + len(triangles) // 3
    write_text(out, "\n".join(lines) + "\n")
    return {"file": str(out), "triangles": count}


def sleeves(points: list) -> str:
    """How far down the arm a top reaches: the kind of arms that belong to it."""
    at = joints()
    reach = max((abs(p[0]) for p in points), default=0.0)
    if reach > (at["elbow"][0] + 2 * at["wrist"][0]) / 3:
        return "long sleeves"
    return "short sleeves" if reach > at["shoulder"][0] + 0.06 else "no sleeves"
