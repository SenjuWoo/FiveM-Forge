"""Meshes of the parts at every distance."""

import math

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from vehicle_base import args, joined, link, tree
from vehicle_read import Soup
from vehicle_tone import behind_covers, lamp, pane, soiled, tyre, values
from vehicle_what import looks


class Mesher:
    """Blender meshes out of the triangle list. `shade` = how much light reaches every corner, 0 to 1."""

    def __init__(self, s, materials, like=None):
        self.s, self.mats = s, materials
        self.lo, self.hi = (like.lo, like.hi) if like else s.box()
        self.shade = np.ones((len(s.P), 3), np.float32)
        self.far = behind_covers(s) if hasattr(s, "part") else (s.cls, s.M)

    def dirt(self, p, n):
        """Where the game's shared mud texture expects a car: front at u 0, the roof in the upper two thirds, the sides below."""
        u = 0.5 - 0.95 * p[..., 1] / (self.hi[1] - self.lo[1])
        side = np.abs(n[..., 0]) > 0.6
        v = np.where(side, np.maximum(0.97 - 0.33 * (p[..., 2] - self.lo[2]), 0.68), 0.45 - 0.2 * p[..., 0])
        return np.stack([u, 1 - v], -1)

    def first_map(self, way, ids):
        s = self.s
        p, n = s.P[ids], s.N[ids]
        axis = np.abs(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])).argmax(1)
        other = np.array([(1, 2), (0, 2), (0, 1)])[axis]
        flat = np.stack([np.take_along_axis(p, other[:, None, [k]].repeat(3, 1), 2)[..., 0] for k in (0, 1)], -1)
        if way == "own":
            return s.T[ids]
        if way == "metres":
            return flat * 13.0
        if way == "dials":
            return self.gauge_map(p)
        if way == "tyre":
            return tyre(p, n)
        if way == "plate":
            out = np.empty((len(ids), 3, 2))
            for front in (True, False):
                m = (n[:, :, 1].mean(1) > 0) == front
                if m.any():
                    q = p[m]
                    a, b = q.reshape(-1, 3).min(0), q.reshape(-1, 3).max(0)
                    u = (q[..., 0] - a[0]) / max(b[0] - a[0], 1e-3)
                    out[m] = np.stack([1 - u if front else u, (q[..., 2] - a[2]) / max(b[2] - a[2], 1e-3)], -1)
            return out
        patch = np.clip(flat / np.maximum(self.hi - self.lo, 1e-3).max(), -0.5, 0.5)  # a small patch instead of one spot, so tangents exist
        if way == "shut":  # the plain place of the shared picture: everywhere else are latches and seams that belong to one place of a door
            return np.array([0.645, 0.605]) + patch * 0.06
        return (np.array([way % 8 + 0.5, way // 8 + 0.5]) + patch * 0.4) / 8

    def gauge_map(self, p):
        """The panel seen by the driver, laid over the part of the gauge picture that has the dials, in its true proportions."""
        a, b = p.reshape(-1, 3).min(0), p.reshape(-1, 3).max(0)
        w, h = max(b[0] - a[0], 1e-3), max(float(np.hypot(*(b - a)[1:])), 1e-3)
        size, (u0, v0, u1, v1) = args["dials"]["size"], args["dials"]["area"]
        want, have = w / h, (u1 - u0) * size[0] / ((v1 - v0) * size[1])
        if want > have:  # wider than the dials: show more beside them
            grow = (u1 - u0) * (want / have - 1) / 2
            u0, u1 = u0 - grow, u1 + grow
        else:
            grow = (v1 - v0) * (have / want - 1) / 2
            v0, v1 = v0 - grow, v1 + grow
        along = (b - a)[1:] / h  # a panel leans back: its height is measured along it
        up = ((p[..., 1:] - a[1:]) * along).sum(-1) / h
        return np.stack([u0 + (u1 - u0) * (p[..., 0] - a[0]) / w, 1 - (v1 - (v1 - v0) * up)], -1)

    def build(self, name, ids, part, origin, share, far=False):
        """One part at one level: triangle numbers -> mesh with `share` of its triangles."""
        s = self.s
        ids = np.asarray(ids)
        cls, slot = (x[ids] for x in (self.far if far else (s.cls, s.M)))
        flip = np.zeros(len(ids), bool)
        if not far and (cls == "glass").any():  # the inside of a pane is a second surface
            g = ids[cls == "glass"]
            ids, cls, slot, flip = (
                np.concatenate([ids, g]),
                np.concatenate([cls, np.full(len(g), "inner", object)]),
                np.concatenate([slot, s.M[g]]),
                np.concatenate([flip, np.ones(len(g), bool)]),
            )
        P, N, V, shade = s.P[ids] - origin, s.N[ids].astype(np.float64), s.V[ids], self.shade[ids]
        uv0, uv1, uv2 = np.empty((len(ids), 3, 2)), self.dirt(s.P[ids], s.N[ids]), np.empty((len(ids), 3, 2))
        mat, mats = np.empty(len(ids), np.int64), []
        for c, m in sorted({(a, int(b)) for a, b in zip(cls, slot)}, key=lambda x: (x[0], looks(self.mats.s)[x[1]].clear, x[1])):  # drawn in this order
            k = (cls == c) & (slot == m)
            material, way = self.mats.get(c, m, far)
            if material not in mats:
                mats.append(material)
            mat[k] = mats.index(material)
            if way == "pane":
                uv0[k], uv1[k] = pane(s.P[ids[k]], part)
                uv2[k] = (1, 1)  # 1, 0 in the file, as on every pane of the game
            else:
                uv0[k], uv1[k], uv2[k] = soiled(c, way, s.P[ids[k]], self.first_map(way, ids[k]), uv1[k])
        if flip.any():
            P[flip] -= N[flip] * 0.004
            P[flip], N[flip], uv0[flip], uv1[flip] = P[flip][:, ::-1], -N[flip][:, ::-1], uv0[flip][:, ::-1], uv1[flip][:, ::-1]
            shade = np.where(flip[:, None], shade[:, ::-1], shade)
            V = np.where(flip[:, None], V[:, ::-1] + s.V.max() + 1, V)
        _, first, inv = np.unique(V.ravel(), return_index=True, return_inverse=True)
        faces = inv.reshape(-1, 3)
        good = (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])
        _, once = np.unique(np.sort(faces, 1), axis=0, return_index=True)
        single = np.zeros(len(faces), bool)
        single[once] = True
        good &= single
        faces, uv0, uv1, uv2, N, mat, shade = (x[good] for x in (faces, uv0, uv1, uv2, N, mat, shade))
        me = bpy.data.meshes.new(name)
        me.vertices.add(len(first))
        me.vertices.foreach_set("co", P.reshape(-1, 3)[first].astype(np.float32).ravel())
        me.loops.add(len(faces) * 3)
        me.loops.foreach_set("vertex_index", faces.ravel().astype(np.int32))
        me.polygons.add(len(faces))
        me.polygons.foreach_set("loop_start", np.arange(0, len(faces) * 3, 3, dtype=np.int32))
        me.polygons.foreach_set("material_index", mat.astype(np.int32))
        for m in mats:
            me.materials.append(m)
        for i, uv in enumerate((uv0, uv1, uv2)):
            me.uv_layers.new(name=f"UVMap {i}").uv.foreach_set("vector", uv.astype(np.float32).ravel())
        me.attributes.new("shade", "FLOAT", "CORNER").data.foreach_set("value", shade.astype(np.float32).ravel())
        me.update(calc_edges=True)
        me.validate(clean_customdata=False)
        me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), bool))
        want = max(4, round(len(me.polygons) * share))
        if want < len(me.polygons):
            me = self.less(me, want)
        elif len(me.polygons) == len(faces):
            me.normals_split_custom_set(N.reshape(-1, 3).astype(np.float32))
        self.colour(me, part)
        return me

    def less(self, me, want):
        o = link("less", me)
        mod = o.modifiers.new("less", "DECIMATE")
        mod.ratio, mod.use_collapse_triangulate = want / len(me.polygons), True
        bpy.context.view_layer.update()
        out = bpy.data.meshes.new_from_object(
            o.evaluated_get(bpy.context.evaluated_depsgraph_get()), preserve_all_data_layers=True, depsgraph=bpy.context.evaluated_depsgraph_get()
        )
        out.name = me.name
        bpy.data.objects.remove(o)
        bpy.data.meshes.remove(me)
        out.set_sharp_from_angle(angle=0.75)
        return out

    def colour(self, me, part):
        """Shade, how far it dents, how it burns, and in alpha the lamp number, as on the game's cars (vehicle_tone.py)."""
        n = len(me.loops)
        slot = np.empty(len(me.polygons), np.int32)
        me.polygons.foreach_get("material_index", slot)
        slot = np.repeat(slot, 3)
        c, shade = np.ones((n, 4), np.float32), np.empty(n, np.float32)
        me.attributes["shade"].data.foreach_get("value", shade)
        me.attributes.remove(me.attributes["shade"])
        c[:, 0] = np.clip(shade, 0, 1)
        for i, m in enumerate(me.materials):
            shader, mine = m.shader_properties.filename.lower().split(".")[0], slot == i
            c[mine, 1:] = values(shader, part)
            if "lightsemissive" in shader:
                at, which = np.empty(len(me.vertices) * 3, np.float32), np.empty(n, np.int32)
                me.vertices.foreach_get("co", at)
                me.loops.foreach_get("vertex_index", which)
                side = at.reshape(-1, 3)[which, 0].reshape(-1, 3).mean(1).repeat(3)  # a triangle belongs to one lamp
                c[mine, 3] = lamp(part, side[mine]) / 255
        layer = me.color_attributes.new("Color 1", "BYTE_COLOR", "CORNER")
        layer.data.foreach_set("color_srgb", c.ravel())


