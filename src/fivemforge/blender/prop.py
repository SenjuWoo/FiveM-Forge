"""Any mesh file to plain game-ready arrays: triangles per LOD and material, images, collision. maps/props.py turns them into a ydr.

args: file, out (folder), scale, height (metres or null), turn (degrees), origin (base | centre | keep), triangles (limit), lods (0 = by size),
collision (auto | box | convex | mesh | none), collision_triangles, directx (normal maps are already green-down), dynamic
Writes <out>/<lod>_<part>.v (12 float32 per vertex: position, normal, colour, uv), .i (uint32) and PNG images.
"""
import math
import re
import struct
import zlib
from pathlib import Path

import bmesh
import bpy
import numpy as np
from forge_bl import args, done
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

OUT = Path(args["out"])
OUT.mkdir(parents=True, exist_ok=True)
FILE = Path(args["file"])
notes = []
LUMA = np.array([0.2126, 0.7152, 0.0722])


# ---- reading ---------------------------------------------------------------------------------------------------------------

def load():
    ext = FILE.suffix.lower()
    if ext == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(FILE), load_ui=False, use_scripts=False)
        return
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(FILE))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(FILE))
    elif hasattr(bpy.ops.wm, "fbx_import"):
        bpy.ops.wm.fbx_import(filepath=str(FILE))
    else:
        bpy.ops.import_scene.fbx(filepath=str(FILE))


def role(name: str) -> str:
    """Exporters mark collision (UCX_, UBX_, *_col) and LODs (_LOD1) in the object's name."""
    n = re.sub(r"\.\d+$", "", name.lower())
    if re.match(r"(ucx|ubx|usp|ucp)_", n) or re.search(r"([_-]col(lision)?|-colonly|-convcol)$", n):
        return "collision"
    m = re.search(r"[_-]lod(\d)$", n)
    return f"lod{min(int(m[1]), 3)}" if m else "lod0"


class Soup:
    """Triangles as arrays of corners: position, normal, uv, colour; one material index per triangle."""

    def __init__(self, pos=None, nor=None, uv=None, col=None, mat=None):
        self.pos = np.zeros((0, 3, 3)) if pos is None else pos
        self.nor = np.zeros((0, 3, 3)) if nor is None else nor
        self.uv = np.zeros((0, 3, 2)) if uv is None else uv
        self.col = np.zeros((0, 3, 4)) if col is None else col
        self.mat = np.zeros(0, np.int64) if mat is None else mat

    def __len__(self):
        return len(self.mat)

    def pick(self, mask):
        return Soup(self.pos[mask], self.nor[mask], self.uv[mask], self.col[mask], self.mat[mask])

    @staticmethod
    def join(rows):
        rows = [r for r in rows if len(r)] or [Soup()]
        return Soup(*(np.concatenate([getattr(r, k) for r in rows]) for k in ("pos", "nor", "uv", "col", "mat")))


materials = []       # bpy materials, None for a surface without one
painted = set()      # indices of materials whose mesh carries vertex colours


