"""Fewer triangles without holes: what every script uses that makes a level for a distance."""
import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import barycentric_transform

KEEP_AREA = 0.6  # of what a material covered
KEEP_ALPHA = 0.12  # its mean vertex alpha may move by this much
KEEP_GAP = 0.05  # this much of its surface may have nothing near it any more
STRAY = 0.05  # this much of the new surface may lie where the old one has none
NEAR = 0.015  # of the size of the part: farther away is a hole


def tris_of(me) -> int:
    me.calc_loop_triangles()
    return len(me.loop_triangles)


def weld(me) -> None:
    """A game file splits its vertices at every hard edge, so the triangles hang loose and thinning takes them out one by one: holes.
    Sewn together they collapse into each other. Only where the picture on both sides goes on: over a seam it would smear."""
    uv, colours = me.uv_layers[0].uv if me.uv_layers else None, me.color_attributes[0] if len(me.color_attributes) else None
    look, spots, onto = {}, {}, {}
    for loop in me.loops:
        at = tuple(round(x, 4) for x in uv[loop.index].vector) if uv else ()
        if colours is not None:
            at += (round(colours.data[loop.index if colours.domain == "CORNER" else loop.vertex_index].color[3], 2),)
        look.setdefault(loop.vertex_index, set()).add(at)
    for i, kinds in look.items():
        if len(kinds) == 1:
            key = (*(round(x, 4) for x in me.vertices[i].co), *next(iter(kinds)))
            onto[i] = spots.setdefault(key, i)
    was, before = sum(f.area for f in me.polygons), me.copy()
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    bmesh.ops.weld_verts(bm, targetmap={bm.verts[i]: bm.verts[j] for i, j in onto.items() if i != j})
    bm.to_mesh(me)
    bm.free()
    if sum(f.area for f in me.polygons) < 0.995 * was:  # both sides of a leaf in one place: they need vertices of their own
        bm = bmesh.new()
        bm.from_mesh(before)
        bm.to_mesh(me)
        bm.free()
    bpy.data.meshes.remove(before)


def light_from(me, src) -> None:
    """The normals of the model it was made of: at each corner those of the nearest face that looks the same way."""
    src.calc_loop_triangles()
    tris, points = src.loop_triangles, [v.co.copy() for v in src.vertices]
    tree = BVHTree.FromPolygons(points, [tuple(t.vertices) for t in tris])
    normals, out = [Vector(n.vector) for n in src.corner_normals], [None] * len(me.loops)
    for face in me.polygons:
        for i in face.loop_indices:
            spot = me.vertices[me.loops[i].vertex_index].co.lerp(face.center, 0.05)
            _, _, first, far = tree.find_nearest(spot)
            best, n = 0.3, face.normal
            for where, _, k, _ in tree.find_nearest_range(spot, far * 1.5 + 0.002)[:40] if first is not None else ():
                same = tris[k].normal.dot(face.normal)
                if same > best:
                    best, corner = same, [points[v] for v in tris[k].vertices]
                    a, b, c = (normals[x] for x in tris[k].loops)
                    share = barycentric_transform(where, *corner, a, b, c)
                    n = share.normalized() if share.length > 1e-6 else tris[k].normal
            out[i] = n
    me.normals_split_custom_set(out)


def boxes(me) -> dict:
    """Material -> the lowest and highest corner of what it covers."""
    out = {}
    for p in me.polygons:
        lo, hi = out.setdefault(p.material_index, ([1e9] * 3, [-1e9] * 3))
        for v in p.vertices:
            for i, x in enumerate(me.vertices[v].co):
                lo[i], hi[i] = min(lo[i], x), max(hi[i], x)
    return out


def hold_in(me, src) -> None:
    """Joining edges can throw a vertex far out, a spike of nearly no surface: none leaves the box its materials filled before."""
    box, of = boxes(src), {}
    for p in me.polygons:
        for v in p.vertices:
            of.setdefault(v, set()).add(p.material_index)
    for v, mats in of.items():
        rows = [box[m] for m in mats if m in box]
        if rows:
            co = me.vertices[v].co
            for i in range(3):
                co[i] = min(max(co[i], min(lo[i] for lo, _ in rows)), max(hi[i] for _, hi in rows))
    me.update()


def decimate_copy(obj, src_me, ratio: float, suffix: str):
    me = src_me.copy()
    me.name = f"{src_me.name}_{suffix}"
    weld(me)
    tmp = bpy.data.objects.new(f"_lod_tmp_{suffix}", me)
    bpy.context.collection.objects.link(tmp)
    try:
        bpy.ops.object.select_all(action="DESELECT")
        tmp.select_set(True)
        bpy.context.view_layer.objects.active = tmp
        mod = tmp.modifiers.new("decimate_lod", "DECIMATE")
        mod.decimate_type = "COLLAPSE"
        mod.ratio = max(0.02, min(1.0, ratio))
        mod.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier=mod.name)
        new_me = tmp.data
        hold_in(new_me, src_me)
        light_from(new_me, src_me)
        new_me.calc_loop_triangles()
        return new_me
    finally:
        bpy.data.objects.remove(tmp, do_unlink=True)


