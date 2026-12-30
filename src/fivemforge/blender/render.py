"""Pictures of game files for assets/view.py: imports CodeWalker XML with Sollumz and renders a contact sheet.

args: folder, files (XML names in it), out (png), size (side of one tile), columns, looks_back (the front is at -Y)
      mlo: {entities: [{name, position, rotation, scale, box}], rooms: [{name, box}], portals: [{from, to, corners}]} or null
      textures: {name: png or dds}, collision: XML names whose bounds are drawn as an overlay
Entities whose model is not among the files are drawn as a grey box of the right size.
"""

import math
import re
from pathlib import Path

import bpy
import numpy as np
from forge_bl import args, done
from mathutils import Matrix, Quaternion, Vector

SCENE = bpy.context.scene
SIZE = args["size"]
LEVELS = ("very_high", "high", "medium", "low", "very_low")
DIFFUSE = ("DiffuseSampler", "DiffuseSampler_layer0", "DiffuseSampler_layer1", "TextureSampler_layer0", "PlateBgSampler", "ColorTexture")
TILES = []


def material(name, colour, alpha=1.0):
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*colour, alpha)
    return m


INK, BOX = material("ink", (0.05, 0.05, 0.05)), material("box", (0.55, 0.57, 0.60), 0.45)
PAPER = material("paper", (0.95, 0.95, 0.96))
SOLID, PORTAL = material("solid", (0.95, 0.35, 0.10), 0.6), material("portal", (0.10, 0.45, 0.95), 0.85)


def load(name):
    """Import one file and return its top objects."""
    before = set(bpy.data.objects)
    bpy.ops.sollumz.import_assets(directory=args["folder"], files=[{"name": name}], use_custom_settings=True, textures_mode="IMPORT_DIR")
    new = [o for o in bpy.data.objects if o not in before]
    return [o for o in new if o.parent is None or o.parent in before]


def family(o):
    return [o, *o.children_recursive]


def is_bound(o):
    return "bound" in o.sollum_type


def tinted(nodes):
    """Weapons keep the shape of their paint in the alpha of the picture and its colours in a palette, a row per tint. The first row is what a
    new weapon shows; without it the metal is white."""
    palette = next((n.image for n in nodes if n.image and n.image.size[0] and re.search(r"(?i)pal(ette)?$", Path(n.image.name).stem)), None)
    base = next((n for want in DIFFUSE for n in nodes if n.name == want and n.image and n.image.size[0]), None)
    if not palette or not base or base.image == palette:
        return
    name = f"{base.image.name}|{palette.name}"
    made = bpy.data.images.get(name)
    if not made:
        px, row = (np.empty(i.size[0] * i.size[1] * 4, np.float32) for i in (base.image, palette))
        base.image.pixels.foreach_get(px)
        palette.pixels.foreach_get(row)
        px, wide = px.reshape(-1, 4), palette.size[0]
        colours = row.reshape(-1, wide, 4)[-1]  # Blender counts rows from below
        px[:, :3] *= colours[np.clip((px[:, 3] * (wide - 1)).round().astype(int), 0, wide - 1), :3]
        px[:, 3] = 1
        made = bpy.data.images.new(name, *base.image.size)
        made.pixels.foreach_set(px.ravel())
        made.pack()
    base.image = made


def look(m):
    """What Workbench draws of a material: the picture of its active node, and its viewport colour."""
    if not m or not m.node_tree or m.sollum_type != "sollumz_material_shader":
        return
    nodes = [n for n in m.node_tree.nodes if n.type == "TEX_IMAGE"]
    for n in nodes:
        file = args["textures"].get((Path(n.image.name).stem if n.image else "").lower())
        if file and not (n.image.has_data and n.image.size[0]):
            n.image = bpy.data.images.load(file, check_existing=True)
    tinted(nodes)
    best = next((n for want in DIFFUSE for n in nodes if n.name == want and n.image), None)
    if best and best.image.size[0]:
        m.node_tree.nodes.active = best
    else:
        for n in nodes:
            n.image = None
        shader = m.shader_properties.filename.lower()
        m.diffuse_color = (0.35, 0.42, 0.50, 0.35) if "glass" in shader else (0.45, 0.47, 0.52, 1)


