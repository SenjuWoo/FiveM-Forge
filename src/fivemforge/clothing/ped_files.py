"""Packed add-on ped resources: one mesh or a resolved freemode look in name.yft, name.ydd, name.ytd, name.ymt and peds.meta.

    from_mesh(mesh, name, gender, out, ...)        one textured standing mesh -> packed ped with the freemode skeleton and body weights
    bake(parts, model, name, out, edition)         resolved look parts -> packed ped with only those parts and props
    preview(parts, png, model)                     contact sheet of the pieces, on the body of the installed game when it is indexed
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from .. import blend, pictures, place, rage, vanilla
from ..resources import Resource
from ..util import ForgeError, joaat, save_json, write_text
from . import appearance, body, images, look, model, names, pack, peds, rsc, skeleton, ydd, ymt

GUIDE = "fivemforge guide ped-create"
PARTS = ("head", "uppr", "lowr", "feet")


def _sex(model_name: str) -> str:
    sex = next((k for k, v in names.PEDS.items() if v == model_name), None)
    if not sex:
        raise ForgeError(f"unknown freemode model {model_name!r}", "use mp_m_freemode_01 or mp_f_freemode_01", next=GUIDE)
    return sex


def _template(sex: str) -> tuple[Path, list[Path]]:
    """The freemode skeleton and the four bare body weight sources from the indexed game."""
    if not vanilla.ready():
        raise ForgeError(
            "the game is not indexed yet", "index the installed GTA V Legacy: the freemode skeleton and body weights come from it",
            next="fivemforge vanilla index",
        )
    ped = names.PEDS[sex]
    yft = vanilla.file(ped, "yft")
    refs = {s: vanilla.file(f"{ped}^{names.model(s, body.BARE[sex][s], True)}", "ydd") for s in PARTS}
    if not yft or not all(refs.values()):
        raise ForgeError(f"no freemode skeleton for {ped} in the game index", "refresh the game index", next="fivemforge vanilla index")
    ats = [yft["at"], *(r["at"] for r in refs.values())]
    try:
        got = place.fetch(ats)
    except (OSError, StopIteration) as e:
        raise ForgeError("cannot take the freemode files out of the game", "refresh the game index", next="fivemforge vanilla index") from e
    paths = [got.get(at) for at in ats]
    if not all(paths):
        raise ForgeError("the freemode files are missing from the game", "refresh the game index", next="fivemforge vanilla index")
    return paths[0], paths[1:]


def _raced(part: appearance.Part) -> bool:
    """Whether the piece shows the player's own skin; the game marks those files _r and their textures _whi."""
    n = names.parse(Path(part.model).stem)
    if n and n.kind == "model" and n.raced is not None:
        return n.raced
    if part.texture:
        found = rsc.textures(part.texture)
        if found:
            low = found[0].name.lower()
            if low.endswith("_whi"):
                return True
            if low.endswith("_uni"):
                return False
    return False


def _buckets(d: rsc.Drawable) -> int:
    mask = 0
    for geoms in d.lods.values():
        for g in geoms:
            mask |= 1 << (d.shaders[g.shader].bucket if g.shader < len(d.shaders) else 0)
    return mask


def _row(slot: str, raced: bool, count: int, d: rsc.Drawable) -> ymt.Row:
    return ymt.Row([(1 if raced else 0, 255)] * count, mask=1 | _buckets(d) & 0b1110 | (16 if raced else 0))


def _prop_row(slot: str, count: int, d: rsc.Drawable) -> ymt.Prop:
    return ymt.Prop(
        [(0, 0, i, 0, 0, 255) for i in range(count)],
        prop_flags=pack.PROP_FLAGS.get(slot, 0),
        render_flags=_buckets(d) >> 1 & 1,
    )


def _material(d: rsc.Drawable, g: rsc.Geometry) -> str:
    if g.shader < len(d.shaders):
        s = d.shaders[g.shader]
        for kind, pair in ydd.MATERIALS.items():
            if any(joaat(t[0]) == s.name and t[2] == s.bucket for t in pair):
                return kind
    return "cloth"


