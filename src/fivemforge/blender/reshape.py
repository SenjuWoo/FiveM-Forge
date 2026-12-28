"""Runs somebody's script on game files opened with Sollumz, and exports every file again. For assets/reshape.py.

args: folder, files (XML names in it), script, out, places {XML name: (position, quaternion x y z w, scale xy, scale z)}
A model that the interior places once stands there while the script runs: every coordinate is one of the interior.
The script finds these names ready:
  bpy, Vector         as in Blender
  files               {"abc_bar.ydr": <top object>, "abc_bar.ybn": ...} under the names of the files
  meshes(top)         the mesh objects below it
  cut(lo, hi, only=None, lining=True)
                      an opening: takes away every surface inside the box, in all files or in those named in `only`, and closes the
                      thickness of the wall around it. A solid primitive (Bound Poly Box, Capsule, ...) whose whole box lies inside
                      is removed; one crossing the opening is named in the answer and stays for the script to remove or reshape
  box(top, lo, hi, like=0, room=None)
                      a solid box in the look of a material of that file: `like` is part of a material's or texture's name, or an
                      index. In a collision `room` gives it the number of a room, which the floor of every room needs. On a file
                      of solid primitives the box becomes a new Bound Poly Box beside them, never stretched into one of theirs
  say(text)           a line for the answer
"""
from pathlib import Path

import bmesh
import bpy
from forge_bl import args, done
from mathutils import Matrix, Quaternion, Vector

SAID = []
FILES = {}
EPS = 1e-4
LEVELS = ("very_high", "high", "medium", "low", "very_low")
SOLIDS = ("poly_box", "poly_cylinder", "poly_capsule", "poly_sphere", "bound_box", "bound_cylinder", "bound_capsule", "bound_sphere", "bound_disc")


def say(text):
    SAID.append(str(text)[:300])


def load(name):
    before = set(bpy.data.objects)
    bpy.ops.sollumz.import_assets(directory=args["folder"], files=[{"name": name}], use_custom_settings=True, textures_mode="IMPORT_DIR")
    tops = [o for o in bpy.data.objects if o not in before and o.parent is None]
    if len(tops) != 1:
        raise RuntimeError(f"Sollumz opened {len(tops)} objects from {name}")
    return tops[0]


def meshes(top):
    return [o for o in (top, *top.children_recursive) if o.type == "MESH"]


def data_of(o):
    """Every mesh an object keeps: Sollumz stores the distance models of one object beside it."""
    out = [o.data]
    for name in LEVELS:
        me = getattr(getattr(getattr(o, "sz_lods", None), name, None), "mesh", None)
        if me and me not in out:
            out.append(me)
    return out


def _touches(f, world, lo, hi):
    pts = [world @ v.co for v in f.verts]
    return all(min(p[k] for p in pts) < hi[k] - EPS and max(p[k] for p in pts) > lo[k] + EPS for k in range(3)) or (
        all(min(p[k] for p in pts) <= hi[k] and max(p[k] for p in pts) >= lo[k] for k in range(3)))


def _cut(bm, world, lo, hi):
    """Split the faces along the sides of the box and drop what lies inside: (number, edges around the hole, material)."""
    back, turn = world.inverted(), world.to_3x3().transposed()
    for axis in range(3):
        for value in (lo[axis], hi[axis]):
            near = [f for f in bm.faces if _touches(f, world, lo, hi)]
            if not near:
                return 0, [], 0
            point, normal = Vector((0, 0, 0)), Vector((0, 0, 0))
            point[axis], normal[axis] = value, 1
            geom = [*near, *{e for f in near for e in f.edges}, *{v for f in near for v in f.verts}]
            bmesh.ops.bisect_plane(bm, geom=geom, dist=EPS, plane_co=back @ point, plane_no=(turn @ normal).normalized())
    gone = {f for f in bm.faces if all(lo[k] - EPS <= (world @ f.calc_center_median())[k] <= hi[k] + EPS for k in range(3))}
    if not gone:
        return 0, [], 0
    used = [f.material_index for f in gone]
    rim = {e for f in gone for e in f.edges if any(g not in gone for g in e.link_faces)}
    lines = [(world @ e.verts[0].co, world @ e.verts[1].co) for e in rim]
    bmesh.ops.delete(bm, geom=list(gone), context="FACES")
    return len(gone), lines, max(set(used), key=used.count)