def outside(s, pick):
    """Which of these triangles can be seen from around the car, windows counted as closed."""
    bvh = tree(s.P)
    d = [
        Vector((x, y, z)).normalized()
        for z, ring in ((0.05, 12), (0.6, 8), (1.6, 4))
        for x, y in ((math.cos(a), math.sin(a)) for a in np.arange(ring) * 2 * math.pi / ring)
    ]
    out = np.zeros(len(s.P), bool)
    face = np.cross(s.P[:, 1] - s.P[:, 0], s.P[:, 2] - s.P[:, 0])
    face /= np.maximum(np.linalg.norm(face, axis=1, keepdims=True), 1e-12)
    for i, c, n in zip(pick, s.centre[pick], face[pick]):
        at, n = Vector(c), Vector(n)
        start = at + n * 0.002
        out[i] = any(v.dot(n) > 0.02 and bvh.ray_cast(start, v)[0] is None for v in d)
    return out


def far_shape(s, seen, count, large):
    """The whole car as one closed shape of about `count` triangles, for the farthest level: reducing single parts that far tears them apart.
    Only `large` pieces give it their colour: a handle or a headlight on a single triangle is a bright spike."""
    me = bpy.data.meshes.new("far")
    p = s.P[seen]
    me.from_pydata(p.reshape(-1, 3).tolist(), [], np.arange(len(p) * 3).reshape(-1, 3).tolist())
    o = link("far", me)
    for kind, settings in (
        ("WELD", {"merge_threshold": 0.001}),
        ("SOLIDIFY", {"thickness": 0.11, "offset": -1}),
        ("REMESH", {"mode": "VOXEL", "voxel_size": 0.05}),
        ("TRIANGULATE", {}),
    ):
        m = o.modifiers.new(kind, kind)
        for k, v in settings.items():
            setattr(m, k, v)
    f = Soup.__new__(Soup)

    def read():
        me = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        co, vi = np.empty(len(me.vertices) * 3, np.float32), np.empty(len(me.loops), np.int64)
        me.vertices.foreach_get("co", co)
        me.loops.foreach_get("vertex_index", vi)
        f.V = vi.reshape(-1, 3)
        f.P = co.reshape(-1, 3)[f.V].astype(np.float64)
        return me

    bpy.context.view_layer.update()
    shape = read()
    skin = outside(f, np.arange(len(f.P)))
    bm = bmesh.new()
    bm.from_mesh(shape)
    bmesh.ops.delete(bm, geom=[x for x, k in zip(bm.faces[:], skin) if not k], context="FACES")
    o.modifiers.clear()
    bm.to_mesh(me)
    bm.free()
    m = o.modifiers.new("less", "DECIMATE")
    m.ratio, m.use_collapse_triangulate = min(1, count / max(1, len(me.polygons))), True
    bpy.context.view_layer.update()
    small = read()
    small.set_sharp_from_angle(angle=0.9)
    no = np.empty(len(small.loops) * 3, np.float32)
    small.corner_normals.foreach_get("vector", no)
    f.N = no.reshape(-1, 3, 3)
    ids = np.flatnonzero(seen & large & (s.cls != "rim"))
    ids = ids if len(ids) else np.flatnonzero(seen)
    src = ids[majority(tree(s.P[ids]), f, list(zip(s.cls[ids], s.M[ids].tolist())))]
    f.M, f.cls, f.T = s.M[src], s.cls[src].copy(), np.repeat(s.T[src].mean(1, keepdims=True), 3, 1)
    f.cls[np.isin(f.cls, ("light", "cover", "plate", "interior", "tire", "rim"))] = "plain"
    bpy.data.objects.remove(o)
    return f


