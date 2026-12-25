"""Pictures of a map or interior from its game files: Sollumz imports the drawables, this places them and finds the cameras.

args: folder with *.ydr.xml, textures (folder with *.dds), models {name: null | [lo, hi] | {points, faces}} (null = in the folder, a box = drawn as a box),
entities [[name, [x, y, z], [x, y, z, w]]], rooms [[name, lo, hi]], levels [[name, floor, cut]] (from above, with everything over the cut
taken away), frame [lo, hi] (what they show), around (bool: three more views per room), outside (bool), out, width, height
"""
import math
from pathlib import Path

import bpy
from forge_bl import args, done
from mathutils import Matrix, Quaternion, Vector

FOLDER, OUT = Path(args["folder"]), Path(args["out"])
scene = bpy.context.scene
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)

# ---- models
files = [p.name for n, box in args["models"].items() if box is None for p in (FOLDER / f"{n}.ydr.xml", FOLDER / f"{n}.yft.xml") if p.is_file()]
if files:
    bpy.ops.sollumz.import_assets(directory=str(FOLDER), files=[{"name": f} for f in files], use_custom_settings=True)
textures = {p.stem.lower(): p for p in Path(args["textures"]).rglob("*.dds")}
missing = set()
for mat in bpy.data.materials:
    for node in mat.node_tree.nodes if mat.node_tree else ():
        if node.type != "TEX_IMAGE":
            continue
        name = (getattr(node, "sollumz_texture_name", "") or (node.image.name if node.image else "")).lower()
        if name in textures:
            node.image = bpy.data.images.load(str(textures[name]), check_existing=True)
            if "bump" in node.name.lower() or "spec" in node.name.lower():
                node.image.colorspace_settings.name = "Non-Color"
        elif name:
            missing.add(name)

sources = {}
for name, box in args["models"].items():
    if box is None:
        root = bpy.data.objects.get(name)
        if root is None:
            continue
        family = [root, *root.children_recursive]
        parts = []
        for o in family:
            if o.type == "MESH" and "collision" not in str(getattr(o, "sollum_type", "")) and "bound" not in str(getattr(o, "sollum_type",
                                                                                                                         "")) or o.type == "LIGHT":
                m = Matrix.Identity(4)
                p = o
                while p is not None and p is not root:
                    m = p.matrix_parent_inverse @ p.matrix_basis @ m
                    p = p.parent
                parts.append((o.data, m))
        sources[name] = parts
        for o in family:
            bpy.data.objects.remove(o)
    elif isinstance(box, dict):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(box["points"], [], box["faces"])
        sources[name] = [(mesh, Matrix.Identity(4))]
    else:
        lo, hi = map(Vector, box)
        mesh = bpy.data.meshes.new(name)
        c = [(x, y, z) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)]
        mesh.from_pydata(c, [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
        sources[name] = [(mesh, Matrix.Identity(4))]
grey = bpy.data.materials.new("stand-in")
grey.diffuse_color = (0.35, 0.45, 0.6, 1)
grey.use_nodes = True
grey.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.25, 0.35, 0.5, 1)
plain = grey.copy()
plain.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.6, 0.58, 0.54, 1)
points, lights = [], 0
for name, pos, (x, y, z, w) in args["entities"]:
    at = Matrix.Translation(pos) @ Quaternion((w, x, y, z)).to_matrix().to_4x4()
    for data, m in sources.get(name, ()):
        o = bpy.data.objects.new(name, data)
        o.matrix_world = at @ m
        scene.collection.objects.link(o)
        if o.type == "MESH":
            if args["models"][name] is not None and not data.materials:
                data.materials.append(plain if isinstance(args["models"][name], dict) else grey)
            points += [o.matrix_world @ Vector(c) for c in o.bound_box]
        else:
            lights += 1
bpy.context.view_layer.update()