def collect() -> dict:
    deps = bpy.context.evaluated_depsgraph_get()
    out = {}
    for inst in deps.object_instances:
        o = inst.object
        if o.type not in ("MESH", "CURVE", "SURFACE", "FONT",
                          "META") or o.hide_render or any("glTF_not_exported" in c.name for c in o.original.users_collection):
            continue
        me = o.to_mesh()
        if me is None or not len(me.polygons):
            continue
        me.calc_loop_triangles()
        n, world = len(me.loop_triangles), np.array(inst.matrix_world)
        loops, verts, poly_mat = np.zeros(n * 3, np.int32), np.zeros(n * 3, np.int32), np.zeros(n, np.int32)
        me.loop_triangles.foreach_get("loops", loops)
        me.loop_triangles.foreach_get("vertices", verts)
        me.loop_triangles.foreach_get("material_index", poly_mat)
        co, no = np.zeros(len(me.vertices) * 3), np.zeros(len(me.loops) * 3)
        me.vertices.foreach_get("co", co)
        me.corner_normals.foreach_get("vector", no)
        pos = (co.reshape(-1, 3) @ world[:3, :3].T + world[:3, 3])[verts].reshape(n, 3, 3)
        nor = (no.reshape(-1, 3) @ np.linalg.inv(world[:3, :3]))[loops].reshape(n, 3, 3)
        uv = np.zeros((n, 3, 2))
        if me.uv_layers.active:
            raw = np.zeros(len(me.loops) * 2)
            me.uv_layers.active.data.foreach_get("uv", raw)
            uv = raw.reshape(-1, 2)[loops].reshape(n, 3, 2)
        col, paint = np.ones((n, 3, 4)), me.color_attributes.active_color if len(me.color_attributes) else None
        if paint is not None and paint.domain in ("POINT", "CORNER"):
            raw = np.zeros(len(paint.data) * 4)
            paint.data.foreach_get("color_srgb", raw)
            col = raw.reshape(-1, 4)[verts if paint.domain == "POINT" else loops].reshape(n, 3, 4)
        slots = []
        for s in o.material_slots:
            m = s.material.original if s.material else None
            if m not in materials:
                materials.append(m)
            slots.append(materials.index(m))
        if not slots:
            if None not in materials:
                materials.append(None)
            slots = [materials.index(None)]
        mat = np.array(slots)[np.minimum(poly_mat, len(slots) - 1)]
        if paint is not None:
            painted.update(set(mat.tolist()))
        if np.linalg.det(world[:3, :3]) < 0:
            pos, nor, uv, col = (a[:, ::-1] for a in (pos, nor, uv, col))
        out.setdefault(role(o.name), []).append(Soup(pos, nor, uv, col, mat))
        o.to_mesh_clear()
    return {k: Soup.join(v) for k, v in out.items()}


def clean(s: Soup) -> Soup:
    area = np.linalg.norm(np.cross(s.pos[:, 1] - s.pos[:, 0], s.pos[:, 2] - s.pos[:, 0]), axis=1)
    s = s.pick(area > 1e-10)
    size = np.linalg.norm(s.nor, axis=2, keepdims=True)
    flat = np.cross(s.pos[:, 1] - s.pos[:, 0], s.pos[:, 2] - s.pos[:, 0])
    flat = np.repeat((flat / np.maximum(np.linalg.norm(flat, axis=1, keepdims=True), 1e-20))[:, None], 3, axis=1)
    s.nor = np.where(size > 1e-6, s.nor / np.maximum(size, 1e-9), flat)
    return s


# ---- meshes -----------------------------------------------------------------------------------------------------------------

def welded(pos, decimals=5):
    """(unique points, corner index per triangle)."""
    points, index = np.unique(np.round(pos.reshape(-1, 3), decimals), axis=0, return_inverse=True)
    return points, index.reshape(-1, 3)


def to_object(s: Soup, name: str):
    points, tri = welded(s.pos)
    ok = (tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2])
    s, tri = s.pick(ok), tri[ok]
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(points))
    me.vertices.foreach_set("co", points.ravel().astype(np.float32))
    me.loops.add(len(tri) * 3)
    me.loops.foreach_set("vertex_index", tri.ravel().astype(np.int32))
    me.polygons.add(len(tri))
    me.polygons.foreach_set("loop_start", np.arange(0, len(tri) * 3, 3, dtype=np.int32))
    me.update(calc_edges=True)
    for k in range(int(s.mat.max(initial=0)) + 1):
        me.materials.append(bpy.data.materials.new(f"slot{k}"))
    me.polygons.foreach_set("material_index", s.mat.astype(np.int32))
    me.uv_layers.new(name="uv").data.foreach_set("uv", s.uv.reshape(-1).astype(np.float32))
    colour = me.color_attributes.new("paint", "FLOAT_COLOR", "CORNER")
    colour.data.foreach_set("color", s.col.reshape(-1).astype(np.float32))
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def decimate(s: Soup, target: int) -> Soup:
    if len(s) <= target:
        return s
    o = to_object(s, "reduce")
    mod = o.modifiers.new("d", "DECIMATE")
    mod.ratio = target / len(s)
    mod.use_collapse_triangulate = True
    o.data.shade_smooth()
    me = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh().copy()
    bpy.data.objects.remove(o)
    me.set_sharp_from_angle(angle=math.radians(45))
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    loops, verts, mat = np.zeros(n * 3, np.int32), np.zeros(n * 3, np.int32), np.zeros(n, np.int32)
    me.loop_triangles.foreach_get("loops", loops)
    me.loop_triangles.foreach_get("vertices", verts)
    me.loop_triangles.foreach_get("material_index", mat)
    co, no, uv, col = np.zeros(len(me.vertices) * 3), np.zeros(len(me.loops) * 3), np.zeros(len(me.loops) * 2), np.zeros(len(me.loops) * 4)
    me.vertices.foreach_get("co", co)
    me.corner_normals.foreach_get("vector", no)
    me.uv_layers["uv"].data.foreach_get("uv", uv)
    me.color_attributes["paint"].data.foreach_get("color", col)
    out = Soup(co.reshape(-1, 3)[verts].reshape(n, 3, 3), no.reshape(-1, 3)[loops].reshape(n, 3, 3), uv.reshape(-1, 2)[loops].reshape(n, 3, 2),
               col.reshape(-1, 4)[loops].reshape(n, 3, 4), mat.astype(np.int64))
    bpy.data.meshes.remove(me)
    return clean(out)