def simple(s, shapes):
    """A soup of plain shapes for the far levels. shapes = [(triangles as points, numbers of the triangles whose look they take)]."""
    f = Soup.__new__(Soup)
    area = np.linalg.norm(np.cross(s.P[:, 1] - s.P[:, 0], s.P[:, 2] - s.P[:, 0]), axis=1)
    rows = []
    for points, ids in shapes:
        keys = list(zip(s.cls[ids], s.M[ids].tolist()))
        most = max(set(keys), key=lambda k: area[ids[[x == k for x in keys]]].sum())
        mine = ids[[x == most for x in keys]]
        at = s.T[mine[area[mine].argmax()]].mean(0)  # one spot of its picture
        rows.append((points, np.full(len(points), most[0], object), np.full(len(points), most[1]), np.tile(at, (len(points), 3, 1))))
    f.P, f.cls, f.M, f.T = (np.concatenate(x) for x in zip(*rows))
    f.V = np.arange(len(f.P) * 3).reshape(-1, 3)
    n = np.cross(f.P[:, 1] - f.P[:, 0], f.P[:, 2] - f.P[:, 0])
    f.N = np.repeat((n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12))[:, None], 3, 1)
    return f


def majority(near, f, looks):
    """For every triangle of the far shape the source triangle whose look it takes: most of its own spots and of its neighbours have to agree,
    or a single handle would colour a whole door."""
    centre = f.P.mean(1, keepdims=True)
    spots = np.concatenate([centre, centre + (f.P - centre) * 0.55, centre + (np.roll(f.P, -1, 1) + f.P - 2 * centre) * 0.3], 1)
    hit = np.array([[near.find_nearest(Vector(q))[2] for q in row] for row in spots])
    names = {k: n for n, k in enumerate(dict.fromkeys(looks))}
    number = np.array([names[k] for k in looks])
    votes = np.zeros((len(hit), len(names)))
    np.add.at(votes, (np.arange(len(hit))[:, None], number[hit]), 1)
    edges = {}
    for t, tri in enumerate(f.V.tolist()):
        for a, b in ((0, 1), (1, 2), (2, 0)):
            edges.setdefault(frozenset((tri[a], tri[b])), []).append(t)
    pairs = np.array([p for p in edges.values() if len(p) == 2]).reshape(-1, 2)
    around = votes.copy()
    np.add.at(around, pairs[:, 0], 0.4 * votes[pairs[:, 1]])
    np.add.at(around, pairs[:, 1], 0.4 * votes[pairs[:, 0]])
    best = around.argmax(1)
    out = hit[:, 0].copy()
    for t in np.flatnonzero(number[out] != best):
        mine = [h for h in hit[t] if number[h] == best[t]]
        out[t] = mine[0] if mine else np.flatnonzero(number == best[t])[0]
    return out


