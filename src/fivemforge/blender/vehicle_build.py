"""Turns any model file into a GTA vehicle fragment: understands its parts, places the bones, writes levels of detail, materials and collision.

args: file (None = the generated car), name, out (folder), kind (car, bike, trailer, boat), skeletons (knowledge/data/vehicle_skeleton.json),
inspect (only say what was understood), pieces (path of a picture with a number on every part), forward, up, length, parts {object: kind},
paint and paint2 [material names], dials (a row of vehicle_dials.json), triangles, texture, directx, plan and lightbar (generated car).
Writes <name>.yft.xml, <name>_hi.yft.xml and PNG textures into `out`. One step per file: vehicle_read opens the model, _what names its parts,
_place turns and scales it, _assign gives every triangle a bone, _bones places them, _look makes the materials, _levels the meshes,
_solid the collision, _frame holds the result.
"""

from collections import Counter, defaultdict

import bpy
import numpy as np
from forge_bl import args, done
from vehicle_assign import assign
from vehicle_base import KIND, LODS, NAME, OUT, connected, decided, notes, select, use_skeleton
from vehicle_bones import chassis_at, skeleton, solid_bones
from vehicle_frame import Fragment
from vehicle_levels import Levels, Mesher, drum, far_pieces, far_shape, light, outline, outside, points_of
from vehicle_look import Materials
from vehicle_place import scale, turn, wheels
from vehicle_read import Soup, load, number
from vehicle_solid import collisions, hull, riders
from vehicle_tone import shuts, tones
from vehicle_what import classes, kinds


def budgets(total):
    hi = min(total, args["triangles"])
    high = min(hi, max(0.35 * hi, min(0.7 * hi, 12000), 2500))  # a simple model has nothing to give away
    medium = min(high, max(0.35 * high, 1200))
    low = min(medium, max(0.12 * high, 600))
    return {"very_high": hi, "high": high, "medium": medium, "low": low, "very_low": min(max(0.07 * high, 400), 900, 0.8 * low)}


def understand():
    """-> (triangles with bone and class, wheels, doors, class per material)"""
    load(args.get("file"))
    s = Soup()
    s.weld()
    number(s, args.get("parts") or {})
    kind = kinds(s)
    skip = np.array([k == "skip" for k in kind])[s.O]
    if skip.all():
        raise ValueError("every object of the file is left out by its name")
    if skip.any():
        notes.append("left out: " + ", ".join(c[0] for c, k in zip(s.objects, kind) if k == "skip"))
        s.keep(~skip)
    turn(s, kind)
    scale(s)
    s.weld()
    cls = classes(s, kind)
    try:
        wheel = wheels(s, kind)
    except ValueError:
        if not args.get("pieces"):
            raise
        s.part = np.full(len(s.P), "bodyshell", dtype=object)  # the numbers are there to say which parts the wheels are
        return s, {}, {}, cls
    if KIND == "car" and len(wheel) > 4:
        use_skeleton("truck")
    move = -chassis_at(s, wheel)
    s.move(move)
    for w in wheel.values():
        w["centre"] = w["centre"] + move
    return s, wheel, assign(s, kind, cls, wheel), cls


def thinned(s, body, levels):
    """What the close-up model gave up for the limit, and the limit that would have kept it. None: nothing."""
    kept = {True: levels.share["very_high"][True], False: levels.share["very_high"][False]}
    gone = Counter()
    for side, share in kept.items():
        for o, n in Counter(s.O[body & (levels.skin == side)].tolist()).items():
            gone[s.objects[o][0]] += n * (1 - share)
    lost = [(name, round(n)) for name, n in gone.most_common(8) if n >= 1]
    if not lost:
        return None
    return {"kept_outside": round(kept[True], 3), "kept_inside_and_below": round(kept[False], 3), "fewer_triangles": dict(lost), "whole_with": int(body.sum())}


def loose(s):
    """(number of the loose piece, its size) per triangle."""
    piece = connected(s.V)
    lows, highs = np.full((piece.max() + 1, 3), np.inf), np.full((piece.max() + 1, 3), -np.inf)
    np.minimum.at(lows, piece, s.P.min(1))
    np.maximum.at(highs, piece, s.P.max(1))
    return piece, np.linalg.norm(highs - lows, axis=1)[piece]