def look_of(me) -> dict:
    """Material -> what it covers in square metres and how opaque its vertex colours are there, 0 to 1."""
    colours = me.color_attributes[0] if len(me.color_attributes) else None
    by_corner, out = colours is not None and colours.domain == "CORNER", {}
    for p in me.polygons:
        alpha = 1.0
        if colours is not None:
            at = p.loop_indices if by_corner else p.vertices
            alpha = sum(colours.data[i].color[3] for i in at) / len(at)
        row = out.setdefault(p.material_index, [0.0, 0.0])
        row[0] += p.area
        row[1] += p.area * alpha
    return {m: (a, s / a if a else 0.0) for m, (a, s) in out.items()}


def name_of(me, m: int) -> str:
    slot = me.materials[m] if m < len(me.materials) else None
    return slot.name if slot else str(m)


def gaps(src, me, facing=True) -> dict:
    """Material -> the share of its surface in `src` that has no surface of the same material near it in `me`
    that looks the same way: holes, slits, torn edges, the front of a tube whose back is still there.
    Measured at about 2,000 points spread evenly over the model."""
    src.calc_loop_triangles()
    me.calc_loop_triangles()
    points, spots = [v.co.copy() for v in src.vertices], [v.co.copy() for v in me.vertices]
    if not points:
        return {}
    size = (Vector([max(p[i] for p in points) for i in range(3)]) - Vector([min(p[i] for p in points) for i in range(3)])).length
    faces, out = {}, {}
    for t in me.loop_triangles:
        faces.setdefault(t.material_index, []).append(tuple(t.vertices))
    trees = {m: BVHTree.FromPolygons(spots, f) for m, f in faces.items()}
    step = sum(t.area for t in src.loop_triangles) / 2000 or 1.0
    due, n = step / 2, 0
    for t in src.loop_triangles:
        row, tree = out.setdefault(t.material_index, [0, 0]), trees.get(t.material_index)
        due -= t.area
        while due < 0:
            due += step
            n += 1
            u, v = n * 0.7548776662 % 1, n * 0.5698402910 % 1  # fills a triangle evenly without chance
            if u + v > 1:
                u, v = 1 - u, 1 - v
            a, b, c = (points[i] for i in t.vertices)
            row[0] += 1
            near = tree.find_nearest_range(a + (b - a) * u + (c - a) * v, NEAR * size) if tree else ()
            row[1] += not any(not facing or way.dot(t.normal) > 0.2 for _, way, _, _ in near)
    return {m: bare / seen if seen >= 12 else 0.0 for m, (seen, bare) in out.items()}


def only(me, materials: set, name: str):
    """A copy with the faces of these materials."""
    new = me.copy()
    new.name = name
    bm = bmesh.new()
    bm.from_mesh(new)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index not in materials], context="FACES")
    bm.to_mesh(new)
    bm.free()
    return new


def joined(meshes: list, name: str):
    obs = [bpy.data.objects.new(f"_lod_join_{i}", me) for i, me in enumerate(meshes)]
    for ob in obs:
        bpy.context.collection.objects.link(ob)
    bpy.ops.object.select_all(action="DESELECT")
    for ob in obs:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]
    bpy.ops.object.join()
    me = obs[0].data
    me.name = name
    bpy.data.objects.remove(obs[0], do_unlink=True)
    return me


def thinned(obj, src_me, ratio: float, suffix: str, kept: set, before=None, least=KEEP_AREA, alpha=KEEP_ALPHA, gap=KEEP_GAP):
    """Decimated, but no material may be eaten: collapsing takes flat things first (decals, signs, leaves, panes) and the soft edge
    or glow that vertex alpha draws, and then a hole shows where the model changes to this level. Those get more triangles,
    and at last the ones of the level before (`before`, else the high one)."""
    me, was = decimate_copy(obj, src_me, ratio, suffix), look_of(src_me)
    before = before or src_me

    def eaten(made, of) -> set:
        now, bare = look_of(made), gaps(src_me, made) if gap < 1 else {}
        stray = gaps(made, src_me, facing=False)  # surface where the model has none: a railing that became a sheet
        return {m for m in of if was[m][0] > 0 and (now.get(m, (0, 0))[0] < least * was[m][0] or abs(now[m][1] - was[m][1]) > alpha
                                                    or bare.get(m, 0) > gap or stray.get(m, 0) > STRAY or now[m][0] > 1.5 * was[m][0])}
    bad = eaten(me, was)
    if not bad:
        return me
    parts = [only(me, set(was) - bad, "rest")] if set(was) - bad else []
    for m in sorted(bad):
        source, last = only(src_me, {m}, "part"), only(before, {m}, "last")
        some = last
        for more in (1.5, 2.2, 3.3):
            if ratio * more * len(source.polygons) >= 0.9 * len(last.polygons):
                break
            tried = decimate_copy(obj, source, ratio * more, "part")
            if not eaten(tried, {m}):
                some = tried
                break
        if some is last:
            kept.add(name_of(src_me, m))
        parts.append(some)
    return joined(parts, f"{src_me.name}_{suffix}")
