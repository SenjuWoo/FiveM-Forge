"""Generate missing LOD levels (medium, low, optional very_low) and/or cap high LOD triangles on .ydr drawables.

args: folder, files (XML names), out, med (ratio), low (ratio), vlow (ratio, 0=skip), max_tris (int or 0), force (bool)
Preserves materials, UVs, vertex colours (Colour0), and embedded collision bounds.
"""
from pathlib import Path

import bmesh
import bpy
from forge_bl import args, done
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import barycentric_transform

MIN_TRIS = 24
KEEP_AREA = 0.6  # of what a material covered
KEEP_ALPHA = 0.12  # its mean vertex alpha may move by this much
KEEP_GAP = 0.05  # this much of its surface may have nothing near it any more
STRAY = 0.05  # this much of the new surface may lie where the old one has none
NEAR = 0.015  # of the size of the part: farther away is a hole
LIGHTER = 0.85  # a level beside those of the author has to be lighter than this times the one before
LIGHTER_AT_ALL = 0.97


def load(name: str):
    before = set(bpy.data.objects)
    bpy.ops.sollumz.import_assets(
        directory=args["folder"],
        files=[{"name": name}],
        use_custom_settings=True,
        textures_mode="IMPORT_DIR",
    )
    tops = [o for o in bpy.data.objects if o not in before and o.parent is None]
    if len(tops) != 1:
        raise RuntimeError(f"Sollumz opened {len(tops)} objects from {name}")
    return tops[0]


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


def capped(obj, src_me, want: int):
    """At most `want` triangles, as near as it goes without losing a material: what is saved from vanishing is taken off the rest."""
    ratio = want / tris_of(src_me)
    for _ in range(5):
        me = thinned(obj, src_me, ratio, "highcap", set(), least=0.05, alpha=2.0, gap=2.0)
        if tris_of(me) <= want * 1.01:
            break
        ratio *= 0.97 * want / tris_of(me)
    return me


def weigh(meshes: dict) -> int:
    return sum(tris_of(me) for me in meshes.values())


def process_drawable(top) -> dict:
    """A level belongs to the whole model: one the file has stays as it is, with every part it leaves out, unless `force` is given."""
    cap, force = int(args.get("max_tris", 0) or 0), bool(args.get("force", False))
    added, replaced, skipped, kept, thin, before, after = [], [], 0, {}, set(), {}, {}
    slots = {}
    for o in (top, *top.children_recursive):
        if o.type == "MESH" and "bound" not in getattr(o, "sollum_type", "").lower() and getattr(o, "sz_lods", None) is not None:
            slot = next((s for n in ("high", "very_high") if (s := getattr(o.sz_lods, n, None)) is not None and s.mesh is not None), None)
            if slot is not None:
                slots[o] = slot
    level = {o: s.mesh for o, s in slots.items()}
    before["high"] = total = weigh(level)
    if 0 < cap < total:
        small = {o for o, me in level.items() if tris_of(me) <= MIN_TRIS}
        rest = sum(tris_of(level[o]) for o in small)
        share = max(0.0, cap - rest) / ((total - rest) or 1)
        for o in [o for o in level if o not in small]:
            full = level[o]
            me = level[o] = slots[o].mesh = o.data = capped(o, full, max(MIN_TRIS, int(tris_of(full) * share)))
            now, bare = look_of(me), gaps(full, me)
            for m, (area, _) in look_of(full).items():  # the number asked for counts; what is hardly there any more is named
                if area and (now.get(m, (0, 0))[0] < KEEP_AREA * area or bare.get(m, 0) > 0.25):
                    thin.add(name_of(full, m))
        replaced.append("high")
    after["high"] = base = heavy = weigh(level)
    source, authored = level, False  # `source` is thinned, `level` is the one before, `heavy` its triangles
    for name, part, usual in (("medium", args.get("med", 0.5), 0.5), ("low", args.get("low", 0.2), 0.2), ("very_low", args.get("vlow", 0.0), 0.1)):
        part, old = float(part), {o: me for o in slots if (me := getattr(getattr(o.sz_lods, name, None), "mesh", None)) is not None}
        if old:
            before[name] = weigh(old)
        over = bool(old) and "high" in replaced and before[name] > LIGHTER * heavy  # --max-tris made the level before it lighter
        if old and not over and (not force or part <= 0):
            source, level, heavy, authored = old, old, before[name], True
            after[name] = heavy
            continue
        if part <= 0 and not over:
            continue
        want = base * (part or usual)
        if not old and (total <= MIN_TRIS * 2 or want > (LIGHTER if authored else 1) * heavy):
            skipped += 1
            continue
        if want > heavy:
            want = heavy * 0.5
        whole, names, made = weigh(source), set(), {}
        for o in level:  # a part that is gone in the level before does not come back
            src = source[o]
            goal = max(MIN_TRIS, int(tris_of(src) * want / whole))
            # A small part keeps its mesh: without one it would vanish where the rest changes to this level.
            made[o] = src.copy() if goal >= tris_of(src) else thinned(o, src, goal / tris_of(src), name, names, level[o])
        if weigh(made) > LIGHTER_AT_ALL * heavy:
            if not old:
                skipped += 1
                continue
            made = {o: me.copy() for o, me in level.items()}  # a level the file has must stay one
        if not old:  # no gap between the levels: a file cannot hold a low one without a medium one
            name = next(n for n in ("medium", "low", "very_low") if n not in after)
        for o in slots:
            if o in made or o in old:
                getattr(o.sz_lods, name).mesh = made.get(o)
        kept[name] = names
        level, heavy = made, weigh(made)
        after[name] = heavy
        (replaced if old else added).append(name)
    return {"before": before, "after": after, "lods_added": added, "lods_replaced": replaced, "not_needed": [n for n in ("medium", "low", "very_low") if n not in after][:skipped],
            "kept_whole": {k: sorted(v) for k, v in kept.items() if v}, "thin": sorted(thin)}


def main():
    out = Path(args["out"])
    out.mkdir(parents=True, exist_ok=True)
    # Clean scene and process each drawable in isolation to avoid name collisions
    summary = {}
    for name in args["files"]:
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        for me in list(bpy.data.meshes):
            if me.users == 0:
                bpy.data.meshes.remove(me)
        try:
            top = load(name)
            summary[name.removesuffix(".xml")] = process_drawable(top)
        except Exception as e:  # one odd model does not stop a folder
            summary[name.removesuffix(".xml")] = {"error": f"{type(e).__name__}: {e}"[:300]}
            continue
        bpy.ops.object.select_all(action="DESELECT")
        for o in (top, *top.children_recursive):
            o.hide_set(False)
            o.select_set(True)
        bpy.context.view_layer.objects.active = top
        bpy.ops.sollumz.export_assets(
            directory=str(out),
            direct_export=True,
            use_custom_settings=True,
            target_formats={"CWXML"},
            target_versions={"GEN8"},
            limit_to_selected=True,
        )
    done({"summary": summary, "files": sorted(p.name for p in out.glob("*.xml"))})


main()
