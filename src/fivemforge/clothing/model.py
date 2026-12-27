"""A garment mesh (glb, gltf, fbx, obj, blend) to a finished clothing model: placed on the body, weighted, with LODs and maps.

    make(mesh, "jbib", "male", out_folder, "red_shirt")  -> report

The result is a loose item for `clothing build`: <out>/male/jbib/red_shirt.ydd with red_shirt_a.png beside it.
Blender opens the file, triangulates and reduces; everything about the game happens here.
"""

from __future__ import annotations

import json
import math
import re
import tempfile
from collections import defaultdict
from pathlib import Path

from .. import blend
from ..util import ForgeError, load_json, save_json
from . import check, images, names, rsc, skeleton, ydd
from .pack import Item, _item

# slot -> (axis that says how large it is, its size in metres, "top" or "bottom", its height, middle of the depth); medians of the game's own items
FIT = {
    "body": (2, 1.819, "bottom", -1.003, 0.0),
    "jbib": (1, 0.341, "top", 0.610, 0.010),
    "accs": (1, 0.264, "top", 0.573, -0.020),
    "task": (1, 0.335, "top", 0.559, -0.021),
    "uppr": (1, 0.227, "top", 0.561, -0.002),
    "decl": (1, 0.300, "top", 0.505, 0.020),
    "teef": (1, 0.221, "top", 0.567, -0.010),
    "lowr": (1, 0.283, "top", 0.088, 0.006),
    "feet": (1, 0.320, "bottom", -1.003, -0.043),
    "hand": (2, 0.518, "top", 0.584, 0.035),
    "berd": (0, 0.200, "top", 0.827, -0.026),
    "hair": (0, 0.208, "top", 0.847, -0.002),
    "head": (0, 0.181, "top", 0.816, -0.022),
    "p_head": (0, 0.215, "top", 0.844, -0.017),
    "p_eyes": (0, 0.159, "top", 0.719, -0.046),
    "p_lwrist": (0, 0.079, "top", 0.060, 0.046),
    "p_rwrist": (0, 0.079, "top", 0.060, 0.046),
}
ASIDE = {"p_lwrist": 0.491, "p_rwrist": -0.491}
SLEEVES = {"jbib", "accs", "uppr"}
SHOULDER, DROP = (0.200, 0.049, 0.459), 57.0  # the arms of the bind pose hang 57 degrees below a T-pose
FORMATS = {".glb", ".gltf", ".fbx", ".obj", ".blend"}


# ---- place on the body ----------------------------------------------------------------------------------------------------------


def turns(text: str) -> list[tuple]:
    """'180' or 'x90,z180' -> rotations"""
    out = []
    for part in str(text).replace(" ", "").lower().split(",") if text else []:
        m = re.fullmatch(r"([xyz]?)(-?\d+(?:\.\d+)?)", part)
        if not m:
            raise ForgeError(f"--turn {text}: {part!r} is no rotation", "degrees about the vertical axis, or with an axis: 180 or x90,z180")
        out.append(skeleton.turn({"x": (1, 0, 0), "y": (0, 1, 0)}.get(m[1], (0, 0, 1)), float(m[2])))
    return out