def islands(tri, count):
    """Island number per triangle, by shared points."""
    label = np.arange(count)
    while True:
        low = label[tri].min(axis=1)
        new = label.copy()
        np.minimum.at(new, tri.ravel(), np.repeat(low, 3))
        new = new[new]
        if (new == label).all():
            return label[tri[:, 0]]
        label = new


def open_sheets(pos):
    """Triangles of parts that are a sheet and not a body: many of their edges belong to one triangle only."""
    points, tri = welded(pos, 4)
    isle = islands(tri, len(points))
    edges = np.sort(np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1)
    _, back, count = np.unique(edges, axis=0, return_inverse=True, return_counts=True)
    single = (count[back.ravel()] == 1).reshape(3, -1).sum(axis=0)
    total = np.bincount(isle, minlength=len(points))
    border = np.bincount(isle, weights=single, minlength=len(points))
    return (border / np.maximum(total * 3, 1) > 0.05)[isle]


def with_backs(s: Soup, sheet) -> Soup:
    """The game draws the front of a triangle only."""
    b = s.pick(sheet)
    return Soup.join([s, Soup(b.pos[:, ::-1], -b.nor[:, ::-1], b.uv[:, ::-1], b.col[:, ::-1], b.mat)])


# ---- materials ----------------------------------------------------------------------------------------------------------------

def principled(m):
    if not m or not m.node_tree:
        return None
    return next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def chain(socket):
    """(image, channel name, colour factor, uses vertex colours, alpha threshold) of what feeds a socket."""
    image, channel, factor, paint, cut = None, None, np.ones(3), False, None
    todo, seen = [socket], set()
    while todo:
        s = todo.pop(0)
        for link in s.links if s.is_linked else ():
            n = link.from_node
            if n.type in ("VERTEX_COLOR", "ATTRIBUTE"):
                paint = True
            if n.type == "MATH" and n.operation in ("GREATER_THAN", "LESS_THAN", "ROUND"):  # how importers write a hard edge
                cut = next((float(i.default_value) for i in n.inputs if i.enabled and not i.is_linked), 0.5)
            if n.type == "TEX_IMAGE":
                if image is None and n.image:
                    image = n.image
                    channel = channel or ("Alpha" if link.from_socket.name == "Alpha" else None)
                continue
            if n.type in ("SEPARATE_COLOR", "SEPRGB") and channel is None:
                channel = {"R": "Red", "G": "Green", "B": "Blue"}.get(link.from_socket.name, link.from_socket.name)
            if n.name in seen:
                continue
            seen.add(n.name)
            if n.type in ("MIX", "MIX_RGB") and n.blend_type == "MULTIPLY":
                for i in n.inputs:
                    if i.enabled and i.type == "RGBA" and not i.is_linked:
                        factor = factor * np.array(i.default_value[:3])
            todo += [i for i in n.inputs if i.is_linked]
    return image, channel, factor, paint, cut


_pixels = {}


def pixels(image):
    """Rows from the top, as stored in the file: height x width x 4."""
    if image.name not in _pixels:
        w, h = image.size
        if not w or not h:
            notes.append(f"the image {image.name} is missing, its material became a plain colour")
            _pixels[image.name] = None
        else:
            raw = np.zeros(w * h * 4, np.float32)
            image.pixels.foreach_get(raw)
            _pixels[image.name] = raw.reshape(h, w, 4)[::-1]
    return _pixels[image.name]


