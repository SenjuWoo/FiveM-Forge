"""Any garment file -> plain triangles per level of detail and material, for clothing/model.py. Nothing is moved or weighted here.

args: file, out (folder for textures and mesh.json), targets {lod: [share of the full model, most triangles]}
mesh.json: {"lods": {lod: [{material, positions, normals, uvs, triangles, groups?}]},
            "materials": [{name, colour, alpha, image, normal, rough, metal}], ...}
UVs keep Blender's direction (v upwards); groups: [[name, weight], ...] per vertex when the file brings bones.
"""

import json
import math
from pathlib import Path

import bpy
import numpy as np
from forge_bl import args, done

OUT = Path(args["out"])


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
    elif ext == ".blend":
        with bpy.data.libraries.load(str(path)) as (src, dst):
            dst.objects = src.objects
        for o in dst.objects:
            if o:
                bpy.context.scene.collection.objects.link(o)
    else:
        raise ValueError(f"{ext} files cannot be read; use glb, gltf, fbx, obj or blend")
    bpy.context.view_layer.update()


def bare_normals(path):
    """An .obj may leave out its normals; Blender then shows every triangle flat, and the garment looks like cut paper."""
    if path.suffix.lower() != ".obj":
        return False
    with path.open("rb") as f:
        return not any(line.startswith(b"vn ") for line in f)


def smoothed(o, degrees=60):
    """Corners at the same place become one, and everything flatter than this angle is shaded round."""
    bpy.context.view_layer.objects.active = o
    weld = o.modifiers.new("weld", "WELD")
    weld.merge_threshold = 0.00001
    bpy.ops.object.modifier_apply(modifier="weld")
    bpy.ops.object.select_all(action="DESELECT")
    o.select_set(True)
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(degrees))
    return o


def joined(objects):
    """One triangulated mesh in world space, modifiers applied, armatures in rest position."""
    for a in bpy.data.armatures:
        a.pose_position = "REST"
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    made = []
    for o in objects:
        me = bpy.data.meshes.new_from_object(o.evaluated_get(deps), preserve_all_data_layers=True, depsgraph=deps)
        me.transform(o.matrix_world)
        if o.matrix_world.determinant() < 0:
            me.flip_normals()
        keep = me.uv_layers.active
        for layer in [x for x in me.uv_layers if x != keep]:
            me.uv_layers.remove(layer)
        if me.uv_layers:
            me.uv_layers[0].name = "UV"
        n = bpy.data.objects.new("garment", me)
        bpy.context.scene.collection.objects.link(n)
        for g in o.vertex_groups:
            n.vertex_groups.new(name=g.name)
        if not me.materials:
            me.materials.append(bpy.data.materials.new("plain"))
        made.append(n)
    bpy.ops.object.select_all(action="DESELECT")
    for n in made:
        n.select_set(True)
    bpy.context.view_layer.objects.active = made[0]
    if len(made) > 1:
        bpy.ops.object.join()
    return modified(bpy.context.view_layer.objects.active, "TRIANGULATE", keep_custom_normals=True)


def modified(o, kind, **values):
    bpy.context.view_layer.objects.active = o
    mod = o.modifiers.new("step", kind)
    for k, v in values.items():
        setattr(mod, k, v)
    bpy.ops.object.modifier_apply(modifier="step")
    return o


def lowered(o, triangles):
    c = o.copy()
    c.data = o.data.copy()
    bpy.context.scene.collection.objects.link(c)
    if len(c.data.polygons) > triangles:
        modified(c, "DECIMATE", ratio=triangles / len(c.data.polygons), use_collapse_triangulate=True)
    return c


def read(attribute, name, width, count, kind=np.float32):
    a = np.empty(count * width, kind)
    attribute.foreach_get(name, a)
    return a.reshape(-1, width) if width > 1 else a


