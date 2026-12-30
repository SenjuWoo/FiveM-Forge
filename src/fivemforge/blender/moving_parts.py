"""A mesh file taken apart into what stands still and what moves, for assets/moving.py. Each piece becomes a .glb of its own, in the place it
has at the first moment, and its way through the animation is written down 30 times a second.

args: file, out (folder), parts (object or material names that move, or null: the animation of the file says it), scale, height (metres or
null), turn (degrees), origin (base | centre | keep)
Answers {seconds, frames, pieces: [{name, file, objects, box, pivot, way: [[x y z, qx qy qz qw, sx sy sz], ...] or null}], names, notes}.
The first piece is what stands still; it is left out when everything moves.
"""

import math
import re
from pathlib import Path

import bpy
import numpy as np
from forge_bl import args, done
from mathutils import Matrix, Vector

FILE, OUT, FPS = Path(args["file"]), Path(args["out"]), 30
HIDDEN = re.compile(r"(?i)^(ucx|ubx|usp|ucp)_|([_-]col(lision)?|-colonly|-convcol)$|[_-]lod[1-9]$")
notes = []


def load():
    ext = FILE.suffix.lower()
    if ext == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(FILE), load_ui=False, use_scripts=False)
        return
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(FILE))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(FILE))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(FILE))
    else:
        raise ValueError(f"{ext} files cannot be read; use glb, blend, fbx or obj")


def plain(name):
    return re.sub(r"\.\d+$", "", name)


def visible():
    return [o for o in bpy.context.scene.objects if o.type == "MESH" and len(o.data.polygons) and not o.hide_render and not HIDDEN.search(plain(o.name))
            and not any("glTF_not_exported" in c.name for c in o.users_collection)]


def baked(o, deps):
    me = bpy.data.meshes.new_from_object(o.evaluated_get(deps), preserve_all_data_layers=True, depsgraph=deps)
    me.transform(o.matrix_world)
    if o.matrix_world.determinant() < 0:
        me.flip_normals()
    return me


def leader(o):
    """What carries each polygon of the object: the object itself, or a bone (armature, bone name)."""
    rig = next((m.object for m in o.modifiers if m.type == "ARMATURE" and m.object), None)
    if rig is None:
        return [(o, None)] * len(o.data.polygons)
    names = [g.name for g in o.vertex_groups]
    best = []
    for v in o.data.vertices:
        g = max(v.groups, key=lambda x: x.weight, default=None)
        name = names[g.group] if g and g.group < len(names) else None
        best.append(name if name in rig.data.bones else None)
    out = []
    for p in o.data.polygons:
        votes = [best[v] for v in p.vertices]
        name = max(set(votes), key=votes.count)
        out.append((rig, name) if name else (o, None))
    return out


def place(carrier):
    o, bone = carrier
    return o.matrix_world @ o.pose.bones[bone].matrix if bone else o.matrix_world.copy()


def ways(carriers, first, last):
    """{carrier: [its matrix, 30 times a second]}"""
    fps = bpy.context.scene.render.fps / bpy.context.scene.render.fps_base
    count = max(2, round((last - first) / fps * FPS) + 1)
    out = {c: [] for c in carriers}
    for i in range(count):
        at = first + (last - first) * i / (count - 1)
        bpy.context.scene.frame_set(math.floor(at), subframe=at - math.floor(at))
        bpy.context.view_layer.update()
        for c in carriers:
            out[c].append(place(c))
    return out, (count - 1) / FPS


def moved(way):
    """The movement relative to the first moment, as a key that equal movements share; None when nothing moves."""
    back = way[0].inverted_safe()
    steps = np.array([[*row] for m in way for row in (m @ back)], dtype=float).reshape(len(way), 16)
    if np.abs(steps - np.eye(4).ravel()).max() < 1e-4:
        return None
    return steps.round(3).tobytes()


def named(o, wanted):
    own = [plain(o.name).lower(), *(plain(s.material.name).lower() for s in o.material_slots if s.material)]
    up = o.parent
    while up:
        own.append(plain(up.name).lower())
        up = up.parent
    return any(w in own for w in wanted)


def cut(me, keep):
    """The polygons of a mesh that are to be kept."""
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if not keep[f.index]], context="FACES")
    copy = me.copy()
    bm.to_mesh(copy)
    bm.free()
    return copy


