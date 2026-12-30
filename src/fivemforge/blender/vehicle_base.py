"""What the vehicle scripts share: the job, the names of a car's bones, small helpers around Blender.

`decided` and `notes` are filled along the way and become part of the answer.
"""

import re
from pathlib import Path

import bpy
import numpy as np
from forge_bl import args
from mathutils.bvhtree import BVHTree

NAME, OUT = args.get("name", "car"), Path(args.get("out") or ".")
KIND = args.get("kind", "car")  # car, bike, trailer or boat
SK = dict((args.get("skeletons") or {}).get(KIND) or {"bones": {}})  # where the game's vehicles of this kind have their bones, vehicles/measure.py
BONES = SK["bones"] = dict(SK["bones"])
GROUND_GAP = 0.15  # the body collision stays this far above the road
LODS = ("very_high", "high", "medium", "low", "very_low")
LIGHTS = {
    "headlight_l": 1,
    "headlight_r": 2,
    "taillight_l": 3,
    "taillight_r": 4,
    "indicator_lf": 5,
    "indicator_rf": 6,
    "indicator_lr": 7,
    "indicator_rr": 8,
    "brakelight_l": 9,
    "brakelight_r": 10,
    "brakelight_m": 11,
    "reversinglight_l": 12,
    "reversinglight_r": 13,
    "extralight_1": 14,
    "extralight_2": 15,
    "extralight_3": 16,
    "extralight_4": 17,
}
DOORS = ("door_dside_f", "door_pside_f", "door_dside_r", "door_pside_r")
OPTIONAL = re.compile(r"extra_(\d|ten|1[12])|siren\d+|siren_glass\d+")  # parts only some cars have; they get a bone where the mesh is
EXACT = re.compile(
    r"misc_[a-z]|hub_[lr][fmr]\d?|suspension_[lr][fmr]\d?|transmission_[fmr]|engineblock|supercharger_\d|tail|legs"
)  # drawn on a bone of their own
SOLID = re.compile(r"mod_col_\d+")  # collision for tuning parts, never drawn
WINDOWS = {"window_lf": "door_dside_f", "window_rf": "door_pside_f", "window_lr": "door_dside_r", "window_rr": "door_pside_r"}
MASS = {
    "chassis": 1800,
    "chassis_lowlod": 1800,
    "chassis_dummy": 2900,
    "bonnet": 21,
    "boot": 12,
    "bumper_f": 30,
    "bumper_r": 24,
    "wing": 12,
    "window": 1,
    "windscreen": 1,
    "wheel": 29,
    "extra": 5,
    "door": 30,
}
MASS |= {  # the game weighs a vehicle by its handling; these only share it out
    "car": {},
    "bike": {"chassis": 157, "chassis_dummy": 450, "wheel": 22},
    "trailer": {"chassis": 12000, "chassis_lowlod": 12000, "chassis_dummy": 35000, "wheel": 98, "door": 100, "bumper_r": 109, "legs": 130},
    "boat": {"chassis": 600, "chassis_dummy": 21000},
}[KIND]
notes, decided = [], {}


def use_skeleton(name):
    """Take another table when the model turned out to be of a special kind: a car with three axles sits like the game's trucks."""
    new = args["skeletons"][name]
    BONES.clear()
    BONES.update(new["bones"])
    SK.update({**new, "bones": BONES})


def words(name):
    s = re.sub(r"\.\d+$", "", name)
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)
    return re.sub(r"[^a-z]+", " ", s.lower()).strip()


def match(table, text):
    return next((k for k, r in table if r.search(text)), None)


def link(name, data):
    o = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(o)
    return o


def select(*objects):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objects:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]


def index(collection, name):
    return next(i.index for i in collection if i.name == name)


def connected(v):
    """Number of the connected piece per triangle."""
    label = np.arange(v.max() + 1)
    while True:
        new = label.copy()
        np.minimum.at(new, v.ravel(), np.repeat(label[v].min(1), 3))
        new = new[new]
        if (new == label).all():
            return np.unique(label[v[:, 0]], return_inverse=True)[1]
        label = new


def save(name, data):
    h, w = data.shape[:2]
    img = bpy.data.images.new("out_" + name, w, h, alpha=True, is_data=True)
    img.pixels.foreach_set(np.ascontiguousarray(np.clip(data, 0, 1), np.float32).ravel())
    img.filepath_raw, img.file_format = str(OUT / f"{name}.png"), "PNG"
    img.save()
    bpy.data.images.remove(img)


def tree(p):
    return BVHTree.FromPolygons(p.reshape(-1, 3).tolist(), np.arange(len(p) * 3).reshape(-1, 3).tolist())


def joined(meshes):
    objects = [link(m.name, m) for m in meshes]
    select(*objects)
    if len(objects) > 1:
        bpy.ops.object.join()
    me = objects[0].data
    bpy.data.objects.remove(objects[0])
    return me