# ---- light and camera
world = scene.world or bpy.data.worlds.new("sky")
scene.world = world
world.use_nodes = True
sky = world.node_tree.nodes.get("Background") or world.node_tree.nodes.new("ShaderNodeBackground")
sky.inputs[0].default_value = (0.55, 0.68, 0.85, 1)
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
sun.data.energy, sun.data.angle = 3.0, 0.02
sun.rotation_euler = (math.radians(48), 0, math.radians(35))
scene.collection.objects.link(sun)
camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
scene.collection.objects.link(camera)
scene.camera = camera
camera.data.clip_start, camera.data.clip_end = 0.02, 5000
engines = [e.identifier for e in type(scene.render).bl_rna.properties["engine"].enum_items]
scene.render.engine = next((e for e in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT") if e in engines), "CYCLES")
if hasattr(scene.eevee, "use_raytracing"):
    scene.eevee.use_raytracing = True
scene.eevee.taa_render_samples = 32
scene.render.resolution_x, scene.render.resolution_y = args["width"], args["height"]
scene.view_settings.view_transform = "Standard" if args.get("flat") else "AgX"
graph = bpy.context.evaluated_depsgraph_get()


def shoot(name, eye, target, fov, sky_light, exposure):
    camera.location = eye
    camera.rotation_euler = (Vector(target) - Vector(eye)).to_track_quat("-Z", "Y").to_euler()
    camera.data.angle = math.radians(fov)
    sky.inputs[1].default_value = sky_light
    scene.view_settings.exposure = exposure
    path = OUT / f"{name}.png"
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    return str(path)


def reach(origin, way, far=60.0):
    hit, place, normal, _, _, _ = scene.ray_cast(graph, origin, way, distance=far)
    return ((place - origin).length, normal) if hit else (far, None)


def border(p, way, lo, hi):
    """Metres to the edge of the room's box."""
    return min((((hi[a] if way[a] > 0 else lo[a]) - p[a]) / way[a] for a in (0, 1) if abs(way[a]) > 1e-6), default=14)


def best_corner(lo, hi):
    """Where in a room a person sees most of it: standing on its floor, looking along the longest open directions."""
    best = None
    z = lo[2] + 1.65
    for i in range(7):
        for j in range(7):
            p = Vector((lo[0] + (hi[0] - lo[0]) * (i + 0.5) / 7, lo[1] + (hi[1] - lo[1]) * (j + 0.5) / 7, z))
            down, floor = reach(p, Vector((0, 0, -1)), 2.5)
            if floor is None or floor.z < 0.7 or not 0.9 < down < 1.9:
                continue
            _, ceiling = reach(p, Vector((0, 0, 1)), hi[2] - lo[2])
            if ceiling is None or ceiling.z > -0.3:
                continue  # beside the room, on the roof of the one below
            seen = []
            for k in range(36):
                way = Vector((math.cos(math.radians(10 * k)), math.sin(math.radians(10 * k)), 0))
                seen.append(min(reach(p, way)[0], border(p, way, lo, hi) + 0.5))
            if min(seen) < 0.35:
                continue
            for k in range(36):
                view = [seen[(k + d) % 36] for d in (-4, -3, -2, -1, 0, 1, 2, 3, 4)]
                score = sum(math.sqrt(v) for v in view) - (3 if view[4] < 1.5 else 0)
                if best is None or score > best[0]:
                    best = (score, p, math.radians(10 * k))
    return best


made, blind = [], []
for name, lo, hi in args["rooms"]:
    spot = best_corner(lo, hi)
    if spot is None:
        blind.append(name)
        continue
    _, eye, angle = spot
    for k in range(4 if args["around"] else 1):
        view = name + (f"_{90 * k}" if k else "")
        way = Vector((math.cos(angle + k * math.pi / 2), math.sin(angle + k * math.pi / 2), 0))
        at = eye
        if reach(eye, way)[0] < 3:  # close before a wall: a step back
            at = eye - way * max(0, min(reach(eye, -way)[0], border(eye, -way, lo, hi)) - 0.3)
        made.append({"view": view, "file": shoot(view, at, at + way + Vector((0, 0, -0.16)), 82, 0.35, 0.6)})
if points:
    lo = Vector(min(p[i] for p in points) for i in range(3))
    hi = Vector(max(p[i] for p in points) for i in range(3))
    mid = (lo + hi) / 2
for name, floor, cut in args["levels"] if points else ():
    a, b = map(Vector, args["frame"])
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = max(b.x - a.x, (b.y - a.y) * args["width"] / args["height"]) * 1.04
    middle = (a + b) / 2
    camera.data.clip_start, camera.data.clip_end = hi.z + 10 - cut, hi.z + 10 - floor + 1
    made.append({"view": name, "file": shoot(name, (middle.x, middle.y, hi.z + 10), (middle.x, middle.y + 0.0001, floor), 50, 1.0, 0.8)})
    camera.data.type, camera.data.clip_start, camera.data.clip_end = "PERSP", 0.02, 5000
if args["outside"] and points:
    corners = [Vector((x, y, z)) - mid for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)]
    wide = math.tan(math.radians(25))
    high = wide * args["height"] / args["width"]
    for name, way in (("outside_south_west", (-0.75, -1, 0.42)), ("outside_north_east", (0.75, 1, 0.42)), ("top", (0, -0.001, 1))):
        way = Vector(way).normalized()
        right = Vector((0, 0, 1)).cross(way).normalized()
        up = way.cross(right)
        back = max(c.dot(way) + max(abs(c.dot(right)) / wide, abs(c.dot(up)) / high) for c in corners)
        made.append({"view": name, "file": shoot(name, mid + way * back * 1.06, mid, 50, 0.8, 0)})
done({"pictures": made, "lights": lights, **({"no_standing_room": blind} if blind else {}),
      **({"missing_textures": sorted(missing)[:20]} if missing else {})})