def save(meshes, path, change):
    bpy.ops.object.select_all(action="DESELECT")
    made = []
    for name, me in meshes:
        me.transform(change)
        o = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(o)
        o.select_set(True)
        made.append(o)
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_animations=False, export_skins=False, export_yup=True,
                              export_apply=False)
    points = np.concatenate([np.array([v.co[:] for v in o.data.vertices]) for o in made])
    for o in made:
        bpy.data.objects.remove(o)
    return [points.min(0).round(5).tolist(), points.max(0).round(5).tolist()]


def main():
    load()
    OUT.mkdir(parents=True, exist_ok=True)
    scene, objects = bpy.context.scene, visible()
    if not objects:
        raise ValueError(f"no mesh in {FILE.name}")
    names = sorted({plain(o.name) for o in objects} | {plain(s.material.name) for o in objects for s in o.material_slots if s.material})
    wanted = [w.lower() for w in args.get("parts") or []]
    if wanted:
        wrong = [w for w in wanted if not any(named(o, [w]) for o in objects)]
        if wrong:
            return done({"unknown": wrong, "names": names, "things": len(objects)})
        groups = {None: [], "part": []}
        table, seconds = {}, 0.0
        carriers = {o: [((o, None))] * len(o.data.polygons) for o in objects}
        key_of = {(o, None): "part" if named(o, wanted) else None for o in objects}
    else:
        actions = [a for a in bpy.data.actions if a.frame_range[1] > a.frame_range[0]]
        if not actions:
            return done({"still": True, "names": names})
        for o in scene.objects:  # the glTF importer lays its clips in tracks above one another
            data = o.animation_data
            if data and data.nla_tracks and data.action is None:
                for i, track in enumerate(data.nla_tracks):
                    track.mute = i > 0
        first = min(a.frame_range[0] for a in actions)
        last = max(a.frame_range[1] for a in actions)
        scene.frame_set(math.floor(first))
        carriers = {o: leader(o) for o in objects}
        table, seconds = ways(sorted({c for row in carriers.values() for c in row}, key=lambda c: (c[0].name, c[1] or "")), first, last)
        key_of = {c: moved(w) for c, w in table.items()}
        groups = {None: []}
        if any(c[1] for c in key_of):
            notes.append("the skin of the file bends with its bones; a prop of the game moves in stiff pieces, so every face follows one bone")
    scene.frame_set(scene.frame_current)
    deps = bpy.context.evaluated_depsgraph_get()
    chief = {}
    for o in objects:
        me, row = baked(o, deps), carriers[o]
        if len(row) != len(me.polygons):  # a modifier made new faces: the whole object follows its first carrier
            row = [row[0]] * len(me.polygons)
        keys = [key_of[c] for c in row]
        for key in dict.fromkeys(keys):
            groups.setdefault(key, []).append((plain(o.name), me if len(set(keys)) == 1 else cut(me, [k == key for k in keys])))
            chief.setdefault(key, next(c for c in row if key_of[c] == key))
    every = np.concatenate([np.array([v.co[:] for v in me.vertices]) for rows in groups.values() for _, me in rows])
    lo, hi = every.min(0), every.max(0)
    size = args["height"] / max(float(hi[2] - lo[2]), 1e-6) if args.get("height") else args.get("scale") or 1.0
    middle = {"base": [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]], "centre": (lo + hi) / 2, "keep": [0, 0, 0]}[args.get("origin") or "base"]
    change = (Matrix.Rotation(math.radians(args.get("turn") or 0), 4, "Z") @ Matrix.Scale(size, 4)
              @ Matrix.Translation(-Vector([float(v) for v in middle])))
    pieces = []
    for key, rows in groups.items():
        if not rows:
            continue
        n, way, spot = len(pieces), None, None
        box = save(rows, OUT / f"piece{n}.glb", change)
        if key is not None:
            carrier = chief[key]
            spot = change @ (table[carrier][0] if carrier in table else carrier[0].matrix_world).to_translation()
            if carrier in table:
                way, start = [], (change @ table[carrier][0]).to_quaternion().inverted()
                thick = table[carrier][0].to_scale()
                for m in table[carrier]:
                    p, q, s = (change @ m).decompose()
                    q = q @ start
                    way.append([[round(v, 6) for v in p], [round(v, 7) for v in (q.x, q.y, q.z, q.w)],
                                [round(a / (b * size) if b else 1.0, 5) for a, b in zip(s, thick)]])
        pieces.append({"name": rows[0][0], "objects": [r[0] for r in rows][:20], "file": f"piece{n}.glb", "box": box, "moves": key is not None,
                       "pivot": [round(v, 6) for v in spot] if spot else [0, 0, 0], "way": way})
    done({"seconds": round(seconds, 5), "pieces": pieces, "names": names, "notes": notes})


main()