def place(points: list, slot: str, like: list | None, scale: float, move: tuple, fit: bool, arms: float | None = None) -> tuple[float, tuple, str]:
    """Scale and offset that put the garment on the body, and how they were found. `like`: points of a finished item of the same kind;
    `arms`: height of the sleeves of a T-pose, a better mark than the collar."""
    lo, hi = skeleton.bounds(points)
    said, k, at = "as modelled", 1.0, [0.0, 0.0, 0.0]
    if fit and slot in FIT:
        axis, size, edge, height, depth = FIT[slot]
        if like:
            a, b = skeleton.bounds(like)
            size, height, depth = b[axis] - a[axis], b[2] if edge == "top" else a[2], (a[1] + b[1]) / 2
        have = hi[axis] - lo[axis]
        if have <= 0:
            raise ForgeError("the mesh is flat", "clothing needs a mesh with depth")
        end = hi[2] if edge == "top" else lo[2]
        if arms is not None:
            end, height = arms, SHOULDER[2]
        aside = ASIDE.get(slot, 0.0)
        fits = (
            0.7 < have / size < 1.4
            and abs(end - height) < 0.10
            and abs((lo[0] + hi[0]) / 2 - aside) < 0.05
            and abs((lo[1] + hi[1]) / 2 - depth) < 0.08
        )
        soles = 0.7 < have / size < 1.4 and abs(end - 1 - height) < 0.10  # modelled with the soles at 0
        if fits and not like:
            said = "already in place"
        elif soles and not like:
            at[2], said = -1.0, "moved down 1 m: it was modelled with the soles at 0"
        else:
            k = size / have
            at = [aside - (lo[0] + hi[0]) / 2 * k, depth - (lo[1] + hi[1]) / 2 * k, height - end * k]
            mark = "sleeves" if arms is not None else edge
            said = (
                f"scaled by {k:.3g} and moved so that its {('width', 'depth', 'height')[axis]} and its {mark} match "
                f"{'the reference' if like else 'a typical item of the game'}"
            )
    k *= scale
    if scale != 1:
        pivot = [ASIDE.get(slot, 0.0), FIT.get(slot, (0, 0, 0, 0, 0.0))[4], FIT[slot][3] if slot in FIT else 0.0]
        at = [p + (a - p) * scale for a, p in zip(at, pivot)]
        said += f", then scaled by {scale:g}"
    if any(move):
        said += f", then moved by {', '.join(f'{v:g}' for v in move)} m"
    return k, tuple(a + m for a, m in zip(at, move)), said


