"""Inside Blender: builds a stick human with the bone names of a common program, moves it and exports it.

args: style (mixamo, unreal, bvh), out, travel (metres to the front over the clip). It returns where the joints really are in
a few frames, taken from Blender itself, so that a test can compare the converted clip with something the converter never saw.
"""
import math

import bpy
from mathutils import Euler, Matrix, Vector

from forge_bl import args, done

style = args["style"]
S = 1.25  # somebody much taller than the ped
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = 24  # not the 30 the game uses

# Joints of the left half in metres, front towards -Y. T-pose; for "unreal" the arms hang 45 degrees down.
DROP = math.radians(45 if style == "unreal" else 0)


def arm(length: float) -> tuple:
    return 0.2 + length * math.cos(DROP), 0.0, 1.45 - length * math.sin(DROP)


def finger(length: float, across: float) -> tuple:
    x, _, z = arm(length)
    return x, across, z


CENTRE = [("hips", None, (0, 0, 1.0)), ("spine1", "hips", (0, 0, 1.1)), ("spine2", "spine1", (0, 0, 1.22)), ("spine3", "spine2", (0, 0, 1.34)),
          ("neck", "spine3", (0, 0, 1.5)), ("head", "neck", (0, -0.02, 1.6))]
SIDE = [("clavicle", "spine3", (0.05, 0, 1.45)), ("upperarm", "clavicle", arm(0)), ("forearm", "upperarm", arm(0.28)), ("hand", "forearm", arm(0.54)),
        ("thigh", "hips", (0.1, 0, 0.95)), ("calf", "thigh", (0.1, -0.01, 0.52)), ("foot", "calf", (0.1, 0.0, 0.09)), ("toe", "foot", (0.1, -0.14, 0.02))]
FINGERS = {"index": -0.03, "middle": -0.01, "ring": 0.01, "pinky": 0.03}
for f, y in FINGERS.items():
    SIDE += [(f"{f}1", "hand", finger(0.63, y)), (f"{f}2", f"{f}1", finger(0.67, y)), (f"{f}3", f"{f}2", finger(0.70, y))]
TIPS = {"head": (0, -0.02, 1.8), "hand": arm(0.7), "toe": (0.1, -0.2, 0.02), **{f"{f}3": finger(0.72, y) for f, y in FINGERS.items()}}

MIXAMO = {"hips": "Hips", "spine1": "Spine", "spine2": "Spine1", "spine3": "Spine2", "neck": "Neck", "head": "Head", "clavicle": "Shoulder", "upperarm": "Arm",
          "forearm": "ForeArm", "hand": "Hand", "thigh": "UpLeg", "calf": "Leg", "foot": "Foot", "toe": "ToeBase"}
UNREAL = {"hips": "pelvis", "spine1": "spine_01", "spine2": "spine_02", "spine3": "spine_03", "neck": "neck_01", "toe": "ball"}
CMU = {"hips": "Hips", "spine1": "LowerBack", "spine2": "Spine", "spine3": "Spine1", "neck": "Neck", "head": "Head", "clavicle": "Shoulder", "upperarm": "Arm",
       "forearm": "ForeArm", "hand": "Hand", "thigh": "UpLeg", "calf": "Leg", "foot": "Foot", "toe": "ToeBase"}


def named(part: str, side: str) -> str:
    base, digit = (part[:-1], part[-1]) if part[:-1] in FINGERS else (part, "")
    if style == "unreal":
        name = f"{base}_0{digit}" if digit else UNREAL.get(part, "lowerarm" if part == "forearm" else part)
        return f"{name}_{side.lower()}" if side else name
    long = {"L": "Left", "R": "Right", "": ""}[side]
    if digit:
        return f"{'mixamorig:' if style == 'mixamo' else ''}{long}Hand{base.title()}{digit}"
    return f"mixamorig:{long}{MIXAMO[part]}" if style == "mixamo" else long + CMU[part]


joints = [(p, "", q, Vector(at)) for p, q, at in CENTRE]
for side, flip in (("L", 1), ("R", -1)):
    joints += [(p, side, q, Vector((at[0] * flip, at[1], at[2]))) for p, q, at in SIDE if style != "bvh" or p[:-1] not in FINGERS]
