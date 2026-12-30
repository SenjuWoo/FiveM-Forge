"""A finished vehicle opened with Sollumz, and the ways to change it that keep all of its levels in step.

car = Car(folder, "sultan")        # folder holds sultan.yft.xml, maybe sultan_hi.yft.xml, and folders of these names with the textures
car.part("boot"), car.box("boot")  # the meshes that hang on a bone, and the space they fill
car.shift({"wheel_lf": (0, 0, 0.05)}), car.remove(["boot"]), car.add_bone(...), car.hang(bone, meshes), car.export(out)
"""

import re
from collections import Counter

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from vehicle_base import LODS, link, select, tree

PANELS = re.compile(r"door_|bonnet$|boot$|window_|windscreen|bumper_|wing_|chassis|bodyshell")  # without them the far shape would have a hole
HUMAN = re.compile(r"seat_|steering|handlebars|hbgrip")


def weigh(me, index, only=None):
    """Hang a whole mesh, or these vertices of it, on one bone."""
    bm = bmesh.new()
    bm.from_mesh(me)
    layer = bm.verts.layers.deform.verify()
    bm.verts.ensure_lookup_table()
    for v in bm.verts if only is None else (bm.verts[i] for i in only):
        v[layer].clear()
        v[layer][index] = 1.0
    bm.to_mesh(me)
    bm.free()


