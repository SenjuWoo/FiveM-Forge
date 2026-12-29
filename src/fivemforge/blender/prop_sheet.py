"""Labeled contact sheet of props: 3/4 view, red +Y forward arrow on the floor, model name and size.

args: folder (with *.ydr.xml / *.yft.xml), textures (folder with *.dds),
      models: [{name, file, size: [w, d, h]}], out (png), size (tile px), columns
      icons: a folder; every model becomes <name>.webp there, on clear ground, without floor, arrow and label
"""
import math
from pathlib import Path

import bpy
from forge_bl import args, done
from mathutils import Vector

SCENE = bpy.context.scene
FOLDER = Path(args["folder"])
SIZE = int(args.get("size") or 384)
ITEMS = args["models"]
COLS = int(args.get("columns") or min(4, max(1, math.ceil(math.sqrt(len(ITEMS))))))
DIFFUSE = ("DiffuseSampler", "DiffuseSampler_layer0", "DiffuseSampler_layer1", "TextureSampler_layer0", "PlateBgSampler", "ColorTexture")


def _clear_scene():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for m in list(bpy.data.meshes):
        bpy.data.meshes.remove(m, do_unlink=True)


def _mat(name, rgba):
    m = bpy.data.materials.new(name)
    m.diffuse_color = rgba
    return m


def _fix_materials(tex_map):
    for m in bpy.data.materials:
        if not m or not m.node_tree:
            continue
        if getattr(m, "sollum_type", "") != "sollumz_material_shader":
            continue
        nodes = [n for n in m.node_tree.nodes if n.type == "TEX_IMAGE"]
        for n in nodes:
            key = (getattr(n, "sollumz_texture_name", "") or (Path(n.image.name).stem if n.image else "")).lower()
            if key in tex_map:
                n.image = bpy.data.images.load(str(tex_map[key]), check_existing=True)
        best = next((n for want in DIFFUSE for n in nodes if n.name == want and n.image), None)
        if best and best.image.size[0]:
            m.node_tree.nodes.active = best
        else:
            for n in nodes:
                n.image = None
            shader = m.shader_properties.filename.lower() if hasattr(m, "shader_properties") else ""
            m.diffuse_color = (0.35, 0.42, 0.52, 0.35) if "glass" in shader else (0.55, 0.57, 0.60, 1.0)


def _bounds(objs):
    pts = [o.matrix_world @ Vector(c) for o in objs if o.type == "MESH" and o.data and o.data.vertices for c in o.bound_box]
    if not pts:
        return Vector((-0.5, -0.5, 0.0)), Vector((0.5, 0.5, 1.0))
    return Vector(map(min, zip(*pts))), Vector(map(max, zip(*pts)))


def _add_arrow(length, z):
    """Flat red arrow along +Y on the floor, showing heading 0 (front)."""
    w = max(0.03, length * 0.06)
    hw = w * 2.4
    base_y = -length * 0.3
    shaft_end = length * 0.62
    tip_y = length * 0.95
    verts = [
        (-w, base_y, z), (w, base_y, z), (w, shaft_end, z), (hw, shaft_end, z),
        (0.0, tip_y, z), (-hw, shaft_end, z), (-w, shaft_end, z),
    ]
    faces = [(0, 1, 2, 6), (6, 2, 3, 5), (5, 3, 4)]
    me = bpy.data.meshes.new("arrow")
    me.from_pydata(verts, [], faces)
    me.materials.append(_mat("arrow_red", (0.88, 0.14, 0.12, 1.0)))
    obj = bpy.data.objects.new("arrow", me)
    SCENE.collection.objects.link(obj)
    return obj


def _add_floor(lo, hi, span):
    pad = max(0.4, span * 0.25)
    z = lo.z - 0.005
    me = bpy.data.meshes.new("floor")
    me.from_pydata([(lo.x - pad, lo.y - pad, z), (hi.x + pad, lo.y - pad, z), (hi.x + pad, hi.y + pad, z), (lo.x - pad, hi.y + pad, z)], [], [(0, 1, 2, 3)])
    me.materials.append(_mat("floor_grey", (0.80, 0.82, 0.85, 1.0)))
    obj = bpy.data.objects.new("floor", me)
    SCENE.collection.objects.link(obj)
    return obj


