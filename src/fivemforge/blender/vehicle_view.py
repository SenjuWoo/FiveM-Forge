"""One picture of a finished vehicle, drawn from CodeWalker XML that was read back out of the .yft files.

args: folder (holds <name>.yft.xml, maybe <name>_hi.yft.xml, and folders of the same names with the textures), name, picture,
parts [[file name, bone]] (tuning parts to hang on the car), hide [bones that are switched off with them]
Top row: front, rear with everything open, side with the bones. Bottom row: collision, then the levels medium, low and very low.
"""

import math
import re
from pathlib import Path

import bmesh
import bpy
import numpy as np
from forge_bl import args, done
from mathutils import Matrix, Vector

WIDTH, HEIGHT = 760, 440
DOTS = (
    ("wheel", r"wheel_|hub_|suspension", (0.1, 0.35, 1)),
    ("seat", r"seat_", (0.05, 0.9, 0.15)),
    ("light", r"light|indicator|siren|neon", (1, 0.85, 0.05)),
    ("hinge", r"door_|bonnet|boot|window|windscreen|handle", (1, 0.1, 0.05)),
    ("exhaust", r"exhaust|overheat|engine", (1, 0.4, 0.9)),
    ("other", r"", (0.8, 0.8, 0.8)),
)
PAINT = {
    "PRIMARY": (0.45, 0.05, 0.05),
    "SECONDARY": (0.05, 0.15, 0.5),
    "PEARLESCENT": (0.4, 0.3, 0.6),
    "WHEEL": (0.6, 0.61, 0.63),
    "INTERIOR_TRIM": (0.35, 0.25, 0.15),
    "INTERIOR_DASH": (0.15, 0.15, 0.17),
}


def load():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    folder = Path(args["folder"])
    bpy.ops.sollumz.import_assets(
        directory=str(folder) + "/",
        files=[{"name": f"{args['name']}.yft.xml"}],
        use_custom_settings=True,
        split_by_group=True,
        frag_import_vehicle_windows=False,
    )
    root = next((o for o in bpy.data.objects if o.sollum_type == "sollumz_fragment"), None)
    if root is None:
        raise ValueError("Sollumz could not import the fragment")
    return root


def kit(root):
    """Tuning parts on their bones; what they switch off is taken away."""
    off = {b.lower() for b in args.get("hide") or []}
    for o in [o for o in root.children_recursive if o.sollum_type == "sollumz_drawable_model" and not o.sollumz_is_physics_child_mesh]:
        used = {g.group for v in o.data.vertices[:1] for g in v.groups}
        if off & {o.vertex_groups[i].name.lower() for i in used if i < len(o.vertex_groups)}:
            bpy.data.objects.remove(o)
    out = []
    for name, bone in args.get("parts") or []:
        before = set(bpy.data.objects)
        bpy.ops.sollumz.import_assets(
            directory=str(Path(args["folder"])) + "/", files=[{"name": f"{name}.yft.xml"}], use_custom_settings=True, split_by_group=True
        )
        fresh = [o for o in bpy.data.objects if o not in before]
        host = next(b for b in root.data.bones if b.name.lower() == bone.lower())
        for o in fresh:
            if o.sollum_type == "sollumz_drawable_model":
                o.modifiers.clear()
                o.constraints.clear()
                o.parent, o.parent_type, o.parent_bone = root, "BONE", host.name
                o.matrix_world = root.matrix_world @ host.matrix_local
                out.append(o)
            else:
                o.hide_render = True
    bpy.context.view_layer.update()
    return out


def dress():
    """Viewport look per material: its texture where the vehicle brings one, else a colour for its purpose (shared textures are not here)."""
    for m in bpy.data.materials:
        if not m.node_tree:
            continue
        shader = m.shader_properties.filename
        node = next((n for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.name == "DiffuseSampler"), None)
        layer = m.sz_paint_layer if "paint" in shader or "tire" in shader else ""
        glass = "vehglass" in shader
        sign = next((n for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.name == "DiffuseSampler2"), None)
        if sign and sign.image and sign.image.size[0]:
            livery(m, sign, PAINT.get(layer, (0.6, 0.6, 0.6)))
            continue
        if node and node.image and node.image.size[0] and not glass and layer not in PAINT:
            m.node_tree.nodes.active = node
            m.diffuse_color = (1, 1, 1, 1)
            continue
        for n in m.node_tree.nodes:
            if n.type == "TEX_IMAGE":
                n.image = None
        m.node_tree.nodes.active = None
        c = PAINT.get(layer) or (
            (0.05, 0.08, 0.1)
            if glass
            else (0.9, 0.8, 0.3)
            if "lights" in shader
            else (0.8, 0.8, 0.75)
            if "plate" in shader
            else (0.03, 0.03, 0.03)
            if "tire" in shader
            else (0.12, 0.11, 0.1)
            if "interior" in shader or "shuts" in shader
            else (0.25, 0.25, 0.26)
        )
        m.diffuse_color = (*c, 0.3 if glass else 1)


