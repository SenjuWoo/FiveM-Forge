"""Opens a model file and turns everything in it into one triangle list, so no model needs to be prepared."""

import re
from pathlib import Path

import bpy
import numpy as np
from vehicle_base import KIND, args, connected


def load(path, keep=False):
    """`keep`: open it beside what is there already."""
    for o in list(bpy.data.objects) if not keep else ():
        bpy.data.objects.remove(o)
    if path is None:
        import vehicle_car
        import vehicle_shapes

        if KIND == "car":
            vehicle_car.build(args["plan"], args.get("lightbar"))
        else:
            {"bike": vehicle_shapes.bike, "trailer": vehicle_shapes.trailer, "boat": vehicle_shapes.boat}[KIND]()
        return
    path = Path(path)
    ext = path.suffix.lower()
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
    elif ext == ".stl":
        bpy.ops.wm.stl_import(filepath=str(path))
    elif ext == ".ply":
        bpy.ops.wm.ply_import(filepath=str(path))
    elif ext == ".blend":
        with bpy.data.libraries.load(str(path)) as (src, dst):
            dst.objects = src.objects
        for o in dst.objects:
            if o:
                bpy.context.scene.collection.objects.link(o)
    else:
        raise ValueError(f"{ext} files cannot be read; use glb, gltf, fbx, obj, ply, stl or blend")
    bpy.context.view_layer.update()


class Soup:
    """All triangles: P corner positions, N corner normals, T texture coordinates, M material, O object; `part` = the bone each one ends up on.
    `pivots` = the origin of every object, `tint` = the average vertex colour per material that uses one."""

    def __init__(self, objects=None):
        self.objects, self.materials, pivots, tint = [], [], [], {}
        slots = {}
        P, N, T, M, O = [], [], [], [], []
        deps = bpy.context.evaluated_depsgraph_get()
        for o in objects or bpy.data.objects:
            if o.type not in ("MESH", "CURVE", "SURFACE", "FONT") or o.hide_render:
                continue
            e = o.evaluated_get(deps)
            me = e.to_mesh()
            if not me or not len(me.polygons):
                e.to_mesh_clear()
                continue
            me.calc_loop_triangles()
            n = len(me.loop_triangles)
            loops, verts, mat = np.empty(n * 3, np.int64), np.empty(n * 3, np.int64), np.empty(n, np.int64)
            me.loop_triangles.foreach_get("loops", loops)
            me.loop_triangles.foreach_get("vertices", verts)
            me.loop_triangles.foreach_get("material_index", mat)
            co, no = np.empty(len(me.vertices) * 3, np.float32), np.empty(len(me.loops) * 3, np.float32)
            me.vertices.foreach_get("co", co)
            me.corner_normals.foreach_get("vector", no)
            uv = np.zeros(len(me.loops) * 2, np.float32)
            layer = next((x for x in me.uv_layers if x.active_render), None)
            if layer:
                layer.uv.foreach_get("vector", uv)
            w = np.array(o.matrix_world)
            p = (co.reshape(-1, 3) @ w[:3, :3].T + w[:3, 3])[verts].reshape(-1, 3, 3)
            nn = (no.reshape(-1, 3) @ np.linalg.inv(w[:3, :3] + np.eye(3) * 1e-12))[loops].reshape(-1, 3, 3)
            nn /= np.maximum(np.linalg.norm(nn, axis=2, keepdims=True), 1e-9)
            t = uv.reshape(-1, 2)[loops].reshape(-1, 3, 2)
            if o.matrix_world.determinant() < 0:
                p, nn, t = p[:, ::-1], nn[:, ::-1], t[:, ::-1]
            used = [s.material for s in o.material_slots] or [None]
            ids = []
            for m in used:
                key = m.name if m else ""
                if key not in slots:
                    slots[key] = len(self.materials)
                    self.materials.append(m)
                ids.append(slots[key])
            P.append(p), N.append(nn), T.append(t), M.append(np.array(ids)[np.minimum(mat, len(ids) - 1)]), O.append(np.full(n, len(self.objects)))
            pivots.append(w[:3, 3])
            for i in {int(x) for x in np.unique(ids)}:
                self.mean_colour(me, self.materials[i], M[-1] == i, loops.reshape(-1, 3), tint, i)
            chain, up = [], o
            while up:
                chain.append(up.name)
                up = up.parent
            self.objects.append(chain)
            e.to_mesh_clear()
        if not P:
            raise ValueError("the file has no mesh")
        self.P, self.N, self.T, self.M, self.O = (
            np.concatenate(P).astype(np.float64),
            np.concatenate(N),
            np.concatenate(T),
            np.concatenate(M),
            np.concatenate(O),
        )
        self.pivots = np.array(pivots, np.float64).reshape(-1, 3)
        self.tint = {i: np.sum([c for c, _ in rows], 0) / max(1, sum(n for _, n in rows)) for i, rows in tint.items()}
        size = float((self.P.reshape(-1, 3).max(0) - self.P.reshape(-1, 3).min(0)).max())
        cross = np.cross(self.P[:, 1] - self.P[:, 0], self.P[:, 2] - self.P[:, 0])
        flat = np.linalg.norm(cross, axis=1) < (size * 1e-6) ** 2
        if flat.any():
            self.keep(~flat)

    @staticmethod
    def mean_colour(me, material, mask, loops, tint, i):
        """Some models are coloured by their vertices, and the material only says so."""
        nodes = material.node_tree.nodes if material and material.node_tree else ()
        if not any(n.type in ("VERTEX_COLOR", "ATTRIBUTE") for n in nodes) or not me.color_attributes or not mask.any():
            return
        layer = me.color_attributes.active_color or me.color_attributes[0]
        c = np.empty(len(layer.data) * 4, np.float32)
        layer.data.foreach_get("color", c)
        at = loops[mask].ravel()
        if layer.domain == "POINT":
            verts = np.empty(len(me.loops), np.int64)
            me.loops.foreach_get("vertex_index", verts)
            at = verts[at]
        tint.setdefault(i, []).append((c.reshape(-1, 4)[at, :3].sum(0), len(at)))

    def keep(self, mask):
        for k in ("P", "N", "T", "M", "O", "V", "C", "part", "cls"):
            if hasattr(self, k):
                setattr(self, k, getattr(self, k)[mask])

    def weld(self):
        """V: vertex numbers by position; C: connected piece of its object."""
        size = float((self.P.reshape(-1, 3).max(0) - self.P.reshape(-1, 3).min(0)).max())
        q = np.round(self.P.reshape(-1, 3) / (size * 2e-5)).astype(np.int64)
        q = np.hstack([q, np.repeat(self.O, 3)[:, None]])
        _, inv = np.unique(q, axis=0, return_inverse=True)
        self.V = inv.reshape(-1, 3)
        self.C = connected(self.V)

    def transform(self, m):
        r = np.array(m)[:3, :3]
        self.P = self.P @ r.T + np.array(m)[:3, 3]
        self.pivots = self.pivots @ r.T + np.array(m)[:3, 3]
        n = self.N @ np.linalg.inv(r)
        self.N = n / np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-9)

    def move(self, by):
        self.P, self.pivots = self.P + by, self.pivots + by

    @property
    def centre(self):
        return self.P.mean(1)

    def box(self, mask=None):
        p = self.P if mask is None else self.P[mask]
        p = p.reshape(-1, 3)
        return p.min(0), p.max(0)