def _add_label(cam, text_str, ink_mat, plate_mat):
    # Place HUD bar at z=-0.10 (> clip_start 0.02, < min cam dist 0.35) so small props never occlude it
    d = 0.10
    half = d * (cam.data.sensor_width * 0.5) / cam.data.lens
    bar_h = half * 0.34
    y_bot = -half
    y_top = y_bot + bar_h
    curve = bpy.data.curves.new("label", "FONT")
    curve.body = text_str
    curve.align_x = "CENTER"
    curve.align_y = "CENTER"
    curve.size = half * 0.095
    curve.space_line = 1.15
    curve.materials.append(ink_mat)
    t_obj = bpy.data.objects.new("label", curve)
    t_obj.parent = cam
    t_obj.location = (0.0, (y_bot + y_top) * 0.5, -d)
    SCENE.collection.objects.link(t_obj)
    p_me = bpy.data.meshes.new("plate")
    p_me.from_pydata([(-half, y_bot, -d - 0.001), (half, y_bot, -d - 0.001), (half, y_top, -d - 0.001), (-half, y_top, -d - 0.001)], [], [(0, 1, 2, 3)])
    p_me.materials.append(plate_mat)
    p_obj = bpy.data.objects.new("plate", p_me)
    p_obj.parent = cam
    SCENE.collection.objects.link(p_obj)


def _setup_render():
    r = SCENE.render
    r.engine = "BLENDER_WORKBENCH"
    r.resolution_x, r.resolution_y = SIZE, SIZE
    r.film_transparent = False
    r.image_settings.file_format = "PNG"
    if SCENE.world is None:
        SCENE.world = bpy.data.worlds.new("w")
    SCENE.world.color = (0.91, 0.92, 0.94)
    SCENE.view_settings.view_transform = "Standard"
    s = SCENE.display.shading
    s.light = "STUDIO"
    s.color_type = "TEXTURE"
    s.show_shadows = False
    s.background_type = "VIEWPORT"
    s.background_color = (0.91, 0.92, 0.94)
    s.show_cavity = True
    s.cavity_type = "BOTH"


