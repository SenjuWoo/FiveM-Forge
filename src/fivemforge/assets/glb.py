"""glTF 2.0 binary files (.glb) read and written without Blender: what `asset export` hands out and `asset import` takes back.

    doc = Doc()                                                  # writing
    image = doc.image("wood", png_bytes)
    material = doc.material("0 wood", colour=image)
    node = doc.node("crate", mesh=doc.mesh("crate", [doc.primitive({"POSITION": points, "NORMAL": normals}, triangles, material)]))
    doc.save(path, [node])

    scene = read(path)                                           # reading: scene.meshes -> [Mesh], places in the space of the file
    scene.animations -> [{"name", "seconds", "channels": [(node, "translation" | "rotation" | "scale", times, values, how)]}]

glTF counts with Y up and looks along +Z, the game with Z up. `to_gltf` and `to_game` change between them; quaternions are x, y, z, w.
"""
from __future__ import annotations

import base64
import json
import struct
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

from ..util import ForgeError, write_bytes

_KINDS = {5120: ("b", 1, 127), 5121: ("B", 1, 255), 5122: ("h", 2, 32767), 5123: ("H", 2, 65535), 5125: ("I", 4, 0), 5126: ("f", 4, 0)}
_WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
_READS = {"KHR_materials_unlit", "KHR_materials_emissive_strength", "KHR_texture_transform", "KHR_mesh_quantization", "KHR_materials_specular",
          "KHR_materials_transmission", "KHR_materials_ior", "KHR_materials_clearcoat", "KHR_materials_sheen", "KHR_materials_volume",
          "KHR_lights_punctual", "KHR_materials_variants"}
IDENTITY = (0.0, 0.0, 0.0, 1.0)


def to_gltf(v) -> tuple:
    return v[0], v[2], -v[1]


def to_game(v) -> tuple:
    return v[0], -v[2], v[1]


def turn_to_gltf(q) -> tuple:
    return q[0], q[2], -q[1], q[3]


def turn_to_game(q) -> tuple:
    return q[0], -q[2], q[1], q[3]


# ---- matrices, column by column as glTF stores them ---------------------------------------------------------------------------

def matrix(t=(0, 0, 0), r=IDENTITY, s=(1, 1, 1)) -> list[float]:
    x, y, z, w = r
    return [(1 - 2 * (y * y + z * z)) * s[0], 2 * (x * y + z * w) * s[0], 2 * (x * z - y * w) * s[0], 0.0,
            2 * (x * y - z * w) * s[1], (1 - 2 * (x * x + z * z)) * s[1], 2 * (y * z + x * w) * s[1], 0.0,
            2 * (x * z + y * w) * s[2], 2 * (y * z - x * w) * s[2], (1 - 2 * (x * x + y * y)) * s[2], 0.0, *map(float, t), 1.0]


def times(a, b) -> list[float]:
    """a after b."""
    return [sum(a[k * 4 + row] * b[column * 4 + k] for k in range(4)) for column in range(4) for row in range(4)]


def apply(m, p) -> tuple:
    x, y, z = p
    return m[0] * x + m[4] * y + m[8] * z + m[12], m[1] * x + m[5] * y + m[9] * z + m[13], m[2] * x + m[6] * y + m[10] * z + m[14]


def determinant(m) -> float:
    return m[0] * (m[5] * m[10] - m[6] * m[9]) - m[4] * (m[1] * m[10] - m[2] * m[9]) + m[8] * (m[1] * m[6] - m[2] * m[5])


def inverse(m) -> list[float]:
    d = determinant(m)
    if abs(d) < 1e-18:
        raise ForgeError("an object of the file is scaled to nothing", "give it a size, or delete it")
    a, b, c, e, f, g, h, i, j = m[0], m[4], m[8], m[1], m[5], m[9], m[2], m[6], m[10]
    r = [(f * j - g * i) / d, (g * h - e * j) / d, (e * i - f * h) / d, 0.0, (c * i - b * j) / d, (a * j - c * h) / d, (b * h - a * i) / d, 0.0,
         (b * g - c * f) / d, (c * e - a * g) / d, (a * f - b * e) / d, 0.0, 0.0, 0.0, 0.0, 1.0]
    x, y, z = m[12], m[13], m[14]
    r[12:15] = [-(r[k] * x + r[4 + k] * y + r[8 + k] * z) for k in range(3)]
    return r


