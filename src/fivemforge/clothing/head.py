"""Freemode component 0 from a fitted mesh or a diffuse map for the indexed head."""

from __future__ import annotations

import math
import re
import shutil
import tempfile
from pathlib import Path

from .. import blend, pictures, place, vanilla
from ..resources import Resource
from ..util import ForgeError, save_json
from . import body, check, images, model, names, pack, rsc, skeleton, work


def _base(ped: str) -> Path:
    key = f"{names.PEDS[ped]}^{names.model('head', body.BARE[ped]['head'], True)}"
    record = vanilla.file(key, "ydd") if vanilla.ready() else None
    if record:
        at = record["at"]
        try:
            path = place.fetch([at]).get(at)
        except StopIteration:  # The archive moved since the game was indexed.
            path = None
        if path:
            return path
    raise ForgeError(
        f"no indexed base head {key}.ydd for this texture",
        "index the installed game or supply a head mesh with its own materials",
        next="fivemforge vanilla index",
    )


def _preview(drawable: rsc.Drawable, texture: Path, out: Path) -> tuple[str, list]:
    """Frame the component alone, including both profiles, the neck opening and two skinned poses."""
    parts = []
    for g in drawable.lods["high"]:
        mesh = g.vertices()
        rows = body.rows_of(g, mesh)
        if not rows or not all(rows) or "TexCoord0" not in mesh.columns:
            raise ForgeError("the head needs weights and a UV map", "check the model in Blender and export it again")
        parts.append((mesh.columns["Position"], rows, mesh.columns["TexCoord0"], list(mesh.indices), drawable.shaders[g.shader].bucket))
    lo, hi = skeleton.bounds([p for points, *_ in parts for p in points])
    centre = [(a + b) / 2 for a, b in zip(lo, hi)]
    views = [
        ("front", 0, 0, 0),
        ("profile", 90, 0, 0),
        ("back", 180, 0, 0),
        ("profile", -90, 0, 0),
        ("above", 0, 90, 0),
        ("below", 0, -90, 0),
        ("turn -45", 0, 0, -45),
        ("turn +45", 0, 0, 45),
    ]
    figures, radius = [], 0.0
    with tempfile.TemporaryDirectory(prefix="forge-head-") as td:
        png = images.load(texture).save(Path(td) / "diffuse.png")
        for i, (label, turn, pitch, yaw) in enumerate(views):
            meshes = []
            q = skeleton.turn((1, 0, 0), pitch)
            for points, rows, uvs, triangles, bucket in parts:
                posed = skeleton.skin(points, rows, {"SKEL_Head": ((0, 0, 1), yaw)}) if yaw else points
                at = [skeleton.rotate(q, tuple(v - c for v, c in zip(p, centre))) for p in posed]
                radius = max(radius, max(abs(v) for p in at for v in p))
                meshes.append({"positions": at, "uvs": uvs, "triangles": triangles, "texture": str(png), "alpha": bucket in (1, 2, 3)})
            figures.append({"label": label, "turn": turn, "row": i // 4, "meshes": meshes, "dummy": []})
        if not radius or not math.isfinite(radius):
            raise ForgeError("the head has no measurable size", "use a mesh with volume")
        scene = Path(td) / "scene.json"
        save_json(scene, {"height": 640, "low": -1.06 * radius, "high": 1.06 * radius, "step": 2.18 * radius, "figures": figures})
        rendered = blend.run("clothing_render.py", {"scene": str(scene), "out": str(out.resolve())}, need=False)
    if not out.is_file():
        raise ForgeError("Blender drew no head preview", "check the Blender installation", next="fivemforge doctor")
    return pictures.sign(out), rendered.get("blender_warnings", [])


def make(
    source: Path,
    gender: str,
    out: Path,
    *,
    name: str = "custom_head",
    scale: float = 1.0,
    move: tuple = (0.0, 0.0, 0.0),
    turn: str = "",
    weights_from: Path | None = None,
    size: int = 1024,
    fmt: str = "auto",
) -> dict:
    """Build in an empty staging directory. The caller publishes the completed tree."""
    source, out = Path(source), Path(out)
    pack.check_name(name)
    if re.fullmatch(r"work|con|prn|aux|nul|(?:com|lpt)[1-9]", name):
        raise ForgeError(f"{name!r} is reserved", "choose another pack name, for example custom_head")
    if gender not in ("male", "female"):
        raise ForgeError(f"unknown ped {gender!r}", "use --ped male or --ped female")
    if not source.is_file() or source.suffix.lower() not in model.FORMATS | names.IMAGES:
        raise ForgeError(f"no supported head file at {source}", "supply a mesh such as head.glb or a UV-aligned diffuse map such as face.png")
    if size < 4 or size > 2048 or size & (size - 1):
        raise ForgeError(f"invalid texture size {size}", "use a power of two from 4 to 2048")
    if fmt not in ("auto", "BC1", "BC3", "BC7"):
        raise ForgeError(f"unknown compression {fmt!r}", "use auto, BC1, BC3 or BC7")
    if scale <= 0 or len(move) != 3 or not all(math.isfinite(v) for v in (scale, *move)):
        raise ForgeError("invalid head transform", "use a positive finite scale and three finite offsets in metres")
    ped, loose, resource = names.PED_WORD[gender], out / "work", out / name
    folder = loose / gender / "head"
    target = folder / "face.ydd"
    limits = ["Inspect neck fit, facial expressions, head blend and overlays in a game client. The preview shows the component alone."]
    notes = []
    if source.suffix.lower() in names.IMAGES:
        if scale != 1 or any(move) or turn or weights_from:
            raise ForgeError("an image uses the original head unchanged", "only use scale, move, turn and weights-from with a mesh")
        base = _base(ped)
        img = images.load(source)
        sides = tuple(images._power(n, size) for n in (img.width, img.height))
        if sides != (img.width, img.height):
            img = images.load(source, sides)
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(base, target)
        img.save(folder / "face_a.png")
        details = {"input": "texture", "base": names.model("head", body.BARE[ped]["head"], True), "weights": "original base head"}
        limits.append("The image must already match the base head UV map. A portrait cannot reconstruct a face or change its shape.")
    else:
        if weights_from and (not Path(weights_from).is_file() or Path(weights_from).suffix.lower() != ".ydd"):
            raise ForgeError(f"no weight reference at {weights_from}", "pass --weights-from with a skinned head .ydd")
        made = model.make(source, "head", gender, loose, "face", scale=scale, move=move, turn=turn, weights_from=weights_from, size=size)
        notes.extend(made["notes"])
        weights = made["weights"]
        if not weights_from and weights != "the bones in the file":
            weights = "automatic head and neck weights by height"
            limits.append("Automatic weights do not create a facial rig. Supply a rigged mesh or --weights-from for finer movement.")
        details = {"input": "mesh", "placed": made["placed"], "weights": weights, "material": made["material"]}

    save_json(loose / "clothing.json", {"name": name, "items": {target.relative_to(loose).as_posix(): {"skin": True}}}, indent=2)
    loose_files = pack.scan(loose)
    work.usable(loose_files)
    built = pack.write(pack.arrange(loose_files.items, name), resource, name, fmt=fmt)
    found = pack.read(resource)
    findings = check.structure(found, Resource(resource)) + check.editions(resource)
    deep, counts = check.contents(found.items)
    findings.extend(deep)
    if len(found.collections) != 1 or len(found.items) != 1 or found.items[0][0] != names.PEDS[ped]:
        raise ForgeError("the head collection did not round-trip", "check its name and clothing metadata")
    item = found.items[0][1]
    if item.slot != "head" or not item.raced or not item.model or len(item.textures) != 1 or not item.textures[0]:
        raise ForgeError("the head or its texture is missing from component 0", "check the clothing metadata and streamed files")
    if any(f["level"] == "error" for f in findings):
        first = next(f for f in findings if f["level"] == "error")
        raise ForgeError(first["message"], first.get("fix") or "check the head mesh and texture", findings=findings)
    drawable = rsc.drawables(item.model)[0]
    tex = rsc.textures(item.textures[0])[0]
    preview, warnings = _preview(drawable, item.textures[0], out / "preview.png")
    spec = out / "look.json"
    choice = {"collection": found.collections[0].name, "localIndex": 0, "texture": 0}
    save_json(spec, {"gender": gender, "packs": ["./" + name], "head": choice}, indent=2)
    return {
        "ok": True,
        "gender": gender,
        "slot": "head",
        "head": choice,
        **details,
        "work": str(loose),
        "resource": str(resource),
        "spec": str(spec),
        "preview": preview,
        "model": str(item.model),
        "texture": str(item.textures[0]),
        "triangles": {lod: sum(g.triangles for g in gs) for lod, gs in drawable.lods.items()},
        "bones": len(model.bones_of(drawable)),
        "diffuse": {"width": tex.width, "height": tex.height, "format": tex.format, "mips": tex.mips},
        "checks": {**counts, **check.summary(findings)},
        "findings": findings,
        "notes": notes + built["notes"] + found.notes + warnings,
        "limits": limits,
    }
