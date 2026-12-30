"""asset import: what was changed in an export folder goes back into the game file.

Each object and each material of the mesh is compared with the original. What is the same stays as it was, to the last digit; what changed
gets new triangles in the old shader, and what a mesh file cannot carry (light in the vertices, wind, second UV map, tangents) comes from
the nearest old vertex. Pictures that changed are encoded in the format of the old ones.
"""
from __future__ import annotations

import re
import shutil
import tempfile
from collections import Counter
from pathlib import Path

from .. import blend, place, rage, reload
from ..clothing import images as pixels
from ..maps.drawable import Shader
from ..util import ForgeError, which
from . import export, glb, images, quoted
from .mesh import LEVELS, Model, Surface, pair, same

FORMAT = {"D3DFMT_DXT1": "BC1", "D3DFMT_DXT3": "BC3", "D3DFMT_DXT5": "BC3", "D3DFMT_ATI1": "BC4", "D3DFMT_ATI2": "BC5", "D3DFMT_BC7": "BC7"}


def plain(name: str) -> str:
    """The name without the .001 that Blender puts behind a copy."""
    return re.sub(r"\.\d{3}$", "", name)


def source(given: Path) -> tuple[Path, Path, dict, str]:
    """-> (folder, mesh file, note, what was chosen)"""
    given = Path(given).resolve()
    folder = given if given.is_dir() else given.parent
    if not given.exists():
        raise ForgeError(f"no such file or folder: {given}", "the folder that asset export made")
    note = export.note_of(folder)
    if given.is_file():
        if given.suffix.lower() not in (".glb", ".gltf", ".blend", ".fbx", ".obj"):
            raise ForgeError(f"{given.name} is no mesh file", "glb, gltf, blend, fbx or obj, or the folder itself")
        return folder, given, note, ""
    first = folder / note["mesh"]
    others = [f for f in folder.iterdir() if f.suffix.lower() in (".glb", ".gltf", ".blend", ".fbx", ".obj") and f != first]
    changed = [f for f in others if not re.search(r"\.blend\d$", f.name)]
    if first.is_file() and export.sha(first) != note["mesh_sha256"] or not changed:
        if not first.is_file():
            raise ForgeError(f"{note['mesh']} is gone from {folder}", "save your mesh there, or name the file")
        return folder, first, note, f"{', '.join(f.name for f in changed)} was not used: name it to use it" if changed else ""
    newest = max(changed, key=lambda f: f.stat().st_mtime)
    return folder, newest, note, f"{newest.name} was taken: it is the one you saved"


def surfaces(scene: glb.Scene, model: Model, note: dict) -> tuple[dict, dict, list]:
    """What the mesh file holds, as {(object name, material key): Surface}. -> (surfaces, new materials, notes)"""
    known, out, fresh, notes = note["objects"], {}, {}, []
    bones = {}
    for d in {v[0] for v in known.values()}:
        bones[d] = {b.name: i for i, b in enumerate(model.bones(d))}
        bones[d].update({f"{b.name}#{i}": i for i, b in enumerate(model.bones(d))})
        bones[d].update({f"bone_{i}": i for i in range(1024)})
    names = sorted(known, key=len, reverse=True)
    lost_bones: Counter = Counter()
    for m in scene.meshes:
        title = plain(m.node)
        home = next((n for n in names if title == n), None) or next((n for n in names if title.startswith(n)), None)
        if home is None:
            home = _host(m, note)
            notes.append(f"{m.node} is new: it became part of {home}")
        drawable = known[home][0]
        material = scene.materials[m.material] if m.material is not None and m.material < len(scene.materials) else None
        key = _known(material["name"], note["materials"]) if material else None
        if key is None or key[0] != drawable and not _shares(model, key[0], drawable):
            label = material["name"] if material else "no material"
            fresh.setdefault((drawable, label), material)
            slot: object = label
        else:
            slot = key[1]
        s = out.setdefault((home, slot), Surface([], [], [], [], source=[]))
        base = len(s.points)
        s.points += [glb.to_game(p) for p in m.points]
        normals = m.normals or glb.smooth_normals(m.points, m.triangles)
        s.normals += [glb.to_game(n) for n in normals]
        s.uvs += m.uvs[0] if m.uvs else [(0.0, 0.0)] * len(m.points)
        if len(m.uvs) > 1 and (base == 0 or s.uvs2):
            s.uvs2 = (s.uvs2 or []) + m.uvs[1]
        else:
            s.uvs2 = None
        s.triangles += [i + base for i in m.triangles]
        group = model.groups[home]
        if group.skinned:
            table, rows = bones[drawable], []
            for row in m.weights or [[] for _ in m.points]:
                kept = [(table[b], w) for b, w in row if b in table]
                lost_bones.update(b for b, _ in row if b not in table)
                rows.append(kept)
            s.weights = (s.weights or []) + rows
        ids = m.own.get("_FORGE_ID")
        s.source += [round(x) if abs(x - round(x)) < 1e-3 else None for x in ids] if ids and isinstance(ids[0], (int, float)) else [None] * len(m.points)
    if lost_bones:
        notes.append(f"bones that the game does not have were left out: {', '.join(n for n, _ in lost_bones.most_common(6))}")
    return out, fresh, notes