def livery(m, node, under):
    """The livery over the paint. It has the second UV map and the viewport draws the first, so its faces get a copy."""
    img = node.image.copy()
    px = np.empty(img.size[0] * img.size[1] * 4, np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(-1, 4)
    px[:, :3] = px[:, :3] * px[:, 3:] + np.array(under, np.float32) ** (1 / 2.2) * (1 - px[:, 3:])
    px[:, 3] = 1
    img.pixels.foreach_set(px.ravel())
    node.image, m.node_tree.nodes.active, m.diffuse_color = img, node, (1, 1, 1, 1)
    for me in bpy.data.meshes:
        slots = [i for i, x in enumerate(me.materials) if x == m]
        if not slots or len(me.uv_layers) < 2:
            continue
        mine, first, second = np.empty(len(me.polygons), np.int32), np.empty(len(me.loops) * 2, np.float32), np.empty(len(me.loops) * 2, np.float32)
        me.polygons.foreach_get("material_index", mine)
        me.uv_layers[0].uv.foreach_get("vector", first)
        me.uv_layers[1].uv.foreach_get("vector", second)
        pick = np.repeat(np.isin(mine, slots), 6)
        me.uv_layers[0].uv.foreach_set("vector", np.where(pick, second, first))


def wheels(root):
    """The game shows the front left wheel at every corner, mirrored on the right."""
    models = {
        o: o.matrix_world.copy() for o in root.children_recursive if o.sollum_type == "sollumz_drawable_model" and o.sollumz_is_physics_child_mesh
    }
    at = {b.name.lower(): root.matrix_world @ b.head_local for b in root.data.bones if re.fullmatch(r"wheel_[lr][fmr]\d?", b.name.lower())}
    have = {}
    for o, m in models.items():
        bone = min(at, key=lambda n: (at[n] - m.translation).length, default=None)
        if bone:
            have[bone] = o
    main = have.get("wheel_lf")
    out = []
    for n, p in at.items():
        src = have.get(n) or have.get("wheel_lr" if n[-1] != "f" else "") or main
        if n in have or not src:
            continue
        c = src.copy()
        c.constraints.clear()
        bpy.context.scene.collection.objects.link(c)
        c.parent = None
        c.matrix_world = Matrix.Translation(p) @ (Matrix.Rotation(math.pi, 4, "Z") if n[6] == "r" else Matrix())
        out.append(c)
    return out


def level(objects, lod):
    """Show this level everywhere; a part without it is not drawn that far away."""
    shown = []
    for o in objects:
        me = getattr(o.sz_lods, lod).mesh
        o.hide_render = me is None
        if me is not None:
            o.data = me
            shown.append(o)
    return shown


def pose(root, opened):
    for b in root.pose.bones:
        k = next((c for c in b.constraints if c.type == "LIMIT_ROTATION"), None)
        if k and re.match(r"door_|bonnet|boot", b.name.lower()):
            b.rotation_mode = "XYZ"
            b.rotation_euler = [max((getattr(k, "min_" + a), getattr(k, "max_" + a)), key=abs) * 0.85 if opened else 0 for a in "xyz"]
    bpy.context.view_layer.update()


def dots(root):
    out, size = [], 0.035
    colours = {}
    for n, _, c in DOTS:
        m = bpy.data.materials.new("dot_" + n)
        m.diffuse_color = (*c, 1)
        colours[n] = m
    for b in root.data.bones:
        kind = next(n for n, r, _ in DOTS if re.search(r, b.name.lower()))
        me = bpy.data.meshes.new("dot")
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=8, radius=size if kind != "other" else size * 0.6)
        bm.to_mesh(me)
        bm.free()
        me.materials.append(colours[kind])
        o = bpy.data.objects.new("dot", me)
        o.location, o.show_in_front, o.hide_render = root.matrix_world @ b.head_local, True, True
        bpy.context.scene.collection.objects.link(o)
        out.append(o)
    return out