def far_pieces(s, seen, count, piece, reach, wheel, hull):
    """The farthest shape of a bike or a trailer: every larger piece as a plain closed block, the biggest first, and the wheels.
    There is too much air between the parts for one closed skin."""
    rows = []
    ids = np.flatnonzero(seen & (reach > 0.2) & (s.cls != "glass") & ~np.isin(s.part, list(wheel)))
    for k in np.unique(piece[ids]):
        mine = ids[piece[ids] == k]
        p = s.P[mine].reshape(-1, 3)
        size = np.sort(np.ptp(p, axis=0))
        rows.append((size[1] * size[2], p, mine))
    if len(rows) < 6:
        return None
    left, shapes = count, []
    for n, w in wheel.items():
        m = np.flatnonzero(s.part == n)
        shapes.append(drum(s, m, w, 8, True))
        left -= len(shapes[-1][0])
    for _, p, mine in sorted(rows, key=lambda r: -r[0]):
        v, f = hull(p, 2)
        if len(f) >= 4 and left >= len(f):
            shapes.append((v[f], mine))
            left -= len(f)
    return simple(s, shapes)


def drum(s, ids, w, n=14, plain=False):
    """A wheel for the far level: a tyre and a disc. Reducing the spokes that far leaves a star."""
    r, half, (cx, cy, cz) = w["radius"], w["width"] / 2, w["centre"]
    a = np.arange(n) * 2 * math.pi / n
    def ring(x, q):
        return np.stack([np.full(n, cx + x), cy + q * np.cos(a), cz + q * np.sin(a)], 1)

    def band(p, q):
        p1, q1 = np.roll(p, -1, 0), np.roll(q, -1, 0)
        return np.concatenate([np.stack([p, p1, q1], 1), np.stack([p, q1, q], 1)])

    left, right = (ring(x, r) for x in (-half, half))
    inner = [ring(x, 0.68 * r) for x in (-half, half)]
    middle = [np.tile([[cx + x, cy, cz]], (n, 1)) for x in (-half * 0.7, half * 0.7)]
    tyre = np.concatenate([band(right, left), band(left, inner[0]), band(inner[1], right)])
    discs = np.concatenate([np.stack([p, np.roll(p, -1, 0), m], 1) for p, m in zip(inner, middle)])
    for shape in (tyre, discs):  # everything looks away from the middle
        up = np.cross(shape[:, 1] - shape[:, 0], shape[:, 2] - shape[:, 0])
        wrong = (up * (shape.mean(1) - (cx, cy, cz))).sum(1) < 0
        shape[wrong] = shape[wrong][:, ::-1]
    if plain:
        return np.concatenate([tyre, discs]), ids
    far = np.hypot(*(s.centre[ids] - (cx, cy, cz))[:, 1:].T) > 0.72 * r
    return simple(s, [(tyre, ids[far] if far.any() else ids), (discs, ids[~far] if (~far).any() else ids)])


