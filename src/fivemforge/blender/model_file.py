"""Any mesh file into another kind: glb, blend, fbx, obj. Objects, materials, weights, both UV maps and the vertex numbers of the forge stay.

args: file, out, share (null, or how much of the triangles stay: each object is reduced on its own)
"""
from pathlib import Path

import bpy
from forge_bl import args, done
from thin import decimate_copy, thinned

SOURCE, OUT = Path(args["file"]), Path(args["out"])


def load(path):
    ext = path.suffix.lower()
    if ext == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
        return
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
    else:
        raise ValueError(f"{ext} files cannot be read; use glb, blend, fbx or obj")


def visible():
    return [o for o in bpy.data.objects if o.type == "MESH"]


def save(path):
    ext = path.suffix.lower()
    if ext == ".glb":
        bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", export_attributes=True, export_apply=True, export_animations=False,
                                  export_materials="EXPORT", export_image_format="AUTO", export_yup=True, export_skins=True,
                                  export_all_influences=False, export_def_bones=False)
    elif ext == ".blend":
        bpy.ops.file.pack_all()
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
    elif ext == ".fbx":
        bpy.ops.export_scene.fbx(filepath=str(path), path_mode="COPY", embed_textures=True, add_leaf_bones=False, bake_anim=False,
                                 object_types={"MESH", "ARMATURE", "EMPTY"}, mesh_smooth_type="FACE")
    else:
        bpy.ops.wm.obj_export(filepath=str(path), export_materials=True, path_mode="COPY")


load(SOURCE)
for o in list(bpy.data.objects):  # the balls that the glTF importer draws bones with
    if any("glTF_not_exported" in c.name for c in o.users_collection):
        bpy.data.objects.remove(o)
share = args.get("share")
if share:
    for o in visible():
        if len(o.data.polygons) * share > 12:
            # weights hang on the vertices, and only the plain way keeps those
            o.data = decimate_copy(o, o.data, share, "far") if o.vertex_groups else thinned(o, o.data, share, "far", set())
rows = {o.name: len(o.data.polygons) for o in visible()}
if not rows:
    raise ValueError(f"no mesh in {SOURCE.name}")
OUT.parent.mkdir(parents=True, exist_ok=True)
save(OUT)
done({"objects": rows})
