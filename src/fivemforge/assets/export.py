"""asset export: a model of the game as a .glb that every 3D program opens, with its pictures, and a note of all that glTF cannot say.

    <out>/<name>.glb          the mesh with bones, weights, both UV maps and pictures
    <out>/textures/*.png      the pictures alone, for a paint program
    <out>/original/<file>     the file as it was: shaders, bones, collision, lights, flags and distances come from here on the way back
    <out>/source.json         which object and material of the .glb is which part of the file

`asset import` (bring.py) takes the folder back.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from pathlib import Path

from .. import place, rage, vanilla
from ..clothing import images as pixels
from ..util import ForgeError, save_json
from . import glb, inspect, quoted
from .mesh import LEVELS, Model
from .view import neighbours

NOTE = "source.json"
AS = ("glb", "blend", "fbx", "obj")
CLEAR = {1: "BLEND", 2: "BLEND", 3: "MASK", 6: "BLEND", 7: "BLEND"}  # render bucket -> how the material is see-through


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def outside(names: set[str], path: Path, folder: Path) -> tuple[dict[str, Path], dict[str, str]]:
    """Textures that lie in other files: beside the model, else in the installed game. -> ({name: dds}, {name: the .ytd it came from})"""
    got, where, left = {}, {}, set(names)
    ytds = [f for f in neighbours(path) if f.suffix.lower() == ".ytd"]
    for f, row in zip(ytds, inspect(ytds) if ytds and left else []):
        here = [t["name"] for t in row.get("textures") or [] if (t["name"] or "").lower() in left]
        if here:
            for t in rage.get_textures(f, folder / f.stem, here)["textures"]:
                name = Path(t["file"]).stem.lower()
                got[name], where[name] = Path(t["file"]), str(f)
                left.discard(name)
    if left and vanilla.ready():
        books: dict[str, list] = {}
        for name in sorted(left):
            for book in [f["at"] for f in [vanilla.file(name, "ytd")] if f] or _books(name, path.stem.lower()):
                books.setdefault(book, []).append(name)
        for at, f in place.fetch(list(books)).items():
            for t in rage.get_textures(f, folder / Path(at).stem, books[at])["textures"]:
                name = Path(t["file"]).stem.lower()
                if name in left:
                    got[name], where[name] = Path(t["file"]), f"game:{at}"
                    left.discard(name)
    return got, where


def _books(texture: str, model: str) -> list[str]:
    """The dictionary of the game with this texture: the one named like the model comes first."""
    names = vanilla.dictionaries_with(texture)
    names.sort(key=lambda n: (n.lower() != model, len(n)))
    return [f["at"] for n in names[:1] for f in [vanilla.file(n, "ytd")] if f]


class Pictures:
    """The textures of a model as PNG files, each made once."""

    def __init__(self, model: Model, path: Path, work: Path, out: Path):
        self.out, self.rows, self.missing = out / "textures", {}, []
        names = {t.lower(): t for i in range(len(model.drawables)) for s in model.shaders(i) for t in s["textures"].values()}
        names.pop("givemechecker", None)  # a place holder the game fills by itself
        inside = {n: work / path.stem / e.findtext("FileName") for n, e in model.embedded().items()}
        if any(not f.is_file() for f in inside.values()):
            found = {f.name.lower(): f for f in work.rglob("*.dds")}
            inside = {n: found.get(f.name.lower(), f) for n, f in inside.items()}
        other, where = outside(set(names) - set(inside), path, work / "outside")
        self.files = {**other, **{n: f for n, f in inside.items() if f.is_file()}}
        self.missing = sorted(names[n] for n in names if n not in self.files)
        self.out.mkdir(parents=True, exist_ok=True)
        for n, dds in sorted(self.files.items()):
            if n not in names and n not in inside:
                continue
            png = self.out / f"{n}.png"
            _picture(dds).save(png)
            self.rows[n] = {"file": f"textures/{n}.png", "sha256": sha(png), **({"from": where[n], "format": pixels.dds_format(dds)} if n in where else {})}
        self._used: dict = {}

    def use(self, doc: glb.Doc, name: str | None, normal: bool = False) -> int | None:
        """The number of the picture in the .glb. Normal maps get green up there, as glTF wants it."""
        name = (name or "").lower()
        if name not in self.rows:
            return None
        if (name, normal) not in self._used:
            png = self.out / f"{name}.png"
            if normal:
                img = _picture(self.files[name])
                img.turn_green()
                with tempfile.TemporaryDirectory(prefix="forge-green-") as td:
                    raw = img.save(Path(td) / "n.png").read_bytes()
            else:
                raw = png.read_bytes()
            self._used[(name, normal)] = doc.image(name, raw)
        return self._used[(name, normal)]


def _picture(dds: Path) -> pixels.Image:
    from .images import load
    return load(dds)


def diffuse(shader: dict) -> str | None:
    """The texture a person sees."""
    t = shader["textures"]
    return t.get("DiffuseSampler") or t.get("PlateBgSampler") or next((v for k, v in t.items() if "diffuse" in k.lower()), None)


def objects(model: Model, doc: glb.Doc, materials: dict, levels) -> list[int]:
    """The nodes of all meshes, and the skeleton when something hangs on it by weights."""
    roots, joints, skin = [], {}, None
    wanted = [g for g in model.groups.values() if g.level in levels]
    if any(g.skinned for g in wanted):
        index = next(g.drawable for g in wanted if g.skinned)
        bones = model.bones(index)
        most = max((b for g in wanted if g.skinned for s in g.shaders() for row in g.surface(s).weights or () for b, _ in row), default=0)
        if bones and most >= len(bones):
            bones = []
        if not bones:  # a ped without its .yft: the bones are only numbers
            from .mesh import Bone
            bones = [Bone(f"bone_{i}", -1, glb.matrix(), ((0.0, 0.0, 0.0), glb.IDENTITY, (1.0, 1.0, 1.0))) for i in range(most + 1)]
        taken: set = set()
        for i, b in enumerate(bones):
            name = b.name if b.name not in taken else f"{b.name}#{i}"
            taken.add(name)
            t, r, s = b.local
            joints[i] = doc.node(name, t=glb.to_gltf(t), r=glb.turn_to_gltf(r), s=(s[0], s[2], s[1]))
        for i, b in enumerate(bones):
            if b.parent in joints:
                doc.doc["nodes"][joints[b.parent]].setdefault("children", []).append(joints[i])
        ends = [joints[i] for i, b in enumerate(bones) if b.parent not in joints]
        root = doc.node(f"{model.name}_skeleton", children=ends)
        roots.append(root)
        binds = [tuple(glb.inverse(_y_up(b.world))) for b in bones]
        skin = doc.skin(f"{model.name}_skeleton", [joints[i] for i in range(len(bones))], binds, root)
    for g in wanted:
        parts = []
        back = glb.inverse(g.place)
        for number in g.shaders():
            s = both_sides(g.surface(number))
            columns = {"POSITION": [glb.to_gltf(p if g.skinned else glb.apply(back, p)) for p in s.points]}
            turned = glb.turn_normal(back)
            columns["NORMAL"] = [glb.to_gltf(n if g.skinned else turned(n)) for n in s.normals]
            columns["TEXCOORD_0"] = s.uvs
            if s.uvs2:
                columns["TEXCOORD_1"] = s.uvs2
            if s.weights:
                rows = [([b for b, _ in row] + [0] * 4, [round(w * 255) for _, w in row] + [0] * 4) for row in s.weights]
                columns["JOINTS_0"] = [tuple(b[:4]) for b, _ in rows]
                columns["WEIGHTS_0"] = [_whole(w[:4]) for _, w in rows]
            columns["_FORGE_ID"] = [float(i) for i in s.source]
            parts.append(doc.primitive(columns, s.triangles, materials[(g.drawable, number)]))
        at = None if g.skinned or g.place == glb.matrix() else _y_up(g.place)
        node = doc.node(g.name, mesh=doc.mesh(g.name, parts), skin=skin if g.skinned else None)
        if at:
            doc.doc["nodes"][node]["matrix"] = at
        roots.append(node)
    return roots


def both_sides(s):
    """Thin things have a second triangle with the same corners that looks the other way. Blender would throw it away as a double,
    so it gets corners of its own."""
    s.source, seen, copies = list(range(len(s))), set(), {}
    triangles = list(s.triangles)
    for t in range(0, len(triangles), 3):
        key = frozenset(triangles[t:t + 3])
        if key not in seen:
            seen.add(key)
            continue
        for k in range(t, t + 3):
            old = triangles[k]
            if old not in copies:
                copies[old] = len(s.source)
                s.source.append(old)
            triangles[k] = copies[old]
    if copies:
        s.triangles = triangles
        for key in ("points", "normals", "uvs", "uvs2", "weights"):
            rows = getattr(s, key)
            if rows:
                setattr(s, key, [rows[i] for i in s.source])
    return s


def _whole(row: list) -> tuple:
    """Bytes that add up to 255."""
    row[0] += 255 - sum(row)
    return tuple(row)


_UP = [1.0, 0, 0, 0, 0, 0, -1.0, 0, 0, 1.0, 0, 0, 0, 0, 0, 1.0]     # the turn from Z up to Y up
_BACK = [1.0, 0, 0, 0, 0, 0, 1.0, 0, 0, -1.0, 0, 0, 0, 0, 0, 1.0]


def _y_up(m: list) -> list:
    return glb.times(glb.times(_UP, m), _BACK)


def export(path, out, kind: str = "glb", lods: bool = False, force: bool = False) -> dict:
    path = Path(path).resolve()
    if kind not in AS:
        raise ForgeError(f"no format {kind!r}", "one of " + ", ".join(AS))
    out = Path(out).resolve() if out else Path.cwd() / f"{path.stem}_edit"
    if out.is_file() or out.suffix.lower() in (".glb", ".blend", ".fbx", ".obj"):
        raise ForgeError(f"--out {out.name}: export writes a folder", "name a folder, for example edit_jacket")
    if out.exists() and any(out.iterdir()) and not force:
        ours = (out / NOTE).is_file()
        raise ForgeError(f"{out} is not empty", "--force writes over the export in it; what you changed there would be lost" if ours else "choose a new folder")
    if out.exists() and any(out.iterdir()) and not (out / NOTE).is_file():
        raise ForgeError(f"{out} holds files that no export made", "choose a new folder; --force only replaces an older export")
    with tempfile.TemporaryDirectory(prefix="forge-export-") as td:
        work, made = Path(td) / "work", Path(td) / "made"
        work.mkdir()
        made.mkdir()
        model = Model.open(path, work)
        pictures = Pictures(model, path, work, made)
        doc, materials, names = glb.Doc(), {}, {}
        for d in range(len(model.drawables)):
            for i, s in enumerate(model.shaders(d)):
                picture = diffuse(s)
                name = f"{i} {s['name']}" + (f" {picture}" if picture else "")
                name = (f"{d}." if len(model.drawables) > 1 else "") + name[:58]
                extra = {"shader": s["name"], "textures": s["textures"]}
                materials[(d, i)] = doc.material(name, pictures.use(doc, picture), pictures.use(doc, s["textures"].get("BumpSampler"), True),
                                                 alpha=CLEAR.get(s["bucket"], "OPAQUE"), glow="emissive" in s["name"], extras=extra)
                names[name] = [d, i]
        levels = LEVELS if lods else [next(k for k in LEVELS if any(g.level == k for g in model.groups.values()))]
        roots = objects(model, doc, materials, levels)
        doc.save(made / f"{path.stem}.glb", roots)
        (made / "original").mkdir()
        shutil.copyfile(path, made / "original" / path.name)
        note = {"made_by": "fivemforge asset export", "file": str(path), "sha256": sha(path), "original": f"original/{path.name}",
                "mesh": f"{path.stem}.{kind}", "mesh_sha256": "", "levels": list(levels),
                "objects": {g.name: [g.drawable, g.level, g.bone] for g in model.groups.values() if g.level in levels},
                "materials": names, "textures": pictures.rows}
        if kind != "glb":
            from .. import blend
            blend.run("model_file.py", {"file": str(made / f"{path.stem}.glb"), "out": str(made / f"{path.stem}.{kind}")})
            (made / f"{path.stem}.glb").unlink()
        note["mesh_sha256"] = sha(made / f"{path.stem}.{kind}")
        save_json(made / NOTE, note, indent=1)
        if out.exists():
            shutil.rmtree(out)
        shutil.copytree(made, out)
        triangles, box = model.triangles(), model.box()
        others = [k for k in triangles if k not in levels]
    result = {
        "ok": True, "folder": str(out), "open_this": str(out / f"{path.stem}.{kind}"), "pictures": f"{len(pictures.rows)} in {out / 'textures'}",
        "objects": list(note["objects"])[:12], "materials": list(names)[:12], "triangles": {k: triangles[k] for k in levels},
        "size_m": [round(b - a, 3) for a, b in zip(*box)],
        "keep": "names of objects and materials: they say where a part goes on the way back. The .glb has Y up, Blender turns it by itself",
        "rest": "shaders, collision, lights, flags and distances stay in original/ and come back with the import",
    }
    if others:
        result["other_levels"] = (f"{', '.join(others)} (seen from further away) are made anew from your high level on the way back; "
                                  "--lods exports them too")
    if pictures.missing:
        result["textures_not_found"] = pictures.missing[:12]
        result["why_missing"] = "they lie in a .ytd that is not beside this file: copy it there and export again" + (
            "" if vanilla.ready() else ", or let the forge read the installed game: fivemforge vanilla index")
    twin = next((f for f in (path.with_name(f"{path.stem}_hi{path.suffix}"), path.with_name(f"{path.stem.removesuffix('_hi')}{path.suffix}"))
                 if f != path and f.is_file()), None)
    if twin:
        result["also"] = f"{twin.name} shows the same thing at another distance: change it the same way"
    result["next"] = f"change {path.stem}.{kind} or a picture, save it there, then: fivemforge asset import {quoted(out)} --out <file or folder>"
    return result


def note_of(folder: Path) -> dict:
    try:
        d = json.loads((folder / NOTE).read_text(encoding="utf-8"))
        if d.get("made_by") != "fivemforge asset export":
            raise ValueError
        return d
    except (OSError, ValueError, AttributeError):
        raise ForgeError(f"{folder} holds no export", "asset export makes such a folder; to turn any other mesh into a prop: fivemforge map prop <file>",
                         next="fivemforge asset export <model> --out <folder>") from None