def box_mesh(name, low, high, mat):
    me = bpy.data.meshes.new(name)
    x, y, z = zip(low, high)
    me.from_pydata(
        [(a, b, c) for a in x for b in y for c in z], [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    )
    me.materials.append(mat)
    return me


def link(name, data, matrix=None):
    o = bpy.data.objects.new(name, data)
    SCENE.collection.objects.link(o)
    if matrix is not None:
        o.matrix_world = matrix
    return o


def corners(objects):
    out = [o.matrix_world @ Vector(c) for o in objects if o.type == "MESH" and o.data.vertices for c in o.bound_box]
    if not out:
        return Vector((-0.5, -0.5, -0.5)), Vector((0.5, 0.5, 0.5))
    return Vector(map(min, zip(*out))), Vector(map(max, zip(*out)))


CAM = bpy.data.cameras.new("cam")
EYE = link("cam", CAM)
SCENE.camera = EYE
LABEL = bpy.data.curves.new("label", "FONT")
LABEL.materials.append(INK)
TEXT = link("label", LABEL)
TEXT.parent = EYE
PLATE = link("plate", bpy.data.meshes.new("plate"))  # keeps the label readable in a dark room
PLATE.parent = EYE


def setup():
    r = SCENE.render
    r.engine, r.resolution_x, r.resolution_y, r.film_transparent = "BLENDER_WORKBENCH", SIZE, SIZE, False
    r.image_settings.file_format = "PNG"
    if SCENE.world is None:
        SCENE.world = bpy.data.worlds.new("w")
    SCENE.world.color = (0.86, 0.87, 0.89)
    SCENE.view_settings.view_transform = "Standard"
    s = SCENE.display.shading
    s.light, s.color_type, s.show_shadows = "STUDIO", "TEXTURE", False
    s.background_type, s.background_color = "VIEWPORT", (0.86, 0.87, 0.89)
    s.show_cavity, s.cavity_type = True, "BOTH"  # edges stay visible between surfaces of one colour


def shot(label, shown, eye, target, ortho=None, lens=35, near=None, cull=False, up="Y"):
    """One tile: only `shown` is visible."""
    for o in SCENE.objects:
        if o.type in ("MESH", "FONT", "EMPTY", "LIGHT", "CURVE"):
            o.hide_render = o not in shown and o is not TEXT and o is not PLATE
    direction = (target - eye).normalized()
    EYE.matrix_world = Matrix.Translation(eye) @ direction.to_track_quat("-Z", up).to_matrix().to_4x4()
    CAM.type = "ORTHO" if ortho else "PERSP"
    if ortho:
        CAM.ortho_scale = ortho
    else:
        CAM.lens = lens
    far = (target - eye).length
    CAM.clip_start, CAM.clip_end = near or max(0.01, far / 500), far * 20 + 100
    depth = CAM.clip_start * 1.05
    half = ortho / 2 if ortho else depth * CAM.sensor_width / 2 / lens
    LABEL.body, LABEL.size = label, half * 0.10
    TEXT.matrix_parent_inverse = Matrix.Identity(4)
    TEXT.matrix_basis = Matrix.Translation((-half * 0.96, half * 0.88, -depth))
    bpy.context.view_layer.update()
    PLATE.data.clear_geometry()
    wide, back = -half * 0.90 + TEXT.dimensions.x, -depth * 1.02
    PLATE.data.from_pydata(
        [(x * 1.02, y * 1.02, back) for x, y in ((-half, half), (wide, half), (wide, half * 0.83), (-half, half * 0.83))], [], [(0, 3, 2, 1)]
    )
    PLATE.data.materials.clear()
    PLATE.data.materials.append(PAPER)
    SCENE.display.shading.show_backface_culling = cull
    file = Path(args["out"]).with_name(f"_tile{len(TILES)}.png")
    SCENE.render.filepath = str(file)
    bpy.ops.render.render(write_still=True)
    TILES.append((label, file))


def sheet():
    columns = min(args["columns"], len(TILES))
    rows = -(-len(TILES) // columns)
    full = np.ones((rows * SIZE, columns * SIZE, 4), np.float32)
    for i, (_, file) in enumerate(TILES):
        img = bpy.data.images.load(str(file))
        px = np.empty(SIZE * SIZE * 4, np.float32)
        img.pixels.foreach_get(px)
        y, x = (rows - 1 - i // columns) * SIZE, i % columns * SIZE
        full[y : y + SIZE, x : x + SIZE] = px.reshape(SIZE, SIZE, 4)
        full[y : y + 2, x : x + SIZE] = full[y : y + SIZE, x : x + 2] = (0.3, 0.3, 0.3, 1)
        bpy.data.images.remove(img)
        file.unlink()
    out = bpy.data.images.new("sheet", columns * SIZE, rows * SIZE)
    out.pixels.foreach_set(full.ravel())
    out.filepath_raw, out.file_format = args["out"], "PNG"
    out.save()


def wire(objects):
    """Copies of the meshes as thin lines over their surface."""
    out = []
    low, high = corners(objects)
    for o in objects:
        if o.type == "MESH" and o.data.polygons:
            w = link("wire", o.data.copy(), o.matrix_world)
            w.data.materials.clear()
            w.data.materials.append(INK)
            mod = w.modifiers.new("w", "WIREFRAME")
            mod.thickness, mod.use_even_offset = (high - low).length / 600, False
            out.append(w)
    return out


def level(objects, name):
    """Show one LOD; the meshes that have it."""
    out = []
    for o in objects:
        if o.type != "MESH":
            continue
        lods = o.sz_lods
        meshes = {k: getattr(lods, k).mesh for k in LEVELS}
        if meshes.get(name):
            out.append(link(f"{o.name}_{name}", meshes[name], o.matrix_world))
    return out


def side(x, y, z):
    """Direction from the model to the camera. Peds, clothes and props look to -Y in their file, vehicles to +Y."""
    return Vector((-x, -y, z)) if args["looks_back"] else Vector((x, y, z))


def around(shown, low, high, cull=False):
    mid, size = (low + high) / 2, high - low
    r = max(size.length / 2, 0.05)
    spread = max(size) * 1.18 + 0.01
    front, back = ("front (-Y)", "back (+Y)") if args["looks_back"] else ("front (+Y)", "back (-Y)")
    for label, d in ((front, (0, 1, 0)), (back, (0, -1, 0)), ("left", (-1, 0, 0)), ("right", (1, 0, 0)), ("top", (0, 0, 1))):
        shot(label, shown, mid + side(*d) * r * 3, mid, ortho=spread, cull=cull)
    return mid, r


def corner_shot(label, shown, mid, r, cull=False, turn=1):
    shot(label, shown, mid + side(0.75 * turn, 1.0, 0.62).normalized() * r * 3.0, mid, lens=46, cull=cull)


def show_model():
    drawn, solid = [], []
    for name in args["files"]:
        for top in load(name):
            for o in family(top):
                if o.type != "MESH":
                    continue
                (solid if is_bound(o) else drawn).append(o)
    for name in args["collision"]:
        solid += [o for top in load(name) for o in family(top) if o.type == "MESH"]
    bpy.context.view_layer.update()
    for m in bpy.data.materials:
        look(m)
    counts = {k: 0 for k in LEVELS}
    for o in drawn:
        for k in LEVELS:
            me = getattr(o.sz_lods, k).mesh
            counts[k] += len(me.polygons) if me else 0
    best = next((k for k in LEVELS if counts[k]), None)
    shown = level(drawn, best) if best else [link(o.name + "_c", o.data, o.matrix_world) for o in solid]
    if not shown:
        raise RuntimeError("Sollumz imported no mesh from this file")
    low, high = corners(shown)
    if not best:
        for o in shown:
            o.data.materials.clear()
            o.data.materials.append(SOLID)
    mid, r = around(shown, low, high)
    corner_shot("corner", shown, mid, r)
    lines = wire(shown)
    corner_shot("wireframe", shown + lines, mid, r)
    if best and solid:
        over = []
        for o in solid:
            c = link("solid", o.data.copy(), o.matrix_world)
            c.data.materials.clear()
            c.data.materials.append(SOLID)
            over.append(c)
        corner_shot("collision (orange)", shown + over, mid, r)
    for k in LEVELS:
        if best and k != best and counts[k]:
            corner_shot(k.replace("_", " ") + f" lod, {counts[k]} triangles", level(drawn, k), mid, r)
    return {"triangles": {k: v for k, v in counts.items() if v}, "collision_meshes": len(solid), "size": [round(v, 3) for v in high - low]}


def show_mlo(mlo):
    models, solid, shown, missing, unfiled = {}, [], [], {}, []
    for name in args["files"]:
        models[name.split(".")[0].lower()] = [o for top in load(name) for o in family(top)]
    for name in args["collision"]:
        solid += [o for top in load(name) for o in family(top) if o.type == "MESH"]
    bpy.context.view_layer.update()
    for m in bpy.data.materials:
        look(m)
    for e in mlo["entities"]:
        q = e["rotation"]  # stored inverted for everything but the MLO itself
        place = Matrix.LocRotScale(
            Vector(e["position"]), Quaternion((q[3], -q[0], -q[1], -q[2])), Vector((e["scale"][0], e["scale"][0], e["scale"][1]))
        )
        parts = models.get(e["name"].lower())
        if parts:
            for o in parts:
                if o.type == "MESH" and not is_bound(o):
                    mesh = next((getattr(o.sz_lods, k).mesh for k in LEVELS if getattr(o.sz_lods, k).mesh), None)
                    if mesh:
                        shown.append(link(e["name"], mesh, place @ o.matrix_world))
        elif e.get("box"):
            missing[e["name"]] = missing.get(e["name"], 0) + 1
            shown.append(link(e["name"], box_mesh(e["name"], *e["box"], BOX), place))
        else:
            unfiled.append(e["name"])
    bpy.context.view_layer.update()
    if not shown and not solid:
        raise RuntimeError("neither the models nor the collision of this MLO are here: view needs its whole resource")
    note = ""
    if solid and not any(e["name"].lower() in models for e in mlo["entities"]):
        note = "none of its models are here: walls and floors in the pictures are the collision"
        shell = [link("shell", o.data.copy(), o.matrix_world) for o in solid]
        for o in shell:
            o.data.materials.clear()
        shown += shell
    rooms = [r for r in mlo["rooms"] if max(b - a for a, b in zip(*r["box"])) > 0.5]
    boxes = [r["box"] for r in rooms] + ([corners(solid)] if solid else [])  # not the models: one in limbo can be a whole street
    low, high = corners(shown)
    if boxes:
        low, high = Vector([min(b[0][i] for b in boxes) for i in range(3)]), Vector([max(b[1][i] for b in boxes) for i in range(3)])
    mid, size = (low + high) / 2, high - low
    cut = low.z + min(2.2, size.z * 0.75)  # the camera's near plane takes the ceiling off
    doors = []
    for p in mlo["portals"]:
        me = bpy.data.meshes.new("portal")
        me.from_pydata([(c[0], c[1], min(c[2], cut - 0.05)) for c in p["corners"]], [], [(0, 1, 2, 3)])
        me.materials.append(PORTAL)
        doors.append(link("portal", me))
        doors[-1].modifiers.new("thick", "SOLIDIFY").thickness = 0.12  # a flat portal cannot be seen from above
        doors[-1].modifiers["thick"].offset = 0
        doors[-1].hide_viewport = True  # out of the way of ray_cast below, still rendered
    spread = max(size.x, size.y) * 1.12
    shot("plan, cut at 2.2 m, portals blue", shown + doors, Vector((mid.x, mid.y, cut + 1)), Vector((mid.x, mid.y, low.z)), ortho=spread, near=1.0)
    r = size.length / 2
    corner_shot("from outside, back faces hidden", shown, mid, r, cull=True)
    corner_shot("from the other side", shown, mid, r, cull=True, turn=-1)
    if solid:
        over = [link("solid", o.data.copy(), o.matrix_world) for o in solid]
        for c in over:
            c.hide_viewport = True
            c.data.materials.clear()
            c.data.materials.append(SOLID)
        shot("collision (orange), cut", shown + over, Vector((mid.x, mid.y, cut + 1)), Vector((mid.x, mid.y, low.z)), ortho=spread, near=1.0)
    for room in sorted(rooms, key=lambda x: -math.prod(b - a for a, b in zip(*x["box"])))[:4]:
        a, b = Vector(room["box"][0]), Vector(room["box"][1])
        eye = Vector(((a.x + b.x) / 2, (a.y + b.y) / 2, a.z + min(1.65, (b.z - a.z) * 0.6)))
        for label, d in (
            (("north", (0, 1, -0.06)), ("south", (0, -1, -0.06))) if b.y - a.y >= b.x - a.x else (("east", (1, 0, -0.06)), ("west", (-1, 0, -0.06)))
        ):
            away = Vector((-d[0], -d[1], 0))
            far = max(b.x - a.x, b.y - a.y) * 0.42
            hit, wall, *_ = SCENE.ray_cast(bpy.context.evaluated_depsgraph_get(), eye, away, distance=far + 0.3)
            back = eye + away * (max(0, (wall - eye).length - 0.3) if hit else far)
            shot(f"{room['name']}, looking {label}", shown, back, back + Vector(d), lens=19, near=0.05)
    return {
        "entities": len(mlo["entities"]),
        "drawn_as_boxes": missing,
        "without_model": sorted(set(unfiled)),
        "note": note,
        "size": [round(v, 2) for v in size],
    }


for o in list(bpy.data.objects):
    if o not in (EYE, TEXT, PLATE):
        bpy.data.objects.remove(o)
setup()
facts = show_mlo(args["mlo"]) if args["mlo"] else show_model()
sheet()
black = sorted(
    {n.image.name for m in bpy.data.materials if m.node_tree for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.image and not n.image.size[0]}
)
done({**facts, "tiles": [t for t, _ in TILES], "columns": min(args["columns"], len(TILES)), "textures_not_loaded": black[:20]})