def wheel_models(frag, s, wheel, mats, mesher):
    """One mesh serves all wheels; the rear gets its own when it differs, as it always does on a bike."""
    names = list(wheel)
    first = "wheel_lf" if "wheel_lf" in wheel else "wheel_lr"
    a, b = wheel[first], wheel["wheel_lr"]
    differs = abs(b["radius"] / a["radius"] - 1) > 0.03 or abs(b["width"] / a["width"] - 1) > 0.06
    both = KIND == "bike" or first != "wheel_lr" and differs and not decided["wheels"].split(", ")[1].startswith("cut")
    for n in (first, "wheel_lr") if both else (first,):
        ids = np.flatnonzero(s.part == n)
        at = wheel[n]["centre"]
        caps = {"very_high": 9000, "high": 2500, "medium": 700}
        meshes = {k: mesher.build(f"{n}_{k}", ids, n, at, min(1, c / len(ids))) for k, c in caps.items()}
        soup = drum(s, ids, wheel[n])
        meshes["low"] = Mesher(soup, mats).build(f"{n}_low", np.arange(len(soup.P)), n, at, 1, True)
        frag.model(n + ".mesh", n, meshes, wheel=True)
    return names


def main():
    s, wheel, have, cls = understand()
    counts = Counter(s.part)
    if args.get("pieces"):
        from vehicle_pieces import draw

        return done(draw(s, args["pieces"]))
    report = {
        "kind": KIND,
        "decided": decided,
        "notes": notes,
        "triangles": len(s.part),
        "parts": dict(sorted(counts.items())),
        "objects": len(s.objects),
        "materials": {(m.name if m else "none"): c for m, c in zip(s.materials, cls)},
    }
    if wheel:
        front = wheel.get("wheel_lf") or wheel["wheel_lr"]
        report["wheel"] = {
            "count": len(wheel),
            "radius": round(front["radius"], 4),
            "width": round(front["width"], 4),
            "rear_radius": round(wheel["wheel_lr"]["radius"], 4),
        }
    if args.get("inspect"):
        names = defaultdict(set)
        for p, o in {(a, int(b)) for a, b in zip(s.part, s.O)}:
            names[p].add(s.objects[o][0])
        return done({**report, "from": {p: sorted(v)[:6] for p, v in sorted(names.items())}})
    OUT.mkdir(parents=True, exist_ok=True)
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    bones = skeleton(s, wheel, have)
    parts = [p for p in sorted(counts) if p not in wheel and not p.startswith("mod_col")]
    frag = Fragment(bones, solid_bones([p for p in counts if p not in wheel], bones, riders(args["skeletons"][KIND]["solid"])) | set(wheel))
    mats = Materials(s)
    seen = outside(s, np.arange(len(s.P)))
    shuts(s, seen)
    mesher = Mesher(s, mats)
    mesher.shade = tones(s, light(s), seen)
    body = np.isin(s.part, parts)
    wanted = budgets(int(body.sum()))
    piece, reach = loose(s)
    levels = Levels(s, mesher, wanted, body, piece, reach, seen, hull)
    made, near = Counter(), defaultdict(list)
    deck = None
    for p in parts:
        meshes = levels.part(p)
        if p == "bodyshell":
            far = far_pieces(s, seen, wanted["very_low"], piece, reach, wheel, hull) if KIND in ("bike", "trailer") else None
            far = far or far_shape(s, seen, wanted["very_low"], reach > 0.6)
            meshes["very_low"] = Mesher(far, mats, mesher).build("far", np.arange(len(far.P)), p, 0, 1, True)
            if KIND == "boat":
                deck = np.unique(far.P.reshape(-1, 3).round(4), axis=0, return_inverse=True)
        for lod, me in meshes.items():
            made[lod] += len(me.polygons)
            near[lod].append(me)
        frag.model(p + ".mesh", p, meshes)
    shapes = {lod: points_of(near[lod]) for lod in LODS[1:] if near[lod]}
    if wheel:
        wheel_models(frag, s, wheel, mats, mesher)
        rolling = s.P[np.isin(s.part, list(wheel))]
        shapes["very_low"] = np.concatenate([shapes["very_low"], rolling])  # the farthest shape has its wheels in it, the others next to it
        shapes = {k: v if k == "very_low" else np.concatenate([v, rolling]) for k, v in shapes.items()}
    collisions(frag, s, wheel, bones, (deck[0], deck[1].reshape(-1, 3)) if deck else None)
    files = mats.finish()
    bpy.context.view_layer.update()
    select(frag.root)
    bpy.ops.sollumz.export_assets(
        directory=str(OUT), direct_export=True, use_custom_settings=True, target_formats={"CWXML"}, target_versions={"GEN8"}, limit_to_selected=True
    )
    done(
        {
            **report,
            "bones": len(bones),
            "thinned": thinned(s, body, levels),
            "lods": {("hi" if k == "very_high" else k): v for k, v in made.items()},
            "outline": {k: outline(shapes["high"], v) for k, v in shapes.items() if k != "high"},
            "textures": files,
            "files": sorted(p.name for p in OUT.glob(f"{NAME}*.xml")),
        }
    )


main()
