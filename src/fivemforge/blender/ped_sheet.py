"""Labeled contact sheet of GTA V / FiveM peds (packed or streamed): single-outfit front 3/4 view.

args: folder (scratch), models: [{name, who, dir, textures, files, variant, closeup}], out (png), size (tile px), columns
      icons: a folder; every ped becomes <name>.webp there: cut out, from the front, arms down, `size` px on the long side, no label
"""
import math
import re
import textwrap
from pathlib import Path

import bpy
from forge_bl import args, done
from mathutils import Vector

SCENE = bpy.context.scene
SIZE = int(args.get("size") or 384)
ITEMS = args["models"]
VARIANTS = {}
COLS = int(args.get("columns") or min(4, max(1, math.ceil(math.sqrt(len(ITEMS))))))
DIFFUSE = ("DiffuseSampler", "DiffuseSampler_layer0", "DiffuseSampler_layer1", "TextureSampler_layer0", "ColorTexture")
SLOTS = "head berd hair uppr lowr hand feet teef accs task decl jbib".split()
_SLOT_RX = re.compile(r"(" + "|".join(SLOTS) + r")_(?:diff_)?(\d{3})", re.I)


def _joaat(text):
    h = 0
    for c in text.encode():
        h = (h + c) & 0xFFFFFFFF
        h = (h + (h << 10)) & 0xFFFFFFFF
        h ^= h >> 6
    h = (h + (h << 3)) & 0xFFFFFFFF
    h ^= h >> 11
    return (h + (h << 15)) & 0xFFFFFFFF


# a packed .ydd only keeps the hash of a drawable's name, and Sollumz calls it hash_XXXXXXXX
HASHES = {f"{_joaat(f'{s}_{i:03d}_{kind}'):08x}": (s, i) for s in SLOTS for i in range(100) for kind in "rum"}


def _part(o):
    """(slot, number) of a mesh: by its name or a parent's, by the hash of it, or by the texture it wears."""
    names, up = [], o
    while up:
        names.append(up.name)
        up = up.parent
    for name in names:
        m = _SLOT_RX.search(name)
        if m:
            return m[1].lower(), int(m[2])
        m = re.search(r"(?:hash_|0x)?\b([0-9a-f]{8})\b", name.replace("hash_", ""), re.I)
        if m and m[1].lower() in HASHES:
            return HASHES[m[1].lower()]
    for mat in o.data.materials:
        for n in mat.node_tree.nodes if mat and mat.node_tree else ():
            m = _SLOT_RX.search(getattr(n, "sollumz_texture_name", "") or (n.image.name if n.type == "TEX_IMAGE" and n.image else ""))
            if m:
                return m[1].lower(), int(m[2])
    return None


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
    """(meshes of one drawable per slot, how many drawables the fullest slot has)."""
    parts = {o.name: _part(o) for o in meshes}
    slots = {}
    for part in filter(None, parts.values()):
        slots.setdefault(part[0], set()).add(part[1])
    chosen = {slot: variant if variant in numbers else min(numbers) for slot, numbers in slots.items()}
    visible = []
    for o in meshes:
        part = parts[o.name]
        if part and part[1] != chosen[part[0]]:
            o.hide_render = o.hide_viewport = True
        else:
            visible.append(o)
    return visible or meshes, max((len(n) for n in slots.values()), default=0)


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


