"""Any model file -> plain triangles in the game's weapon space, for weapons/model.py. Also draws the check picture.

args: file, out, base {min, max}, barrel (find its end), marks {bone: place}, axis (0 = the barrel runs along +X, 2 = the blade runs up +Z), forward, up, length, scale, offset, hi, low, texture, one_part
Writes out/<part>_<hi|low>_<n>.bin (float32 x y z nx ny nz u v per corner, already unique, then uint32 triangles) and PNG textures.
"""
import math
import re
from pathlib import Path

import bmesh
import bpy
import numpy as np
from forge_bl import args, done
from mathutils import Matrix, Vector

OUT = Path(args["out"])
BONE = re.compile(r"(?i)^(gun_|wap|aap|nm_|bulb_)")
MAG = re.compile(r"(?i)(^|[_\W])(mag\d*|magazine|clip\d*)([_\W]|$)")
IGNORE = re.compile(r"(?i)^(ucx_|col_|collision)")


def load(path):
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    ext = path.suffix.lower()
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
    elif ext == ".stl":
        bpy.ops.wm.stl_import(filepath=str(path))
    elif ext == ".ply":
        bpy.ops.wm.ply_import(filepath=str(path))
    elif ext == ".blend":
        with bpy.data.libraries.load(str(path)) as (src, dst):
            dst.objects = src.objects
        for o in dst.objects:
            if o:
                bpy.context.scene.collection.objects.link(o)
    else:
        raise ValueError(f"{ext} files cannot be read; use glb, fbx, obj, ply, stl or blend")
    bpy.context.view_layer.update()


def baked(objects, name):
    """One mesh object in world space from the evaluated objects, triangulated."""
    deps = bpy.context.evaluated_depsgraph_get()
    made = []
    for o in objects:
        me = bpy.data.meshes.new_from_object(o.evaluated_get(deps), preserve_all_data_layers=True, depsgraph=deps)
        me.transform(o.matrix_world)
        if o.matrix_world.determinant() < 0:
            me.flip_normals()
        for layer in list(me.uv_layers)[1:]:
            me.uv_layers.remove(layer)
        if me.uv_layers:
            me.uv_layers[0].name = "UV"
        n = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(n)
        if not me.materials:
            me.materials.append(bpy.data.materials.new("plain"))
        made.append(n)
    bpy.ops.object.select_all(action="DESELECT")
    for n in made:
        n.select_set(True)
    bpy.context.view_layer.objects.active = made[0]
    if len(made) > 1:
        bpy.ops.object.join()
    o = bpy.context.view_layer.objects.active
    mod = o.modifiers.new("tri", "TRIANGULATE")
    mod.keep_custom_normals = True
    bpy.ops.object.modifier_apply(modifier="tri")
    return o


def coords(o):
    a = np.empty(len(o.data.vertices) * 3, np.float32)
    o.data.vertices.foreach_get("co", a)
    return a.reshape(-1, 3)


AXES = {"+x": (1, 0, 0), "-x": (-1, 0, 0), "+y": (0, 1, 0), "-y": (0, -1, 0), "+z": (0, 0, 1), "-z": (0, 0, -1)}


def orient(points):
    """Rotation into weapon space, and how it was decided."""
    size = points.max(0) - points.min(0)
    said = "as given"
    if args["axis"] == 2:  # blades, bats, bottles stand upright
        forward = args.get("forward")
        if not forward:
            k = int(size.argmax())
            forward, said = "+" + "xyz"[k], "the long side points up"
            lo, hi = thickness(points, k)
            if k != 2 and lo > hi:
                said += "; the thicker end was taken for the handle"
            elif k != 2:
                forward = "-" + forward[1]
                said += "; the thicker end was taken for the handle"
        up = Vector(AXES[forward])
        side = Vector(AXES[args.get("up") or ("+x" if forward[1] != "x" else "+z")])
        side = (side - up * side.dot(up)).normalized()
        return Matrix((side, up.cross(side), up)).to_4x4(), forward, said
    up = Vector(AXES[args.get("up") or "+z"])
    forward = args.get("forward")
    if not forward:
        flat = [i for i in range(3) if abs(up[i]) < 0.5]
        k = max(flat, key=lambda i: size[i])
        lo, hi = thickness(points, k)
        forward = ("-" if lo < hi else "+") + "xyz"[k]
        said = "the long side is the barrel; its thinner end was taken for the muzzle"
    f = Vector(AXES[forward])
    if abs(f.dot(up)) > 0.1:
        raise ValueError(f"--forward {forward} and --up {args.get('up') or '+z'} are the same axis")
    return Matrix((f, up.cross(f), up)).to_4x4(), forward, said