def _geometries(d: rsc.Drawable) -> dict:
    """The drawables's LODs as the forge writes them: vertex arrays, weights and the material each part uses."""
    if not d.lods:
        raise ForgeError("a piece has no geometry", "check the model in fivemforge clothing check")
    top = d.lods.get("high") or next(iter(d.lods.values()))
    mats = [_material(d, g) for g in top]
    lods = {}
    for lod, geoms in d.lods.items():
        rows = []
        for i, g in enumerate(geoms):
            mesh = g.vertices()
            c, n = mesh.columns, g.vertex_count
            rows_left = body.rows_of(g, mesh)
            rows.append(
                ydd.Geometry(
                    mats[i] if i < len(mats) else mats[-1],
                    [tuple(p) for p in c["Position"]],
                    [tuple(p) for p in c.get("Normal", [(0.0, 0.0, -1.0)] * n)],
                    [tuple(p) for p in c.get("TexCoord0", [(0.0, 0.0)] * n)],
                    list(mesh.indices),
                    weights=[[(b % ydd.BONES, w) for b, w in row] for row in rows_left] if rows_left is not None else None,
                    uvs2=[tuple(p) for p in c["TexCoord1"]] if "TexCoord1" in c else None,
                    colours=[tuple(p) for p in c["Colour0"]] if "Colour0" in c else None,
                    sway=[tuple(p) for p in c["Colour1"]] if "Colour1" in c else None,
                )
            )
        lods[lod] = rows
    return lods


def _flat(folder: Path, kind: str, colour: tuple, name: str) -> Path:
    with tempfile.TemporaryDirectory(prefix="forge-ped-flat-") as td:
        png = images.blank(4, 4, colour).save(Path(td) / f"flat_{kind}.png")
        return images.encode(png, folder, name, "BC1", 1024)


def _write_ydd(out: Path, drawables: list[tuple[str, dict]]) -> None:
    """One DrawableDictionary holding every (name, lods) item, each with 4x4 neutral normal and specular maps."""
    out = Path(out)
    with tempfile.TemporaryDirectory(prefix="forge-ped-ydd-") as td:
        td, folder = Path(td), Path(td) / out.stem
        items = []
        for name, lods in drawables:
            tex = ydd.texture_names(name)
            embedded = "".join(
                images.texture_xml(tex[kind], _flat(folder, kind, colour, tex[kind]), kind)
                for kind, colour in (("normal", (128, 128, 255, 255)), ("specular", (40, 90, 0, 0)))
            )
            text = ydd.xml(name, lods, tex, embedded)
            items.append(text[text.find("<Item>") : text.rfind("</Item>") + 7])
        src = td / f"{out.stem}.ydd.xml"
        src.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<DrawableDictionary>' + "".join(items) + "</DrawableDictionary>\n", encoding="utf-8")
        got = rage.to_bin(src, out)
    if got.get("not_imported"):
        raise ForgeError(f"{out.name}: the converter dropped {got['not_imported'][:3]}", "report this: the forge wrote a field the format does not have")


def _write_ytd(out: Path, jobs: list[tuple[Path, str]], fmt: str = "auto") -> None:
    """One texture dictionary with every (image or .ytd, texture name) job, encoded like game clothing."""
    out = Path(out)
    with tempfile.TemporaryDirectory(prefix="forge-ped-ytd-") as td:
        td, folder = Path(td), Path(td) / out.stem
        items = []
        for source, name in jobs:
            items.append(images.texture_xml(name, images.encode(source, folder, name, fmt, 2048)))
        xml = td / f"{out.name}.xml"
        xml.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<TextureDictionary>' + "".join(items) + "</TextureDictionary>\n", encoding="utf-8")
        got = rage.to_bin(xml, out)
    if got.get("not_imported"):
        raise ForgeError(f"{out.name}: the converter dropped {got['not_imported'][:3]}", "report this: the forge wrote a field the format does not have")


def _resource(out: Path, name: str, gender: str, props: bool, edition: str) -> dict:
    rows = [{"model": name, "kind": "packed", "gender": gender, "props": props}]
    write_text(out / "peds.meta", peds.meta_xml([peds.entry(name, gender, props, False)]))
    write_text(out / "fxmanifest.lua", peds.manifest(rows, edition))
    save_json(out / "peds.json", {"peds": rows}, indent=1)
    if edition != "legacy":
        pack.enhance(out / "stream", out / "stream_enhanced")
    findings = []
    for e in (("legacy", "enhanced") if edition == "both" else (edition,)):
        found, _models = peds.check(Resource(out), e == "enhanced", deep=True)
        findings += found
    errors = [f for f in findings if f["level"] == "error"]
    if errors:
        raise ForgeError(errors[0]["message"], errors[0].get("fix") or "check the generated ped files", findings=findings)
    return {"findings": len(findings)}


