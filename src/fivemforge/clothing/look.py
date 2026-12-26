"""Pictures of finished clothing files: read back from the .ydd, on the body of the installed game or a plain dummy, in two poses, all colours."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from .. import blend, pictures
from ..util import ForgeError
from . import body, images, names, rsc, skeleton

# limbs of the dummy: bone, bone (or a point), radius; slimmer than the real body, which only an indexed game has
LIMBS = [
    ("SKEL_Pelvis", "SKEL_Spine2", 0.105),
    ("SKEL_Spine2", "SKEL_Neck_1", 0.095),
    ("SKEL_Neck_1", "SKEL_Head", 0.05),
    ("SKEL_L_Clavicle", "SKEL_L_UpperArm", 0.05),
    ("SKEL_R_Clavicle", "SKEL_R_UpperArm", 0.05),
    ("SKEL_L_UpperArm", "SKEL_L_Forearm", 0.040),
    ("SKEL_R_UpperArm", "SKEL_R_Forearm", 0.040),
    ("SKEL_L_Forearm", "SKEL_L_Hand", 0.031),
    ("SKEL_R_Forearm", "SKEL_R_Hand", 0.031),
    ("SKEL_L_Hand", "SKEL_L_Finger22", 0.022),
    ("SKEL_R_Hand", "SKEL_R_Finger22", 0.022),
    ("SKEL_L_Thigh", "SKEL_L_Calf", 0.050),
    ("SKEL_R_Thigh", "SKEL_R_Calf", 0.050),
    ("SKEL_L_Calf", "SKEL_L_Foot", 0.036),
    ("SKEL_R_Calf", "SKEL_R_Foot", 0.036),
    ("SKEL_L_Foot", "SKEL_L_Toe0", 0.033),
    ("SKEL_R_Foot", "SKEL_R_Toe0", 0.033),
]
CROWN = (0.0, -0.02, 0.735)  # middle of the skull
COLOURS = 7  # textures in one picture
NO_BODY = "a plain dummy, slimmer than the body: with GTA V installed, fivemforge vanilla index puts the real body into the picture"
SKIN = "skin stands out of the cloth there: push the cloth out at that place, or copy the weights of a similar item (--weights-from)"


def _dummy(pose: dict) -> list:
    ix, table, moves = skeleton.index(), skeleton.bones(), skeleton.posed(pose)

    def at(bone: str, point=None) -> tuple:
        i = ix[bone]
        q, move = moves[i]
        return tuple(a + b for a, b in zip(skeleton.rotate(q, point or table[i][3]), move))

    return [[at(a), at(b), r] for a, b, r in LIMBS] + [[at("SKEL_Head", (0.0, 0.0, 0.70)), at("SKEL_Head", CROWN), 0.075]]


def slot_of(path: Path) -> str:
    n = names.parse(path.stem)
    return n.slot if n else names.find_slot(path.stem) or next((s for p in reversed(path.parts[-4:-1]) if (s := names.find_slot(p))), "")


def ped_of(path: Path) -> str:
    """m or f, from the file name or a folder named like a ped; male when nothing says it."""
    n = names.parse(path.stem)
    owner = names.split_owner(n.owner)[0] if n else ""
    return next((names.PED_WORD[w] for w in (owner, *(p.lower() for p in reversed(path.parts[:-1]))) if w in names.PED_WORD), "m")


def textures_for(path: Path) -> list[Path]:
    """The textures of a finished item, or the textures and images named like the file; a first."""
    n = names.parse(path.stem)
    every = [f for f in path.parent.iterdir() if f.suffix.lower() in {".ytd"} | names.IMAGES]
    if n:
        hits = [f for f in every if (t := names.parse(f.stem)) and (t.owner, t.slot, t.number) == (n.owner, n.slot, n.number)]
    else:
        hits = [f for f in every if f.stem.lower().startswith(path.stem.lower())]
    return sorted(hits, key=lambda f: f.name.lower())


def _skin(ped: str, slot: str, points: list) -> tuple[list, dict]:
    """The parts of the body the game shows beside this item, and what was chosen."""
    said = {}
    if slot == "jbib":
        sleeve = body.sleeves(points)
        said = {"sleeves": sleeve, "arms": body.ARMS[ped][sleeve][0]}
    meshes = body.parts(ped, said.get("arms", 15))
    return [m for part, ms in meshes.items() if part != slot for m in ms], said


def figures(path: Path, slot: str, textures: list[tuple[str, str]], poses: bool, lod: str = "high", ped: str = "m") -> tuple[list, list, dict]:
    """textures: (label, png); the first is on every view, each of the others gets a view from the front."""
    d = rsc.drawables(path)[0]
    geos = d.lods.get(lod) or next(iter(d.lods.values()))
    prop, parts = names.is_prop(slot), []
    for g in geos:
        m = g.vertices()
        points = m.columns["Position"]
        rows = body.rows_of(g, m)
        if rows is None and prop and slot in skeleton.PROP_BONE:
            points, rows = skeleton.from_prop(slot, points), [[(skeleton.index()[skeleton.PROP_BONE[slot]], 1.0)]] * len(points)
        bucket = d.shaders[g.shader].bucket if g.shader < len(d.shaders) else 0
        parts.append((points, rows, m.columns.get("TexCoord0") or [(0, 0)] * len(points), list(m.indices), bucket))
    out, every = [], []
    skin, said = _skin(ped, slot, [p for points, *_ in parts for p in points])
    main = textures[0][1] if textures else ""
    views = [("front", 0, {}, main), ("side", -90, {}, main), ("back", 180, {}, main)]
    if poses and not prop and all(rows for _, rows, *_ in parts):
        views += [("arms up", 20, skeleton.POSES["arms"], main), ("step", 40, skeleton.POSES["step"], main)]
    turned = len(views)
    views += [(label, 0, {}, png) for label, png in textures[1:]]
    for i, (label, turn, pose, texture) in enumerate(views):
        meshes = []
        for points, rows, uvs, triangles, bucket in parts:
            at = skeleton.skin(points, rows, pose) if pose else points
            every += at
            meshes.append({"positions": at, "uvs": uvs, "triangles": triangles, "texture": texture, "alpha": bucket in (1, 2, 3)})
        bare = [
            {
                "positions": skeleton.skin(points, rows, pose) if pose else points,
                "triangles": triangles,
                "bones": [skeleton.name(max(row, key=lambda x: x[1])[0]) for row in rows],
            }
            for points, rows, triangles in skin
        ]
        out.append({"label": label, "turn": turn, "row": int(i >= turned), "meshes": meshes, "body": bare, "dummy": [] if bare else _dummy(pose)})
    return out, every, said


def target(out: str, name: str) -> Path:
    """The .png to write: `out` is that file, or a folder that gets one called `name`."""
    at = Path(out or name)
    return at if at.suffix.lower() == ".png" else at / name


def draw(path: Path, out: Path, slot: str = "", textures=(), poses: bool = True, lod: str = "high", height: int = 720, ped: str = "",
         force: bool = False) -> dict:
    """Write a picture of a component or prop with all its colours. Returns {picture, slot, textures, on, skin_through ...}."""
    path, out = Path(path), pictures.claim(Path(out), force)
    slot = slot or slot_of(path)
    textures = [Path(t) for t in textures] or textures_for(path)
    shown = textures[:COLOURS]
    with tempfile.TemporaryDirectory(prefix="forge-look-") as td:
        flat = [(_letter(t, i), str(images.load(t).save(Path(td) / f"texture{i}.png"))) for i, t in enumerate(shown)]
        ped = ped or ped_of(path)
        figs, points, said = figures(path, slot, flat, poses, lod, ped)
        real = bool(figs[0]["body"])
        lo, hi = skeleton.bounds(points)
        low, high = lo[2] - 0.04, hi[2] + 0.04
        if high - low < 0.35:  # small items keep some body around them
            low, high = (low + high) / 2 - 0.175, (low + high) / 2 + 0.175
        widest = max(max(abs(v) for v in (*lo[:2], *hi[:2])), 0.16)
        for f in figs:  # only the limbs near the garment
            f["dummy"] = [
                (a, b, r)
                for a, b, r in f["dummy"]
                if max(a[2], b[2]) + r > low and min(a[2], b[2]) - r < high and max(abs(a[0]), abs(b[0])) < widest + 0.08
            ]
        scene = {"height": height, "low": low, "high": high, "step": widest * 2.15, "figures": figs}
        file = Path(td) / "scene.json"
        file.write_text(json.dumps(scene), encoding="utf-8")
        out.parent.mkdir(parents=True, exist_ok=True)
        got = blend.run("clothing_render.py", {"scene": str(file), "out": str(out.resolve())}, need=False)
    if not out.is_file():
        raise ForgeError("Blender drew no picture", "fivemforge doctor")
    return {
        "picture": pictures.sign(out),
        "slot": slot,
        "textures": [t.name for t in shown],
        "on": f"the {'female' if ped == 'f' else 'male'} body of the installed game" if real else NO_BODY,
        **said,
        **({"skin_through": got["through"], "skin_note": SKIN} if got.get("through") else {}),
        **({"not_shown": [t.name for t in textures[COLOURS:]]} if len(textures) > COLOURS else {}),
    }


def _letter(texture: Path, i: int) -> str:
    n = names.parse(texture.stem)
    return n.letter if n and n.letter else names.LETTERS[i % 26]