def thickness(points, k):
    """Mean cross-section of the first and last fifth along axis k."""
    a = points[:, k]
    lo, hi = a.min(), a.max()
    cut = (hi - lo) / 5
    rest = [i for i in range(3) if i != k]

    def area(mask):
        p = points[mask][:, rest]
        return float(np.prod(p.max(0) - p.min(0))) if len(p) > 1 else 0.0
    return area(a <= lo + cut), area(a >= hi - cut)


def lowered(o, triangles, name):
    """A copy with at most this many triangles."""
    c = o.copy()
    c.data = o.data.copy()
    c.name = name
    bpy.context.scene.collection.objects.link(c)
    if len(c.data.polygons) > triangles:
        bpy.context.view_layer.objects.active = c
        mod = c.modifiers.new("less", "DECIMATE")
        mod.ratio = triangles / len(c.data.polygons)
        mod.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier="less")
    return c


def dump(o, stem):
    """One file per material."""
    me = o.data
    loops, tris = len(me.loops), len(me.polygons)
    vi, no, uv = np.empty(loops, np.int32), np.empty(loops * 3, np.float32), np.zeros(loops * 2, np.float32)
    me.loops.foreach_get("vertex_index", vi)
    me.corner_normals.foreach_get("vector", no)
    if me.uv_layers:
        me.uv_layers[0].uv.foreach_get("vector", uv)
    mat = np.empty(tris, np.int32)
    me.polygons.foreach_get("material_index", mat)
    uv = uv.reshape(-1, 2)
    uv[:, 1] = 1 - uv[:, 1]
    rows = np.hstack([coords(o)[vi], no.reshape(-1, 3), uv]).astype(np.float32)
    out = []
    for m in np.unique(mat):
        ids = np.flatnonzero(mat == m)
        corners = rows[(ids[:, None] * 3 + np.arange(3)).ravel()]
        key = np.round(corners, 5)
        _, first, back = np.unique(key, axis=0, return_index=True, return_inverse=True)
        t = back.reshape(-1, 3).astype(np.uint32)
        t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
        if not len(t):
            continue
        f = OUT / f"{stem}_{len(out)}.bin"
        f.write_bytes(corners[first].tobytes() + t.tobytes())
        slot = me.materials[min(m, len(me.materials) - 1)]
        out.append({"file": f.name, "vertices": int(len(first)), "triangles": int(len(t)), "material": slot.name if slot else "plain"})
    return out


# ---- textures --------------------------------------------------------------------------------------------------------------

def source(socket):
    """(image, channel or None) behind a socket."""
    seen = 0
    while socket and socket.is_linked and seen < 12:
        link = socket.links[0]
        node, seen = link.from_node, seen + 1
        if node.type == "TEX_IMAGE":
            return node.image, None
        if node.type in ("SEPARATE_COLOR", "SEPRGB"):
            img, _ = source(node.inputs[0])
            return img, {"Red": 0, "Green": 1, "Blue": 2, "R": 0, "G": 1, "B": 2}.get(link.from_socket.name, 0)
        nxt = next((s for s in node.inputs if s.is_linked and s.type in ("RGBA", "VECTOR", "VALUE")), None)
        if nxt is None:
            return None, None
        socket = nxt
    return None, None


def pixels(img, size):
    c = img.copy()
    if tuple(c.size) != size:
        c.scale(*size)
    a = np.empty(size[0] * size[1] * 4, np.float32)
    c.pixels.foreach_get(a)
    bpy.data.images.remove(c)
    return a.reshape(size[1], size[0], 4)


def save(name, data):
    h, w = data.shape[:2]
    img = bpy.data.images.new(name, w, h, alpha=True, is_data=True)  # is_data: the numbers are written as they are
    img.pixels.foreach_set(np.ascontiguousarray(np.clip(data, 0, 1), np.float32).ravel())
    img.filepath_raw, img.file_format = str(OUT / f"{name}.png"), "PNG"
    img.save()
    return f"{name}.png"


def power(n):
    return max(4, min(args["texture"], 2 ** round(math.log2(max(n, 4)))))


