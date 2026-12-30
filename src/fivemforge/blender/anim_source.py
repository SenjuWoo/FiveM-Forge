"""Inside Blender: opens fbx, bvh, glb, gltf or blend and writes down where every bone is, 30 times a second.

args: file, armature (name or None), clips (names or None), out (json path). Result: armatures, clips written, notes.
Everything is in world space, so scale and axis settings of the file are already applied.
"""
import json
import math
from pathlib import Path

import bpy
from forge_bl import args, done

FPS = 30
path = Path(args["file"])
kind = path.suffix.lower()

if kind != ".blend":
    bpy.ops.wm.read_factory_settings(use_empty=True)
if kind == ".fbx":
    bpy.ops.import_scene.fbx(filepath=str(path), automatic_bone_orientation=False)
elif kind == ".bvh":
    bpy.ops.import_anim.bvh(filepath=str(path), update_scene_fps=True, update_scene_duration=True)
elif kind in (".glb", ".gltf"):
    bpy.ops.import_scene.gltf(filepath=str(path))
elif kind == ".blend":
    bpy.ops.wm.open_mainfile(filepath=str(path))
else:
    raise ValueError(f"no importer for {kind}")

scene = bpy.context.scene
fps = scene.render.fps / scene.render.fps_base
rigs = [o for o in scene.objects if o.type == "ARMATURE"]
if args["armature"]:
    rigs = [o for o in rigs if o.name == args["armature"]]
if not rigs and args["armature"]:
    raise ValueError(f"no armature {args['armature']} in {path.name}; there are: {', '.join(o.name for o in scene.objects if o.type == 'ARMATURE') or 'none'}")


def read():
    rig = max(rigs, key=lambda o: len(o.data.bones))

    def used_bones(action):
        out = set()
        for layer in getattr(action, "layers", []):
            for strip in layer.strips:
                for bag in getattr(strip, "channelbags", []):
                    for curve in bag.fcurves:
                        out.add(curve.data_path.split('"')[1] if '"' in curve.data_path else "")
        if not out and hasattr(action, "fcurves"):
            out = {c.data_path.split('"')[1] if '"' in c.data_path else "" for c in action.fcurves}
        return out

    names = {b.name for b in rig.data.bones}
    actions = [a for a in bpy.data.actions if used_bones(a) & names]
    wanted = args["clips"]
    if wanted:
        missing = [w for w in wanted if w not in [a.name for a in actions]]
        if missing:
            raise ValueError(f"no action {', '.join(missing)}; there are: {', '.join(a.name for a in actions) or 'none'}")
        actions = [a for a in actions if a.name in wanted]
    if not actions:
        raise ValueError(f"{path.name} has a skeleton but no animation on it")

    def transform(matrix):
        place, turn, _ = matrix.decompose()
        return [*(round(v, 6) for v in place), round(turn.x, 7), round(turn.y, 7), round(turn.z, 7), round(turn.w, 7)]

    bones = list(rig.data.bones)
    clips = []
    rig.data.pose_position = "POSE"
    if not rig.animation_data:
        rig.animation_data_create()
    for track in rig.animation_data.nla_tracks:
        track.mute = True
    for action in actions:
        for b in rig.pose.bones:
            b.matrix_basis.identity()
        rig.animation_data.action = action
        if hasattr(rig.animation_data, "action_suitable_slots") and not rig.animation_data.action_slot and rig.animation_data.action_suitable_slots:
            rig.animation_data.action_slot = rig.animation_data.action_suitable_slots[0]
        first, last = action.frame_range
        count = max(2, round((last - first) / fps * FPS) + 1)
        frames = []
        for i in range(count):
            at = first + (last - first) * i / (count - 1)
            scene.frame_set(math.floor(at), subframe=at - math.floor(at))
            graph = bpy.context.evaluated_depsgraph_get()
            live = rig.evaluated_get(graph)
            world = live.matrix_world
            frames.append([transform(world @ live.pose.bones[b.name].matrix) for b in bones])
        clips.append({"name": action.name, "seconds": (last - first) / fps, "frames": frames})

    rig.animation_data.action = None
    rest = rig.matrix_world.copy()
    result = {
        "armature": rig.name,
        "bones": [{"name": b.name, "parent": bones.index(b.parent) if b.parent else -1, "deform": b.use_deform,
                   "rest": transform(rest @ b.matrix_local), "tail": [round(v, 6) for v in rest @ b.tail_local]} for b in bones],
        "clips": clips,
    }
    Path(args["out"]).write_text(json.dumps(result), encoding="utf-8")
    done({"armature": rig.name, "armatures": [o.name for o in scene.objects if o.type == "ARMATURE"], "bones": len(bones),
          "clips": [{"name": c["name"], "seconds": round(c["seconds"], 3), "frames": len(c["frames"])} for c in clips]})


if rigs:
    read()
else:
    done({"no_armature": True, "moving": sorted(o.name for o in scene.objects if o.animation_data and (o.animation_data.action or o.animation_data.nla_tracks))})