def srgb(linear):
    c = np.clip(np.asarray(linear, float), 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def write_png(name: str, a) -> dict:
    a = (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)
    h, w, n = a.shape
    raw = b"".join(b"\0" + a[y].tobytes() for y in range(h))

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))
    head = struct.pack(">IIBBBBB", w, h, 8, {3: 2, 4: 6}[n], 0, 0, 0)
    (OUT / name).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(raw, 1)) + chunk(b"IEND", b""))
    return {"file": name, "size": [w, h]}


def sample(img, uv):
    h, w = img.shape[:2]
    return img[np.floor((1 - uv[..., 1]) % 1.0 * h).astype(int) % h, np.floor(uv[..., 0] % 1.0 * w).astype(int) % w]


def one(img, channel):
    return img[..., {"Red": 0, "Green": 1, "Blue": 2, "Alpha": 3}.get(channel, 0)]


def fit(img, shape):
    """Nearest-neighbour to the size of another map."""
    h, w = shape
    return img if img.shape[:2] == (h, w) else img[np.arange(h) * img.shape[0] // h][:, np.arange(w) * img.shape[1] // w]


def read_material(m) -> dict:
    p = principled(m)
    d = {"name": m.name if m else "plain", "base": None, "factor": np.ones(3), "alpha": None, "opacity": 1.0, "normal": None, "strength": 1.0,
         "rough": None, "roughness": 0.6,
         "metal": None, "metallic": 0.0, "glow": None, "glow_colour": np.zeros(3), "paint": False, "cut": None}
    if p is None:
        d["factor"] = np.array(m.diffuse_color[:3]) if m else np.full(3, 0.6)
        return d
    base = p.inputs["Base Color"]
    img, _, factor, d["paint"], _ = chain(base)
    d["base"] = pixels(img) if img else None
    d["factor"] = factor if base.is_linked else np.array(base.default_value[:3])
    alpha = p.inputs["Alpha"]
    if alpha.is_linked:
        img, channel, _, _, d["cut"] = chain(alpha)
        a = pixels(img) if img else None
        d["alpha"] = one(a, channel or "Alpha") if a is not None else None
    else:
        d["opacity"] = float(alpha.default_value)
    if p.inputs["Transmission Weight"].default_value > 0.5 and not p.inputs["Transmission Weight"].is_linked:
        d["opacity"] = min(d["opacity"], 0.3)
    bump = next((link.from_node for link in p.inputs["Normal"].links if link.from_node.type == "NORMAL_MAP"), None)
    if bump:
        img = chain(bump.inputs["Color"])[0]
        d["normal"] = pixels(img) if img else None
        d["strength"] = float(bump.inputs["Strength"].default_value)
    for key, value, socket in (("rough", "roughness", "Roughness"), ("metal", "metallic", "Metallic")):
        s = p.inputs[socket]
        img, channel, *_ = chain(s)
        a = pixels(img) if img else None
        d[key] = one(a, channel) if a is not None else None
        d[value] = 0.5 if s.is_linked else float(s.default_value)
    s, power = p.inputs["Emission Color"], p.inputs["Emission Strength"]
    if power.is_linked or power.default_value > 0:
        img, _, factor, *_ = chain(s)
        d["glow"] = pixels(img) if img else None
        d["glow_colour"] = factor if s.is_linked else np.array(s.default_value[:3])
    return d


def gloss(d, shape=None):
    """How strong the highlight is, from roughness and metal."""
    r = fit(d["rough"], shape) if shape and d["rough"] is not None else d["roughness"]
    m = fit(d["metal"], shape) if shape and d["metal"] is not None else d["metallic"]
    return np.clip((1 - r) ** 1.5 * (0.55 + 0.45 * m) + 0.12 * m, 0.02, 1.0)


def describe(d) -> dict:
    """Images and shader of a material that has a texture of its own."""
    key, name = d["key"], d["name"]
    base = d["base"]
    shape = (base if base is not None else d["normal"] if d["normal"] is not None else d["alpha"]).shape[:2]
    rgb = (base[..., :3] if base is not None else np.ones((*shape, 3))) * srgb(d["factor"])
    out, blend = {"name": name, "maps": {}}, ""
    if d["alpha"] is not None or d["opacity"] < 0.99:
        a = fit(d["alpha"], shape) if d["alpha"] is not None else np.full(shape, d["opacity"])
        if d["cut"] is not None and d["alpha"] is not None:
            a = np.clip((a - d["cut"]) * 6 + 0.5, 0, 1)
        half = float(((a > 0.1) & (a < 0.9)).mean())
        if float(a.min()) < 0.9:
            blend = "_alpha" if d["alpha"] is None or half > 0.2 and d["cut"] is None else "_cutout"
            rgb = np.concatenate([rgb, a[..., None]], axis=2)
    out["maps"]["DiffuseSampler"] = write_png(f"{key}_d.png", rgb)
    if d["normal"] is not None:
        n = np.array(d["normal"][..., :3])
        if not args["directx"]:
            n[..., 1] = 1 - n[..., 1]
        n[..., :2] = 0.5 + (n[..., :2] - 0.5) * min(d["strength"], 1.0)
        out["maps"]["BumpSampler"] = write_png(f"{key}_n.png", n)
        g = gloss(d, n.shape[:2])
        out["maps"]["SpecSampler"] = write_png(f"{key}_s.png", np.repeat(np.broadcast_to(np.asarray(g), n.shape[:2])[..., None], 3, axis=2))
        out["shader"] = "normal_spec" + blend
    elif d["rough"] is not None and blend != "_cutout":
        g = gloss(d, shape)
        out["maps"]["SpecSampler"] = write_png(f"{key}_s.png", np.repeat(np.broadcast_to(np.asarray(g), shape)[..., None], 3, axis=2))
        out["shader"] = "spec" + blend
    else:
        out["shader"] = {"": "default", "_alpha": "alpha", "_cutout": "cutout"}[blend]
    return out


DARK, PARTLY, LIT = 0, 1, 2
GRID = np.array([(a, b, 16 - a - b) for a in range(17) for b in range(17 - a)]) / 16  # spots spread over a triangle


def glowing(s: Soup, d) -> np.ndarray:
    """DARK, PARTLY or LIT per triangle: how much of it is bright in the emission map."""
    if d["glow"] is None:
        return np.full(len(s), LIT if float(d["glow_colour"] @ LUMA) > 0.05 else DARK)
    bright = (d["glow"][..., :3] * srgb(d["glow_colour"])).max(axis=2)[..., None]
    h, w = bright.shape[:2]
    rows, columns = (np.arange(min(n, 16)) * n // min(n, 16) for n in (h, w))
    coarse = np.maximum.reduceat(np.maximum.reduceat(bright, rows, axis=0), columns, axis=1)  # thin lines between the spots count as well
    out = np.zeros(len(s), np.int64)
    for k in range(0, len(s), 4096):
        uv = np.einsum("gc,tcx->tgx", GRID, s.uv[k:k + 4096])
        on = sample(bright, uv)[..., 0] > 0.2
        wide = np.ptp(s.uv[k:k + 4096], axis=1).max(axis=1) > 1 / 16
        some = on.any(axis=1) | wide & (sample(coarse, uv)[..., 0] > 0.2).any(axis=1)
        out[k:k + 4096] = np.where(on.mean(axis=1) > 0.6, LIT, np.where(some, PARTLY, DARK))
    return out


def halo(d) -> dict:
    """The bright part of an emission map as a picture of its own: what does not shine is transparent."""
    glow = d["glow"][..., :3] * srgb(d["glow_colour"])
    a = glow.max(axis=2, keepdims=True)
    lit = a[..., 0] > 0.2
    colour = np.where(a > 0.02, glow / np.maximum(a, 0.02), glow[lit].mean(axis=0) if lit.any() else 0)
    return {"name": d["name"] + " (glow)", "shader": "emissive_alpha",
            "maps": {"DiffuseSampler": write_png(f"{d['key']}_g.png", np.concatenate([colour, a], axis=2))}}


def assign(lods: dict) -> tuple[list, dict]:
    """(parts, {lod: [(part index, triangles)]}). Plain colours share one small palette, so ten materials cost one draw call."""
    used = sorted({int(i) for s in lods.values() for i in np.unique(s.mat)})
    parts, out = [], {k: [] for k in lods}
    info = {i: read_material(materials[i]) for i in used}
    plain = {}  # part name: {lod: [(triangles, colours, gloss)]}

    def put(lod, part, s):
        if len(s):
            out[lod].append((part, s))
    for i in used:
        d = info[i]
        d["key"] = f"m{i}"
        painted_here = i in painted and (d["paint"] or FILE.suffix.lower() in (".obj", ".blend") and d["base"] is None and d["paint"])
        textured = d["base"] is not None or d["normal"] is not None or d["alpha"] is not None
        if d["base"] is not None and painted_here:
            notes.append(f"{d['name']}: vertex colours on top of a texture are dropped; bake them into the texture to keep them")
        cache = {}
        for lod, all_ in lods.items():
            s = all_.pick(all_.mat == i)
            if not len(s):
                continue
            shine = glowing(s, d)
            glow = s.pick(shine == PARTLY)
            if len(glow):  # the surface stays as it is, its bright part lies 3 mm above it
                if "glow" not in cache:
                    cache["glow"] = len(parts)
                    parts.append(halo(d))
                glow.pos = glow.pos + glow.nor * 0.003
                put(lod, cache["glow"], glow)
            for lit in (False, True):
                t = s.pick((shine == LIT) == lit)
                if not len(t):
                    continue
                if textured or lit and d["glow"] is not None:
                    if lit not in cache:
                        cache[lit] = len(parts)
                        if lit:
                            base = d["base"]
                            colour = srgb(d["glow_colour"])
                            if d["glow"] is not None:
                                shining = d["glow"][..., :3] * colour
                            elif d["base"] is not None:  # a glow without a picture of its own: the picture of the surface shines, tinted
                                shining = base[..., :3] * srgb(d["factor"]) * colour / colour.max()
                            else:
                                shining = np.broadcast_to(colour, (4, 4, 3))
                            parts.append({"name": d["name"] + " (lit)", "shader": "emissive",
                                          "maps": {"DiffuseSampler": write_png(f"m{i}_e.png", shining)}})
                        else:
                            parts.append(describe(d))
                    put(lod, cache[lit], t)
                else:
                    kind = "emissive" if lit else "alpha" if d["opacity"] < 0.99 else "spec"
                    colour = np.repeat(srgb(d["glow_colour"] if lit and d["glow"] is None else d["factor"])[None], len(t), axis=0)
                    if painted_here:
                        colour = colour * t.col.mean(axis=1)[:, :3]
                    key = (kind, round(d["opacity"], 2)) if kind == "alpha" else (kind, 0)
                    plain.setdefault(key, {}).setdefault(lod, []).append((t, colour, np.full(len(t), float(gloss(d)))))
    for (kind, opacity), by_lod in plain.items():
        rows = np.concatenate([np.concatenate([c, g[:, None]], axis=1) for r in by_lod.values() for _, c, g in r])
        steps = 31
        while len(table := np.unique(np.round(rows * steps), axis=0)) > 1024:
            steps //= 2
        n = math.ceil(math.sqrt(len(table)))
        cell = 16 if n <= 4 else 8 if n <= 16 else 4  # a block of the texture format is 4 pixels wide
        side = 2 ** math.ceil(math.log2(n * cell))
        per = side // cell
        img = np.zeros((side, side, 4))
        for k, c in enumerate(table / steps):
            y, x = k // per * cell, k % per * cell
            img[y:y + cell, x:x + cell] = c
        key, maps = f"p{len(parts)}", {}
        if kind == "alpha":
            maps["DiffuseSampler"] = write_png(f"{key}_d.png", np.concatenate([img[..., :3], np.full((side, side, 1), opacity)], axis=2))
        else:
            maps["DiffuseSampler"] = write_png(f"{key}_d.png", img[..., :3])
        if kind == "spec":
            maps["SpecSampler"] = write_png(f"{key}_s.png", np.repeat(img[..., 3:], 3, axis=2))
        parts.append({"name": f"{len(table)} plain colours ({kind})", "shader": kind, "maps": maps, "plain": True})
        for lod, r in by_lod.items():
            for t, c, g in r:
                want = np.round(np.concatenate([c, g[:, None]], axis=1) * steps)
                order = {tuple(row): k for k, row in enumerate(table.tolist())}
                k = np.array([order[tuple(row)] for row in want.tolist()])
                centre = np.stack([(k % per + 0.5) * cell / side, 1 - (k // per + 0.5) * cell / side], axis=1)
                t.uv = np.repeat(centre[:, None], 3, axis=1)
                put(lod, len(parts) - 1, t)
    merged = {}
    for lod, rows in out.items():
        merged[lod] = [(k, Soup.join([s for p, s in rows if p == k])) for k in sorted({p for p, _ in rows})]
    return parts, merged


# ---- light, collision ------------------------------------------------------------------------------------------------------------

def shade(points, normals, tree, reach) -> np.ndarray:
    """Ambient light per point, 0 to 1: how much of the half sphere above it is free."""
    k = np.arange(28) + 0.5
    phi, z = math.pi * (1 + 5 ** 0.5) * k, 1 - k / 28 * 0.95
    rays = np.stack([np.cos(phi) * np.sqrt(1 - z * z), np.sin(phi) * np.sqrt(1 - z * z), z], axis=1)
    out = np.ones(len(points))
    for i, (p, n) in enumerate(zip(points, normals)):
        turn = Vector((0, 0, 1)).rotation_difference(Vector(n)).to_matrix()
        start = Vector(p) + Vector(n) * reach * 0.004
        hit = sum(1 - d / reach for _, _, _, d in (tree.ray_cast(start, turn @ Vector(r), reach) for r in rays) if d is not None)
        out[i] = 1 - hit / len(rays)
    return out


def hull(points, limit: int):
    """(vertices, triangles) of the convex hull, simplified by moving points onto a growing grid."""
    size = float(np.max(points.max(axis=0) - points.min(axis=0)))
    step = 0.0
    while True:
        pts = np.unique(np.round(points / step) * step if step else np.round(points, 4), axis=0)
        bm = bmesh.new()
        for p in pts:
            bm.verts.new(p)
        r = bmesh.ops.convex_hull(bm, input=bm.verts[:])
        bmesh.ops.delete(bm, geom=list({v for v in r["geom_interior"] + r["geom_unused"] if isinstance(v, bmesh.types.BMVert)}), context="VERTS")
        bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(1), verts=bm.verts[:], edges=bm.edges[:])
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        if len(bm.faces) <= limit or step > size / 4:
            break
        bm.free()
        step = max(step * 1.4, size / 200)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.verts.index_update()
    volume = bm.calc_volume(signed=True)
    tris = [[v.index for v in (f.verts if volume > 0 else reversed(f.verts))] for f in bm.faces]
    out = [[round(c, 5) for c in v.co] for v in bm.verts], tris, abs(volume)
    bm.free()
    return out


def collision(solid: Soup, given: Soup | None) -> dict:
    want = args["collision"]
    if want == "none":
        return {"kind": "none"}
    pos = given.pos if given is not None and len(given) else solid.pos
    lo, hi = pos.reshape(-1, 3).min(axis=0), pos.reshape(-1, 3).max(axis=0)
    size = np.maximum(hi - lo, 0.02)
    box = {"kind": "box", "lo": [round(float(c), 4) for c in (lo + hi - size) / 2], "hi": [round(float(c), 4) for c in (lo + hi + size) / 2]}
    if want == "box" or min(hi - lo) < 0.005 and want != "mesh":
        return box
    points, tri = welded(pos, 4)
    v, t, volume = hull(points, 120)
    whole = {"kind": "convex", "parts": [{"v": v, "t": t}]}
    if want == "auto" and volume / float(np.prod(size)) > 0.93:
        return box
    isle = islands(tri, len(points))
    pieces = [points[np.unique(tri[isle == i])] for i in np.unique(isle)]
    pieces = [p for p in pieces if len(p) > 3 and min(p.max(axis=0) - p.min(axis=0)) > 0.004]
    if 1 < len(pieces) <= 16:
        hulls = [hull(p, 60) for p in pieces]
        if sum(h[2] for h in hulls) < volume * 0.7:
            whole["parts"] = [{"v": a, "t": b} for a, b, _ in hulls]
    a, b, c = (points[tri[:, i]] - lo for i in range(3))
    filled = abs(float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6))
    if want == "convex" or args["dynamic"] or given is not None and len(given) or want == "auto" and filled / max(volume, 1e-9) > 0.88:
        return whole
    s = decimate(Soup(pos, np.zeros_like(pos) + [0, 0, 1], np.zeros((len(pos), 3, 2)), np.ones((len(pos), 3, 4)), np.zeros(len(pos), np.int64)),
                 args["collision_triangles"])
    s = with_backs(s, open_sheets(s.pos))
    v, t = welded(s.pos, 4)
    return {"kind": "mesh", "parts": [{"v": v.round(4).tolist(), "t": t.tolist()}]}


# ---- everything together -----------------------------------------------------------------------------------------------------------

load()
soups = {k: clean(v) for k, v in collect().items()}
given = soups.pop("collision", None)
if "lod0" not in soups and soups:
    soups["lod0"] = soups.pop(min(soups))
if not soups or not len(soups["lod0"]):
    raise ValueError(f"no triangles in {FILE.name}: nothing visible, or only empties and armatures")
source = len(soups["lod0"])
corners = soups["lod0"].pos.reshape(-1, 3)
lo, hi = corners.min(axis=0), corners.max(axis=0)
size = hi - lo
factor = args["height"] / max(float(size[2]), 1e-6) if args["height"] else args["scale"]
shift = {"base": np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]]), "centre": (lo + hi) / 2, "keep": np.zeros(3)}[args["origin"]]
turn = np.array(Matrix.Rotation(math.radians(args["turn"]), 3, "Z"))
for s in [*soups.values(), *([given] if given is not None else [])]:
    s.pos = (s.pos - shift) * factor @ turn.T
    s.nor = s.nor @ turn.T
