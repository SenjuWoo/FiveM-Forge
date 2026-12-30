"""Eight moments of a prop that moves, for assets/moving.py: always seen from the same place, so that the movement is what differs.

args: pieces [{file, pivot, at: [[place, turn x y z w, size], ...] or null}], uv [[u row, v row], ...] or null, materials (names whose picture
runs, empty = all), out, size
"""

import re
from pathlib import Path

import bpy
import numpy as np
from forge_bl import args, done
from mathutils import Matrix, Quaternion, Vector

SIZE, SCENE = args["size"], bpy.context.scene


def load(path):
    before = set(bpy.data.objects)
    ext = path.suffix.lower()
    if ext == ".blend":
        with bpy.data.libraries.load(str(path)) as (src, dst):
            dst.objects = src.objects
        for o in dst.objects:
            if o:
                SCENE.collection.objects.link(o)
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    else:
        bpy.ops.wm.obj_import(filepath=str(path))
    return [o for o in bpy.data.objects if o not in before]


def pose(row, i):
    place, q, size = row["at"][i]
    return (Matrix.Translation(Vector(place)) @ Quaternion((q[3], *q[:3])).to_matrix().to_4x4() @ Matrix.Diagonal((*size, 1.0))
            @ Matrix.Translation(-Vector(row["pivot"])))


for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
groups = []
for row in args["pieces"]:
    new = load(Path(row["file"]))
    groups.append((row, [(o, o.matrix_world.copy()) for o in new if o.parent is None]))
bpy.context.view_layer.update()
meshes = [o for o in bpy.data.objects if o.type == "MESH" and not any("glTF_not_exported" in c.name for c in o.users_collection)]
for o in bpy.data.objects:
    if o.type == "MESH" and o not in meshes:
        o.hide_render = True

layers = []
if args.get("uv"):
    for o in meshes:
        layer = o.data.uv_layers.active
        if not layer:
            continue
        names = [re.sub(r"\.\d+$", "", s.material.name).lower() if s.material else "" for s in o.material_slots]
        mask = np.zeros(len(o.data.loops), bool)
        for p in o.data.polygons:
            if not args["materials"] or (names and names[p.material_index] in args["materials"]):
                mask[p.loop_indices] = True
        uv = np.empty(len(o.data.loops) * 2, np.float32)
        layer.data.foreach_get("uv", uv)
        layers.append((layer, mask, uv.reshape(-1, 2)))

points = []
for i in range(8):
    for row, tops in groups:
        for o, rest in tops:
            o.matrix_world = pose(row, i) @ rest if row["at"] else rest
    bpy.context.view_layer.update()
    points += [(o.matrix_world @ Vector(c))[:] for o in meshes for c in o.bound_box]
points = np.array(points)
middle = (points.min(0) + points.max(0)) / 2
wide = float(np.linalg.norm(points.max(0) - points.min(0)))

SCENE.render.engine = "BLENDER_WORKBENCH"
shade = SCENE.display.shading
shade.light, shade.color_type, shade.show_cavity = "STUDIO", "TEXTURE", True
shade.background_type, shade.background_color = "VIEWPORT", (0.80, 0.82, 0.85)
SCENE.display.render_aa = "8"
SCENE.render.resolution_x = SCENE.render.resolution_y = SIZE
SCENE.view_settings.view_transform = "Standard"
camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
SCENE.collection.objects.link(camera)
SCENE.camera = camera
camera.data.type, camera.data.clip_end = "ORTHO", 10000
look = Vector((0.55, -0.75, 0.42)).normalized()
camera.matrix_world = Matrix.Translation(Vector(middle) + look * (wide * 2 + 1)) @ look.to_track_quat("Z", "Y").to_matrix().to_4x4()
camera.data.ortho_scale = wide * 1.02

sheet = np.ones((2 * SIZE, 4 * SIZE, 4), np.float32)
for i in range(8):
    for row, tops in groups:
        for o, rest in tops:
            o.matrix_world = pose(row, i) @ rest if row["at"] else rest
    for layer, mask, uv in layers:
        (a, b, c), (d, e, f) = args["uv"][i]
        now, u, v = uv.copy(), uv[mask, 0], 1 - uv[mask, 1]  # the file has v downwards
        now[mask, 0], now[mask, 1] = a * u + b * v + c, 1 - (d * u + e * v + f)
        layer.data.foreach_set("uv", now.ravel())
    for o in meshes:
        o.data.update()
    path = Path(args["out"]).with_suffix(f".{i}.png")
    SCENE.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(str(path))
    raw = np.empty(SIZE * SIZE * 4, np.float32)
    image.pixels.foreach_get(raw)
    y, x = (1 - i // 4) * SIZE, i % 4 * SIZE
    sheet[y:y + SIZE, x:x + SIZE] = raw.reshape(SIZE, SIZE, 4)
    sheet[y:y + SIZE, x:x + 2, :3] = sheet[y:y + 2, x:x + SIZE, :3] = 0.35
    bpy.data.images.remove(image)
    path.unlink()
sheet[..., 3] = 1
final = bpy.data.images.new("sheet", 4 * SIZE, 2 * SIZE)
final.pixels.foreach_set(sheet.ravel())
final.filepath_raw, final.file_format = args["out"], "PNG"
final.save()
done({"wide": round(wide, 3)})