class Camera:
    def __init__(self, points):
        sc, lo, hi = bpy.context.scene, points.min(0), points.max(0)
        self.scene, self.mid, self.size = sc, (lo + hi) / 2, float((hi - lo).max())
        self.points = points - self.mid
        sc.render.engine = "BLENDER_WORKBENCH"
        sh = sc.display.shading
        sh.light, sh.color_type, sh.show_cavity, sh.show_backface_culling = "STUDIO", "TEXTURE", True, True
        sc.view_settings.view_transform = "Standard"
        if sc.world is None:
            sc.world = bpy.data.worlds.new("w")
        sc.world.color = (0.11, 0.12, 0.14)
        self.cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
        sc.collection.objects.link(self.cam)
        sc.camera = self.cam
        self.count = 0

    def shot(self, direction, width, flat=False, near=1.0):
        d = Vector(direction).normalized()
        self.scene.render.resolution_x, self.scene.render.resolution_y = width, HEIGHT
        self.cam.data.type = "ORTHO" if flat else "PERSP"
        self.cam.data.lens = 55
        self.cam.data.ortho_scale = self.size * 1.12 * near
        self.cam.data.clip_end = 1000
        turn = d.to_track_quat("Z", "Y")
        x, y, z = (self.points @ np.array(turn.to_matrix())).T
        wide = 18 / 55  # half the picture at a distance of 1
        away = max((z + np.abs(x) / wide).max(), (z + np.abs(y) / (wide * HEIGHT / width)).max())  # so that every corner is in it
        self.cam.location = Vector([float(v) for v in self.mid]) + d * float(away) * 1.03 * near
        self.cam.rotation_euler = turn.to_euler()
        path = Path(args["picture"]).with_suffix(f".{self.count}.png")
        self.count += 1
        self.scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(str(path))
        a = np.empty(width * HEIGHT * 4, np.float32)
        img.pixels.foreach_get(a)
        path.unlink()
        a = a.reshape(HEIGHT, width, 4)
        a[:, -2:, :3] = a[-2:, :, :3] = 0.3
        return a


def main():
    root = load()
    extra = kit(root)
    dress()
    models = [o for o in root.children_recursive if o.sollum_type == "sollumz_drawable_model" and o not in extra] + extra + wheels(root)
    bounds = [o for o in root.children_recursive if o.type == "MESH" and "bound" in o.sollum_type]
    for o in bpy.data.objects:
        o.hide_set(False)
        o.hide_render = o.type != "ARMATURE" and o not in models
    fine = "very_high" if any(o.sz_lods.very_high.mesh for o in models) else "high"
    cam = Camera(np.array([(o.matrix_world @ v.co)[:] for o in level(models, "high") for v in o.data.vertices]))
    marks = dots(root)
    level(models, fine)
    top = [cam.shot((-1, 1.25, 0.5), WIDTH)]
    pose(root, True)
    top.append(cam.shot((-1, -1.1, 0.62), WIDTH, near=1.22))
    pose(root, False)
    for o in marks:
        o.hide_render = False
    sh = bpy.context.scene.display.shading
    sh.show_xray, sh.xray_alpha = True, 0.35
    top.append(cam.shot((-1, 0, 0), WIDTH, flat=True))
    sh.show_xray = False
    for o in marks:
        o.hide_render = True
    third = WIDTH * 3 // 4
    bottom = []
    for o in models:
        o.hide_render = True
    glass, hard = bpy.data.materials.new("col_glass"), bpy.data.materials.new("col")
    glass.diffuse_color, hard.diffuse_color = (0.2, 0.6, 0.9, 1), (0.35, 0.6, 0.25, 1)
    dummy = [o for o in bounds if o.sollum_type == "sollumz_bound_box"]
    sh.show_backface_culling = False
    for o in bounds:
        clear = any("GLASS" in (m.name if m else "").upper() for m in o.data.materials)
        o.data.materials.clear()
        o.data.materials.append(glass if clear else hard)
        o.hide_render = o in dummy or "lod" in o.name.lower()
    bottom.append(cam.shot((-1, 1.25, 0.5), third))
    sh.show_backface_culling = True
    for o in bounds:
        o.hide_render = True
    for lod in ("medium", "low", "very_low"):
        level(models, lod)
        bottom.append(cam.shot((-1, 1.25, 0.5), third))
    sheet = np.vstack([np.hstack(bottom), np.hstack(top)])
    sheet[..., 3] = 1
    img = bpy.data.images.new("sheet", sheet.shape[1], sheet.shape[0], is_data=True)
    img.pixels.foreach_set(sheet.astype(np.float32).ravel())
    img.filepath_raw, img.file_format = args["picture"], "PNG"
    img.save()
    done({"picture": args["picture"], "models": len(models), "bones": len(root.data.bones)})


main()