def textures(material, index):
    node = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if material and material.node_tree else None
    get = (lambda n: node.inputs[n]) if node else (lambda n: None)
    base, _ = source(get("Base Color"))
    normal, _ = source(get("Normal"))
    rough, rc = source(get("Roughness"))
    metal, mc = source(get("Metallic"))
    row = {"name": material.name if material else "plain", "from_images": [i.name for i in (base, normal, rough) if i]}
    sizes = [i.size for i in (base, normal, rough) if i and i.size[0]]
    size = (power(max(s[0] for s in sizes)), power(max(s[1] for s in sizes))) if sizes else (16, 16)
    h, w = size[1], size[0]
    if base:
        diff = pixels(base, size)
    else:
        c = list(get("Base Color").default_value) if node else [0.5, 0.5, 0.5, 1]
        srgb = [x * 12.92 if x < 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055 for x in c[:3]]
        diff = np.tile(np.array([*srgb, 1], np.float32), (h, w, 1))
    row["alpha"] = bool(base and diff[..., 3].min() < 0.5)
    row["diffuse"] = save(f"t{index}_d", diff)
    n = pixels(normal, size) if normal else np.tile(np.array([0.5, 0.5, 1, 1], np.float32), (h, w, 1))
    n[..., 3] = 1
    if not args.get("directx"):
        n[..., 1] = 1 - n[..., 1]  # model files have green up, the game has it down
    row["normal"] = save(f"t{index}_n", n)

    def level(img, channel, socket, default):
        if img:
            a = pixels(img, size)
            return a[..., channel] if channel is not None else a[..., :3].mean(-1)
        return np.full((h, w), get(socket).default_value if node else default, np.float32)
    gloss = 1 - level(rough, rc, "Roughness", 0.6)
    shine = level(metal, mc, "Metallic", 0.0)
    spec = np.ones((h, w, 4), np.float32)
    spec[..., 0] = np.clip(gloss * (0.45 + 0.55 * shine), 0, 1)  # red: strength of the highlight
    spec[..., 1] = gloss                                          # green: how tight it is
    spec[..., 2] = 0.25 + 0.75 * shine
    row["spec"] = save(f"t{index}_s", spec)
    return row


# ---- the check picture -------------------------------------------------------------------------------------------------------

def picture(objects, marks, file):
    """Side view (what a player sees from the right) and top view, with the skeleton's points marked."""
    sc = bpy.context.scene
    keep = set(objects)
    for o in bpy.data.objects:
        o.hide_render = o not in keep
    pts = np.vstack([coords(o) for o in objects])
    lo, hi = pts.min(0), pts.max(0)
    mid, size = (lo + hi) / 2, float((hi - lo).max())
    colours = {"hand": (0.05, 0.9, 0.1, 1), "muzzle": (1, 0.05, 0.02, 1), "magazine": (0.1, 0.35, 1, 1), "other": (1, 0.8, 0.05, 1)}
    for name, p in marks.items():
        kind = "hand" if name.lower() == "gun_gripr" else "muzzle" if name.lower() == "gun_muzzle" else "magazine" if name.lower() == "wapclip" else "other"
        me = bpy.data.meshes.new(name)
        s = bpy.data.objects.new(name, me)
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=8, radius=size * (0.014 if kind != "other" else 0.008))
        bm.to_mesh(me)
        bm.free()
        m = bpy.data.materials.new(name)
        m.diffuse_color = colours[kind]
        me.materials.append(m)
        s.location = p
        s.show_in_front = True
        sc.collection.objects.link(s)
    sc.render.engine = "BLENDER_WORKBENCH"
    sh = sc.display.shading
    sh.light, sh.color_type, sh.show_xray, sh.xray_alpha = "STUDIO", "TEXTURE", True, 0.9
    sh.show_cavity, sh.cavity_type, sh.studiolight_intensity = True, "BOTH", 1.6
    sc.render.film_transparent = False
    if sc.world is None:
        sc.world = bpy.data.worlds.new("w")
    sh.background_type, sh.background_color = "VIEWPORT", (0.42, 0.45, 0.5)  # guns are dark
    sc.render.resolution_x, sc.render.resolution_y = 900, 420
    sc.view_settings.view_transform = "Standard"
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    cam.data.type, cam.data.clip_end = "ORTHO", 100
    sc.camera = cam
    shots = []
    # looking along -d; the long axis always runs to the right of the picture
    right, views = (Vector((0, 0, 1)), {"side": (0, -1, 0), "front": (1, 0, 0)}) if args["axis"] == 2 else (Vector((1, 0, 0)), {"side": (0, -1, 0), "top": (0, 0, 1)})
    for name, d in views.items():
        z = Vector(d)
        cam.matrix_world = Matrix.Translation(Vector([float(x) for x in mid]) + z * (size * 3 + 1)) @ Matrix((right, z.cross(right), z)).transposed().to_4x4()
        cam.data.ortho_scale = max(size * 1.15, 900 / 420 * 1.1 * float(np.sort(hi - lo)[-2]))
        sc.render.filepath = str(OUT / f"view_{name}.png")
        bpy.ops.render.render(write_still=True)
        shots.append(OUT / f"view_{name}.png")
    imgs = [bpy.data.images.load(str(s)) for s in shots]
    a = np.vstack([pixels(i, (900, 420)) for i in reversed(imgs)])
    a[..., 3] = 1
    img = bpy.data.images.new("sheet", 900, 840, is_data=True)
    img.pixels.foreach_set(a.astype(np.float32).ravel())
    img.filepath_raw, img.file_format = file, "PNG"
    img.save()