tail_of = {}
for part, side, parent, at in joints:
    key = (parent, side if (parent, side) in {(p, s) for p, s, *_ in joints} else "")
    if parent and (key not in tail_of or part in ("spine1", "neck", "middle1")):
        tail_of[key] = at

rig = bpy.data.objects.new("Armature", bpy.data.armatures.new("Armature"))
scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
made = {}
for n, (part, side, parent, at) in enumerate(joints):
    bone = rig.data.edit_bones.new(named(part, side))
    tip = tail_of.get((part, side)) or Vector(TIPS[part]) * 1
    if (part, side) not in tail_of and side == "R":
        tip.x = -tip.x
    bone.head, bone.tail = at * S, tip * S
    bone.roll = (n * 0.7) % 3  # rigs never agree on roll, so neither do these
    if parent:
        bone.parent = made.get((parent, side)) or made[(parent, "")]
    made[(part, side)] = bone
names = {key: b.name for key, b in made.items()}
bpy.ops.object.mode_set(mode="POSE")

# Rotations in world space, in degrees around X, Y, Z, on top of what the parent does; at the middle of the clip.
POSE = {("hips", ""): (0, 0, 25), ("spine2", ""): (18, 0, 0), ("spine3", ""): (0, 0, 20), ("neck", ""): (0, 0, -15), ("head", ""): (-12, 0, 10),
        ("clavicle", "L"): (0, -8, 0), ("upperarm", "L"): (0, -60, 30), ("forearm", "L"): (0, 0, -70), ("hand", "L"): (30, 0, 0),
        ("upperarm", "R"): (20, -50, 0), ("forearm", "R"): (0, 0, 95), ("hand", "R"): (0, 25, 0),
        ("thigh", "L"): (-55, 0, 10), ("calf", "L"): (70, 0, 0), ("foot", "L"): (-15, 0, 0), ("thigh", "R"): (12, 0, -5), ("calf", "R"): (10, 0, 0),
        ("index1", "R"): (0, 40, 0), ("index2", "R"): (0, 35, 0), ("middle1", "L"): (0, 50, 0)}
LENGTH = 48
for frame in range(1, LENGTH + 2):
    part_of_way = math.sin(math.pi * (frame - 1) / LENGTH) ** 2
    for key, angles in POSE.items():
        if key not in names:
            continue
        bone = rig.pose.bones[names[key]]
        bone.rotation_mode = "QUATERNION"
        rest = bone.bone.matrix_local.to_3x3()
        spin = Euler([math.radians(a) for a in angles]).to_matrix()
        full = (rest.inverted() @ spin @ rest).to_quaternion()
        bone.rotation_quaternion = bone.rotation_quaternion.identity() or Matrix.Identity(3).to_quaternion().slerp(full, part_of_way)
        bone.keyframe_insert("rotation_quaternion", frame=frame)
    hips = rig.pose.bones[names[("hips", "")]]
    way = Vector((0, -args.get("travel", 0) * (frame - 1) / LENGTH, 0.05 * part_of_way)) * S
    hips.location = hips.bone.matrix_local.to_3x3().inverted() @ way
    hips.keyframe_insert("location", frame=frame)
scene.frame_start, scene.frame_end = 1, LENGTH + 1
bpy.ops.object.mode_set(mode="OBJECT")

truth = {}
for frame in (1, 13, 25, 37, 49):
    scene.frame_set(frame)
    live = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    truth[(frame - 1) / 24] = {f"{side}.{part}" if side else part: [round(v, 5) for v in live.matrix_world @ live.pose.bones[name].head] for (part, side), name in names.items()}

out = args["out"]
bpy.ops.object.select_all(action="SELECT")
if style == "mixamo":
    bpy.ops.export_scene.fbx(filepath=out, use_selection=True, bake_anim=True, add_leaf_bones=True, object_types={"ARMATURE"})
elif style == "unreal":
    bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", export_animations=True)
else:
    bpy.ops.export_anim.bvh(filepath=out, frame_start=1, frame_end=LENGTH + 1, global_scale=100.0)
done({"truth": [{"second": s, "joints": j} for s, j in truth.items()]})