def _paint(bm, f, spots, axes, uv):
    """Colours of a new face: white, and one metre of texture for a metre of wall."""
    for loop, p in zip(f.loops, spots):
        if uv:
            loop[uv].uv = (p[axes[0]], p[axes[1]])
        for kind in (bm.loops.layers.color, bm.loops.layers.float_color):
            for layer in kind.values():
                loop[layer] = (1, 1, 1, 1)


def _line(bm, back, lo, hi, lines, material):
    """For each side of the box one face between the skins of the wall, which may lie in different files."""
    uv = bm.loops.layers.uv.active
    for axis in range(3):
        u, v = (k for k in range(3) if k != axis)
        for value, inward in ((lo[axis], 1), (hi[axis], -1)):
            pts = [p for line in lines if all(abs(p[axis] - value) < 5e-3 for p in line) for p in line]
            if not pts:
                continue
            a, b = ([f(p[k] for p in pts) for k in (u, v)] for f in (min, max))
            if any(q - p < 5e-3 for p, q in zip(a, b)):
                continue  # one skin only: a wall without thickness has nothing to line
            spots = []
            for s, t in ((a[0], a[1]), (b[0], a[1]), (b[0], b[1]), (a[0], b[1])):
                p = Vector((0, 0, 0))
                p[axis], p[u], p[v] = value, s, t
                spots.append(p)
            if (spots[1] - spots[0]).cross(spots[2] - spots[0])[axis] * inward < 0:
                spots.reverse()
            f = bm.faces.new([bm.verts.new(back @ p) for p in spots])
            f.material_index = material
            f.normal_update()
            _paint(bm, f, spots, (u, v), uv)


def cut(lo, hi, only=None, lining=True):
    lo, hi = [min(a, b) for a, b in zip(lo, hi)], [max(a, b) for a, b in zip(lo, hi)]
    bpy.context.view_layer.update()
    total, dropped, rims, widest = 0, 0, {True: [], False: []}, {}
    for name, top in FILES.items():
        if only and name not in only:
            continue
        removed, solid = 0, "bound" in top.sollum_type
        for o in list(meshes(top)):
            if any(o.sollum_type.endswith(s) for s in SOLIDS):
                pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
                if all(min(p[k] for p in pts) < hi[k] - EPS and max(p[k] for p in pts) > lo[k] + EPS for k in range(3)):
                    kind = o.sollum_type.rsplit("_", 1)[-1]
                    if all(lo[k] - EPS <= min(p[k] for p in pts) and max(p[k] for p in pts) <= hi[k] + EPS for k in range(3)):
                        label = f"{name}: {o.name} (solid {kind})"
                        bpy.data.objects.remove(o, do_unlink=True)
                        dropped += 1
                        say(f"{label} lay inside the opening and was removed")
                    else:
                        say(f"{name}: {o.name} is a solid {kind} in the way and was not cut: remove or reshape it in the script")
                continue
            for me in data_of(o):
                bm = bmesh.new()
                bm.from_mesh(me)
                n, lines, material = _cut(bm, o.matrix_world.copy(), lo, hi)
                if n:
                    bm.to_mesh(me)
                    me.update()
                    removed += n
                    if me == o.data:
                        rims[solid] += lines
                    if n > widest.get(solid, (0,))[0]:
                        widest[solid] = n, o, me, material
                bm.free()
        for o in list(meshes(top)):
            if o.type == "MESH" and not o.data.polygons:
                bpy.data.objects.remove(o, do_unlink=True)  # everything in it was cut away
        for o in list(top.children_recursive):
            if o.type == "EMPTY" and not o.children:
                bpy.data.objects.remove(o, do_unlink=True)  # a BVH volume left with nothing in it
        if removed:
            say(f"{name}: {removed} faces cut away")
        total += removed
    for solid, (_, o, me, material) in widest.items() if lining else ():
        bm = bmesh.new()
        bm.from_mesh(me)
        _line(bm, o.matrix_world.inverted(), lo, hi, rims[solid], material)
        bm.to_mesh(me)
        me.update()
        bm.free()
    if not total and not dropped:
        raise ValueError(f"nothing lies inside the box {lo} to {hi}: coordinates are those of the interior, see `fivemforge map info`")
    return total + dropped