def from_mesh(
    mesh: Path,
    name: str,
    gender: str,
    out: Path,
    edition: str = "legacy",
    pose: str = "auto",
    *,
    scale: float = 1.0,
    move: tuple = (0.0, 0.0, 0.0),
    turn: str = "",
    weights_from: Path | None = None,
    size: int = 1024,
    fmt: str = "auto",
) -> dict:
    """A whole character mesh in fit and weights of the freemode body of its gender, as a packed add-on ped resource."""
    out = Path(out)
    sex = names.PED_WORD[gender]
    yft, references = _template(sex)
    with tempfile.TemporaryDirectory(prefix="forge-ped-") as td:
        drawable = names.model("uppr", 0)
        made = model.make(
            Path(mesh), "uppr", gender, Path(td), drawable, weights_from=weights_from or references,
            scale=scale, move=move, turn=turn, pose=pose, size=size, force=True, whole=True,
        )
        source, png = Path(made["file"]), Path(made["file"]).parent / made["textures"][0]
        texture = names.texture("uppr", 0, False)
        stream = out / "stream"
        stream.mkdir(parents=True, exist_ok=True)
        (stream / f"{name}.yft").write_bytes(yft.read_bytes())
        (stream / f"{name}.ydd").write_bytes(source.read_bytes())
        _write_ytd(stream / f"{name}.ytd", [(png, texture)], fmt)
        d = rsc.drawables(stream / f"{name}.ydd")[0]
        v = ymt.Variation("")
        v.components[names.slot_id("uppr")] = [_row("uppr", False, 1, d)]
        ymt.write(ymt.variation_xml(v), stream / f"{name}.ymt")
        checked = _resource(out, name, gender, False, edition)
        shown = preview([appearance.Part("uppr", stream / f"{name}.ydd", png)], out / "preview.png", names.PEDS[sex], with_body=False)
    return {
        "ok": True,
        "resource": str(out),
        "kind": "packed",
        "model": name,
        "gender": gender,
        "pose": made.get("pose", "a"),
        "bones": made["bones"],
        "triangles": made["triangles"],
        "weights": made["weights"],
        "material": made["material"],
        "files": sorted(p.name for p in stream.iterdir() if p.is_file()),
        "checks": checked,
        "preview": shown["preview"],
        "notes": made["notes"],
        "next": [
            f"fivemforge ped check {out}",
            f"fivemforge ped info {out}",
            GUIDE,
        ],
    }


def bake(parts: list[appearance.Part], model_name: str, name: str, out: Path, edition: str = "legacy") -> dict:
    """Resolved look parts and props into a packed add-on ped: chosen pieces only, row 0 of each slot they use."""
    out = Path(out)
    sex = _sex(model_name)
    gender = "female" if sex == "f" else "male"
    yft, _refs = _template(sex)
    stream = out / "stream"
    stream.mkdir(parents=True, exist_ok=True)
    (stream / f"{name}.yft").write_bytes(yft.read_bytes())
    v = ymt.Variation("")
    comps, props_map, slots, prop_slots = [], [], {}, {}
    for part in parts:
        d = rsc.drawables(part.model)[0]
        if names.is_prop(part.slot):
            job = (part.texture, names.texture(part.slot, 0, 0)) if part.texture else None
            props_map.append((part.slot, names.model(part.slot, 0), _geometries(d), job, d))
            prop_slots[part.slot] = 1
        else:
            raced = _raced(part)
            job = (part.texture, names.texture(part.slot, 0, 0, raced)) if part.texture else None
            comps.append((part.slot, names.model(part.slot, 0, raced), _geometries(d), job, d, raced))
            slots[part.slot] = 1
    if comps:
        _write_ydd(stream / f"{name}.ydd", [(dn, lods) for slot, dn, lods, job, d, raced in comps])
        jobs = [(job[0], job[1]) for slot, dn, lods, job, d, raced in comps if job]
        if jobs:
            _write_ytd(stream / f"{name}.ytd", jobs)
        for slot, dn, lods, job, d, raced in comps:
            v.components[names.slot_id(slot)] = [_row(slot, raced, 1 if job else 0, d)]
    if props_map:
        _write_ydd(stream / f"{name}_p.ydd", [(dn, lods) for slot, dn, lods, job, d in props_map])
        jobs = [(job[0], job[1]) for slot, dn, lods, job, d in props_map if job]
        if jobs:
            _write_ytd(stream / f"{name}_p.ytd", jobs)
        for slot, dn, lods, job, d in props_map:
            v.props[names.slot_id(slot)] = [_prop_row(slot, 1 if job else 0, d)]
    ymt.write(ymt.variation_xml(v), stream / f"{name}.ymt")
    checked = _resource(out, name, gender, bool(props_map), edition)
    return {
        "ok": True,
        "model": name,
        "kind": "packed",
        "resource": str(out),
        "gender": gender,
        "components": slots,
        "props": prop_slots,
        "files": sorted(p.name for p in stream.iterdir() if p.is_file()),
        "checks": checked,
        "next": [f"fivemforge ped check {out}", f"fivemforge ped info {out}", f"ensure {out.name} in server.cfg"],
    }


