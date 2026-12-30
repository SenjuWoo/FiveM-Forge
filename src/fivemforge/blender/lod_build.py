"""Generate missing LOD levels (medium, low, optional very_low) and/or cap high LOD triangles on .ydr drawables.

args: folder, files (XML names), out, med (ratio), low (ratio), vlow (ratio, 0=skip), max_tris (int or 0), force (bool)
Preserves materials, UVs, vertex colours (Colour0), and embedded collision bounds.
"""
from pathlib import Path

import bpy
from forge_bl import args, done
from thin import KEEP_AREA, gaps, look_of, name_of, thinned, tris_of

MIN_TRIS = 24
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