class Car:
    def __init__(self, folder, name):
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        bpy.ops.sollumz.import_assets(
            directory=str(folder) + "/",
            files=[{"name": f"{name}.yft.xml"}],
            use_custom_settings=True,
            split_by_group=True,
            frag_import_vehicle_windows=True,
        )
        self.root = next((o for o in bpy.data.objects if o.sollum_type == "sollumz_fragment"), None)
        if self.root is None:
            raise ValueError(f"Sollumz could not open {name}.yft")
        self.near = "very_high" if any(o.sz_lods.very_high.mesh for o in self.models()) else "high"
        bpy.context.view_layer.update()

    # ---- looking -------------------------------------------------------------------------------------------------------------

    def models(self):
        return [o for o in self.root.children_recursive if o.sollum_type == "sollumz_drawable_model"]

    @property
    def drawable(self):
        return next(o for o in self.root.children if o.sollum_type == "sollumz_drawable")

    @property
    def bounds(self):
        return next((o for o in self.root.children if o.sollum_type == "sollumz_bound_composite"), None)

    def bone(self, name):
        return next((b for b in self.root.data.bones if b.name.lower() == name.lower()), None)

    def need(self, name):
        b = self.bone(name)
        if b is None:
            raise ValueError(f"the model has no {name}. It has " + ", ".join(sorted(x.name for x in self.root.data.bones))[:400])
        return b

    def at(self, name):
        return self.need(name).head_local.copy()

    @staticmethod
    def levels(o):
        return {k: getattr(o.sz_lods, k).mesh for k in LODS if getattr(o.sz_lods, k).mesh}

    @staticmethod
    def holder(o):
        """The bone a wheel or a collision follows."""
        k = next((k for k in o.constraints if k.type in ("COPY_TRANSFORMS", "CHILD_OF", "ARMATURE")), None)
        if k is None:
            return None
        return k.targets[0].subtarget if k.type == "ARMATURE" else k.subtarget

    def group(self, o, me=None):
        """The bone most of this mesh hangs on."""
        me = me or o.data
        if o.sollumz_is_physics_child_mesh:
            return self.holder(o)
        if not o.vertex_groups:
            return None
        n = Counter(v.groups[0].group for v in me.vertices if v.groups)
        return o.vertex_groups[n.most_common(1)[0][0]].name if n else o.vertex_groups[0].name

    def part(self, name):
        """[(object, level, mesh)] of a bone, without the farthest level: that is one mesh for the whole car."""
        low = name.lower()
        return [(o, k, me) for o in self.models() for k, me in self.levels(o).items() if k != "very_low" and (self.group(o, me) or "").lower() == low]

    def solids(self, name=None):
        rows = self.bounds.children if self.bounds else ()
        return [o for o in rows if name is None or (self.holder(o) or "").lower() == name.lower()]

    def place(self, o):
        """Where the mesh of this object stands in the car."""
        return self.root.data.bones[self.holder(o)].matrix_local.copy() if o.sollumz_is_physics_child_mesh else Matrix()

    def triangles(self, only=None, skip=None, lod=None):
        """Corner positions of the closest level, in the space of the car; `only` and `skip` are patterns of bone names."""
        out = []
        for o in self.models():
            me = getattr(o.sz_lods, lod or self.near).mesh
            if not me or not len(me.polygons):
                continue
            name = (self.group(o, me) or "").lower()
            if only and not re.search(only, name) or skip and re.search(skip, name):
                continue
            me.calc_loop_triangles()
            co, i = np.empty(len(me.vertices) * 3, np.float32), np.empty(len(me.loop_triangles) * 3, np.int64)
            me.vertices.foreach_get("co", co)
            me.loop_triangles.foreach_get("vertices", i)
            m = np.array(self.place(o))
            out.append((co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3])[i].reshape(-1, 3, 3))
        return np.concatenate(out) if out else np.empty((0, 3, 3))

    def box(self, only=None, skip=None):
        p = self.triangles(only, skip).reshape(-1, 3)
        return (p.min(0), p.max(0)) if len(p) else None

    # ---- bones ------------------------------------------------------------------------------------------------------------------

    def edit_bones(self, change):
        select(self.root)
        bpy.ops.object.mode_set(mode="EDIT")
        try:
            for b in self.root.data.edit_bones:
                b.use_connect = False
            change(self.root.data.edit_bones)
        finally:
            bpy.ops.object.mode_set(mode="OBJECT")
        bpy.context.view_layer.update()

    def shift(self, moves, carry=True):
        """Move bones by (x, y, z). `carry`: what hangs on them comes along; without it only the hinge moves."""
        names = {b.name.lower(): b.name for b in self.root.data.bones}
        moves = {names[k.lower()]: Vector(v) for k, v in moves.items() if k.lower() in names}
        back = {n: Matrix.Translation(-(self.root.data.bones[n].matrix_local.to_3x3().inverted() @ v)) for n, v in moves.items()}

        def change(bones):
            for n, v in moves.items():
                bones[n].head += v
                bones[n].tail += v

        self.edit_bones(change)
        for o in self.models():
            if o.sollumz_is_physics_child_mesh:
                if self.holder(o) in moves and not carry:
                    self.each(o, back[self.holder(o)])
            elif carry:
                index = {g.index: moves[g.name] for g in o.vertex_groups if g.name in moves}
                for me in self.levels(o).values() if index else ():
                    for v in me.vertices:
                        if v.groups and v.groups[0].group in index:
                            v.co += index[v.groups[0].group]
        for o in self.solids() if not carry else ():
            if self.holder(o) in moves:
                self.reshape_solid(o, back[self.holder(o)])

    def add_bone(self, name, at, parent="chassis"):
        """A new bone, or the old one put somewhere else; what hangs on it stays where it is. -> was it new"""
        at = Vector(at)
        if b := self.bone(name):
            self.shift({b.name: at - b.head_local}, carry=False)
            return False

        def change(bones):
            e = bones.new(name)
            e.head, e.tail = at, at + Vector((0, 0.05, 0))
            e.parent = bones.get(parent) or bones[0]

        self.edit_bones(change)
        for f in ("RotX", "RotY", "RotZ"):
            self.root.data.bones[name].bone_properties.flags.add().name = f
        return True

    # ---- meshes -------------------------------------------------------------------------------------------------------------------

    def each(self, o, m):
        for me in self.levels(o).values():
            me.transform(m)

    def reshape_solid(self, o, m):
        """`m` counts in the space of the bone; a capsule or a wheel shape has a place of its own in it."""
        home = self.root.matrix_world @ self.root.data.bones[self.holder(o)].matrix_local
        for x in (o, *o.children_recursive):
            if x.type == "MESH":
                at, up = home.inverted() @ x.matrix_world if x == o else x.matrix_local.copy(), x
                while up != o:
                    up = up.parent
                    at = up.matrix_local @ at
                x.data.transform(at.inverted() @ m @ at)

    def scale(self, k):
        """Everything grows with the car except people: seats keep their size, and so do steering wheel and hand grips."""
        k = Vector(k)
        big = Matrix.Diagonal((*k, 1))
        wheel = Vector((k.x, *[(k.y * k.z) ** 0.5] * 2))  # a wheel stays round
        turns = {b.name: b.matrix_local.to_3x3() for b in self.root.data.bones}
        old = {b.name: b.head_local.copy() for b in self.root.data.bones}

        def change(bones):
            for b in bones:
                move = Vector(a * f for a, f in zip(b.head, k)) - b.head
                b.head, b.tail = b.head + move, b.tail + move

        self.edit_bones(change)
        moved = {n: self.root.data.bones[n].head_local - at for n, at in old.items()}
        for o in self.models():
            if o.sollumz_is_physics_child_mesh:
                self.each(o, Matrix.Diagonal((*wheel, 1)))
                continue
            keep = {g.index: moved[g.name] for g in o.vertex_groups if HUMAN.match(g.name.lower()) and g.name in moved}
            for lod, me in self.levels(o).items():
                if not keep or lod == "very_low":
                    me.transform(big)
                    continue
                for v in me.vertices:
                    by = keep.get(v.groups[0].group) if v.groups else None
                    v.co = v.co + by if by is not None else big @ v.co
        for o in self.solids():
            n = self.holder(o)
            if n and not HUMAN.match(n.lower()):
                turn = turns[n].inverted() @ Matrix.Diagonal(wheel if n.lower().startswith("wheel_") else k) @ turns[n]
                self.reshape_solid(o, turn.to_4x4())
        bpy.context.view_layer.update()

    def hang(self, bone, meshes, wheel=False):
        """New meshes {level: mesh} on a bone: in the space of the car, a wheel around its own middle."""
        o = link(f"{bone}.new", meshes["high"])
        o.sollum_type, o.parent = "sollumz_drawable_model", self.drawable
        for lod, me in meshes.items():
            getattr(o.sz_lods, lod).mesh = me
            if not wheel:
                weigh(me, 0)
        if wheel:
            o.sollumz_is_physics_child_mesh = True
            self.follow(o, bone)
        else:
            o.vertex_groups.new(name=bone)
            o.modifiers.new("skel", "ARMATURE").object = self.root
        return o

    def follow(self, o, bone):
        k = o.constraints.new("COPY_TRANSFORMS")
        k.target, k.subtarget, k.mix_mode, k.target_space, k.owner_space = self.root, bone, "BEFORE_FULL", "POSE", "LOCAL"

    def solid(self, bone, verts, faces, material, mass):
        """A new convex collision, given in the space of the car."""
        back = self.root.data.bones[bone].matrix_local.inverted()
        me = bpy.data.meshes.new(bone + ".col")
        me.from_pydata([(back @ Vector(v))[:] for v in verts], [], [tuple(map(int, f)) for f in faces])
        o = link(bone + ".col", me)
        o.sollum_type = "sollumz_bound_geometry"
        select(o)
        w = bpy.context.window_manager
        w.sz_collision_material_index = next(i.index for i in w.sz_collision_materials if i.name == material)
        bpy.ops.sollumz.clearandcreatecollisionmaterial()
        o.parent = self.bounds
        self.follow(o, bone)
        o.child_properties.mass = mass
        self.root.data.bones[bone].sollumz_use_physics = True
        return o

    # ---- taking away ------------------------------------------------------------------------------------------------------------------

    def drop_meshes(self, name):
        """The meshes of a part go. The far shape of the whole car may be stored with one of them: it moves to another part."""
        name, count = self.need(name).name, 0
        for o in {o for o, _, _ in self.part(name)}:
            far = o.sz_lods.very_low.mesh
            if far and not o.sollumz_is_physics_child_mesh:
                self.rehang(
                    o, far, next(x for x in self.models() if self.group(x) != name and not x.sollumz_is_physics_child_mesh and x.sz_lods.high.mesh)
                )
            bpy.data.objects.remove(o)
            count += 1
        return count

    def remove(self, names):
        """Take parts away in every level: meshes, collision and the physics of the bone. The bone stays, scripts may ask for it.
        -> names that had no mesh of their own"""
        names = [self.need(n).name for n in names]
        if loose := [n for n in names if not PANELS.match(n.lower())]:
            self.thin_out(loose)
        empty = [n for n in names if not self.drop_meshes(n)]
        for n in names:
            for o in self.solids(n):
                for c in (*o.children_recursive, o):
                    bpy.data.objects.remove(c)
            self.bone(n).sollumz_use_physics = False
        bpy.context.view_layer.update()
        return empty

    def thin_out(self, names):
        """The one mesh for far away loses the faces nearest to these parts."""
        exact = "^(" + "|".join(re.escape(n.lower()) for n in names) + ")$"
        mine, rest = self.triangles(exact, lod="high"), self.triangles(None, exact, lod="high")
        if not len(mine) or not len(rest):
            return
        bvh = tree(np.concatenate([mine, rest]))
        for o in self.models():
            me = o.sz_lods.very_low.mesh
            if not me or o.sollumz_is_physics_child_mesh:
                continue
            bm = bmesh.new()
            bm.from_mesh(me)
            dead = [f for f in bm.faces if (bvh.find_nearest(f.calc_center_median())[2] or 0) < len(mine)]
            if len(dead) < 0.3 * len(bm.faces):
                bmesh.ops.delete(bm, geom=dead, context="FACES")
                bm.to_mesh(me)
            bm.free()

    @staticmethod
    def rehang(o, me, host):
        """Give the far mesh of one object to another; the numbers of its bones change with the list they point into."""
        names = [g.name for g in o.vertex_groups]
        own = {g.name: g.index for g in host.vertex_groups}
        for n in names:
            if n not in own:
                own[n] = host.vertex_groups.new(name=n).index
        bm = bmesh.new()
        bm.from_mesh(me)
        layer = bm.verts.layers.deform.verify()
        for v in bm.verts:
            now = {own[names[i]]: w for i, w in v[layer].items()}
            v[layer].clear()
            for i, w in now.items():
                v[layer][i] = w
        bm.to_mesh(me)
        bm.free()
        if old := host.sz_lods.very_low.mesh:
            a, b = link("far", old), link("far", me)
            select(a, b)
            bpy.ops.object.join()
            me = a.data
            bpy.data.objects.remove(a)
        host.sz_lods.very_low.mesh = me

    # ---- writing -------------------------------------------------------------------------------------------------------------------------

    def export(self, out):
        out.mkdir(parents=True, exist_ok=True)
        bpy.context.view_layer.update()
        for o in (self.root, *self.root.children_recursive):
            o.hide_set(False)
        root = self.root.data.bones[0].name
        for o in self.models():
            for me in self.levels(o).values() if not o.sollumz_is_physics_child_mesh else ():
                if loose := [v.index for v in me.vertices if not v.groups]:  # the game keeps the far shape on the root without saying so
                    group = o.vertex_groups.get(root) or o.vertex_groups.new(name=root)
                    weigh(me, group.index, loose)
        select(self.root)
        bpy.ops.sollumz.export_assets(
            directory=str(out),
            direct_export=True,
            use_custom_settings=True,
            target_formats={"CWXML"},
            target_versions={"GEN8"},
            limit_to_selected=True,
        )
        return sorted(p.name for p in out.glob("*.xml"))