def preview(parts: list[appearance.Part], out: Path, model_name: str = names.PEDS["m"], with_body: bool = True) -> dict:
    """A contact sheet of the pieces from every side and in two skinned poses, on the installed game's body when it is indexed."""
    out = Path(out)
    sex = _sex(model_name)
    with tempfile.TemporaryDirectory(prefix="forge-look-") as td:
        td = Path(td)
        pieces, points = [], []
        for part in parts:
            d = rsc.drawables(part.model)[0]
            geos = d.lods.get("high") or next(iter(d.lods.values()))
            texture = str(images.load(part.texture).save(td / f"{part.slot}.png")) if part.texture else ""
            for g in geos:
                m = g.vertices()
                at, rows = list(m.columns["Position"]), body.rows_of(g, m)
                if rows is None and names.is_prop(part.slot) and part.slot in skeleton.PROP_BONE:
                    at = skeleton.from_prop(part.slot, at)
                    rows = [[(skeleton.index()[skeleton.PROP_BONE[part.slot]], 1.0)]] * len(at)
                bucket = d.shaders[g.shader].bucket if g.shader < len(d.shaders) else 0
                points += at
                pieces.append((at, rows, m.columns.get("TexCoord0") or [(0.0, 0.0)] * len(at), list(m.indices), bucket, texture))
        lined = []
        on_game = with_body and vanilla.ready()
        if on_game:
            covered = {p.slot for p in parts}
            for slot, meshes in body.parts(sex, 15).items():
                if slot in covered:
                    continue
                lined += list(meshes)
        views = [
            ("front", 0, None),
            ("side", -90, None),
            ("back", 180, None),
            ("side", 90, None),
            ("arms up", 20, skeleton.POSES["arms"]),
            ("step", 40, skeleton.POSES["step"]),
        ]
        figures, every = [], []
        for i, (label, turn, pose) in enumerate(views):
            meshes = []
            for at, rows, uvs, triangles, bucket, texture in pieces:
                moved = skeleton.skin(at, rows, pose) if pose and rows else at
                every += moved
                meshes.append({"positions": moved, "uvs": uvs, "triangles": triangles, "texture": texture, "alpha": bucket in (1, 2, 3)})
            bare = []
            for at, rows, triangles in lined:
                moved = skeleton.skin(at, rows, pose) if pose and rows else at
                every += moved
                bare.append({
                    "positions": moved,
                    "triangles": triangles,
                    "bones": [skeleton.name(max(row, key=lambda x: x[1])[0]) for row in rows],
                })
            figures.append({
                "label": label, "turn": turn, "row": i // 3, "meshes": meshes, "body": bare,
                "dummy": look._dummy(pose or {}) if with_body and not bare and not on_game else [],
            })
        if not every:
            raise ForgeError("the look has no geometry to draw", "choose pieces that exist", next=GUIDE)
        lo, hi = skeleton.bounds(every)
        low, high = lo[2] - 0.04, hi[2] + 0.04
        widest = max(max(abs(v) for v in (*lo[:2], *hi[:2])), 0.16)
        scene = {"height": 640, "low": low, "high": high, "step": max(widest * 2.15, 1.1), "figures": figures}
        file = td / "scene.json"
        file.write_text(json.dumps(scene), encoding="utf-8")
        out.parent.mkdir(parents=True, exist_ok=True)
        blend.run("clothing_render.py", {"scene": str(file), "out": str(out.resolve())}, need=False)
    if not out.is_file():
        raise ForgeError("Blender drew no preview", "fivemforge doctor", next="fivemforge doctor")
    return {"preview": pictures.sign(out), "on": (f"the {'female' if sex == 'f' else 'male'} body of the installed game" if lined else "the chosen pieces alone")}