def light(s, rays=10):
    """How much sky every corner sees, windows left open: 1 outside, 0 under seats and in the engine bay. vehicle_tone.py makes the shade of it."""
    solid = np.flatnonzero(~np.isin(s.cls, ("glass", "cover")))
    bvh = tree(s.P[solid])
    golden = math.pi * (3 - math.sqrt(5))
    k = np.arange(rays)
    z = 1 - (k + 0.5) / rays * 1.15
    r = np.sqrt(1 - z * z)
    sky = [Vector(d) for d in np.stack([r * np.cos(golden * k), r * np.sin(golden * k), z], 1)]
    _, first, inv = np.unique(s.V.ravel(), return_index=True, return_inverse=True)
    points, normals = s.P.reshape(-1, 3)[first], s.N.reshape(-1, 3)[first]
    # at most 40000 spots are measured; the rest take the nearest one
    step = max(1, len(points) // 40000)
    seen = np.empty(len(points[::step]), np.float32)
    for i, (p, n) in enumerate(zip(points[::step], normals[::step])):
        n = Vector(n)
        start = Vector(p) + n * 0.006
        # both sides count, thin panels are drawn from inside, too
        weights = [max(d.dot(n), 0) for d in sky]
        seen[i] = sum(w for d, w in zip(sky, weights) if w and bvh.ray_cast(start, d, 3.0)[0] is None) / max(sum(weights), 1e-6)
    if step > 1:
        from mathutils.kdtree import KDTree

        kd = KDTree(len(seen))
        for i, p in enumerate(points[::step]):
            kd.insert(p, i)
        kd.balance()
        seen = np.array([seen[kd.find(p)[1]] for p in points], np.float32)
    return np.clip(seen, 0, 1)[inv].reshape(-1, 3)


def outline(a, b, cell=0.04):
    """How well two sets of triangles cover the same picture from the side, the front and above: 1 = the same outline."""

    def cover(p, axes, lo, shape):
        area = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1) / 2
        n = np.clip(np.ceil(area / (cell * cell) * 3), 3, 40000).astype(int)
        i = np.repeat(np.arange(len(p)), n)
        rng = np.random.default_rng(1)
        u, v = rng.random((2, len(i)))
        flip = u + v > 1
        u[flip], v[flip] = 1 - u[flip], 1 - v[flip]
        q = p[i, 0] + (p[i, 1] - p[i, 0]) * u[:, None] + (p[i, 2] - p[i, 0]) * v[:, None]
        grid = np.zeros(shape, bool)
        at = np.clip(((q[:, axes] - lo[axes]) / cell).astype(int), 0, np.array(shape) - 1)
        grid[at[:, 0], at[:, 1]] = True
        return grid

    every = np.concatenate([a, b]).reshape(-1, 3)
    lo, hi = every.min(0), every.max(0)
    worst = 1.0
    for axes in ([1, 2], [0, 2], [0, 1]):
        shape = tuple(int(x) + 1 for x in (hi - lo)[axes] / cell)
        x, y = (cover(p, axes, lo, shape) for p in (a, b))
        worst = min(worst, float((x & y).sum() / max(1, (x | y).sum())))
    return round(worst, 3)


