"""Generate missing LOD levels (medium, low, optional very_low) and/or cap high LOD triangles on .ydr drawables.

args: folder, files (XML names), out, med (ratio), low (ratio), vlow (ratio, 0=skip), max_tris (int or 0), force (bool)
Preserves materials, UVs, vertex colours (Colour0), and embedded collision bounds.
"""
from pathlib import Path

import bpy
from forge_bl import args, done

MIN_TRIS = 24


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


def decimate_copy(obj, src_me, ratio: float, suffix: str):
    me = src_me.copy()
    me.name = f"{src_me.name}_{suffix}"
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
        new_me.calc_loop_triangles()
        return new_me
    finally:
        bpy.data.objects.remove(tmp, do_unlink=True)


def process_drawable(top) -> dict:
    med_r = float(args.get("med", 0.5))
    low_r = float(args.get("low", 0.2))
    vlow_r = float(args.get("vlow", 0.0))
    max_tris = int(args.get("max_tris", 0) or 0)
    force = bool(args.get("force", False))

    added = []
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
            src_me = decimate_copy(o, src_me, ratio, "highcap")
            high.mesh = src_me
            o.data = src_me
            base_tris = tris_of(src_me)
            if "high(capped)" not in added:
                added.append("high(capped)")
        after_tris["high"] = after_tris.get("high", 0) + base_tris

        for lvl, r in (("medium", med_r), ("low", low_r), ("very_low", vlow_r)):
            slot = getattr(lods, lvl, None)
            if slot is None or (r <= 0.0 and slot.mesh is None):
                continue
            if slot.mesh is not None:
                before_tris[lvl] = before_tris.get(lvl, 0) + tris_of(slot.mesh)
                if not force or r <= 0.0:
                    after_tris[lvl] = after_tris.get(lvl, 0) + tris_of(slot.mesh)
                    continue
            if total <= MIN_TRIS * 2:
                continue
            target_tris = max(MIN_TRIS, int(base_tris * r))
            # A small part keeps its mesh: without one it would vanish where the rest changes to this level.
            me = src_me.copy() if target_tris >= base_tris else decimate_copy(o, src_me, target_tris / base_tris, lvl)
            slot.mesh = me
            after_tris[lvl] = after_tris.get(lvl, 0) + tris_of(me)
            if lvl not in added:
                added.append(lvl)

    return {"before": before_tris, "after": after_tris, "lods_added": added}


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