def turn_normal(m):
    """A function that turns normals by the matrix, right for uneven scale as well."""
    v = inverse([*m[:12], 0.0, 0.0, 0.0, 1.0])

    def turned(n):
        x, y, z = (v[k * 4] * n[0] + v[k * 4 + 1] * n[1] + v[k * 4 + 2] * n[2] for k in range(3))
        size = (x * x + y * y + z * z) ** 0.5 or 1.0
        return x / size, y / size, z / size
    return turned


# ---- writing --------------------------------------------------------------------------------------------------------------------

class Doc:
    def __init__(self, generator: str = "FiveM-Forge"):
        self.data = bytearray()
        self.doc: dict = {"asset": {"version": "2.0", "generator": generator}, "scene": 0}
        self._shared: dict = {}

    def _add(self, kind: str, row: dict) -> int:
        rows = self.doc.setdefault(kind, [])
        rows.append(row)
        return len(rows) - 1

    def _view(self, raw: bytes, target: int = 0) -> int:
        self.data += b"\0" * (-len(self.data) % 4)
        row = {"buffer": 0, "byteOffset": len(self.data), "byteLength": len(raw), **({"target": target} if target else {})}
        self.data += raw
        return self._add("bufferViews", row)

    def accessor(self, values, kind: str = "VEC3", code: int = 5126, target: int = 0, box: bool = False) -> int:
        """`values`: numbers for SCALAR, else tuples. Equal columns are stored once."""
        flat = list(values) if kind == "SCALAR" else [x for v in values for x in v]
        raw = struct.pack(f"<{len(flat)}{_KINDS[code][0]}", *flat)
        key = (raw, kind, code)
        if key not in self._shared:
            row = {"bufferView": self._view(raw, target), "componentType": code, "count": len(flat) // _WIDTH[kind], "type": kind}
            if box and flat:
                width = _WIDTH[kind]
                stored = struct.unpack(f"<{len(flat)}{_KINDS[code][0]}", raw)  # the limits have to be the numbers as they are stored
                row |= {"min": [min(stored[k::width]) for k in range(width)], "max": [max(stored[k::width]) for k in range(width)]}
            self._shared[key] = self._add("accessors", row)
        return self._shared[key]

    def image(self, name: str, png: bytes) -> int:
        """-> the number of a texture that shows the picture."""
        image = self._add("images", {"name": name, "mimeType": "image/png", "bufferView": self._view(png)})
        if "samplers" not in self.doc:
            self._add("samplers", {"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497})
        return self._add("textures", {"name": name, "source": image, "sampler": 0})

    def material(self, name: str, colour: int | None = None, normal: int | None = None, plain=(1, 1, 1, 1), alpha: str = "OPAQUE",
                 glow: bool = False, rough: float = 0.7, extras: dict | None = None) -> int:
        surface: dict = {"metallicFactor": 0.0, "roughnessFactor": rough, "baseColorFactor": list(plain)}
        if colour is not None:
            surface["baseColorTexture"] = {"index": colour}
        row: dict = {"name": name, "pbrMetallicRoughness": surface, "alphaMode": alpha}
        if alpha == "MASK":
            row["alphaCutoff"] = 0.5
        if normal is not None:
            row["normalTexture"] = {"index": normal}
        if glow and colour is not None:
            row |= {"emissiveTexture": {"index": colour}, "emissiveFactor": [1, 1, 1]}
        return self._add("materials", row | ({"extras": extras} if extras else {}))

    def primitive(self, columns: dict, triangles, material: int | None = None) -> dict:
        """columns: POSITION, NORMAL, TEXCOORD_n, JOINTS_n, WEIGHTS_n (bytes that add up to 255), and own ones that begin with _."""
        out = {}
        for name, values in columns.items():
            if name.startswith("JOINTS"):
                big = max((max(v) for v in values), default=0) > 255
                out[name] = self.accessor(values, "VEC4", 5123 if big else 5121, 34962)
            elif name.startswith("WEIGHTS"):
                out[name] = self.accessor(values, "VEC4", 5121, 34962)
                self.doc["accessors"][out[name]]["normalized"] = True
            else:
                kind = {2: "VEC2", 3: "VEC3", 4: "VEC4"}[len(values[0])] if isinstance(values[0], tuple) else "SCALAR"
                out[name] = self.accessor(values, kind, 5126, 34962, box=name == "POSITION")
        row = {"attributes": out, "indices": self.accessor(triangles, "SCALAR", 5125 if len(columns["POSITION"]) > 65534 else 5123, 34963)}
        return row | ({"material": material} if material is not None else {})

    def mesh(self, name: str, primitives: list[dict]) -> int:
        return self._add("meshes", {"name": name, "primitives": primitives})

    def node(self, name: str, mesh: int | None = None, skin: int | None = None, children=(), t=None, r=None, s=None,
             extras: dict | None = None) -> int:
        row: dict = {"name": name}
        for key, value in (("mesh", mesh), ("skin", skin), ("children", list(children) or None), ("translation", t), ("rotation", r), ("scale", s),
                           ("extras", extras)):
            if value is not None:
                row[key] = list(value) if isinstance(value, tuple) else value
        return self._add("nodes", row)

    def skin(self, name: str, joints: list[int], binds: list, root: int) -> int:
        return self._add("skins", {"name": name, "joints": joints, "skeleton": root, "inverseBindMatrices": self.accessor(binds, "MAT4")})

    def save(self, path, roots: list[int]) -> Path:
        self.doc["scenes"] = [{"nodes": roots}]
        self.data += b"\0" * (-len(self.data) % 4)
        self.doc["buffers"] = [{"byteLength": len(self.data)}]
        text = json.dumps(self.doc, ensure_ascii=False, separators=(",", ":")).encode()
        text += b" " * (-len(text) % 4)
        size = 28 + len(text) + len(self.data)
        write_bytes(Path(path), struct.pack("<4sIII4s", b"glTF", 2, size, len(text), b"JSON") + text
                    + struct.pack("<I4s", len(self.data), b"BIN\0") + self.data)
        return Path(path)


# ---- reading --------------------------------------------------------------------------------------------------------------------

@dataclass
class Mesh:
    """One material of one object. Places and normals are those of the whole file, still with Y up."""
    node: str
    material: int | None
    points: list
    normals: list | None
    uvs: list[list]            # one list for each UV map
    triangles: list            # corner numbers in one row
    weights: list | None       # per vertex [(node name of the bone, 0 to 1)]
    colours: list | None
    own: dict = field(default_factory=dict)  # attributes whose name begins with _
    parents: tuple = ()        # names of the nodes above it


@dataclass
class Scene:
    path: Path
    meshes: list
    materials: list            # {"name", "colour": picture name, "normal", "factor", "alpha", "cutoff", "glow"}
    images: dict               # name -> bytes of the picture file
    nodes: list
    worlds: list
    animations: list


class _File:
    def __init__(self, path: Path):
        self.path = path
        raw = path.read_bytes()
        if raw[:4] == b"glTF":
            if len(raw) < 20 or struct.unpack("<I", raw[8:12])[0] > len(raw):
                raise ForgeError(f"{path.name} ends too early", "export or download it again")
            size = struct.unpack("<I", raw[12:16])[0]
            text, rest = raw[20:20 + size], raw[20 + size:]
            self.inside = rest[8:8 + struct.unpack("<I", rest[:4])[0]] if len(rest) > 8 else b""
        else:
            text, self.inside = raw, b""
        try:
            self.doc = json.loads(text)
            if not isinstance(self.doc, dict) or "asset" not in self.doc:
                raise ValueError
        except ValueError:
            raise ForgeError(f"{path.name} is no glTF file", "export it as .glb") from None
        needs = set(self.doc.get("extensionsRequired", ())) - _READS
        if needs:
            packed = needs & {"KHR_draco_mesh_compression", "EXT_meshopt_compression"}
            raise ForgeError(f"{path.name} is compressed ({sorted(packed)[0]})" if packed else f"{path.name} needs {sorted(needs)[0]}",
                             "export it again without compression" if packed else "open it in Blender and export a plain .glb")
        self.buffers = {}

    def rows(self, kind: str) -> list:
        return self.doc.get(kind, [])

    def link(self, uri: str) -> bytes:
        if uri.startswith("data:"):
            return base64.b64decode(uri.partition(",")[2])
        file = self.path.parent / unquote(uri)
        if not file.is_file():
            raise ForgeError(f"{self.path.name} needs {uri}, which is not beside it", "export one .glb that holds everything")
        return file.read_bytes()

    def buffer(self, n: int) -> bytes:
        if n not in self.buffers:
            uri = self.rows("buffers")[n].get("uri")
            self.buffers[n] = self.link(uri) if uri else self.inside
        return self.buffers[n]

    def view(self, n: int) -> tuple[bytes, int, int]:
        v = self.rows("bufferViews")[n]
        return self.buffer(v.get("buffer", 0)), v.get("byteOffset", 0), v.get("byteStride", 0)

    def values(self, n: int) -> list:
        a = self.rows("accessors")[n]
        letter, size, top = _KINDS[a["componentType"]]
        width, count = _WIDTH.get(a["type"], 0), a["count"]
        if not width:
            raise ForgeError(f"{self.path.name}: values of the kind {a['type']} are not read", "export it again as .glb")
        if "bufferView" in a:
            rows = self._table(a["bufferView"], a.get("byteOffset", 0), letter, size, width, count)
        else:
            rows = [(0,) * width] * count
        if "sparse" in a:  # a few values that differ from the rest
            s = a["sparse"]
            kind = _KINDS[s["indices"]["componentType"]]
            at = self._table(s["indices"]["bufferView"], s["indices"].get("byteOffset", 0), kind[0], kind[1], 1, s["count"])
            new = self._table(s["values"]["bufferView"], s["values"].get("byteOffset", 0), letter, size, width, s["count"])
            rows = list(rows)
            for (i,), v in zip(at, new):
                rows[i] = v
        if a.get("normalized") and top:
            rows = [tuple(max(x / top, -1.0) for x in r) for r in rows]
        return [r[0] for r in rows] if width == 1 else rows

    def _table(self, view: int, start: int, letter: str, size: int, width: int, count: int) -> list[tuple]:
        raw, offset, stride = self.view(view)
        one = struct.Struct(f"<{width}{letter}")
        stride, at = stride or one.size, offset + start
        end = at + stride * (count - 1) + one.size if count else at
        if end > len(raw):
            raise ForgeError(f"{self.path.name} ends too early", "export or download it again")
        if stride == one.size:
            return list(one.iter_unpack(raw[at:end]))
        return [one.unpack_from(raw, at + i * stride) for i in range(count)]

    def picture(self, texture) -> tuple[str, bytes] | None:
        if not texture:
            return None
        t = self.rows("textures")[texture["index"]]
        source = t.get("source", next((x["source"] for x in t.get("extensions", {}).values() if "source" in x), None))
        if source is None:
            return None
        image = self.rows("images")[source]
        name = image.get("name") or t.get("name") or Path(unquote(image.get("uri", ""))[:200]).stem or f"image_{source}"
        if "uri" in image:
            return name, self.link(image["uri"])
        raw, at, _ = self.view(image["bufferView"])
        return name, raw[at:at + self.rows("bufferViews")[image["bufferView"]]["byteLength"]]


def _materials(f: _File) -> tuple[list, dict]:
    out, images = [], {}
    for i, m in enumerate(f.rows("materials")):
        surface = m.get("pbrMetallicRoughness", {})
        row = {"name": m.get("name", f"material {i}"), "factor": surface.get("baseColorFactor", [1, 1, 1, 1]), "alpha": m.get("alphaMode", "OPAQUE"),
               "cutoff": m.get("alphaCutoff", 0.5), "glow": any(m.get("emissiveFactor", ()))}
        for key, texture in (("colour", surface.get("baseColorTexture")), ("normal", m.get("normalTexture"))):
            found = f.picture(texture)
            row[key] = found[0] if found else None
            if found:
                images[found[0]] = found[1]
        out.append(row)
    return out, images


def _corners(p: dict, f: _File, count: int) -> list[int]:
    ids = f.values(p["indices"]) if "indices" in p else list(range(count))
    if ids and max(ids) >= count:
        raise ForgeError(f"{f.path.name} names corners it does not hold", "export it again")
    mode = p.get("mode", 4)
    if mode == 4:
        return ids[:len(ids) // 3 * 3]
    if mode == 5:
        rows = [(ids[i], ids[i + 1], ids[i + 2]) if i % 2 == 0 else (ids[i + 1], ids[i], ids[i + 2]) for i in range(len(ids) - 2)]
    elif mode == 6:
        rows = [(ids[0], ids[i], ids[i + 1]) for i in range(1, len(ids) - 1)]
    else:
        return []  # points and lines are no surface
    return [c for t in rows if len(set(t)) == 3 for c in t]


def smooth_normals(points: list, triangles: list) -> list:
    """Normals from the triangles around each point, for files without any."""
    out = [[0.0, 0.0, 0.0] for _ in points]
    for i in range(0, len(triangles), 3):
        a, b, c = triangles[i:i + 3]
        u, v = [[points[k][j] - points[a][j] for j in range(3)] for k in (b, c)]
        n = u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]
        for k in (a, b, c):
            for j in range(3):
                out[k][j] += n[j]
    return [tuple(x / size for x in n) if (size := sum(x * x for x in n) ** 0.5) > 1e-20 else (0.0, 1.0, 0.0) for n in out]


def read(path) -> Scene:
    path = Path(path)
    if not path.is_file():
        raise ForgeError(f"no file {path}", "check the path")
    try:
        return _read(_File(path))
    except (KeyError, IndexError, TypeError, struct.error) as e:
        raise ForgeError(f"{path.name} is damaged: {type(e).__name__} {e}", "export or download it again") from None


def _read(f: _File) -> Scene:
    nodes = f.rows("nodes")
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", ())}
    if len(parent) == len(nodes) and nodes:
        raise ForgeError(f"{f.path.name}: its objects hang on each other in a ring", "export it again")
    worlds: list = [None] * len(nodes)

    def world(i: int) -> list:
        if worlds[i] is None:
            n = nodes[i]
            own = n["matrix"] if "matrix" in n else matrix(n.get("translation", (0, 0, 0)), n.get("rotation", IDENTITY), n.get("scale", (1, 1, 1)))
            worlds[i] = times(world(parent[i]), own) if i in parent else own
        return worlds[i]

    def above(i: int) -> tuple:
        return (nodes[parent[i]].get("name", ""), *above(parent[i])) if i in parent else ()
    meshes = []
    materials, images = _materials(f)
    for i, n in enumerate(nodes):
        world(i)
        if "mesh" not in n:
            continue
        skin = f.rows("skins")[n["skin"]] if "skin" in n else None
        joints = [nodes[j].get("name", f"node {j}") for j in skin["joints"]] if skin else []
        m = _rest(f, skin, world) if skin else worlds[i]
        for p in f.rows("meshes")[n["mesh"]]["primitives"]:
            made = _primitive(f, p, n.get("name") or f.rows("meshes")[n["mesh"]].get("name", f"object {i}"), m, joints)
            if made:
                made.parents = above(i)
                meshes.append(made)
    return Scene(f.path, meshes, materials, images, nodes, worlds, _animations(f))


def _rest(f: _File, skin: dict, world) -> list:
    """Where the skeleton puts a mesh at rest: the place of a bone times its bind matrix, the same for all of them. The place of the
    object itself does not count for a skinned mesh."""
    if "inverseBindMatrices" not in skin:
        return matrix()
    return times(world(skin["joints"][0]), list(f.values(skin["inverseBindMatrices"])[0]))


def _primitive(f: _File, p: dict, name: str, m: list, joints: list) -> Mesh | None:
    a = p["attributes"]
    if "POSITION" not in a:
        return None
    points = [apply(m, v) for v in f.values(a["POSITION"])]
    corners = _corners(p, f, len(points))
    if not corners:
        return None
    if determinant(m) < 0:  # mirrored: the front of each triangle would look inwards
        corners = [c for i in range(0, len(corners), 3) for c in (corners[i], corners[i + 2], corners[i + 1])]
    turned = turn_normal(m)
    normals = [turned(v) for v in f.values(a["NORMAL"])] if "NORMAL" in a else None
    uvs = [[tuple(v) for v in f.values(a[f"TEXCOORD_{k}"])] for k in range(8) if f"TEXCOORD_{k}" in a]
    weights = None
    if joints and "JOINTS_0" in a:
        weights = [[] for _ in points]
        for k in range(8):
            if f"JOINTS_{k}" in a and f"WEIGHTS_{k}" in a:
                for row, js, ws in zip(weights, f.values(a[f"JOINTS_{k}"]), f.values(a[f"WEIGHTS_{k}"])):
                    row += [(joints[j], w) for j, w in zip(js, ws) if w > 0]
    colours = [tuple(c) if len(c) == 4 else (*c, 1.0) for c in f.values(a["COLOR_0"])] if "COLOR_0" in a else None
    own = {k: f.values(n) for k, n in a.items() if k.startswith("_")}
    return Mesh(name, p.get("material"), points, normals, uvs, corners, weights, colours, own)


def _animations(f: _File) -> list[dict]:
    out = []
    for i, a in enumerate(f.rows("animations")):
        rows, end = [], 0.0
        for c in a.get("channels", ()):
            target = c.get("target", {})
            if "node" not in target or target.get("path") not in ("translation", "rotation", "scale"):
                continue
            s = a["samplers"][c["sampler"]]
            when = f.values(s["input"])
            end = max(end, when[-1] if when else 0.0)
            rows.append((target["node"], target["path"], when, f.values(s["output"]), s.get("interpolation", "LINEAR")))
        out.append({"name": a.get("name", f"animation {i}"), "seconds": end, "channels": rows})
    return out