def _icon_light():
    """What every icon shares: clear ground and a soft sky."""
    r = SCENE.render
    engines = [e.identifier for e in type(r).bl_rna.properties["engine"].enum_items]
    r.engine = next((e for e in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT") if e in engines), "CYCLES")
    r.film_transparent = True
    r.image_settings.file_format = "WEBP"
    r.image_settings.color_mode, r.image_settings.quality = "RGBA", 90
    SCENE.world.use_nodes = True
    sky = SCENE.world.node_tree.nodes["Background"].inputs
    sky[0].default_value, sky[1].default_value = (0.9, 0.95, 1.0, 1.0), 0.55


def _icon(meshes, out_path):
    """The camera looks at the big sides of the thing, and the thing fills four fifths of the picture."""
    import numpy as np
    bpy.context.view_layer.update()
    spots = []
    for o in meshes:
        flat = np.empty(len(o.data.vertices) * 3, dtype=np.float32)
        o.data.vertices.foreach_get("co", flat)
        world = np.array(o.matrix_world)
        spots.append(flat.reshape(-1, 3) @ world[:3, :3].T + world[:3, 3])
    spots = np.concatenate(spots)
    lo, hi = spots.min(0), spots.max(0)
    x, y, z = np.maximum(hi - lo, 0.001)
    side = np.array([y * z, x * z, x * y])
    side = 0.3 + side / side.max()
    way = Vector((-side[0], -side[1], side[2] * 0.8)).normalized()
    turn = way.to_track_quat("Z", "Y")
    right, up = np.array(turn @ Vector((1, 0, 0))), np.array(turn @ Vector((0, 1, 0)))
    across, high, deep = spots @ right, spots @ up, spots @ np.array(way)
    mid = Vector(right * (across.min() + across.max()) / 2 + up * (high.min() + high.max()) / 2)
    far = float(np.linalg.norm(hi - lo)) + 1
    cam_data = bpy.data.cameras.new("cam")
    cam_data.type, cam_data.ortho_scale = "ORTHO", float(max(np.ptp(across), np.ptp(high))) / 0.8
    cam_data.clip_start, cam_data.clip_end = 0.01, far * 4
    cam = bpy.data.objects.new("cam", cam_data)
    cam.location, cam.rotation_euler = mid + way * (float(deep.max()) + far), turn.to_euler()
    SCENE.collection.objects.link(cam)
    SCENE.camera = cam
    # A key from the upper left, a soft fill, a rim from behind: they turn with the camera, so all pictures belong together.
    for name, strength, toward in (("key", 3.4, (-0.5, 0.75, 0.8)), ("fill", 1.1, (0.9, 0.1, 0.6)), ("rim", 2.6, (0.4, 0.8, -0.9))):
        lamp = bpy.data.objects.new(name, bpy.data.lights.new(name, "SUN"))
        lamp.data.energy, lamp.data.angle = strength, 0.3
        lamp.rotation_euler = (turn @ Vector(toward)).to_track_quat("Z", "Y").to_euler()
        SCENE.collection.objects.link(lamp)
    SCENE.render.filepath = str(out_path)
    bpy.ops.render.render(write_still=True)
    return [round(float(v), 2) for v in (x, y, z)]


def _render_tile(item, tex_map, out_path):
    _clear_scene()
    bpy.ops.sollumz.import_assets(directory=str(FOLDER), files=[{"name": item["file"]}], use_custom_settings=True, textures_mode="IMPORT_DIR")
    _fix_materials(tex_map)
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and "bound" not in str(getattr(o, "sollum_type", "")) and "collision" not in str(getattr(o, "sollum_type", ""))]
    for o in bpy.data.objects:
        if o.type == "MESH" and ("bound" in str(getattr(o, "sollum_type", "")) or "collision" in str(getattr(o, "sollum_type", ""))):
            o.hide_render = True
    if args.get("icons"):
        return _icon([o for o in meshes if o.data.vertices], out_path)
    lo, hi = _bounds(meshes)
    dim = hi - lo
    mid = (lo + hi) * 0.5
    span = max(dim.x, dim.y, dim.z, 0.16)
    _add_floor(lo, hi, span)
    _add_arrow(max(dim.y * 0.75, span * 0.55), lo.z + 0.005)
    cam_data = bpy.data.cameras.new("cam")
    cam_data.lens = 40
    cam_data.clip_start, cam_data.clip_end = 0.02, 1000.0
    cam = bpy.data.objects.new("cam", cam_data)
    SCENE.collection.objects.link(cam)
    SCENE.camera = cam
    # 3/4 view looking toward the model from south-west so +Y forward arrow points away/up-right
    way = Vector((-0.72, -0.88, 0.62)).normalized()
    dist = max(span * 2.35, 0.42)
    cam.location = mid + way * dist - Vector((0.0, 0.0, span * 0.12))
    cam.rotation_euler = (mid - Vector((0.0, 0.0, span * 0.08)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    label = f"{item['name']}\n{dim.x:.2f} x {dim.y:.2f} x {dim.z:.2f} m"
    _add_label(cam, label, _mat("ink", (0.06, 0.07, 0.09, 1.0)), _mat("paper", (0.96, 0.97, 0.98, 1.0)))
    SCENE.render.filepath = str(out_path)
    bpy.ops.render.render(write_still=True)
    return [round(dim.x, 2), round(dim.y, 2), round(dim.z, 2)]


def _stitch(paths, cols, out_file):
    import numpy as np
    rows = math.ceil(len(paths) / cols)
    W, H = cols * SIZE, rows * SIZE
    canvas = np.ones((H, W, 4), dtype=np.float32)
    canvas[:, :, :3] = 0.93
    for idx, p in enumerate(paths):
        img = bpy.data.images.load(str(p), check_existing=False)
        px = np.array(img.pixels[:], dtype=np.float32).reshape(SIZE, SIZE, 4)
        bpy.data.images.remove(img)
        r = rows - 1 - (idx // cols)
        c = idx % cols
        canvas[r * SIZE:(r + 1) * SIZE, c * SIZE:(c + 1) * SIZE] = px
    out_img = bpy.data.images.new("sheet", width=W, height=H, alpha=True)
    out_img.pixels[:] = canvas.ravel().tolist()
    out_img.filepath_raw = str(out_file)
    out_img.file_format = "PNG"
    out_img.save()
    bpy.data.images.remove(out_img)


_setup_render()
if args.get("icons"):
    _icon_light()
tex_map = {p.stem.lower(): p for p in Path(args["textures"]).rglob("*.dds")}
tiles, sizes = [], {}
tmp_dir = FOLDER / "_tiles"
tmp_dir.mkdir(exist_ok=True)
for i, item in enumerate(ITEMS):
    tile_path = Path(args["icons"]) / f"{item['name']}.webp" if args.get("icons") else tmp_dir / f"tile_{i:02d}.png"
    sizes[item["name"]] = _render_tile(item, tex_map, tile_path)
    tiles.append(tile_path)
out_file = Path(args["out"])
if not args.get("icons"):
    out_file.parent.mkdir(parents=True, exist_ok=True)
    _stitch(tiles, COLS, out_file)
done({"sheet": str(out_file), "count": len(ITEMS), "sizes": sizes, "columns": COLS, "tile_px": SIZE})
