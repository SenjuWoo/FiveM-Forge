"""A finished vehicle in Blender, from CodeWalker XML that was read back out of its .yft files. For vehicle_view.py and vehicle_show.py.

args: folder (holds <name>.yft.xml, maybe <name>_hi.yft.xml, and folders of the same names with the textures), name
"""

import math
import re
from pathlib import Path

import bpy
from forge_bl import args
from mathutils import Matrix


def load():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    folder = Path(args["folder"])
    bpy.ops.sollumz.import_assets(
        directory=str(folder) + "/",
        files=[{"name": f"{args['name']}.yft.xml"}],
        use_custom_settings=True,
        split_by_group=True,
        frag_import_vehicle_windows=False,
    )
    root = next((o for o in bpy.data.objects if o.sollum_type == "sollumz_fragment"), None)
    if root is None:
        raise ValueError("Sollumz could not import the fragment")
    return root


def drawn(root):
    """The objects of the vehicle that are seen, without collision."""
    return [o for o in root.children_recursive if o.sollum_type == "sollumz_drawable_model"]


def wheels(root):
    """The game shows the front left wheel at every corner, mirrored on the right."""
    models = {o: o.matrix_world.copy() for o in drawn(root) if o.sollumz_is_physics_child_mesh}
    at = {b.name.lower(): root.matrix_world @ b.head_local for b in root.data.bones if re.fullmatch(r"wheel_[lr][fmr]\d?", b.name.lower())}
    have = {}
    for o, m in models.items():
        bone = min(at, key=lambda n: (at[n] - m.translation).length, default=None)
        if bone:
            have[bone] = o
    main = have.get("wheel_lf")
    out = []
    for n, p in at.items():
        src = have.get(n) or have.get("wheel_lr" if n[-1] != "f" else "") or main
        if n in have or not src:
            continue
        c = src.copy()
        c.constraints.clear()
        bpy.context.scene.collection.objects.link(c)
        c.parent = None
        c.matrix_world = Matrix.Translation(p) @ (Matrix.Rotation(math.pi, 4, "Z") if n[6] == "r" else Matrix())
        out.append(c)
    return out


def level(objects, lod):
    """Show this level everywhere; a part without it is not drawn that far away."""
    shown = []
    for o in objects:
        me = getattr(o.sz_lods, lod).mesh
        o.hide_render = me is None
        if me is not None:
            o.data = me
            shown.append(o)
    return shown
