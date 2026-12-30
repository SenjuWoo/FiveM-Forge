"""The meshes inside a ydr, ydd or yft, read from CodeWalker XML and put back into it. Everything that is not touched stays as it was,
to the last digit: a vertex that did not change keeps the text of its line.

    m = Model.open(path, folder)          # converts, keeps the XML and the textures in `folder`
    m.groups                              # {object name: Group}: one drawable, one level, one bone or skin
    group.surfaces                        # {shader number: Surface(points, normals, uvs, triangles, weights)}, in model space
    m.put(group, shader, surface)         # exchange the triangles of one material
    m.save(out)                           # the game file, read back; .report() compares

Model space is the game's: metres, Z up. Weights name bones by their index in the skeleton.
"""
from __future__ import annotations

import copy
import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from functools import cached_property, lru_cache
from pathlib import Path

from .. import rage
from ..clothing import skeleton as freemode
from ..clothing.ydd import bytes_of
from ..maps.meta import num
from ..util import ForgeError, joaat, read_text
from . import glb

KINDS = (".ydr", ".ydd", ".yft")
LEVELS = {"high": "High", "medium": "Medium", "low": "Low", "verylow": "VeryLow"}
SIZES = {"Position": 3, "BlendWeights": 4, "BlendIndices": 4, "Normal": 3, "Colour0": 4, "Colour1": 4, "Tangent": 4, "Binormal": 4}
LIMIT = 65535
SAME = 5e-5  # metres: what a trip through float32 and another program may move a point


@lru_cache(maxsize=1)
def _parts() -> dict[str, str]:
    """hash_... -> the name of a part of a ped, such as uppr_001_u."""
    every = [f"{slot}_{n:03}{end}" for slot in freemode.REACH for n in range(40) for end in ("_u", "_r", "_m")]
    every += [f"p_{slot}_{n:03}" for slot in ("head", "eyes", "ears", "mouth", "lhand", "rhand", "lwrist", "rwrist", "hip") for n in range(40)]
    return {f"hash_{joaat(n):08x}": n for n in every}


def _value(e, tag: str, default: float = 0.0) -> float:
    x = e.find(tag)
    return float(x.get("value")) if x is not None and x.get("value") else default


def _vector(e, tag: str, axes: str = "xyz") -> tuple:
    x = e.find(tag)
    return tuple(float(x.get(k, 0)) for k in axes) if x is not None else (0.0,) * len(axes)


def _set(e, tag: str, values, axes: str = "xyz") -> None:
    x = e.find(tag)
    if x is not None:
        for k, v in zip(axes, values):
            x.set(k, num(v))


@dataclass
class Surface:
    """Triangles of one material. `source`: for each vertex the number of the original one it comes from, when that is known; it lends
    what a mesh file does not carry."""
    points: list
    normals: list
    uvs: list
    triangles: list
    weights: list | None = None      # per vertex [(bone index, 0 to 1)]
    uvs2: list | None = None
    colours: list | None = None
    colours2: list | None = None
    tangents: list | None = None
    source: list | None = None

    def __len__(self) -> int:
        return len(self.points)


class Geometry:
    """One <Item> below <Geometries>: a vertex buffer, an index buffer and the number of its shader."""

    def __init__(self, e: ET.Element):
        self.e = e
        self.shader = int(_value(e, "ShaderIndex"))
        self.layout = [x.tag for x in e.find("VertexBuffer/Layout")]
        self.bones = [int(x) for x in re.findall(r"\d+", e.findtext("BoneIDs") or "")]

    @cached_property
    def lines(self) -> list[str]:
        text = self.e.findtext("VertexBuffer/Data") or self.e.findtext("VertexBuffer/Data2") or ""
        return [x.strip() for x in text.split("\n") if x.strip()]

    @cached_property
    def triangles(self) -> list[int]:
        return [int(x) for x in (self.e.findtext("IndexBuffer/Data") or "").split()]

    def columns(self) -> dict[str, list]:
        sizes = [SIZES.get(name, 2) for name in self.layout]
        out: dict[str, list] = {name: [] for name in self.layout}
        for line in self.lines:
            v = line.split()
            if len(v) != sum(sizes):
                raise ForgeError(f"a vertex with {len(v)} numbers where its layout has {sum(sizes)}", "report it: a layout the forge does not know", code=3)
            at = 0
            for name, n in zip(self.layout, sizes):
                out[name].append(tuple(map(int if name.startswith(("Blend", "Colour")) else float, v[at:at + n])))
                at += n
        return out


