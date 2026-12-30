"""The empty fragment of a vehicle: armature, drawable and collision, ready for models to be hung on."""

import bmesh
import bpy
from mathutils import Matrix, Vector
from vehicle_base import NAME, index, link, select


class Fragment:
    """bones = {name: (parent, position, (lowest, highest angles) or None, rotation or None)}, solid = bones with a collision of their own."""

    def __init__(self, bones, solid, name=NAME):
        self.bones, self.solid = bones, solid
        arm = bpy.data.armatures.new(name)
        self.root = link(name, arm)
        self.root.sollum_type = "sollumz_fragment"
        select(self.root)
        bpy.ops.object.mode_set(mode="EDIT")
        for n, (p, at, _, turn) in bones.items():
            e = arm.edit_bones.new(n)
            e.head, e.tail = at, (at[0], at[1] + 0.05, at[2])
            if turn is not None:
                e.matrix = Matrix.Translation(Vector(tuple(map(float, at)))) @ turn.to_4x4()
            if p:
                e.parent = arm.edit_bones[p]
        bpy.ops.object.mode_set(mode="OBJECT")
        turnable, movable = ("RotX", "RotY", "RotZ"), ("TransX", "TransY", "TransZ")
        for n, (_, _, limit, _) in bones.items():
            b = arm.bones[n]
            for f in (
                turnable + (movable if n == name or n.startswith(("chassis", "wheel_", "forks_")) else ()) + (("LimitRotation",) if limit else ())
            ):
                b.bone_properties.flags.add().name = f
            b.sollumz_use_physics = n in solid
            if limit:
                k = self.root.pose.bones[n].constraints.new("LIMIT_ROTATION")
                k.owner_space = "LOCAL"
                for i, ax in enumerate("xyz"):
                    setattr(k, "use_limit_" + ax, True)
                    setattr(k, "min_" + ax, limit[0][i])
                    setattr(k, "max_" + ax, limit[1][i])
        self.drawable = self.empty("sollumz_drawable", name + ".mesh")
        for k in ("high", "med", "low", "vlow"):
            setattr(self.drawable.drawable_properties, "lod_dist_" + k, 9998)
        self.bounds = self.empty("sollumz_bound_composite", name + ".col")

    def empty(self, kind, name):
        o = link(name, None)
        o.sollum_type, o.parent = kind, self.root
        return o

    def follow(self, o, bone):
        k = o.constraints.new("COPY_TRANSFORMS")
        k.target, k.subtarget, k.mix_mode, k.target_space, k.owner_space = self.root, bone, "BEFORE_FULL", "POSE", "LOCAL"

    def model(self, name, bone, meshes, wheel=False):
        """meshes: {lod: mesh}. Weights and group names live on every mesh, or only the active level is skinned."""
        o = link(name, meshes["high"])
        o.sollum_type, o.parent = "sollumz_drawable_model", self.drawable
        for lod, me in meshes.items():
            getattr(o.sz_lods, lod).mesh = me
        if wheel:
            o.sollumz_is_physics_child_mesh = True
            self.follow(o, bone)
            return
        for me in meshes.values():
            bm = bmesh.new()
            bm.from_mesh(me)
            layer = bm.verts.layers.deform.verify()
            for v in bm.verts:
                v[layer][0] = 1.0
            bm.to_mesh(me)
            bm.free()
            o.data = me
            if not o.vertex_groups:
                o.vertex_groups.new(name=bone)
        o.data = meshes["high"]
        o.modifiers.new("skel", "ARMATURE").object = self.root

    def bound(self, bone, kind, verts, faces, material, mass):
        """Collision in the bone's own space."""
        me = bpy.data.meshes.new(bone + ".col")
        me.from_pydata([tuple(map(float, v)) for v in verts], [], [tuple(map(int, f)) for f in faces])
        o = shape = link(bone + ".col", me)
        if kind == "sollumz_bound_geometrybvh":  # a shape to walk in: an empty with the mesh below it
            o = link(bone + ".walk", None)
            shape.sollum_type, shape.parent = "sollumz_bound_poly_triangle", o
        o.sollum_type = kind
        select(shape)
        w = bpy.context.window_manager
        w.sz_collision_material_index = index(w.sz_collision_materials, material)
        bpy.ops.sollumz.clearandcreatecollisionmaterial()
        o.parent = self.bounds
        self.follow(o, bone)
        o.child_properties.mass = mass
        if material.startswith("CAR_GLASS"):
            o.child_properties.shattermap_mode = "MANUAL_NO_SHATTERMAP"
