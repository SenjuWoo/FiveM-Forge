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


def thinned(obj, src_me, ratio: float, suffix: str, kept: set, before=None, least=KEEP_AREA, alpha=KEEP_ALPHA):
    """Decimated, but no material may be eaten: collapsing takes flat things first (decals, signs, leaves, panes) and the soft edge
    or glow that vertex alpha draws, and then a hole shows where the model changes to this level. Those get more triangles,
    and at last the ones of the level before (`before`, else the high one)."""
    me, was = decimate_copy(obj, src_me, ratio, suffix), look_of(src_me)
    before = before or src_me

    def eaten(now, of) -> set:
        return {m for m in of if was[m][0] > 0 and (now.get(m, (0, 0))[0] < least * was[m][0] or abs(now[m][1] - was[m][1]) > alpha)}
    bad = eaten(look_of(me), was)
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
            if not eaten(look_of(tried), {m}):
                some = tried
                break
        if some is last:
            slot = src_me.materials[m] if m < len(src_me.materials) else None
            kept.add(slot.name if slot else str(m))
        parts.append(some)
    return joined(parts, f"{src_me.name}_{suffix}")


def process_drawable(top) -> dict:
    med_r = float(args.get("med", 0.5))
    low_r = float(args.get("low", 0.2))
    vlow_r = float(args.get("vlow", 0.0))
    max_tris = int(args.get("max_tris", 0) or 0)
    force = bool(args.get("force", False))

    added, kept, thin = [], {}, set()
    before_tris = {}
    after_tris = {}
    meshes = [
        o for o in (top, *top.children_recursive)
        if o.type == "MESH" and "bound" not in getattr(o, "sollum_type", "").lower()
    ]
    total = 0  # --max-tris is for the whole model, however many meshes it has
    for o in meshes:
        slots = getattr(o, "sz_lods", None)
        slot = getattr(slots, "high", None)
        if slots is not None and (slot is None or slot.mesh is None):
            slot = getattr(slots, "very_high", None)
        if slot is not None and slot.mesh is not None:
            total += tris_of(slot.mesh)
    for o in meshes:
        lods = getattr(o, "sz_lods", None)
        if lods is None:
            continue
        high = getattr(lods, "high", None)
        if high is None or high.mesh is None:
            vhigh = getattr(lods, "very_high", None)
            if vhigh is not None and vhigh.mesh is not None:
                high = vhigh
            else:
                continue
        src_me = high.mesh
        base_tris = tris_of(src_me)
        before_tris["high"] = before_tris.get("high", 0) + base_tris
        if 0 < max_tris < total and base_tris > MIN_TRIS:
            ratio = max(MIN_TRIS / base_tris, max_tris / total)
            full, was = src_me, look_of(src_me)
            # the number asked for counts, but nothing goes entirely, and what is hardly there any more is named
            src_me = thinned(o, full, ratio, "highcap", kept.setdefault("high", set()), least=0.05, alpha=2.0)
            now = look_of(src_me)
            for m, (area, _) in was.items():
                if area and now.get(m, (0, 0))[0] < KEEP_AREA * area:
                    slot = full.materials[m] if m < len(full.materials) else None
                    thin.add(slot.name if slot else str(m))
            high.mesh = src_me
            o.data = src_me
            base_tris = tris_of(src_me)
            if "high(capped)" not in added:
                added.append("high(capped)")
        after_tris["high"] = after_tris.get("high", 0) + base_tris

        last = src_me
        for lvl, r in (("medium", med_r), ("low", low_r), ("very_low", vlow_r)):
            slot = getattr(lods, lvl, None)
            if slot is None or (r <= 0.0 and slot.mesh is None):
                continue
            if slot.mesh is not None:
                before_tris[lvl] = before_tris.get(lvl, 0) + tris_of(slot.mesh)
                if not force or r <= 0.0:
                    after_tris[lvl] = after_tris.get(lvl, 0) + tris_of(slot.mesh)
                    last = slot.mesh
                    continue
            if total <= MIN_TRIS * 2:
                continue
            target_tris = max(MIN_TRIS, int(base_tris * r))
            # A small part keeps its mesh: without one it would vanish where the rest changes to this level.
            me = src_me.copy() if target_tris >= base_tris else thinned(o, src_me, target_tris / base_tris, lvl, kept.setdefault(lvl, set()), last)
            last = me
            slot.mesh = me
            after_tris[lvl] = after_tris.get(lvl, 0) + tris_of(me)
            if lvl not in added:
                added.append(lvl)

    return {"before": before_tris, "after": after_tris, "lods_added": added, "kept_whole": {k: sorted(v) for k, v in kept.items() if v}, "thin": sorted(thin)}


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
        top = load(name)
        summary[name.removesuffix(".xml")] = process_drawable(top)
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