def points_of(meshes):
    """Corner positions of the triangles of Blender meshes."""
    out = []
    for me in meshes:
        me.calc_loop_triangles()
        co, i = np.empty(len(me.vertices) * 3, np.float32), np.empty(len(me.loop_triangles) * 3, np.int64)
        me.vertices.foreach_get("co", co)
        me.loop_triangles.foreach_get("vertices", i)
        out.append(co.reshape(-1, 3)[i].reshape(-1, 3, 3))
    return np.concatenate(out) if out else np.empty((0, 3, 3))


def spend(body, skin, wanted):
    """{True: share of the triangles on the skin of the car, False: share of what lies inside or below} at the near levels. Paint mirrors its
    surroundings: a door that loses 15 % has dents in every reflection, a seat that loses three quarters looks the same."""
    out, inside = {}, body & ~skin
    a, b = int((body & skin).sum()), int(inside.sum())
    for lod in ("very_high", "high"):
        share = min(1, wanted[lod] / max(1, a + b))
        least = min(0.5 * share, 0.25)
        outer = min(1, (wanted[lod] - least * b) / max(1, a))
        out[lod] = {True: outer, False: min(1, max(least, (wanted[lod] - outer * a) / max(1, b)))}
    return out


class Levels:
    """The five meshes of every part. Small loose parts are never reduced to spikes: far away they become a closed simple shape of the same
    outline, thin bits are left out."""

    def __init__(self, s, mesher, wanted, body, piece, reach, seen, hull):
        self.s, self.mesher, self.wanted, self.piece, self.reach, self.seen, self.hull = s, mesher, wanted, piece, reach, seen, hull
        self.total, self.visible = int(body.sum()), max(1, int(seen[body].sum()))
        # a loose piece belongs to one side as a whole: cut apart at a seam it would show a gap
        hits, lined, paint = (np.bincount(piece, weights=w) / np.bincount(piece) for w in (seen, s.cls == "interior", np.isin(s.cls, ("paint", "paint2"))))
        self.skin = ((hits > 0.1) & (lined < 0.5) | (paint > 0.2))[piece]
        self.share = spend(body, self.skin, wanted)

    def small(self, ids, most):
        """{piece: triangles} of the small loose parts with fewer than `most` triangles."""
        near = np.unique(self.piece[ids[(self.reach[ids] < 0.6) & (self.s.cls[ids] != "glass")]])
        return {k: i for k in near if 12 < len(i := ids[self.piece[ids] == k]) < most}

    def closed(self, pieces, part, detail, far):
        """One mesh of simple closed shapes that stand for these pieces, each as convex as the piece itself allows."""
        shapes = []
        for i in pieces.values():
            v, f = self.hull(self.s.P[i].reshape(-1, 3), detail)
            if len(f) >= 4:
                shapes.append((v[f] if len(f) < len(i) else self.s.P[i], i))
        if not shapes:
            return []
        soup = simple(self.s, shapes)
        m = Mesher(soup, self.mesher.mats, self.mesher)
        return [m.build(f"{part}_small", np.arange(len(soup.P)), part, 0, 1, far)]

    def thick_enough(self, ids, least):
        """Without wires, seams and other loose bits too thin to be seen from where this level is shown."""
        if not len(ids):
            return ids
        numbers, inv = np.unique(self.piece[ids], return_inverse=True)
        lo, hi = np.full((len(numbers), 3), np.inf), np.full((len(numbers), 3), -np.inf)
        np.minimum.at(lo, inv, self.s.P[ids].min(1))
        np.maximum.at(hi, inv, self.s.P[ids].max(1))
        middle = np.sort(hi - lo, 1)[:, 1]
        keep = (middle > least) | np.isin(numbers, np.unique(self.piece[ids[self.s.cls[ids] == "light"]]))
        return ids[keep[inv]] if keep.any() else ids

    def part(self, p):
        """{level: mesh} without the farthest one."""
        ids, build = np.flatnonzero(self.s.part == p), self.mesher.build
        out = {}
        for lod in ("very_high", "high", "medium"):
            if lod in self.share:
                sides = [(self.share[lod][k], ids[self.skin[ids] == k]) for k in (True, False)]
                out[lod] = joined([build(f"{p}_{lod}", i, p, 0, min(1, max(4, len(i) * part) / len(i))) for part, i in sides if len(i)])
                continue
            share = min(1, max(4, len(ids) * self.wanted[lod] / self.total) / len(ids))
            use = self.thick_enough(ids, 0.012) if lod == "medium" else ids
            simple_ones = self.small(use, 24 / share) if lod == "medium" and share < 1 else {}
            rest = use[~np.isin(self.piece[use], list(simple_ones))]
            out[lod] = joined(([build(f"{p}_{lod}", rest, p, 0, share)] if len(rest) else []) + self.closed(simple_ones, p, 12, False))
        use = ids[self.seen[ids]]
        want = max(4, len(use) * self.wanted["low"] / self.visible)
        simple_ones = self.small(use, 9999)
        use = use[~np.isin(self.piece[use], list(simple_ones))]
        low = self.closed({k: i for k, i in simple_ones.items() if self.reach[i[0]] > 0.14}, p, 6, True)
        least, me = 0.12, None
        while least < 2:  # only what is seen from outside, and small loose pieces go first: reducing never removes a piece
            use = use[self.reach[use] > least]
            if not len(use):
                me = None
                break
            me = build(f"{p}_low", use, p, 0, min(1, want / len(use)), True)
            if len(me.polygons) < 1.4 * want + 12:
                break
            least *= 1.6
        if me or low:
            out["low"] = joined(([me] if me else []) + low)
        return out
