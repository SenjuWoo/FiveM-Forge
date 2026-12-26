"""Labeled contact sheet of GTA V / FiveM peds (packed or streamed): single-outfit front 3/4 view.

args: folder (scratch), models: [{name, who, dir, textures, files, variant}], out (png), size (tile px), columns, closeup
"""
import math
import re
from pathlib import Path

import bpy
from forge_bl import args, done
from mathutils import Vector

SCENE = bpy.context.scene
SIZE = int(args.get("size") or 384)
ITEMS = args["models"]
CLOSEUP = bool(args.get("closeup"))
COLS = int(args.get("columns") or min(4, max(1, math.ceil(math.sqrt(len(ITEMS))))))
DIFFUSE = ("DiffuseSampler", "DiffuseSampler_layer0", "DiffuseSampler_layer1", "TextureSampler_layer0", "ColorTexture")
_SLOT_RX = re.compile(r"(head|berd|hair|uppr|lowr|hand|feet|teef|accs|task|decl|jbib)_(\d{3})", re.I)


def _clear_scene():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for m in list(bpy.data.meshes):
        bpy.data.meshes.remove(m, do_unlink=True)
    for c in list(bpy.data.curves):
        bpy.data.curves.remove(c, do_unlink=True)
    for mat in list(bpy.data.materials):
        bpy.data.materials.remove(mat, do_unlink=True)


def _mat(name, rgba):
    m = bpy.data.materials.new(name)
    m.diffuse_color = rgba
    return m


def _pick_single_outfit(meshes, variant):
    """For packed .ydd peds containing multiple variations per slot, show only one drawable per slot."""
    by_slot = {}
    for o in meshes:
        m = _SLOT_RX.search(o.name)
        if not m:
            continue
        slot, idx = m.group(1).lower(), int(m.group(2))
        by_slot.setdefault(slot, {}).setdefault(idx, []).append(o)
    chosen = {}
    for slot, variants in by_slot.items():
        chosen[slot] = variant if variant in variants else min(variants)
    visible = []
    for o in meshes:
        m = _SLOT_RX.search(o.name)
        if m:
            slot, idx = m.group(1).lower(), int(m.group(2))
            if idx != chosen[slot]:
                o.hide_render = True
                o.hide_viewport = True
                continue
        visible.append(o)
    return visible or meshes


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
            elif key:
                # Fallback: match <slot>_diff_<idx>_a_* for ped textures whose suffix differs
                mm = re.match(r"([a-z]{4}_diff_\d{3}_[a-z])", key)
                if mm:
                    pref = mm.group(1)
                    hit = next((p for k, p in tex_map.items() if k.startswith(pref)), None)
                    if hit:
                        n.image = bpy.data.images.load(str(hit), check_existing=True)
        best = next((n for want in DIFFUSE for n in nodes if n.name == want and n.image), None)
        if best and best.image.size[0]:
            m.node_tree.nodes.active = best
        else:
            for n in nodes:
                n.image = None
            shader = m.shader_properties.filename.lower() if hasattr(m, "shader_properties") else ""
            if "hair" in shader:
                m.diffuse_color = (0.28, 0.24, 0.20, 1.0)
            elif "skin" in shader or "head" in m.name.lower():
                m.diffuse_color = (0.76, 0.62, 0.52, 1.0)
            else:
                m.diffuse_color = (0.55, 0.58, 0.62, 1.0)


def _bounds(objs):
    pts = [o.matrix_world @ Vector(c) for o in objs if o.type == "MESH" and o.data and o.data.vertices for c in o.bound_box]
    if not pts:
        return Vector((-0.4, -0.4, 0.0)), Vector((0.4, 0.4, 1.8))
    return Vector(map(min, zip(*pts))), Vector(map(max, zip(*pts)))


def _add_label(cam, text_str, ink_mat, plate_mat):
    # Place HUD bar at z=-0.10 (> clip_start 0.02, < min cam dist 0.72) so close-ups never occlude it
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
    SCENE.world.color = (0.90, 0.92, 0.95)
    SCENE.view_settings.view_transform = "Standard"
    s = SCENE.display.shading
    s.light = "STUDIO"
    s.color_type = "TEXTURE"
    s.show_shadows = False
    s.background_type = "VIEWPORT"
    s.background_color = (0.90, 0.92, 0.95)
    s.show_cavity = True
    s.cavity_type = "BOTH"


def _render_tile(item, out_path):
    _clear_scene()
    item_dir = Path(item["dir"])
    tex_dir = Path(item["textures"])
    tex_map = {p.stem.lower(): p for p in tex_dir.rglob("*.dds")}
    bpy.ops.sollumz.import_assets(
        directory=str(item_dir),
        files=[{"name": f} for f in item["files"]],
        use_custom_settings=True,
        textures_mode="IMPORT_DIR",
    )
    all_meshes = []
    for o in bpy.data.objects:
        if o.type != "MESH":
            continue
        st = str(getattr(o, "sollum_type", ""))
        if "bound" in st or "collision" in st:
            o.hide_render = True
            o.hide_viewport = True
            continue
        all_meshes.append(o)
    visible = _pick_single_outfit(all_meshes, int(item.get("variant") or 0))
    _fix_materials(tex_map)
    lo, hi = _bounds(visible)
    dim = hi - lo
    mid = (lo + hi) * 0.5
    span = max(dim.x, dim.y, dim.z, 0.5)

    cam_data = bpy.data.cameras.new("cam")
    cam_data.lens = 45
    cam_data.clip_start, cam_data.clip_end = 0.02, 1000.0
    cam = bpy.data.objects.new("cam", cam_data)
    SCENE.collection.objects.link(cam)
    SCENE.camera = cam

    # Keep only the highest-detail mesh when one slot contains duplicate suffixes or LODs
    if CLOSEUP:
        target = Vector((mid.x, mid.y, hi.z - max(dim.z * 0.18, 0.16)))
        dist = max(dim.z * 0.65, 0.72)
        way = Vector((0.28, -1.0, 0.08)).normalized()
    else:
        target = Vector((mid.x, mid.y, mid.z - dim.z * 0.12))
        dist = max(span * 2.15, 1.55)
        way = Vector((0.36, -1.0, 0.16)).normalized()
    cam.location = target + way * dist
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()

    short_who = (item.get("who") or "")[:34]
    label = f"{item['name']}\n{short_who}"
    _add_label(cam, label, _mat("ink", (0.06, 0.07, 0.09, 1.0)), _mat("paper", (0.97, 0.98, 0.99, 1.0)))
    SCENE.render.filepath = str(out_path)
    bpy.ops.render.render(write_still=True)
    return [round(dim.x, 2), round(dim.y, 2), round(dim.z, 2)]


def _stitch(paths, cols, out_file):
    import numpy as np
    rows = math.ceil(len(paths) / cols)
    W, H = cols * SIZE, rows * SIZE
    canvas = np.ones((H, W, 4), dtype=np.float32)
    canvas[:, :, :3] = 0.92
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
tmp_dir = Path(args["folder"]) / "_tiles"
tmp_dir.mkdir(exist_ok=True)
tiles, sizes = [], {}
for i, item in enumerate(ITEMS):
    tile_path = tmp_dir / f"tile_{i:02d}.png"
    sizes[item["name"]] = _render_tile(item, tile_path)
    tiles.append(tile_path)
out_file = Path(args["out"])
out_file.parent.mkdir(parents=True, exist_ok=True)
_stitch(tiles, COLS, out_file)
done({"sheet": str(out_file), "count": len(ITEMS), "sizes": sizes, "columns": COLS, "tile_px": SIZE})