def pieces(s, most=99):
    """Triangle numbers of the parts a person can point at, largest first: every object, and what hangs loose inside a big one. The order
    comes from the shape alone, so that the numbers of a picture still mean the same in the next call."""
    def diag(i):
        return float(np.linalg.norm(np.subtract(*s.box(i))))
    whole, out = diag(slice(None)), []
    order = np.argsort(s.C, kind="stable")
    loose = np.split(order, np.flatnonzero(np.diff(s.C[order])) + 1)
    of = {}
    for i in loose:
        of.setdefault(int(s.O[i[0]]), []).append(i)
    for rows in of.values():
        every = np.concatenate(rows)
        big = [i for i in rows if diag(i) > 0.02 * whole] if diag(every) > 0.5 * whole or len(of) < 6 else []
        if len(big) > 1:
            out += big
            rest = [i for i in rows if not any(i is b for b in big)]
            out += [np.concatenate(rest)] if rest else []
        else:
            out.append(every)
    out.sort(key=lambda i: (-round(diag(i), 3), *np.round(s.P[i].reshape(-1, 3).mean(0), 3)))
    return out[:most]


def number(s, given):
    """--parts "#12=boot": piece 12 of the picture becomes an object of that name."""
    wanted = {k: int(m[1]) for k in given if (m := re.fullmatch(r"(?:#|no\.? ?|piece ?)(\d+)", k.strip().lower()))}
    if not wanted:
        return
    found = pieces(s)
    s.O = s.O.copy()
    for key, n in wanted.items():
        if not 1 <= n <= len(found):
            raise ValueError(f"--parts {key}: the picture has the numbers 1 to {len(found)}")
        s.O[found[n - 1]] = len(s.objects)
        s.objects.append([key])
        s.pivots = np.vstack([s.pivots, s.P[found[n - 1]].reshape(-1, 3).mean(0)])