def _known(name: str, table: dict):
    """The number of an exported material. Some programs cut long names, or write other signs for spaces and points."""
    if plain(name) in table:
        return table[plain(name)]
    bare = lambda n: re.sub(r"[^a-z0-9]+", "_", plain(n).lower())  # noqa: E731
    hits = [v for n, v in table.items() if min(len(bare(n)), len(bare(name))) > 11 and (bare(n).startswith(bare(name)) or bare(name).startswith(bare(n)))]
    return hits[0] if len(hits) == 1 else None


def _shares(model: Model, a: int, b: int) -> bool:
    return model._homes[a] is model._homes[b]


def _host(m: glb.Mesh, note: dict) -> str:
    """The object a new part joins: the one it hangs below, else the first."""
    for up in m.parents:
        if plain(up) in note["objects"]:
            return plain(up)
        for n in note["objects"]:
            if n.endswith("." + plain(up)):
                return n
    return next(iter(note["objects"]))


def settle(s: Surface, old: Surface | None) -> bool:
    """Finds the old vertex behind each new one, and lends weights to vertices without any. True when nothing changed at all."""
    if old is None or not len(old):
        s.source = [None] * len(s)
        return False
    count = Counter(x for x in s.source if x is not None)
    if len(count) < len(s) * 0.5 or any(not 0 <= x < len(old) for x in count):
        s.source = pair(s, old)      # numbers of another export, or none
    else:
        s.source = pair(s, old, s.source)
    if s.weights is not None and old.weights:
        s.weights = [w or old.weights[i] for w, i in zip(s.weights, s.source)]
    if len(s.triangles) != len(old.triangles):
        return False
    odd = [(i, k) for i, k in enumerate(s.source) if not same(s, i, old, k)]
    if len(odd) > max(2, len(s) // 500):
        return False
    for i, k in odd:  # Blender cannot keep the normal of a vertex without a real surface around it
        was, s.normals[i] = s.normals[i], old.normals[k]
        if not same(s, i, old, k):
            s.normals[i] = was
            return False

    def corners(t: list, name) -> Counter:
        out: Counter = Counter()
        for i in range(0, len(t), 3):
            a, b, c = (name(x) for x in t[i:i + 3])
            out[min((a, b, c), (b, c, a), (c, a, b))] += 1  # where a triangle begins does not matter
        return out
    spot = [(tuple(round(v, 4) + 0.0 for v in p), tuple(round(v, 3) + 0.0 for v in uv)) for p, uv in zip(old.points, old.uvs)]
    return corners(s.triangles, lambda x: spot[s.source[x]]) == corners(old.triangles, lambda x: spot[x])


class Changes:
    """What happened to the parts, for the answer."""

    def __init__(self):
        self.same, self.changed, self.removed, self.added, self.notes = [], [], [], [], []
        self.kept_vertices = self.new_vertices = 0
        self.shaders: dict = {}  # (drawable, name of a new material) -> its shader


def take(model: Model, scene: glb.Scene, note: dict, tex: Path, level: str | None = None, shaders: dict | None = None) -> Changes:
    """Puts the meshes of the scene into the model. `level`: they are a reduced copy for this level, `shaders` those of the first time."""
    told = Changes()
    found, fresh, told.notes = surfaces(scene, model, note)
    first = list(note["objects"])
    told.shaders = shaders or {}
    for (drawable, label), material in fresh.items():
        if (drawable, label) not in told.shaders:
            told.shaders[(drawable, label)] = new_shader(model, drawable, label, material, scene, tex, told)
    gone = []
    for name in first:
        group = model.groups[name] if level is None else _sister(model, model.groups[name], level)
        if group is None:
            continue
        rows = {k[1]: s for k, s in found.items() if k[0] == name}
        rows = _merged((told.shaders[(group.drawable, k)] if isinstance(k, str) else k, s) for k, s in rows.items())
        if level is not None:
            rows = _to_level(model, model.groups[name], group, rows)
        for number in list(dict.fromkeys([*group.shaders(), *rows])):
            old = group.surface(number) if number in group.shaders() else None
            s, label = rows.get(number), f"{group.name}: {_label(model, group.drawable, number)}"
            if s is None:
                gone.append((group, number, label))
                continue
            if level is not None:
                s.source = [None] * len(s)
                old = old or model.groups[name].surface(group.shaders()[0] if group.shaders() else number)
            if settle(s, old) and level is None:
                told.same.append(label)
                told.kept_vertices += len(old)
                continue
            n = model.put(group, number, s)
            told.kept_vertices += n["kept"]
            told.new_vertices += n["changed"]
            (told.changed if old is not None else told.added).append(f"{label}: {len(old.triangles) // 3 if old else 0} -> {len(s.triangles) // 3} triangles")
    if len(gone) == sum(len(model.groups[n].shaders()) for n in first) and level is None:
        raise ForgeError(f"{scene.path.name} holds none of the parts of the original", "keep the names of the objects, or start from a new export")
    for group, number, label in gone:
        model.put(group, number, None)
        told.removed.append(label)
    for group in list(model.groups.values()):
        if not group.geometries:
            model.drop_group(group)
    return told


def _label(model: Model, drawable: int, number: int) -> str:
    s = model.shaders(drawable)[number]
    return export.diffuse(s) or s["name"]


def _sister(model: Model, group, level: str):
    """The same part in another level."""
    return next((g for g in model.groups.values() if g.level == level and g.drawable == group.drawable and g.bone == group.bone
                 and g.skinned == group.skinned), None)


def _to_level(model: Model, high, low, rows: dict) -> dict:
    """Far levels often use simpler shaders of their own: each material goes to the one with the same picture."""
    table, there = model.shaders(low.drawable), low.shaders()
    return _merged((n if n in there else next((k for k in there if export.diffuse(table[k]) == export.diffuse(table[n])), n), s) for n, s in rows.items())


def _merged(rows) -> dict:
    """(shader number, surface) pairs as one surface for each number."""
    out: dict = {}
    for to, s in rows:
        if to in out:
            o, base = out[to], len(out[to].points)
            for key in ("points", "normals", "uvs", "weights", "uvs2", "source"):
                a, b = getattr(o, key), getattr(s, key)
                setattr(o, key, a + b if a is not None and b is not None else None)
            o.triangles = o.triangles + [i + base for i in s.triangles]
        else:
            out[to] = s
    return out


# ---- pictures ---------------------------------------------------------------------------------------------------------------------

def new_shader(model: Model, drawable: int, label: str, material: dict | None, scene: glb.Scene, tex: Path, told: Changes) -> int:
    """A material the original does not have: the shader of the first solid material, with a picture of its own."""
    table = model.shaders(drawable)
    like = next((i for i, s in enumerate(table) if s["bucket"] == 0 and export.diffuse(s)), 0)
    skinned = any(g.skinned for g in model.groups.values() if g.drawable == drawable)
    if model.clothing():
        told.notes.append(f"{label}: clothing has one picture for the whole item, so this part uses that of {_label(model, drawable, like)}")
        return like
    name = re.sub(r"[^a-z0-9_]+", "_", f"{model.name}_{plain(label)}".lower()).strip("_")[:60]
    picture = scene.images.get(material["colour"]) if material and material["colour"] else None
    with tempfile.TemporaryDirectory(prefix="forge-new-") as td:
        png = Path(td) / f"{name}.png"
        see = material["alpha"] if material else "OPAQUE"
        if picture:
            png.write_bytes(picture)
            if see == "OPAQUE" and not (img := images.load(png)).opaque:  # the material does not use the holes in its picture
                img.data[3::4] = b"\xff" * (img.width * img.height)
                img.save(png)
        else:
            factor = material["factor"] if material else (0.6, 0.6, 0.6, 1)
            pixels.blank(8, 8, tuple(round(255 * (c * 12.92 if c < 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055)) for c in factor[:3]) + (255,)).save(png)
        dds, plan = images.encode(png, tex / model.name, name)
        _embed(model, drawable, name, dds)
        if not skinned:
            kind = "emissive" if material and material["glow"] else "default"
            kind = {"OPAQUE": kind, "MASK": "cutout"}.get(see, "alpha" if kind == "default" else "emissive_alpha")
            told.notes.append(f"{label} is a new material: shader {kind} with {'its picture' if picture else 'its plain colour'}")
            return model.add_shader(drawable, Shader.of(kind, {"DiffuseSampler": name}).xml())
        flat = {}
        for sampler, colour in (("BumpSampler", (128, 128, 255, 255)), ("SpecSampler", (40, 40, 40, 255))):
            if sampler in table[like]["textures"]:
                plain_name = f"forge_{sampler[:4].lower()}_flat"
                flat[sampler] = plain_name
                if plain_name not in model.embedded():
                    small = pixels.blank(8, 8, colour).save(Path(td) / f"{plain_name}.png")
                    _embed(model, drawable, plain_name, images.encode(small, tex / model.name, plain_name, "BC1")[0])
    sampler = next(k for k, v in table[like]["textures"].items() if v == export.diffuse(table[like]))
    told.notes.append(f"{label} is a new material: it got the shader {table[like]['name']} and {'its picture' if picture else 'its plain colour'}")
    return model.clone_shader(drawable, like, {sampler: name, **flat})


def _embed(model: Model, drawable: int, name: str, dds: Path) -> None:
    import xml.etree.ElementTree as ET
    group = model._homes[drawable].find("ShaderGroup")
    box = group.find("TextureDictionary")
    if box is None:
        box = ET.Element("TextureDictionary")
        group.insert(0, box)
    box.append(ET.fromstring(pixels.texture_xml(name, dds)))


def pictures(folder: Path, note: dict, scene: glb.Scene | None, model: Model, work: Path, told: Changes) -> dict[str, Path]:
    """Texture name -> PNG, for all pictures that are not what was exported."""
    out: dict[str, Path] = {}
    for name, row in note["textures"].items():
        png = folder / row["file"]
        if png.is_file() and export.sha(png) != row["sha256"]:
            out[name] = png
    if scene is None:
        return out
    for number, key in note["materials"].items():
        material = next((m for m in scene.materials if plain(m["name"]) == number), None)
        name = (export.diffuse(model.shaders(key[0])[key[1]]) or "").lower()
        if not material or not material["colour"] or name not in note["textures"] or name in out:
            continue
        new = work / f"{name}.new.png"
        new.write_bytes(scene.images[material["colour"]])
        old = folder / note["textures"][name]["file"]
        if new.read_bytes() == (old.read_bytes() if old.is_file() else b""):
            continue
        a, b = images.load(new), images.load(old) if old.is_file() else None
        if b is None or (a.width, a.height) != (b.width, b.height) or pixels.difference(a, b) > 1:
            a.save(new)
            out[name] = new
    return out


def repaint(model: Model, changed: dict[str, Path], note: dict, work: Path, out: Path, force: bool) -> tuple[list, dict]:
    """Encodes changed pictures. Those inside the model are exchanged there; for those in a .ytd a copy of the .ytd is made.
    -> (rows for the answer, {target file: finished file})"""
    rows, books, files = [], {}, {}
    inside = model.embedded()
    for name, png in changed.items():
        e = inside.get(name)
        img = images.load(png)
        old = e.findtext("Format") if e is not None else note["textures"][name].get("format", "")
        fmt = FORMAT.get(old, "auto")
        if fmt == "BC1" and not img.opaque:
            fmt = "BC3"
        where = work / model.name if e is not None else work / "books" / _book(note["textures"][name])
        dds, plan = images.encode(png, where, name, fmt)
        if e is not None:
            for tag, v in (("Width", plan.width), ("Height", plan.height), ("MipLevels", plan.mips)):
                e.find(tag).set("value", str(v))
            e.find("Format").text = pixels.dds_format(dds)
            e.find("FileName").text = dds.name
        else:
            books.setdefault(note["textures"][name]["from"], []).append(name)
        rows.append(plan.row())
    for origin, names in books.items():
        src = place.fetch([origin[5:]]).get(origin[5:]) if origin.startswith("game:") else Path(origin)
        if not src or not src.is_file():
            raise ForgeError(f"{names[0]} lies in {origin}, which is gone", "put the .ytd back, or: fivemforge texture make")
        target = out.parent / Path(origin[5:] if origin.startswith("game:") else origin).name
        if target.exists() and not force:
            raise ForgeError(f"{target} exists already", "--force replaces it and keeps a copy, another --out writes elsewhere")
        done = work / "done" / target.name
        rage.set_textures(src, done, work / "books" / _book({"from": origin}))
        files[target] = done
    return rows, files


def _book(row: dict) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", row["from"])[-60:]


# ---- the whole way -----------------------------------------------------------------------------------------------------------------

def _scene(mesh: Path, work: Path, share: float | None = None) -> glb.Scene:
    if mesh.suffix.lower() == ".glb" and share is None:
        return glb.read(mesh)
    out = work / f"plain{'' if share is None else round(share * 1000)}.glb"
    blend.run("model_file.py", {"file": str(mesh), "out": str(out), "share": share})
    return glb.read(out)


def bring(given, out, force: bool = False, keep_levels: bool = False) -> dict:
    folder, mesh, note, chosen = source(Path(given))
    original = folder / note["original"]
    if not original.is_file():
        raise ForgeError(f"{note['original']} is gone from {folder}", "export the model again: shaders and collision come from it")
    if not out:
        raise ForgeError("say where the new file goes", "--out <folder or file>; the old file stays unless you name it and add --force",
                         next=f"fivemforge asset import {quoted(given)} --out {quoted(folder / 'new')}")
    out = Path(out).resolve()
    out = out if out.suffix.lower() == original.suffix.lower() else out / original.name
    if out.exists() and not force:
        raise ForgeError(f"{out} exists already", "--force replaces it and keeps a copy of the old one in the export folder",
                         next=f"fivemforge asset import {quoted(given)} --out {quoted(out)} --force")
    with tempfile.TemporaryDirectory(prefix="forge-import-") as td:
        work = Path(td)
        model = Model.open(original, work)
        before, size = model.triangles(), model.box()
        total = sum(len(g.lines) for x in model.groups.values() for g in x.geometries)
        untouched = mesh == folder / note["mesh"] and export.sha(mesh) == note["mesh_sha256"]
        scene = None if untouched else _scene(mesh, work)
        told = take(model, scene, note, work) if scene else Changes()
        changed = pictures(folder, note, scene, model, work, told)
        made_levels = []
        others = [k for k in LEVELS if k in before and k not in note["levels"]]
        if (told.changed or told.added or told.removed) and others and not keep_levels:
            made_levels = _levels(model, mesh, note, work, before, others, told)
        moved = told.changed or told.added or told.removed
        if not moved and not changed:
            raise ForgeError(f"nothing in {folder.name} differs from the original",
                             f"change {note['mesh']} or a picture in textures/ and save it there" + (f"; {chosen}" if chosen else ""))
        if moved:
            model.refit()
        rows, books = repaint(model, changed, note, work, out, force)
        new = work / "done" / out.name
        new.parent.mkdir(exist_ok=True)
        model.save(new, original)
        again = Model.open(new, work / "again")
        after, new_size = again.triangles(), again.box()
        wanted = model.triangles()
        if after != wanted:
            raise ForgeError(f"{out.name}: {after} triangles were read back where {wanted} were written", "report it: a forge bug", code=3)
        files, backs = {out: new, **books}, []
        for target, made in files.items():
            if target.exists():
                backs.append(str(_put_aside(target, folder)))
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(made, target)
    notes = [n for n in (chosen, *told.notes) if n]
    source_file = Path(note["file"])
    if source_file.is_file() and export.sha(source_file) != note["sha256"] and source_file != out:
        notes.append(f"{source_file.name} was changed after the export: what was done to it there is not in the new file")
    bigger = max(abs(a - b) for x, y in zip(size, new_size) for a, b in zip(x, y)) > 0.02
    if bigger and original.suffix.lower() != ".ydd":
        notes.append(f'its size changed: tell the ytyp with map edit, {{"do": "fit", "model": "{original.stem.lower()}"}}, or it vanishes at the edge of the screen')
        if model.root.find("Bounds") is not None or model.root.tag == "Fragment":
            notes.append("the collision is the old one: people walk through what is new, and bump into what is gone. asset change scales both together")
    if others and moved and keep_levels:
        notes.append(f"the levels {', '.join(others)} still show the old shape from far away")
    answer = {
        "ok": True, "file": str(out), **({"textures_in": [str(f) for f in books]} if books else {}),
        "same": f"{len(told.same)} parts" if scene else "the mesh: every part", "changed": told.changed[:12], "new": told.added[:12],
        "removed": told.removed[:12], "pictures": rows[:12], "levels_made_anew": made_levels,
        "triangles": {k: [before.get(k, 0), after.get(k, 0)] if before.get(k) != after.get(k) else after.get(k) for k in {**before, **after}},
        "vertices_as_before": f"{total if not moved else told.kept_vertices} to the last digit" + (f", {told.new_vertices} new" if told.new_vertices else ""),
        "size_m": [round(b - a, 3) for a, b in zip(*new_size)], "notes": notes, "old_file_kept": backs,
        "checked": "read back: triangles, bones and materials are what was written", "not_tested": "loading in the game",
        **reload.note_of(out), "next": f"fivemforge asset view {quoted(out)}",
    }
    return {k: v for k, v in answer.items() if v not in ([], "", None)}


def _put_aside(target: Path, folder: Path) -> Path:
    n = 1
    while (copy := folder / "before" / f"{target.stem}-{n}{target.suffix}").exists():
        n += 1
    copy.parent.mkdir(exist_ok=True)
    shutil.copyfile(target, copy)
    return copy


def _levels(model: Model, mesh: Path, note: dict, work: Path, before: dict, others: list, told: Changes) -> list:
    """The levels for a distance out of the changed high one, each with the share of triangles it had."""
    if not which("blender"):
        told.notes.append(f"the levels {', '.join(others)} still show the old shape from far away: Blender makes them anew (fivemforge setup blender)")
        return []
    out, high = [], before[note["levels"][0]]
    for level in others:
        share = min(1.0, before[level] / high)
        take(model, _scene(mesh, work, share), note, work, level, told.shaders)
        out.append(f"{level}: {before[level]} -> {model.triangles().get(level, 0)} triangles")
    return out