def _named(material):
    names = [n.image.name for n in (material.node_tree.nodes if material.node_tree else []) if n.type == "TEX_IMAGE" and n.image]
    return " ".join([material.name, *names]).lower()


def box(top, lo, hi, like=0, room=None):
    """Six faces as a mesh, joined to the first mesh of the file that uses the material. A solid primitive stays as it is: the
    box becomes a new Bound Poly Box beside it. `room` is the number a collision carries for its room."""
    pool = {m.name: m for o in meshes(top) for m in o.data.materials if m}
    if isinstance(like, int):
        mat = list(pool.values())[like]
    else:
        mat = next((m for m in pool.values() if str(like).lower() in _named(m)), None)
        if not mat:
            raise ValueError(f"no material like {like!r}; there are: " + "; ".join(_named(m) for m in pool.values())[:400])
    o = next(o for o in meshes(top) if mat.name in [m.name for m in o.data.materials if m])
    primitive = any(o.sollum_type.endswith(s) for s in SOLIDS)
    if room is not None:
        if "bound" not in o.sollum_type:
            raise ValueError("`room` is for collisions (.ybn)")
        name = f"{mat.name}.room{room}"
        copy = bpy.data.materials.get(name) or mat.copy()
        copy.name = name
        copy.collision_properties.room_id = room
        if not primitive:
            for me in data_of(o):
                if name not in [m.name for m in me.materials if m]:
                    me.materials.append(copy)
        mat = copy
    bpy.context.view_layer.update()
    back = o.matrix_world.inverted()
    x, y, z = zip(lo, hi)
    c = [Vector((a, b, d)) for a in x for b in y for d in z]
    sides = ((0, (0, 1, 3, 2)), (0, (4, 6, 7, 5)), (1, (0, 4, 5, 1)), (1, (2, 3, 7, 6)), (2, (0, 2, 6, 4)), (2, (1, 5, 7, 3)))

    def add_box(me, index):
        bm = bmesh.new()
        bm.from_mesh(me)
        uv = bm.loops.layers.uv.active
        for n, ids in sides:
            f = bm.faces.new([bm.verts.new(back @ c[i]) for i in ids])
            f.material_index = index
            f.normal_update()
            _paint(bm, f, [c[i] for i in ids], [k for k in range(3) if k != n], uv)
        bm.to_mesh(me)
        bm.free()
        me.update()

    if primitive:
        # Appending faces to a Bound Poly Box stretches that one box over the old and the new place; a new object keeps both.
        me = bpy.data.meshes.new("Bound Poly Box")
        add_box(me, 0)
        me.materials.append(mat)
        new = o.copy()
        new.data = me
        new.sollum_type = "sollumz_bound_poly_box"
        for coll in o.users_collection:
            coll.objects.link(new)
        return
    for me in data_of(o):
        slots = [m.name if m else "" for m in me.materials]
        if mat.name in slots:
            add_box(me, slots.index(mat.name))


def main():
    out = Path(args["out"])
    out.mkdir(parents=True, exist_ok=True)
    home = {}
    for name in args["files"]:
        FILES[name.removesuffix(".xml")] = top = load(name)
        if name in args["places"]:
            at, (x, y, z, w), flat, high = args["places"][name]
            home[top] = top.matrix_world.copy()
            top.matrix_world = Matrix.LocRotScale(Vector(at), Quaternion((w, x, y, z)), Vector((flat, flat, high))) @ home[top]
    bpy.context.view_layer.update()
    names = {"bpy": bpy, "Vector": Vector, "files": FILES, "meshes": meshes, "cut": cut, "box": box, "say": say}
    exec(compile(Path(args["script"]).read_text(encoding="utf-8-sig"), args["script"], "exec"), {"__name__": "__reshape__", **names})  # noqa: S102
    for top, matrix in home.items():
        top.matrix_world = matrix
    bpy.context.view_layer.update()
    bpy.ops.object.select_all(action="DESELECT")
    for top in FILES.values():
        for o in (top, *top.children_recursive):
            o.hide_set(False)
            o.select_set(True)
    bpy.context.view_layer.objects.active = next(iter(FILES.values()))
    bpy.ops.sollumz.export_assets(directory=str(out), direct_export=True, use_custom_settings=True, target_formats={"CWXML"},
                                  target_versions={"GEN8"}, limit_to_selected=True)
    done({"said": SAID, "files": sorted(p.name for p in out.glob("*.xml"))})


main()