size = size * factor
diag = float(np.linalg.norm(size))

high = decimate(soups["lod0"], args["triangles"])
lods = {"High": high}
names = ("Medium", "Low", "VeryLow")
made = [soups[k] for k in sorted(soups) if k != "lod0"]
if made and args["lods"] != 1:
    for n, s in zip(names, made):
        lods[n] = s
else:
    count = args["lods"] or (1 if len(high) < 1500 else 2 if len(high) < 6000 else 3)
    for n, share in list(zip(names, (0.3, 0.1, 0.03)))[:count - 1]:
        low = decimate(high, max(int(len(high) * share), 12))
        if len(low) < 0.8 * len(list(lods.values())[-1]):
            lods[n] = low

backs = {}
for n, s in lods.items():
    sheet = open_sheets(s.pos)
    backs[n] = int(sheet.sum())
    lods[n] = with_backs(s, sheet)
if backs["High"]:
    notes.append(f"{backs['High']} triangles belong to thin sheets and got a back side, the game draws only the front of a triangle")
solid = collision(high, given)

parts, split = assign(lods)
points, tri = welded(lods["High"].pos)
tree = BVHTree.FromPolygons(points.tolist(), tri.tolist())
geometry = {}
for lod, rows in split.items():
    for k, s in rows:
        n = len(s)
        flat = np.concatenate([s.pos.reshape(-1, 3), s.nor.reshape(-1, 3), s.uv.reshape(-1, 2)], axis=1)
        uniq, index = np.unique(np.round(flat, 5), axis=0, return_inverse=True)
        index = index.reshape(-1, 3)
        keep = (index[:, 0] != index[:, 1]) & (index[:, 1] != index[:, 2]) & (index[:, 0] != index[:, 2])
        spots, back = np.unique(np.round(uniq[:, :6], 3), axis=0, return_inverse=True)
        light = shade(spots[:, :3], spots[:, 3:], tree, max(diag * 0.35, 0.05))[back.ravel()] if len(spots) <= 60000 else np.ones(len(uniq))
        colour = np.stack([light, light, light, np.ones(len(uniq))], axis=1)
        uv = np.stack([uniq[:, 6], 1 - uniq[:, 7]], axis=1)
        np.concatenate([uniq[:, :6], colour, uv], axis=1).astype("<f4").tofile(OUT / f"{lod}_{k}.v")
        index[keep].astype("<u4").tofile(OUT / f"{lod}_{k}.i")
        geometry.setdefault(lod, []).append({"part": k, "file": f"{lod}_{k}"})
done({"parts": parts, "geometry": geometry, "collision": solid, "size": [round(float(c), 4) for c in size], "source_triangles": source,
      "moving": sorted({a.name for a in bpy.data.actions if a.frame_range[1] > a.frame_range[0]}), "notes": notes})