@dataclass
class Bone:
    name: str
    parent: int
    world: list          # matrix in model space, column by column as in glb.py
    local: tuple = ()    # (translation, rotation, scale)


@dataclass
class Group:
    """One <Item> below <DrawableModels...>: what hangs on one bone, or a skin."""
    name: str
    drawable: int
    level: str
    e: ET.Element
    bone: int
    skinned: bool
    place: list                       # matrix from the numbers in the file to model space
    geometries: list = field(default_factory=list)

    def shaders(self) -> list[int]:
        return list(dict.fromkeys(g.shader for g in self.geometries))

    def surface(self, shader: int) -> Surface:
        """All geometries with this shader as one surface in model space."""
        out = Surface([], [], [], [])
        moved = self.place != glb.matrix()
        turned = glb.turn_normal(self.place)
        for g in (g for g in self.geometries if g.shader == shader):
            c, base = g.columns(), len(out.points)
            out.points += [glb.apply(self.place, p) for p in c["Position"]] if moved else c["Position"]
            normals = c.get("Normal") or glb.smooth_normals(c["Position"], g.triangles)
            out.normals += [turned(n) for n in normals] if moved else normals
            out.uvs += c.get("TexCoord0") or [(0.0, 0.0)] * len(c["Position"])
            out.triangles += [i + base for i in g.triangles]
            if "BlendWeights" in c and self.skinned:
                rows = [[(g.bones[b] if b < len(g.bones) else b, w / 255) for w, b in zip(ws, bs) if w]
                        for ws, bs in zip(c["BlendWeights"], c["BlendIndices"])]
                out.weights = (out.weights or []) + rows
            for name, key in (("uvs2", "TexCoord1"), ("colours", "Colour0"), ("colours2", "Colour1"), ("tangents", "Tangent")):
                if key in c:
                    setattr(out, name, (getattr(out, name) or []) + c[key])
        return out