def muzzle(q, points):
    """Put the muzzle, and the suppressor that sits on it, on the end of the barrel: the middle of the foremost two centimetres of the mesh.
    Without this the flash and the bullet start where the base weapon ends. Adds to points and returns what to tell."""
    bone = next((n for n in args["marks"] if n.lower() == "gun_muzzle"), None)
    if not bone or any(n.lower() == "gun_muzzle" for n in points):
        return ""
    tip = q[q[:, 0] > q[:, 0].max() - 0.02]
    if tip[:, 2].max() - tip[:, 2].min() > 0.12:
        return "the front of the mesh is no barrel, so the muzzle stays where the base weapon has it: add an empty named Gun_Muzzle to the file"
    end = np.array([tip[:, 0].max(), *(tip[:, 1:].min(0) + tip[:, 1:].max(0)) / 2])
    off = end - np.array(args["marks"][bone])
    points[bone] = end.tolist()
    for n, at in args["marks"].items():
        if re.match(r"(?i)wapsupp", n) and n not in points:
            points[n] = (np.array(at) + off).tolist()
    far = float(np.linalg.norm(off))
    return f"muzzle put on the end of the barrel, {100 * far:.1f} cm from where the base weapon has it" if far > 0.005 else ""


def main():
    load(Path(args["file"]))
    points, meshes = {}, []
    for o in bpy.data.objects:
        if o.type == "MESH" and not IGNORE.search(o.name) and len(o.data.polygons) and not (BONE.search(o.name) and len(o.data.polygons) < 100):
            meshes.append(o)
        elif BONE.search(o.name):
            points[re.sub(r"\.\d+$", "", o.name)] = o.matrix_world.translation.copy()
    if not meshes:
        raise ValueError("the file has no mesh")
    mags = [] if args["one_part"] else [o for o in meshes if MAG.search(o.name)]
    if len(mags) == len(meshes):
        mags = []
    parts = {"body": baked([o for o in meshes if o not in mags], "body")}
    if mags:
        parts["magazine"] = baked(mags, "magazine")
    rot, forward, said = orient(coords(parts["body"]))
    for o in parts.values():
        o.data.transform(rot)
    points = {n: rot @ p for n, p in points.items()}
    axis, (lo, hi) = args["axis"], (np.array(args["base"]["min"]), np.array(args["base"]["max"]))
    p = coords(parts["body"])
    own = float(p[:, axis].max() - p[:, axis].min())
    want = args.get("length") or float(hi[axis] - lo[axis])
    s = args.get("scale") or want / own
    a, b = p.min(0) * s, p.max(0) * s
    move = (lo + hi) / 2 - (a + b) / 2
    if not args.get("length") and not args.get("scale"):
        move[axis] = lo[axis] - a[axis]
    else:                                     # another length: keep the hand where it is, 40% of the way along the base weapon
        move[axis] = lo[axis] + 0.4 * (hi[axis] - lo[axis]) - (a[axis] + 0.4 * (b[axis] - a[axis]))
    if axis == 0:
        move[2] = hi[2] - b[2]                # barrels sit at the top, grips hang below
    move += np.array(args.get("offset") or (0, 0, 0))
    place = Matrix.Translation(Vector([float(x) for x in move])) @ Matrix.Scale(s, 4)
    for o in parts.values():
        o.data.transform(place)
    points = {n: list(place @ q) for n, q in points.items()}
    said_muzzle = muzzle(coords(parts["body"]), points) if args["barrel"] else ""
    out = {"muzzle": said_muzzle, "forward": forward, "decided": said, "scale": round(s, 5), "points": points, "parts": {}, "textures": []}
    for name, o in parts.items():
        full = len(o.data.polygons)
        hi_o = lowered(o, args["hi"] if name == "body" else args["low"], f"{name}_hi")
        low_o = lowered(o, args["low"] if name == "body" else max(300, args["low"] // 6), f"{name}_low")
        q = coords(o)
        out["parts"][name] = {"source_triangles": full, "min": q.min(0).tolist(), "max": q.max(0).tolist(), "uv": bool(o.data.uv_layers),
                              "hi": dump(hi_o, f"{name}_hi"), "low": dump(low_o, f"{name}_low")}
    names = list(dict.fromkeys(g["material"] for part in out["parts"].values() for g in part["hi"] + part["low"]))
    for i, n in enumerate(names):
        out["textures"].append(textures(bpy.data.materials.get(n), i))
    if args.get("picture"):
        picture([o for o in parts.values()], {**args["marks"], **points}, args["picture"])
    done(out)


main()