def _icon_light():
    """Clear ground and a soft sky, the same for every ped."""
    r = SCENE.render
    engines = [e.identifier for e in type(r).bl_rna.properties["engine"].enum_items]
    r.engine = next((e for e in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT") if e in engines), "CYCLES")
    r.film_transparent = True
    r.image_settings.file_format = "WEBP"
    r.image_settings.color_mode, r.image_settings.quality = "RGBA", 88
    SCENE.world.use_nodes = True
    sky = SCENE.world.node_tree.nodes["Background"].inputs
    sky[0].default_value, sky[1].default_value = (0.92, 0.95, 1.0, 1.0), 0.75


def _arms_down(spots):
    """Peds stand in their files with the arms held out. Each arm turns around the shoulder of the skeleton until it nearly hangs: what lies
    near the line from shoulder to elbow to hand, softly over the armpit. Without a skeleton, and for animals, nothing changes."""
    import numpy as np
    bones = {b.name: np.array(o.matrix_world @ b.head_local) for o in bpy.data.objects if o.type == "ARMATURE" for b in o.data.bones}
    for side in "LR":
        line = [bones.get(f"SKEL_{side}_{part}") for part in ("UpperArm", "Forearm", "Hand")]
        if any(point is None for point in line):
            continue
        shoulder, elbow, hand = line
        away = math.atan2(abs(hand[0] - shoulder[0]), shoulder[2] - hand[2])        # how far the arm stands off, 0: it hangs
        if not math.radians(20) < away < math.radians(100):
            continue
        tip = hand + (hand - elbow) / max(float(np.linalg.norm(hand - elbow)), 0.01) * 0.25
        near = np.full(len(spots), np.inf)
        for start, end in ((shoulder, elbow), (elbow, hand), (hand, tip)):
            way = end - start
            t = np.clip((spots - start) @ way / (way @ way), 0, 1)
            near = np.minimum(near, np.linalg.norm(spots - (start + t[:, None] * way), axis=1))
        down = (elbow - shoulder) / np.linalg.norm(elbow - shoulder)
        soft = np.clip(((spots - shoulder) @ down + 0.05) / 0.16, 0, 1) * np.clip((0.165 - near) / 0.05, 0, 1)
        angle = soft * (away - math.radians(16)) * (1 if hand[0] > shoulder[0] else -1)
        cos, sin = np.cos(angle), np.sin(angle)
        x, z = spots[:, 0] - shoulder[0], spots[:, 2] - shoulder[2]
        spots[:, 0], spots[:, 2] = x * cos + z * sin + shoulder[0], z * cos - x * sin + shoulder[2]


def _icon(meshes, out_path):
    """From the front at the height of the chest, the whole ped, and the picture only as wide as it needs."""
    import numpy as np
    bpy.context.view_layer.update()
    spots = []
    for o in meshes:
        flat = np.empty(len(o.data.vertices) * 3, dtype=np.float32)
        o.data.vertices.foreach_get("co", flat)
        world = np.array(o.matrix_world)
        spots.append(flat.reshape(-1, 3) @ world[:3, :3].T + world[:3, 3])
    counts = [len(s) for s in spots]
    spots = np.concatenate(spots).astype(np.float64)
    _arms_down(spots)
    at = 0
    for o, n in zip(meshes, counts):
        back = np.linalg.inv(np.array(o.matrix_world))
        own = spots[at:at + n] @ back[:3, :3].T + back[:3, 3]
        o.data.vertices.foreach_set("co", own.astype(np.float32).ravel())
        o.data.update()
        at += n
    x, y, z = np.maximum(np.ptp(spots, axis=0), 0.05)
    animal = y > 1.15 * x                                                   # longer than wide: from the side, a little from the front
    way = (Vector((-0.86, -0.5, 0.12)) if animal else Vector((0.0, -1.0, 0.03))).normalized()
    turn = way.to_track_quat("Z", "Y")
    right, up = np.array(turn @ Vector((1, 0, 0))), np.array(turn @ Vector((0, 1, 0)))
    across, high, deep = spots @ right, spots @ up, spots @ np.array(way)
    wide, tall = float(np.ptp(across)), float(np.ptp(high))
    r = SCENE.render
    r.resolution_y = SIZE if tall >= wide else max(64, round(SIZE * tall / wide))
    r.resolution_x = max(64, round(r.resolution_y * wide / tall))
    mid = Vector(right * (across.min() + across.max()) / 2 + up * (high.min() + high.max()) / 2)
    cam_data = bpy.data.cameras.new("cam")
    cam_data.type, cam_data.ortho_scale = "ORTHO", max(wide, tall) * 1.02
    cam_data.clip_start, cam_data.clip_end = 0.01, 50
    cam = bpy.data.objects.new("cam", cam_data)
    cam.location, cam.rotation_euler = mid + way * (float(deep.max()) + 4), turn.to_euler()
    SCENE.collection.objects.link(cam)
    SCENE.camera = cam
    for name, strength, toward in (("key", 3.0, (-0.45, 0.6, 1.0)), ("fill", 1.5, (0.8, 0.2, 0.8)), ("rim", 2.4, (0.5, 0.8, -0.9))):
        lamp = bpy.data.objects.new(name, bpy.data.lights.new(name, "SUN"))
        lamp.data.energy, lamp.data.angle = strength, 0.35
        lamp.rotation_euler = (turn @ Vector(toward)).to_track_quat("Z", "Y").to_euler()
        SCENE.collection.objects.link(lamp)
    r.filepath = str(out_path)
    bpy.ops.render.render(write_still=True)
    return [round(float(v), 2) for v in (x, y, z)]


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
    visible, VARIANTS[item["name"]] = _pick_single_outfit(all_meshes, int(item.get("variant") or 0))
    _fix_materials(tex_map)
    if args.get("icons"):
        return _icon([o for o in visible if o.data.vertices], out_path)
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

    if item.get("closeup"):
        target = Vector((mid.x, mid.y, hi.z - max(dim.z * 0.18, 0.16)))
        dist = max(dim.z * 0.65, 0.72)
        way = Vector((0.28, -1.0, 0.08)).normalized()
    else:
        target = Vector((mid.x, mid.y, mid.z - dim.z * 0.12))
        dist = max(span * 2.15, 1.55)
        way = Vector((0.36, -1.0, 0.16)).normalized()
    cam.location = target + way * dist
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()

    label = "\n".join([item["name"], *textwrap.wrap(item.get("who") or "", 36, max_lines=2, placeholder=" ...")])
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
if args.get("icons"):
    _icon_light()
tmp_dir = Path(args["folder"]) / "_tiles"
tmp_dir.mkdir(exist_ok=True)
tiles, sizes = [], {}
for i, item in enumerate(ITEMS):
    tile_path = Path(args["icons"]) / f"{item['name']}.webp" if args.get("icons") else tmp_dir / f"tile_{i:02d}.png"
    sizes[item["name"]] = _render_tile(item, tile_path)
    tiles.append(tile_path)
out_file = Path(args["out"])
if not args.get("icons"):
    out_file.parent.mkdir(parents=True, exist_ok=True)
    _stitch(tiles, COLS, out_file)
done({"sheet": str(out_file), "count": len(ITEMS), "sizes": sizes, "variants": VARIANTS, "columns": COLS, "tile_px": SIZE})