class Model:
    """A game file with models, as XML in memory."""

    def __init__(self, xml: Path, name: str):
        self.xml, self.name = Path(xml), name
        self.root = ET.fromstring(read_text(self.xml).lstrip("\ufeff").encode("utf-8"))
        self.groups: dict[str, Group] = {}
        self.drawables: list[ET.Element] = []
        self._homes: list[ET.Element] = []    # whose shaders each drawable uses
        self._places: list[list] = []
        self._collect()
        if not self.groups:
            raise ForgeError(f"{name}: no model with triangles in it", "it may hold collision or textures only: fivemforge asset info <file>")

    @classmethod
    def open(cls, path, folder) -> Model:
        path = Path(path)
        if path.suffix.lower() not in KINDS:
            raise ForgeError(f"{path.name} is no model", "models are .ydr, .ydd and .yft; pictures inside a .ytd: fivemforge texture extract")
        if not path.is_file():
            raise ForgeError(f"no file {path}", "check the path")
        head = rage.header(path)
        if head["kind"].startswith("escrowed"):
            raise ForgeError(f"{path.name} is encrypted by Asset Escrow", "ask its author for the open file; nobody else can open it")
        folder = Path(folder)
        plain = rage.legacy_copies([path], folder / "gen8")[0]
        xml = folder / f"{path.name}.xml"
        rage.to_xml(plain, xml, tex=folder)
        return cls(xml, path.stem)

    # ---- what is in it -----------------------------------------------------------------------------------------------------------

    def _collect(self) -> None:
        kind = self.root.tag
        if kind == "DrawableDictionary":
            for i, e in enumerate(self.root.findall("Item")):
                self._drawable(e, e, self.name if len(self.root) == 1 else self._title(e, i), glb.matrix())
        elif kind == "Fragment":
            whole = self.root.find("Drawable")
            if whole is not None:
                self._drawable(whole, whole, self.name, glb.matrix())
            for box, word in (("Physics/LOD1/Children", "part"), ("DrawableArray", "spare")):
                for i, child in enumerate(self.root.findall(f"{box}/Item")):
                    e = child.find("Drawable") if child.find("Drawable") is not None else child
                    at = self._bone_with_tag(int(_value(child, "BoneTag"))) if word == "part" else None
                    self._drawable(e, whole if whole is not None else e, f"{self.name}_{word}{i}", at.world if at else glb.matrix())
        elif kind == "Drawable":
            self._drawable(self.root, self.root, self.name, glb.matrix())
        else:
            raise ForgeError(f"{self.name} holds a {kind}, no model", "models are .ydr, .ydd and .yft")

    def replace_places(self) -> None:
        """The bones moved: find out again where the parts that hang on them are."""
        parts = self.root.findall("Physics/LOD1/Children/Item") if self.root.tag == "Fragment" else []
        for i, d in enumerate(self.drawables):
            for child in parts:
                if child.find("Drawable") is d and (at := self._bone_with_tag(int(_value(child, "BoneTag")))):
                    self._places[i] = at.world
            bones = self.bones(i)
            for g in (g for g in self.groups.values() if g.drawable == i):
                g.place = glb.times(self._places[i], bones[g.bone].world) if not g.skinned and g.bone < len(bones) else self._places[i]

    @staticmethod
    def _title(e: ET.Element, i: int) -> str:
        name = (e.findtext("Name") or "").strip().lower()
        name = _parts().get(name, name)
        return name if re.fullmatch(r"[a-z0-9_]+", name) else f"model{i}"

    def _drawable(self, e: ET.Element, home: ET.Element, name: str, place: list) -> None:
        if not any(e.find(f"DrawableModels{tag}") is not None for tag in LEVELS.values()):
            return
        index = len(self.drawables)
        self.drawables.append(e)
        self._homes.append(home if e.find("ShaderGroup/Shaders") is None else e)
        self._places.append(place)
        bones = self.bones(index)
        for level, tag in LEVELS.items():
            for item in e.findall(f"DrawableModels{tag}/Item"):
                geometries = [Geometry(g) for g in item.findall("Geometries/Item") if g.find("VertexBuffer/Layout") is not None]
                if not geometries:
                    continue
                skinned, bone = _value(item, "HasSkin") > 0, int(_value(item, "BoneIndex"))
                at = glb.times(place, bones[bone].world) if not skinned and bone < len(bones) else place
                title = f"{name}.{level}" + (f".{bones[bone].name}" if not skinned and bone < len(bones) and bone else "")
                while title in self.groups:
                    title += "_b"
                self.groups[title] = Group(title, index, level, item, bone, skinned, at, geometries)

    def _bone_with_tag(self, tag: int) -> Bone | None:
        tags = [int(_value(b, "Tag")) for b in self.root.findall("Drawable/Skeleton/Bones/Item")]
        bones = self.bones(0) if tags else []
        return bones[tags.index(tag)] if tag in tags else None

    def bones(self, drawable: int = 0) -> list[Bone]:
        """The skeleton in the file; the one of the freemode ped for clothing, which has none of its own."""
        rows = self.drawables[drawable].findall("Skeleton/Bones/Item") if self.drawables else []
        if not rows and self.drawables:
            rows = self._homes[drawable].findall("Skeleton/Bones/Item")
        out: list[Bone] = []
        for b in rows:
            t, r, s = _vector(b, "Translation"), _vector(b, "Rotation", "xyzw"), _vector(b, "Scale")
            s = s if all(abs(x) > 1e-6 for x in s) else (1.0, 1.0, 1.0)
            local, parent = glb.matrix(t, r, s), int(_value(b, "ParentIndex", -1))
            out.append(Bone((b.findtext("Name") or f"bone{len(out)}").strip(), parent,
                            glb.times(out[parent].world, local) if 0 <= parent < len(out) else local, (t, r, s)))
        if out or self.root.tag != "DrawableDictionary":
            return out
        if (head := next((i for i, d in enumerate(self.drawables) if d.find("Skeleton/Bones/Item") is not None), None)) is not None:
            return self.bones(head)  # in the file of a ped only the head carries the skeleton
        for name, _, parent, at, q in freemode.bones():
            world = glb.matrix(at, q)
            if 0 <= parent < len(out):
                p = freemode.bones()[parent]
                back = freemode.inverse(p[4])
                t = freemode.rotate(back, tuple(a - b for a, b in zip(at, p[3])))
                out.append(Bone(name, parent, world, (t, freemode.chain(back, q), (1.0, 1.0, 1.0))))
            else:
                out.append(Bone(name, -1, world, (tuple(at), tuple(q), (1.0, 1.0, 1.0))))
        return out

    def shaders(self, drawable: int = 0) -> list[dict]:
        """[{"name", "file", "bucket", "textures": {sampler: name}}]"""
        out = []
        for s in self._homes[drawable].findall("ShaderGroup/Shaders/Item"):
            maps = {p.get("name"): (p.findtext("Name") or "").strip() for p in s.findall("Parameters/Item") if p.get("type") == "Texture"}
            out.append({"name": (s.findtext("Name") or "").strip(), "file": (s.findtext("FileName") or "").strip(),
                        "bucket": int(_value(s, "RenderBucket")), "textures": {k: v for k, v in maps.items() if v}})
        return out

    def embedded(self) -> dict[str, ET.Element]:
        """Texture name in lower case -> its entry."""
        return {(t.findtext("Name") or "").lower(): t for t in self.root.iter() if t.tag == "Item" and t.find("FileName") is not None
                and t.find("Width") is not None}

    def clothing(self) -> bool:
        return self.root.tag == "DrawableDictionary"

    # ---- changing it ------------------------------------------------------------------------------------------------------------

    def put(self, group: Group, shader: int, new: Surface | None) -> dict:
        """Exchange the triangles of one material of one object; None takes them out. -> {"kept", "changed"} vertices."""
        old = [g for g in group.geometries if g.shader == shader]
        parent = group.e.find("Geometries")
        kept = changed = 0
        made = []
        if new is not None:
            pattern = old[0] if old else group.geometries[0]
            was = group.surface(shader) if old else None
            one_palette = len({tuple(g.bones) for g in old}) <= 1  # else the bone numbers in the old lines mean different bones
            lines = _Lines(group, pattern, new, was, [x for g in old for x in g.lines] if one_palette else None)
            rows = lines.rows()
            kept, changed = lines.kept, len(rows) - lines.kept
            for verts, tris in _split(rows, new.triangles):
                made.append(_item(pattern, shader, verts, tris, lines.palette))
        place = min((list(parent).index(g.e) for g in old), default=len(parent))
        for g in old:
            parent.remove(g.e)
            group.geometries.remove(g)
        for k, e in enumerate(made):
            parent.insert(place + k, e)
            group.geometries.append(Geometry(e))
        return {"kept": kept, "changed": changed}

    def add_shader(self, drawable: int, xml: str) -> int:
        """-> its number"""
        shaders = self._homes[drawable].find("ShaderGroup/Shaders")
        shaders.append(ET.fromstring(xml))
        return len(shaders) - 1

    def clone_shader(self, drawable: int, like: int, textures: dict) -> int:
        """A copy of a shader with other textures. -> its number"""
        shaders = self._homes[drawable].find("ShaderGroup/Shaders")
        new = copy.deepcopy(shaders.findall("Item")[like])
        for p in new.findall("Parameters/Item"):
            if p.get("type") == "Texture" and p.get("name") in textures:
                name = p.find("Name") if p.find("Name") is not None else ET.SubElement(p, "Name")
                name.text = textures[p.get("name")]
        shaders.append(new)
        return len(shaders) - 1

    def drop_group(self, group: Group) -> None:
        for tag in LEVELS.values():
            box = self.drawables[group.drawable].find(f"DrawableModels{tag}")
            if box is not None and group.e in list(box):
                box.remove(group.e)
                if not len(box):
                    self.drawables[group.drawable].remove(box)
        del self.groups[group.name]

    def refit(self) -> None:
        """Boxes and spheres after a change: of each geometry and of each drawable. A drawable of clothing stores its box one metre higher
        than its vertices, as the game's own do; what stood there before says by how much."""
        for index, e in enumerate(self.drawables):
            groups = [g for g in self.groups.values() if g.drawable == index]
            points = []
            for g in groups:
                for x in g.geometries:
                    column = x.columns()["Position"]
                    lo, hi = freemode.bounds(column)
                    for tag, v in (("BoundingBoxMin", lo), ("BoundingBoxMax", hi)):
                        _set(x.e, tag, (*v, v[0]), "xyzw" if x.e.find(tag) is not None and x.e.find(tag).get("w") is not None else "xyz")
                    inside = glb.times(glb.inverse(self._places[index]), g.place)
                    points += [glb.apply(inside, p) for p in column] if inside != glb.matrix() else column
            if not points:
                continue
            lift = self._lift(index)
            lo, hi = freemode.bounds(points)
            centre = tuple((a + b) / 2 for a, b in zip(lo, hi))
            radius = max(math.dist(p, centre) for p in points)
            up = lambda v, h=lift: (v[0], v[1], v[2] + h)  # noqa: E731
            _set(e, "BoundingBoxMin", up(lo))
            _set(e, "BoundingBoxMax", up(hi))
            _set(e, "BoundingSphereCenter", up(centre))
            _set(e, "BoundingSphereRadius", (radius,), ("value",))

    def _lift(self, index: int) -> float:
        return 1.0 if self.clothing() and any(g.skinned for g in self.groups.values() if g.drawable == index) else 0.0

    def box(self) -> tuple[list, list]:
        first = next(k for k in LEVELS if any(g.level == k for g in self.groups.values()))
        points = [p for g in self.groups.values() if g.level == first for s in g.shaders() for p in g.surface(s).points]
        return freemode.bounds(points)

    def triangles(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for g in self.groups.values():
            out[g.level] = out.get(g.level, 0) + sum(len(x.triangles) // 3 for x in g.geometries)
        return out

    def save(self, out, original=None, tex=None) -> dict:
        """Write the XML and the game file. `original`: the file whose edition the new one gets."""
        self.xml.write_bytes(ET.tostring(self.root, encoding="utf-8", xml_declaration=True))
        rage.draw_masks(self.xml)
        r = rage.to_bin(self.xml, out, tex=tex or self.xml.parent)
        if r.get("not_imported"):
            raise ForgeError(f"{Path(out).name}: the converter dropped {r['not_imported'][:3]}", "report it: a forge bug", code=3)
        if original:
            rage.like(original, out)
        return r


# ---- vertices ---------------------------------------------------------------------------------------------------------------------

def close(a, b, most: float) -> bool:
    return all(abs(x - y) <= most for x, y in zip(a, b))


class Near:
    """Finds the nearest point of a cloud: cells of a grid, searched in growing shells."""

    def __init__(self, points: list):
        lo, hi = freemode.bounds(points)
        self.points, self.lo = points, lo
        size = max(max(b - a for a, b in zip(lo, hi)), 1e-6)
        self.cell = max(size / max(1.0, len(points) ** (1 / 2)) * 1.5, 1e-5)  # the points of a mesh fill a surface, not a space
        self.reach = int(size / self.cell) + 2
        self.cells: dict = {}
        for i, p in enumerate(points):
            self.cells.setdefault(self._at(p), []).append(i)

    def _at(self, p) -> tuple:
        return tuple(int((v - a) // self.cell) for v, a in zip(p, self.lo))

    def around(self, p, most: int = 6) -> list[int]:
        """The nearest points, nearest first."""
        c = tuple(max(-1, min(self.reach, v)) for v in self._at(p))
        found: list = []
        for shell in range(self.reach * 2 + 2):
            for i in range(-shell, shell + 1):
                for j in range(-shell, shell + 1):
                    steps = range(-shell, shell + 1) if max(abs(i), abs(j)) == shell else (-shell, shell) if shell else (0,)
                    for k in steps:
                        found += self.cells.get((c[0] + i, c[1] + j, c[2] + k), ())
            if found and (shell >= 1 or len(found) >= most):
                break
        return sorted(found, key=lambda i: math.dist(p, self.points[i]))[:most]


def pair(new: Surface, old: Surface, ids: list | None = None) -> list[int]:
    """For every new vertex the old one it comes from: by its own number, by the same place and picture spot, by the picture spot alone
    (the part was moved or bent), else the nearest one that looks the same way."""
    out, spots, near = [], {}, None
    places: dict = {}
    for i, (p, uv) in enumerate(zip(old.points, old.uvs)):
        spots.setdefault((round(uv[0], 4), round(uv[1], 4)), []).append(i)
        places.setdefault(tuple(round(v, 3) for v in p), []).append(i)
    for n, (p, normal, uv) in enumerate(zip(new.points, new.normals, new.uvs)):
        mine = ids[n] if ids else None   # a cut edge gets a number between two others by chance: the vertex has to look like it
        if mine is not None and 0 <= mine < len(old.points) and (close(uv, old.uvs[mine], 1e-3) or close(p, old.points[mine], 1e-3)):
            out.append(mine)
            continue

        def off(i: int, n=n, p=p, normal=normal, uv=uv) -> float:
            second = 0.001 * min(1.0, math.dist(new.uvs2[n], old.uvs2[i])) if new.uvs2 and old.uvs2 else 0.0
            return (math.dist(p, old.points[i]) + 0.002 * math.dist(normal, old.normals[i])
                    + 0.01 * min(1.0, math.dist(uv, old.uvs[i])) + second)
        rows = [i for i in places.get(tuple(round(v, 3) for v in p), ()) if close(uv, old.uvs[i], 2e-4)]
        if not rows:
            u, v = round(uv[0], 4), round(uv[1], 4)
            rows = [i for a in (0, -1e-4, 1e-4) for b in (0, -1e-4, 1e-4) for i in spots.get((round(u + a, 4), round(v + b, 4)), ())]
        if not rows:
            near = near or Near(old.points)
            rows = near.around(p)
        out.append(min(rows, key=off))
    return out


def same(a: Surface, i: int, b: Surface, s: int) -> bool:
    """Is vertex i of the new surface still vertex s of the old one? Some vertices of the game have no normal: any will do for those."""
    if not (close(a.points[i], b.points[s], SAME) and close(a.uvs[i], b.uvs[s], 2e-5)):
        return False
    if not close(a.normals[i], b.normals[s], 0.012) and any(b.normals[s]):
        return False
    for x, y, most in ((a.uvs2, b.uvs2, 2e-4), (a.colours, b.colours, 1), (a.colours2, b.colours2, 1)):
        if x and y and not close(x[i], y[s], most):
            return False
    if a.weights and b.weights:
        x, y = _summed(a.weights[i]), _summed(b.weights[s])
        return all(abs(x.get(k, 0.0) - y.get(k, 0.0)) < 0.009 for k in x.keys() | y.keys())
    return True


class _Lines:
    """The text of the vertices of a new surface: the old line where nothing changed, else a line in the same layout."""

    def __init__(self, group: Group, pattern: Geometry, new: Surface, old: Surface | None, lines: list | None):
        self.group, self.pattern, self.new, self.old = group, pattern, new, old
        self.lines, self.kept = lines, 0
        self.palette = list(pattern.bones)

    def rows(self) -> list[str]:
        new, old, layout = self.new, self.old, self.pattern.layout
        n = len(new.points)
        source = new.source or (pair(new, old) if old and len(old) else [None] * n)
        back = glb.inverse(self.group.place)
        moved = self.group.place != glb.matrix()
        turned = glb.turn_normal(back)
        fresh, out = [], [""] * n
        for i, s in enumerate(source):
            if self.lines and s is not None and same(new, i, old, s):
                out[i] = self.lines[s]
                self.kept += 1
            else:
                fresh.append(i)
        tangents = self._tangents(new) if fresh and "Tangent" in layout else None
        for i in fresh:
            s = source[i]
            p, normal = new.points[i], new.normals[i]
            if moved:
                p, normal = glb.apply(back, p), turned(normal)
            row = {"Position": p, "Normal": normal, "TexCoord0": new.uvs[i]}
            if tangents:
                t = tangents[i]
                row["Tangent"] = (*turned(t[:3]), t[3]) if moved else t
            if "BlendWeights" in layout:
                row["BlendWeights"], row["BlendIndices"] = self._weights(i, s)
            for column, key, flat in ((new.colours, "Colour0", (255, 255, 255, 255)), (new.colours2, "Colour1", (0, 0, 0, 0))):
                kept = getattr(old, "colours" if key == "Colour0" else "colours2") if old else None
                row[key] = column[i] if column else kept[s] if kept and s is not None else flat
            row["TexCoord1"] = new.uvs2[i] if new.uvs2 else old.uvs2[s] if old and old.uvs2 and s is not None else (1.0, 0.0)
            parts = []
            for name in layout:
                v = row.get(name) or (row["TexCoord0"] if name.startswith("TexCoord") else (0.0,) * SIZES.get(name, 2))
                parts.append(" ".join(map(str, v) if name.startswith(("Blend", "Colour")) else map(_short, v)))
            out[i] = "   ".join(parts)
        return out

    def _weights(self, i: int, s: int | None) -> tuple[tuple, tuple]:
        row = self.new.weights[i] if self.new.weights else self.old.weights[s] if self.old and self.old.weights and s is not None else []
        slots = []
        for bone, w in _summed(row or [(self.group.bone, 1.0)]).items():
            if self.palette and bone not in self.palette:
                if len(self.palette) >= 255:
                    continue
                self.palette.append(bone)
            slots.append((self.palette.index(bone) if self.palette else bone, w))
        return bytes_of(slots or [(0, 1.0)])

    @staticmethod
    def _tangents(s: Surface) -> list:
        from ..clothing import ydd
        return ydd.tangents(ydd.Geometry("cloth", s.points, s.normals, s.uvs, s.triangles))


def _summed(row: list) -> dict:
    out: dict = {}
    for bone, w in row:
        out[bone] = out.get(bone, 0.0) + w
    return out


def _short(v: float) -> str:
    return f"{v:.7g}"


def _split(rows: list, triangles: list) -> list[tuple[list, list]]:
    """Pieces that fit a 16-bit index."""
    if len(rows) <= LIMIT:
        return [(rows, triangles)]
    out, ids, verts, tris = [], {}, [], []
    for t in range(0, len(triangles), 3):
        if len(verts) + 3 > LIMIT:
            out.append((verts, tris))
            ids, verts, tris = {}, [], []
        for c in triangles[t:t + 3]:
            if c not in ids:
                ids[c] = len(verts)
                verts.append(rows[c])
            tris.append(ids[c])
    return [*out, (verts, tris)]


def _item(pattern: Geometry, shader: int, rows: list, triangles: list, palette: list) -> ET.Element:
    e = copy.deepcopy(pattern.e)
    e.find("ShaderIndex").set("value", str(shader))
    if palette and e.find("BoneIDs") is not None:
        e.find("BoneIDs").text = ", ".join(map(str, palette))
    buffer = e.find("VertexBuffer")
    for extra in buffer.findall("Data2"):
        buffer.remove(extra)
    data = buffer.find("Data") if buffer.find("Data") is not None else ET.SubElement(buffer, "Data")
    data.text = "\n" + "\n".join(rows) + "\n"
    e.find("IndexBuffer/Data").text = "\n" + "\n".join(" ".join(map(str, triangles[i:i + 24])) for i in range(0, len(triangles), 24)) + "\n"
    return e
