"""Draws a row of figures (garment on a plain dummy) as one picture, for clothing/look.py.

args: scene (json file), out (png). scene: {"height": px, "low": z, "high": z, "step": metres between figures,
"figures": [{"label", "turn": degrees, "row": 0 (default) or 1, "meshes": [{positions, uvs, triangles, texture, alpha}],
             "body" (may be left out): [{positions, triangles, bones}], "dummy": [[a, b, radius], ...]}]}
UVs have v downwards, as in the game file. Answers {"through": [{pose, points, at}]}: skin that stands out of the cloth.
"""

import json
import math

import bmesh
import bpy
import numpy as np
from forge_bl import args, done
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

with open(args["scene"], encoding="utf-8") as f:
    S = json.load(f)
SCENE = bpy.context.scene
MATERIALS = {}


def material(texture, alpha, clip=False):
    key = (texture, alpha, clip)
    if key not in MATERIALS:
        m = bpy.data.materials.new("m")
        m.use_nodes = True
        m.diffuse_color = (0.62, 0.62, 0.64, 1)
        if texture:
            node = m.node_tree.nodes.new("ShaderNodeTexImage")
            node.image = bpy.data.images.load(texture)
            if clip:
                node.extension = "CLIP"  # a design is printed once, it does not repeat
            if not alpha:
                node.image.alpha_mode = "NONE"
            m.node_tree.nodes.active = node
        MATERIALS[key] = m
    return MATERIALS[key]


def mesh(m, place):
    me = bpy.data.meshes.new("g")
    tri = np.array(m["triangles"], np.int32).reshape(-1, 3)
    me.from_pydata(m["positions"], [], tri.tolist())
    layer = me.uv_layers.new(name="UV")
    uv = np.array(m["uvs"], np.float32)[np.array([l.vertex_index for l in me.loops])]
    uv[:, 1] = 1 - uv[:, 1]
    layer.data.foreach_set("uv", uv.ravel())
    me.materials.append(material(m["texture"], m["alpha"], m.get("clip", False)))
    me.shade_smooth()
    o = bpy.data.objects.new("g", me)
    o.matrix_world = place
    SCENE.collection.objects.link(o)


def skin(m, place):
    """Draws the part of the body inside the picture; returns place and direction of every point of it."""
    me = bpy.data.meshes.new("skin")
    me.from_pydata(m["positions"], [], np.array(m["triangles"], np.int32).reshape(-1, 3).tolist())
    points = [(v.co.copy(), v.normal.copy()) for v in me.vertices]
    drawn = bmesh.new()
    drawn.from_mesh(me)
    out = [v for v in drawn.verts if not S["low"] < v.co.z < S["high"]]
    bmesh.ops.delete(drawn, geom=out, context="VERTS")
    drawn.to_mesh(me)
    drawn.free()
    me.materials.append(SKIN)
    me.shade_smooth()
    o = bpy.data.objects.new("skin", me)
    o.matrix_world = place
    SCENE.collection.objects.link(o)
    return points


def through(figure, points):
    """Skin points with cloth less than 3 cm behind them that faces the same way, and no cloth in front."""
    trees = [BVHTree.FromPolygons(m["positions"], np.array(m["triangles"], np.int32).reshape(-1, 3).tolist()) for m in figure["meshes"]]
    at = {}
    for m, rows in points:
        for bone, (co, normal) in zip(m["bones"], rows):
            behind = [t.ray_cast(co - normal * 0.002, -normal, 0.028) for t in trees]
            if any(n and n.dot(normal) > 0.5 for _, n, _, _ in behind) and not any(t.ray_cast(co, normal, 0.05)[0] for t in trees):
                at[bone] = at.get(bone, 0) + 1
    return {"pose": figure["label"], "points": sum(at.values()), "at": sorted(at, key=at.get, reverse=True)[:3]}


def limb(a, b, radius, place):
    a, b = Vector(a), Vector(b)
    d = b - a
    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=radius, depth=max(d.length, 1e-4))
    o = bpy.context.active_object
    o.matrix_world = place @ Matrix.Translation((a + b) / 2) @ d.to_track_quat("Z", "Y").to_matrix().to_4x4()
    o.data.materials.append(DUMMY)
    o.data.shade_smooth()
    for p in (a, b):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=12, radius=radius)
        s = bpy.context.active_object
        s.matrix_world = place @ Matrix.Translation(p)
        s.data.materials.append(DUMMY)
        s.data.shade_smooth()


DUMMY = bpy.data.materials.new("dummy")
DUMMY.diffuse_color = (0.30, 0.33, 0.38, 1)
SKIN = bpy.data.materials.new("skin")
SKIN.diffuse_color = (0.85, 0.52, 0.40, 1)
INK = bpy.data.materials.new("ink")
INK.diffuse_color = (0.02, 0.02, 0.02, 1)


def main():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    step, low, high = S["step"], S["low"], S["high"]
    tall, seen = high - low, []
    rows = [[f for f in S["figures"] if f.get("row", 0) == n] for n in (0, 1)]
    for i, down, f in [(i, n * tall * 1.08, f) for n, row in enumerate(rows) for i, f in enumerate(row)]:
        place = Matrix.Translation((i * step, 0, -down)) @ Matrix.Rotation(math.radians(f["turn"]), 4, "Z")
        points = [(m, skin(m, place)) for m in f.get("body", ())]
        if f["label"] in ("front", "arms up", "step"):
            seen.append(through(f, points))
        for m in f["meshes"]:
            mesh(m, place)
        for a, b, r in f["dummy"]:
            limb(a, b, r, place)
        text = bpy.data.curves.new("t", "FONT")
        text.body, text.size = f["label"], tall * 0.045
        t = bpy.data.objects.new("t", text)
        t.matrix_world = Matrix.Translation(((i - 0.47) * step, -1.5, high + tall * 0.01 - down)) @ Matrix.Rotation(math.radians(90), 4, "X")
        t.data.materials.append(INK)
        SCENE.collection.objects.link(t)
    columns, lines = max(len(row) for row in rows), sum(1 for row in rows if row)
    wide = step * columns
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    SCENE.collection.objects.link(cam)
    SCENE.camera = cam
    total = tall * 1.08 * lines
    cam.data.type, cam.data.clip_end = "ORTHO", 50
    cam.matrix_world = Matrix.Translation(((columns - 1) * step / 2, -10, low + tall * 1.08 - total / 2)) @ Matrix.Rotation(math.radians(90), 4, "X")
    r = SCENE.render
    per_metre = min(S["height"] * lines / total, 2400 / wide)
    r.resolution_x, r.resolution_y = int(per_metre * wide), int(per_metre * total)
    cam.data.ortho_scale = max(wide, total)
    r.engine = "BLENDER_WORKBENCH"
    sh = SCENE.display.shading
    sh.light, sh.color_type, sh.show_backface_culling = "STUDIO", "TEXTURE", False
    sh.show_shadows = False
    sh.background_type, sh.background_color = "VIEWPORT", (0.93, 0.93, 0.94)
    r.film_transparent = False
    if SCENE.world is None:
        SCENE.world = bpy.data.worlds.new("w")
    SCENE.world.color = (0.93, 0.93, 0.94)
    SCENE.view_settings.view_transform = "Standard"
    r.image_settings.file_format = "PNG"
    r.filepath = args["out"]
    bpy.ops.render.render(write_still=True)
    done({"width": r.resolution_x, "height": r.resolution_y, "through": [t for t in seen if t["points"] > 5]})


main()