def t_pose(points: list) -> float | None:
    """The height of the sleeves when they stand out sideways, else None. Works at any size: compares with the depth of the chest."""
    lo, hi = skeleton.bounds(points)
    middle, half, depth = (lo[0] + hi[0]) / 2, (hi[0] - lo[0]) / 2, hi[1] - lo[1]
    far = sorted(p[2] for p in points if abs(p[0] - middle) > half * 0.75)
    height = far[len(far) // 2]
    return height if half > 0.85 * depth and hi[2] - height < 0.8 * depth else None


def _ramp(v: float, a: float, b: float) -> float:
    t = max(0.0, min(1.0, (v - a) / (b - a)))
    return t * t * (3 - 2 * t)


def lower_arms(points: list, normals: list) -> tuple[list, list]:
    """T-pose to the game's bind pose: everything beyond the shoulder turns about the shoulder joint."""
    out, turned = [], []
    for p, n in zip(points, normals):
        side = 1 if p[0] > 0 else -1
        s = _ramp(abs(p[0]), 0.13, 0.25) * max(_ramp(p[2], 0.33, 0.41), _ramp(abs(p[0]), 0.24, 0.30))  # the flanks below the armpit stay
        q = skeleton.turn((0, 1, 0), side * DROP * s)
        at = (SHOULDER[0] * side, SHOULDER[1], SHOULDER[2])
        out.append(tuple(a + b for a, b in zip(skeleton.rotate(q, tuple(v - a for v, a in zip(p, at))), at)))
        turned.append(skeleton.rotate(q, n))
    return out, turned


# ---- weights --------------------------------------------------------------------------------------------------------------------


class Reference:
    """Weights of a finished model, looked up by place and direction, so that the inside of one leg never takes the other leg's."""

    def __init__(self, path: Path | list[Path]):
        sources = path if isinstance(path, list) else [path]
        geos = []
        for src in sources:
            for d in rsc.drawables(src):
                geos.extend(d.lods.get("high") or next(iter(d.lods.values()), []))
        if not geos or not all(g.skinned for g in geos):
            raise ForgeError(
                f"{Path(sources[0]).name} has no weights to copy", "pass a skinned .ydd component or ped, not a rigid prop"
            )
        self.points, self.rows, self.normals, self.cells = [], [], [], defaultdict(list)
        for g in geos:
            m = g.vertices()
            if not all(k in m.columns for k in ("Position", "Normal", "BlendWeights", "BlendIndices")):
                raise ForgeError("incomplete weight reference", "use a skinned freemode .ydd with normals")
            for p, n, ws, bs in zip(m.columns["Position"], m.columns["Normal"], m.columns["BlendWeights"], m.columns["BlendIndices"]):
                self.cells[self._cell(p)].append(len(self.points))
                self.points.append(p)
                self.normals.append(n)
                self.rows.append([(g.bones[b] if b < len(g.bones) else b, w / 255) for w, b in zip(ws, bs) if w])
                if not self.rows[-1] or any(b >= len(skeleton.bones()) for b, _ in self.rows[-1]):
                    raise ForgeError("incompatible weight reference", "use a weighted model with the freemode bone order")

    @staticmethod
    def _cell(p) -> tuple:
        return tuple(math.floor(v / 0.03) for v in p)

    def at(self, p, n) -> dict:
        """The reference within 4 cm; further away, where it has no cloth, the body's average takes over."""
        c, near = self._cell(p), []
        for i in range(-3, 4):
            for j in range(-3, 4):
                for k in range(-3, 4):
                    for v in self.cells.get((c[0] + i, c[1] + j, c[2] + k), ()):
                        if sum(a * b for a, b in zip(n, self.normals[v])) > 0.1:
                            near.append((math.dist(p, self.points[v]), v))
        near.sort()
        trust = 1 - _ramp(near[0][0], 0.04, 0.08) if near else 0.0
        out: dict = defaultdict(float)
        total = sum(1 / (d + 0.001) ** 2 for d, _ in near[:4])
        for d, v in near[:4]:
            for bone, w in self.rows[v]:
                out[skeleton.name(bone)] += trust * w / (d + 0.001) ** 2 / total
        if trust < 1:
            for bone, w in skeleton.field_weights(p).items():
                out[bone] += (1 - trust) * w
        return out


def own_weights(parts: list) -> bool:
    """True when the file's vertex groups are bones of the game."""
    known = total = 0.0
    for p in parts:
        for row in p.get("groups", ()):
            total += sum(w for _, w in row)
            known += sum(w for g, w in row if g in skeleton.index())
    return total > 0 and known / total > 0.9


# ---- materials ------------------------------------------------------------------------------------------------------------------


def kind_of(img: images.Image) -> str:
    alpha = img.channel(3)
    clear = sum(1 for a in alpha if a < 250)
    if clear < len(alpha) * 0.005:
        return "cloth"
    return "alpha" if sum(1 for a in alpha if 25 < a < 230) > clear * 0.3 else "cutout"


def paint(materials: list, folder: Path, size: int, directx: bool = False) -> tuple[Path, Path | None, Path | None, list, list]:
    """One diffuse, normal and specular image for all materials. Returns the files, the place of each material as (u, v, width) and its kind.
    No sheet gets more pixels than its largest picture has."""
    n = math.ceil(math.sqrt(len(materials)))
    sheets, kinds, places, sides = {}, [], [], {}
    for what, key in (("diffuse", "image"), ("normal", "normal"), ("specular", "rough")):
        own = [images.load(m[key]) for m in materials if m[key]]
        sides[what] = min(size // n, max((images._power(max(i.width, i.height), size) for i in own), default=size // n))
    for i, m in enumerate(materials):
        flat = tuple(round(max(0.0, min(1.0, c)) ** (1 / 2.2) * 255) for c in m["colour"]) + (round(m["alpha"] * 255),)
        side = sides["diffuse"]
        maps = {"diffuse": images.load(m["image"], (side, side)) if m["image"] else images.blank(side, side, flat)}
        if m["image"] and m["alpha"] < 0.99:
            maps["diffuse"].data[3::4] = bytes(round(a * m["alpha"]) for a in maps["diffuse"].channel(3))
        if m["normal"]:
            maps["normal"] = images.load(m["normal"], (sides["normal"],) * 2)
            if not directx:
                maps["normal"].turn_green()
        if m["rough"]:
            maps["specular"] = images.gloss(images.load(m["rough"], (sides["specular"],) * 2))
        kinds.append(kind_of(maps["diffuse"]))
        places.append((i % n / n, i // n / n, 1 / n))
        for what, img in maps.items():
            blank = {"diffuse": (0, 0, 0, 255), "normal": (128, 128, 255, 255), "specular": (40, 90, 0, 0)}[what]
            side = sides[what]
            sheets.setdefault(what, images.blank(side * n, side * n, blank)).paste(img, i % n * side, i // n * side)
    files = [sheets[w].save(folder / f"{w}.png") if w in sheets else None for w in ("diffuse", "normal", "specular")]
    return *files, places, kinds


# ---- the whole way --------------------------------------------------------------------------------------------------------------


def make(
    mesh: Path,
    slot: str,
    ped: str,
    out: Path,
    name: str,
    textures: list = (),
    normal=None,
    specular=None,
    material: str = "auto",
    weights_from=None,
    fit: bool = True,
    scale: float = 1.0,
    move: tuple = (0.0, 0.0, 0.0),
    turn: str = "",
    pose: str = "auto",
    triangles: int = 0,
    size: int = 1024,
    heels: float | None = None,
    cut_hair: float | None = None,
    skin: bool = False,
    force: bool = False,
    directx: bool = False,
    whole: bool = False,
) -> dict:
    mesh = Path(mesh)
    if not mesh.is_file() or mesh.suffix.lower() not in FORMATS:
        raise ForgeError(
            f"no model file {mesh}" if not mesh.is_file() else f"{mesh.suffix} files cannot be read", f"use {', '.join(sorted(FORMATS))}"
        )
    if names.is_prop(slot):
        skeleton.prop_bone(slot)
    if heels is not None and slot != "feet" or cut_hair is not None and slot != "p_head":
        raise ForgeError("--heels belongs to shoes and --cut-hair to hats", f"this item is {slot}")
    if material not in ("auto", *ydd.MATERIALS):
        raise ForgeError(f"no material {material!r}", f"auto or {', '.join(ydd.MATERIALS)}")
    if not re.fullmatch(r"[a-z0-9_]+", name):
        raise ForgeError(f"{name!r} cannot be an item name", "lower case letters, digits and underscores")
    folder = Path(out) / next(k for k in ("male", "female") if names.PEDS[names.PED_WORD[k]] == names.PEDS[names.PED_WORD[ped]]) / slot
    target = folder / f"{name}.ydd"
    if target.exists() and not force:
        raise ForgeError(f"{target} exists", "another --name, or --force to replace it")
    reference = Reference(weights_from) if weights_from else None
    targets = {"high": [1.0, triangles or 20000], "medium": [0.4, 7500], "low": [0.12, 2500]}
    notes: list[str] = []
    with tempfile.TemporaryDirectory(prefix="forge-garment-") as td:
        work = Path(td)
        log = blend.run("clothing_model.py", {"file": str(mesh.resolve()), "out": str(work), "targets": targets}, need=False).get("blender_warnings")
        data = json.loads((work / "mesh.json").read_text(encoding="utf-8"))
        if whole and data["objects"] != 1:
            raise ForgeError(f"{data['objects']} mesh objects in {mesh.name}", "join the body into one mesh in Blender and export a GLB")
        if whole and not data["has_uvs"]:
            raise ForgeError("the body has no UV map", "unwrap the character and embed the textures in the GLB")
        if not data["has_uvs"]:
            notes.append(
                "the mesh has no UV map, so a texture cannot be laid out on it: unwrap it in Blender (Smart UV Project is enough for one colour)"
            )
        high = data["lods"]["high"]
        full = sum(len(p["triangles"]) // 3 for p in high)
        if full < 0.95 * data["source_triangles"]:
            notes.append(
                f"reduced from {data['source_triangles']:,} to {full:,} triangles: look at the seams of the texture and at the shoulders, that is "
                "where it tears first. A mesh made for that number looks better"
            )
        diffuse, auto_normal, auto_specular, places, kinds = paint(data["materials"], work, size, directx)
        own = [Path(t) for t in textures]
        if own:  # the given pictures are laid out for the UV map of the file
            places, kinds = [(0.0, 0.0, 1.0)] * len(places), [kind_of(images.load(own[0]))] * len(kinds)
            if len(places) > 1:
                notes.append(f"the mesh has {len(places)} materials and all of them use the given texture")
        if material != "auto" or slot == "hair":
            kinds = [material if material != "auto" else "hair"] * len(kinds)
        maps = {"normal": normal or (None if own else auto_normal), "specular": specular or (None if own else auto_specular)}
        rotations = turns(turn)
        for p in (p for ps in data["lods"].values() for p in ps):
            for q in rotations:
                p["positions"], p["normals"] = [[skeleton.rotate(q, v) for v in p[k]] for k in ("positions", "normals")]
            _uvs(p, places[p["material"]], len(places) > 1, notes)
        points = [v for p in high for v in p["positions"]]
        sleeves = t_pose(points) if slot in SLEEVES and pose != "a" else None
        if whole and pose != "a":
            lo, hi = skeleton.bounds(points)
            height, span = hi[2] - lo[2], hi[0] - lo[0]
            if height <= 0 or min(span, hi[1] - lo[1]) <= 0:
                raise ForgeError("the character mesh is flat", "supply a full standing body with depth")
            # The top of a whole body is its head, not its collar. Test both wrists against the shoulder height.
            middle = (hi[0] + lo[0]) / 2
            ends = [sorted((p[2] - lo[2]) / height for p in points if (p[0] - middle) * side > span * 0.4) for side in (-1, 1)]
            extended = all(e and 0.70 < e[len(e) // 2] < 0.91 for e in ends)
            sleeves = SHOULDER[2] if pose == "t" or (extended and span > height * 0.72) else None
        if pose == "t" and sleeves is None:
            raise ForgeError(f"--pose t: {slot} {mesh.name} has no sleeves that stand out sideways", "leave --pose out")
        if whole:
            k, at, placed = place(points, "body", None, 1.0, (0.0, 0.0, 0.0), fit)
        else:
            k, at, placed = place(points, slot, reference.points if reference and fit else None, scale, move, fit, sleeves)
        for p in (p for ps in data["lods"].values() for p in ps):
            p["positions"] = [tuple(v * k + a for v, a in zip(q, at)) for q in p["positions"]]
        if sleeves is not None:
            for p in (p for ps in data["lods"].values() for p in ps):
                p["positions"], p["normals"] = lower_arms(p["positions"], p["normals"])
            notes.append("T-pose arms turned down to the freemode bind pose (--pose a keeps them)")
        if whole:
            # Move last, so an adjustment cannot change the shoulder pivot or the arm detection.
            for p in (p for ps in data["lods"].values() for p in ps):
                p["positions"] = [tuple(v * scale + shift for v, shift in zip(q, move)) for q in p["positions"]]
        own_rig = not reference and own_weights(high)
        lods, how = {}, ""
        for lod, parts in data["lods"].items():
            geos = [_geometry(p, slot, kinds[p["material"]], reference, own_rig, heels is not None) for p in parts]
            lods[lod] = _merged(geos)
        if names.is_prop(slot):
            how = f"rigid, on {skeleton.PROP_BONE[slot]}"
        else:
            how = (
                "the bones in the file"
                if own_rig
                else "transferred from the freemode head, torso, legs and feet" if isinstance(weights_from, list)
                else f"copied from {Path(weights_from).name} by place and direction"
                if reference
                else "the average of the game's own clothing at each place; good for clothes near the body, for skirts, capes and long "
                "coats use --weights-from"
            )
        folder.mkdir(parents=True, exist_ok=True)
        ydd.write(name, lods, maps, target, size)
        for old in folder.glob(f"{name}_?.*"):
            if old.suffix.lower() in names.IMAGES:
                old.unlink()
        written = []
        for letter, t in zip(names.LETTERS, own or [diffuse]):
            img = images.load(t)
            if "hair" in kinds and not images.is_hair_mask(img):
                img = images.hair_mask(img)
                hair = (
                    "the texture was turned into a tint mask (green shade, red highlight): the game colours it with the player's hair "
                    "colour; --material cutout keeps the picture as it is"
                )
                notes += [hair] if hair not in notes else []
            written.append(img.save(folder / f"{name}_{letter}.png").name)
    options = {k: v for k, v in (("heels", heels), ("cut_hair", cut_hair), ("skin", True if skin else None)) if v is not None}
    _options(Path(out), target, options)
    return {
        **_proof(target, slot, folder / written[0], options),
        **({"pose": "t" if sleeves is not None else "a", "source_triangles": data["source_triangles"]} if whole else {}),
        "textures": written,
        "material": sorted(set(kinds)),
        "placed": placed,
        "weights": how,
        "notes": notes + (log or []),
    }


def _uvs(p: dict, where: tuple, shared: bool, notes: list) -> None:
    uv = [(u, 1 - v) for u, v in p["uvs"]]
    if shared and uv:
        du, dv = math.floor(min(u for u, _ in uv) + 1e-3), math.floor(min(v for _, v in uv) + 1e-3)
        uv = [(u - du, v - dv) for u, v in uv]
        if max(max(u, v) for u, v in uv) > 1.01:
            text = (
                "a material repeats its texture; repeated textures cannot be put together into one, so it is cut off: bake the "
                "materials into one texture in Blender"
            )
            if text not in notes:
                notes.append(text)
        x, y, w = where
        uv = [(x + max(0.001, min(0.999, u)) * w, y + max(0.001, min(0.999, v)) * w) for u, v in uv]
    p["uvs"] = uv


def _geometry(p: dict, slot: str, kind: str, reference, own_rig: bool, heels: bool) -> ydd.Geometry:
    points, normals = p["positions"], p["normals"]
    if names.is_prop(slot):
        a, b = skeleton.to_prop(slot, points, normals)
        return ydd.Geometry(kind, a, b, p["uvs"], p["triangles"])
    if own_rig:
        ix = skeleton.index()
        rows = [[(ix[g], w) for g, w in row if g in ix] or [(ix["SKEL_Spine3"], 1.0)] for row in p["groups"]]
    elif reference:
        ix, swap = skeleton.index(), skeleton.HEELS if heels else {}
        rows = [[(ix[swap.get(b, b)], w) for b, w in reference.at(q, n).items()] for q, n in zip(points, normals)]
    else:
        rows = skeleton.weights(slot, points, p["triangles"], heels)
    return _mapped(ydd.Geometry(kind, points, normals, p["uvs"], p["triangles"], rows))


def _mapped(g: ydd.Geometry) -> ydd.Geometry:
    """Second UV set per triangle corner: one zone per triangle and no jump from 1 to 0 inside a triangle."""
    keep: dict = {}
    order, uv2, tri = [], [], []
    strongest = [max(row, key=lambda x: x[1])[0] for row in g.weights]
    for t in range(0, len(g.triangles), 3):
        corners = g.triangles[t : t + 3]
        zones = [skeleton.zone(strongest[c]) for c in corners]
        zone = max(zones, key=zones.count)
        spots = [skeleton.zone_uv(g.positions[c], zone) for c in corners]
        first = spots[0][0]
        for c, (u, v) in zip(corners, spots):
            spot = (round(u - round(u - first), 4), round(v, 4))
            i = keep.setdefault((c, spot), len(order))
            if i == len(order):
                order.append(c)
                uv2.append(spot)
            tri.append(i)
    return ydd.Geometry(
        g.material, *[[column[c] for c in order] for column in (g.positions, g.normals, g.uvs)], tri, [g.weights[c] for c in order], uv2
    )


def _merged(geos: list) -> list:
    """One geometry per material kind: fewer draw calls."""
    out: dict = {}
    for g in geos:
        o = out.get(g.material)
        if o is None or len(o.positions) + len(g.positions) > 65535:
            out[g.material if o is None else f"{g.material} {len(out)}"] = g
            continue
        base = len(o.positions)
        o.positions, o.normals, o.uvs = o.positions + g.positions, o.normals + g.normals, o.uvs + g.uvs
        o.triangles = list(o.triangles) + [i + base for i in g.triangles]
        if o.weights is not None:
            o.weights, o.uvs2 = o.weights + g.weights, o.uvs2 + g.uvs2
    order = list(ydd.MATERIALS)
    return sorted(out.values(), key=lambda g: order.index(g.material))


def _options(out: Path, target: Path, options: dict) -> None:
    """Keep heels and the like where `clothing build` finds them."""
    spec, key = out / "clothing.json", target.relative_to(out).as_posix()
    data = load_json(spec) if spec.is_file() else {}
    items = data.setdefault("items", {})
    if options or key in items:
        items[key] = {**items.get(key, {}), **options}
        save_json(spec, data, indent=1)


def _proof(target: Path, slot: str, texture: Path, options: dict) -> dict:
    """Read the file back and check it like any other."""
    item: Item = _item(slot, target, [texture], bool(options.get("skin")), target.name)
    if options.get("heels"):
        item.row.mods = (0.0, 0.0, 0.0, 0.0, float(options["heels"]))
    d = rsc.drawables(target)[0]
    return {
        "file": str(target),
        "slot": slot,
        "triangles": {lod: sum(g.triangles for g in gs) for lod, gs in d.lods.items()},
        "vertices": sum(g.vertex_count for g in d.lods["high"]),
        "bones": len(bones_of(d)),
        "findings": check.model(target, item),
    }


def bones_of(d: rsc.Drawable) -> set:
    return {
        g.bones[b]
        for g in d.lods["high"]
        if g.skinned
        for m in [g.vertices()]
        for ws, bs in zip(m.columns["BlendWeights"], m.columns["BlendIndices"])
        for w, b in zip(ws, bs)
        if w
    }