def dump(o):
    """Per material: corners merged into vertices where position, normal and UV agree."""
    me = o.data
    loops, polys = len(me.loops), len(me.polygons)
    co, vi = read(me.vertices, "co", 3, len(me.vertices)), read(me.loops, "vertex_index", 1, loops, np.int32)
    normals = read(me.corner_normals, "vector", 3, loops)
    uv = read(me.uv_layers[0].data, "uv", 2, loops) if me.uv_layers else np.zeros((loops, 2), np.float32)
    mats = read(me.polygons, "material_index", 1, polys, np.int32)
    names = [g.name for g in o.vertex_groups]
    out = []
    for m in sorted(set(mats.tolist())):
        corners = (np.nonzero(mats == m)[0][:, None] * 3 + np.arange(3)).ravel()
        key = np.concatenate([vi[corners][:, None], np.round(normals[corners] * 500), np.round(uv[corners] * 20000)], axis=1)
        _, first, back = np.unique(key, axis=0, return_index=True, return_inverse=True)
        back, used = back.ravel(), corners[first]
        part = {
            "material": m,
            "positions": co[vi[used]].round(6).tolist(),
            "normals": normals[used].round(5).tolist(),
            "uvs": uv[used].round(6).tolist(),
            "triangles": back.tolist(),
        }
        if names:
            part["groups"] = [
                [[names[g.group], round(g.weight, 4)] for g in me.vertices[v].groups if g.weight > 0.001 and g.group < len(names)]
                for v in vi[used].tolist()
            ]
        out.append(part)
    return out


def image_behind(socket, seen=None):
    """The first image that feeds a socket, through colour factors, separators and normal map nodes."""
    seen = seen if seen is not None else set()
    for link in socket.links:
        node = link.from_node
        if node in seen:
            continue
        seen.add(node)
        if node.type == "TEX_IMAGE" and node.image and node.image.size[0]:
            return node.image
        for i in node.inputs:
            hit = image_behind(i, seen)
            if hit:
                return hit
    return None


def saved(image, stem):
    if image is None:
        return ""
    path = OUT / f"{stem}.png"
    copy = image.copy()
    copy.file_format = "PNG"
    copy.save(filepath=str(path))
    return str(path)


def material(m, i):
    row = {"name": m.name if m else "plain", "colour": [0.6, 0.6, 0.6], "alpha": 1.0, "image": "", "normal": "", "rough": "", "metal": 0.0}
    if m is None:
        return row
    row["colour"] = list(m.diffuse_color)[:3]
    shader = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if m.node_tree else None
    if shader is None:
        node = next((n for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.image), None) if m.node_tree else None
        row["image"] = saved(node.image if node else None, f"m{i}_diffuse")
        return row
    ins = shader.inputs
    row.update(
        colour=list(ins["Base Color"].default_value)[:3],
        alpha=ins["Alpha"].default_value,
        image=saved(image_behind(ins["Base Color"]), f"m{i}_diffuse"),
        normal=saved(image_behind(ins["Normal"]), f"m{i}_normal"),
        rough=saved(image_behind(ins["Roughness"]), f"m{i}_rough"),
        metal=ins["Metallic"].default_value,
    )
    return row


def main():
    load(Path(args["file"]))
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH" and len(o.data.polygons)]
    # glTF files with a skeleton bring a small sphere that only draws the bones
    shapes = {b.custom_shape for o in bpy.data.objects if o.type == "ARMATURE" for b in o.pose.bones}
    meshes = [o for o in meshes if o not in shapes]
    if not meshes:
        raise ValueError("the file has no mesh")
    o = joined(meshes)
    flat = bare_normals(Path(args["file"]))
    if flat:
        smoothed(o)
    full = min(len(o.data.polygons), args["targets"]["high"][1])
    lods = {lod: dump(lowered(o, max(60, min(int(full * share), most)))) for lod, (share, most) in args["targets"].items()}
    used = sorted({p["material"] for ps in lods.values() for p in ps})
    slots = o.data.materials
    rows = [material(slots[i] if i < len(slots) else None, i) for i in used]
    for ps in lods.values():
        for p in ps:
            p["material"] = used.index(p["material"])
    (OUT / "mesh.json").write_text(
        json.dumps(
            {"lods": lods, "materials": rows, "has_uvs": bool(o.data.uv_layers), "source_triangles": len(o.data.polygons), "objects": len(meshes), "smoothed": flat}
        ),
        encoding="utf-8",
    )
    done({})


main()
