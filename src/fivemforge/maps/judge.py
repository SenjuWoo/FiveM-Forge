"""Rules of `map check` that look at more than one file: the building around an interior, the other copies of a collision, the shell as a whole.

    in_the_game(files)       # against the installed game: collision in every detail, far models, occluders, doorways that are shut
    inside(files, found)     # the interior itself: gaps between its walls, rooms heavier than nearly all of the game's own

Everything here is measured with straight lines through the triangles that are really in the files. Without the index of the game
`in_the_game` says nothing: it cannot know.
"""
from __future__ import annotations

import math
from collections import Counter
from functools import lru_cache
from pathlib import Path

from .. import place, vanilla
from ..util import KNOWLEDGE, load_json
from . import blind, bounds, drawn, geo, meta, models, occluders, twins
from .findings import SUNK, Finding, some, spot
from .rays import Tree
from .site import _every, skin

DOWN = (0.0, 0.0, -1.0)
TALL = 1.75        # what a person needs to walk through
MOST = 250_000     # triangles of an interior that are still looked at: about ten seconds
SMALL = 2.5        # metres: a model below this size closes no wall
GAP = 0.004        # share of looks that may slip through before it is worth a word


def everything(files, found: dict) -> list[Finding]:
    """`files` as check.load reads them, `found` as check.files lists them."""
    return [*in_the_game(files), *inside(files, found)]


# ---- against the installed game ---------------------------------------------------------------------------------------------------------

def in_the_game(files) -> list[Finding]:
    if not vanilla.ready():
        return []
    return [*other_details(files), *far_models(files), *occluded(files), *shut_doors(files)]


def _corners(t) -> tuple:
    return tuple(sorted(tuple(round(c, 2) for c in p) for p in t))


def opened(old: list, new: list, most: int = 6000) -> list[tuple]:
    """[(point, normal)] where the first set of triangles had a surface and the second has none."""
    have = {_corners(t) for t in new}
    lost = [t for t in old if _corners(t) not in have]
    if not lost:
        return []
    tree, out = Tree((t, 0) for t in new), []
    wide = max(0.3, math.sqrt(sum(geo.length(geo.normal(t)) for t in lost) / 2 / most))  # metres from point to point: a doorway in a long wall counts
    for t in lost:
        n = geo.unit(geo.normal(t))
        steps = max(1, round(max(math.dist(t[i], t[i - 1]) for i in range(3)) / wide))
        for i in range(steps):
            for k in range(steps - i):
                u, v = (i + 1 / 3) / steps, (k + 1 / 3) / steps
                p = tuple(a + (b - a) * u + (c - a) * v for a, b, c in zip(*t))
                if not tree.all(geo.sub(p, geo.scale(n, 0.05)), n, 0.1):
                    out.append((p, n))
    return out


def other_details(files) -> list[Finding]:
    """COL-HI: what was opened or taken away in one detail level of a collision and still stands in another."""
    out = []
    ours = {s: path for s, (path, _) in files.bounds.items() if path.suffix == ".ybn" and models.vanilla("ybn", s)}
    for stem, path in ours.items():
        level, _, plain = stem.rpartition("@")
        others = [f"{x}@{plain}" if x else plain for x in ("", "hi") if x != level]
        others = [o for o in others if models.vanilla("ybn", o)]
        if not others or level == "ma":
            continue
        game = place.extract("ybn", [stem, *others])
        gone = opened(list(skin(game[stem])), list(skin(path))) if stem in game else []
        for o in others if len(gone) > 3 else ():
            tree = Tree((t, 0) for t in skin(ours.get(o, game.get(o)))) if o in game else None
            still = [p for p, n in gone if tree and tree.all(geo.sub(p, geo.scale(n, 0.08)), n, 0.16)]
            if len(still) > max(3, len(gone) * 0.3):
                out.append(Finding("COL-HI", files.rel(path), f"what was taken out of {stem}.ybn at {spot(still[len(still) // 2])} is still solid in {o}.ybn"
                                   + ("" if o in ours else ", which is not streamed"),
                                   f"make the same change in {o}.ybn: `fivemforge map cut` and `map open` change every level"))
    return out


def far_models(files) -> list[Finding]:
    """MAP-FAR: an object went, the model that stands for it from afar did not."""
    out = []
    for stem, (path, m) in files.maps.items():
        if not models.vanilla("ymap", stem):
            continue
        game = place.extract("ymap", [stem]).get(stem)
        if game is None:
            continue
        before = meta.load(game)
        parent = models.title(before["parent"] or "").lower()
        linked = [e for e in before["entities"] if parent and e["flags"] & 8 and e["parentIndex"] >= 0]
        there = Counter((meta.name_hash(e["archetypeName"]), tuple(round(c) for c in e["position"])) for e in m["entities"] if e["position"][2] > SUNK)
        gone = [e for e in linked if not there[meta.name_hash(e["archetypeName"]), tuple(round(c) for c in e["position"])]]
        if not gone:
            continue
        above = files.maps[parent][1] if parent in files.maps else None
        if above is None:
            f = place.extract("ymap", [parent]).get(parent)
            above = meta.load(f) if f else None
        rows = {}
        for e in gone:
            far = above["entities"][e["parentIndex"]] if above and e["parentIndex"] < len(above["entities"]) else None
            if far and far["position"][2] > SUNK:
                rows.setdefault(e["parentIndex"], (far, []))[1].append(e)
        whole = [(far, es) for i, (far, es) in rows.items() if len(es) >= sum(e["parentIndex"] == i for e in linked)]
        if whole:
            names = some(f"{_name(es[0])} (as {_name(far)} from {es[0]['lodDist'] if es[0]['lodDist'] > 0 else (models.find(es[0]['archetypeName']) or {}).get('lod', 0):.0f} m)"
                         for far, es in whole)
            out.append(Finding("MAP-FAR", files.rel(path), f"taken away here, still seen from a distance: {names}; the far model is in {parent}.ymap",
                               f"stream {parent}.ymap too with that entity moved far below the map; never delete it, others are counted by their place in the list"))
        same = len(m["entities"]) >= len(before["entities"]) or all(e["parentIndex"] < 0 for e in gone)
        if not same and parent not in files.maps and not whole:
            out.append(Finding("MAP-FAR", files.rel(path), f"{len(gone)} objects with a far model were deleted, and {parent}.ymap still counts them: near by, the far "
                               f"model of {some(_name(far) for far, _ in rows.values())} may never go away",
                               "move them far below the map instead of deleting them: `fivemforge map build` with \"remove\" and \"vanilla\": \"auto\" does so"))
    return out


def _name(e: dict) -> str:
    return models.title(e["archetypeName"])


def _instances(files):
    """(file, entity, archetype) of every interior the maps here place."""
    inside = {meta.name_hash(a["name"]): a for _, m in files.types.values() for a in m["archetypes"] if a["_type"] == "CMloArchetypeDef"}
    for path, m in files.maps.values():
        for e in m["entities"]:
            if e["_type"] == "CMloInstanceDef" and meta.name_hash(e["archetypeName"]) in inside:
                yield path, e, inside[meta.name_hash(e["archetypeName"])]


def occluded(files) -> list[Finding]:
    """MAP-OCCLUDER: an unseen block of the game or of this resource stands in a room."""
    out = []
    for path, e, a in _instances(files):
        volumes = blind.volumes(e, a)
        found = list(blind.meeting(volumes, skip=files.maps))
        found += [n for n, (_, m) in files.maps.items() if (m["boxOccluders"] or m["occludeModels"]) and any(occluders.found(m, volumes))]
        if found:
            out.append(Finding("MAP-OCCLUDER", files.rel(path), f"an occluder of {some(f'{n}.ymap' for n in sorted(found))} stands in {a['name']}",
                               "fivemforge map occluders <this resource> --out <resource for the changed maps>"))
    return out


def shut_doors(files) -> list[Finding]:
    """COL-DOOR: a doorway to the outside with something solid of the building in it."""
    out = []
    for path, e, a in _instances(files):
        for i, p in enumerate(a["portals"]):
            way = walkable(p, a)
            if not way:
                continue
            foot, n, wide = way
            turn = geo.world(e["rotation"], mlo=True)
            foot, n = geo.add(e["position"], geo.rotate(turn, foot)), geo.rotate(turn, n)
            lo, hi = tuple(c - 3 for c in foot), tuple(c + 3 for c in foot)
            own = {s: f for s, (f, _) in files.bounds.items() if f.suffix == ".ybn"}
            rooms = {meta.name_hash(a["physicsDictionary"]), meta.name_hash(a["name"])}
            around = {**place.extract("ybn", twins.newest([x for x in _every("ybn", lo, hi) if "@" not in x and x not in place._boxes(place._home())["interiors"]]))}
            around = {s: own.get(s, f) for s, f in around.items()} | {s: f for s, f in own.items() if meta.name_hash(s) not in rooms and "@" not in s and not models.vanilla("ybn", s)}
            blocked = [s for s, f in around.items() if (box := _file_box(f)) and all(box[0][k] <= hi[k] and box[1][k] >= lo[k] for k in range(3))
                       and _blocked(Tree((t, 0) for t in skin(f)), foot, n, wide)]
            if blocked:
                out.append(Finding("COL-DOOR", files.rel(path), f"portal {i} of {a['name']} leads outside at {spot(foot)}, and {some(f'{b}.ybn' for b in blocked)} is solid there",
                                   "nobody gets through: cut the building open, fivemforge map cut <x y z before the wall> --out <resource>"))
    return out


def _file_box(path: Path):
    parts = bounds.load(path, detail=False)["parts"]
    return geo.bounds(p for x in parts for p in (x.lo, x.hi)) if parts else None


def walkable(p: dict, a: dict) -> tuple | None:
    """(foot, direction to the outside, width) of a portal somebody can walk out through: upright, at the floor, as high as a person."""
    if 0 not in (p["roomFrom"], p["roomTo"]) or len(p["corners"]) != 4 or p["flags"] & 2:
        return None
    c = [q[:3] for q in p["corners"]]
    lo, hi = geo.bounds(c)
    n = geo.unit(geo.normal(c[:3]))
    room = a["rooms"][p["roomFrom"] or p["roomTo"]]
    if hi[2] - lo[2] < TALL or abs(n[2]) > 0.3 or lo[2] > room["bbMin"][2] + 0.5 or math.dist(lo[:2], hi[:2]) < 0.6:
        return None
    foot = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2])
    return foot, n if p["roomTo"] == 0 else geo.scale(n, -1), math.dist(lo[:2], hi[:2])


def _blocked(tree: Tree, foot, n, wide: float) -> bool:
    """No straight way of a person's width through: at every place across the doorway something stands between knee and head."""
    side = geo.unit((-n[1], n[0], 0.0))
    start = geo.add(foot, geo.scale(n, 0.6))
    free = 0
    for k in range(9):
        across = geo.scale(side, (k / 8 - 0.5) * max(wide - 0.3, 0.1))
        free = 0 if any(tree.first(geo.add(geo.add(start, across), (0.0, 0.0, up)), geo.scale(n, -1), 1.2) for up in (0.5, 1.0, 1.6)) else free + 1
        if free * max(wide - 0.3, 0.1) / 8 >= 0.25:
            return False
    return True


# ---- the interior itself -----------------------------------------------------------------------------------------------------------------

def inside(files, found: dict) -> list[Finding]:
    """`found` are the files as check.files lists them."""
    out = []
    drawables = {meta.name_hash(n): f for n, f in found.get("ydr", {}).items() if f.suffix == ".ydr"}
    for path, m in files.types.values():
        for a in m["archetypes"]:
            if a["_type"] == "CMloArchetypeDef" and a["rooms"]:
                out += _interior(a, drawables, files.rel(path))
    return out


@lru_cache(maxsize=1)
def _limits() -> dict:
    return {what: row for per, what, *row in load_json(KNOWLEDGE / "data" / "interior-budgets.json")["rows"] if per == "room"}


def _interior(a: dict, drawables: dict, rel: str) -> list[Finding]:
    out, read, title = [], {}, models.title(a["name"])

    def of(e: dict):
        h = meta.name_hash(e["archetypeName"])
        if h not in read:
            read[h] = drawn.load(drawables[h]) if h in drawables else None
        return read[h]
    for r in a["rooms"][1:]:
        rows = [a["entities"][i] for i in r["attachedObjects"] if i < len(a["entities"])]
        known = [d for e in rows if (d := of(e))]
        counts = {"objects": len(rows), "triangles": sum(d.triangles for d in known), "lights": sum(d.lights for d in known),
                  "lights with shadow": sum(d.shadows for d in known)}
        over = {what: n for what, n in counts.items() if n > _limits()[what][2]}
        far = {what: n for what, n in over.items() if n > _limits()[what][3]}
        if over:
            text = ", ".join(f"{n:,} {what} ({'more than 99 of 100 rooms of the game have' if what in far else 'nine of ten rooms of the game have fewer than'} "
                             f"{_limits()[what][3 if what in far else 2]:,})" for what, n in over.items())
            out.append(Finding("MLO-ROOMBUDGET", rel, f"{title}, room {r['name']}: {text}", "split the room with a wall and a portal, share lamps, use props with "
                               "detail levels: fivemforge data interior-budgets", grade="warning" if far else ""))
    return out + gaps(a, of, rel, title)


def gaps(a: dict, of, rel: str, title: str) -> list[Finding]:
    """MLO-GAP: looks from the middle of every room in all directions. Each of them has to end at a surface, or go out through a portal."""
    triangles, whole = [], True
    for e in a["entities"]:
        d = of(e)
        if d is None:
            known = models.find(e["archetypeName"])
            whole = whole and bool(known) and max(b - a for a, b in zip(known["lo"], known["hi"])) < SMALL
            continue
        rows = [t for t, _ in drawn.placed({"entities": [e], "portals": []}, of)]
        if rows and max(b - a for a, b in zip(*geo.bounds(p for t in rows for p in t))) >= SMALL:
            triangles += rows
    if not triangles or not whole or len(triangles) > MOST:
        return []  # without every wall nobody can say
    tree = Tree((t, 0) for t in triangles)
    ways = [q for q in ([c[:3] for c in p["corners"]] for p in a["portals"] if 0 in (p["roomFrom"], p["roomTo"])) if len(q) == 4]
    exits = Tree((t, 0) for q in ways for t in ((q[0], q[1], q[2]), (q[0], q[2], q[3])))
    out = []
    for r in a["rooms"][1:]:
        seen, lost = 0, []
        for eye in _eyes(r, tree):
            for way in _directions():
                seen += 1
                hit = next((h for h in tree.all(eye, way, 200.0) if geo.dot(h.normal, way) < 0), None)
                if hit is None and not exits.first(eye, way, 200.0):
                    lost.append((eye, way))
        if seen and len(lost) / seen > GAP:
            eye, way = lost[len(lost) // 2]
            where = Counter(_word(w) for _, w in lost).most_common(1)[0][0]
            out.append(Finding("MLO-GAP", rel, f"{title}, room {r['name']}: {len(lost) / seen:.1%} of the looks from inside meet no wall, floor or ceiling, most of them "
                               f"{where}; one stands at {spot(eye)} and looks along {[round(c, 2) for c in way]}",
                               "close the shell there, turn walls that face the wrong way, or give a real opening its portal"))
    return out


def _eyes(r: dict, tree: Tree) -> list[tuple]:
    """Places in a room where somebody can stand."""
    lo, hi = r["bbMin"], r["bbMax"]
    out = []
    for u, v in ((0.5, 0.5), (0.25, 0.25), (0.75, 0.75), (0.25, 0.75), (0.75, 0.25)):
        p = (lo[0] + (hi[0] - lo[0]) * u, lo[1] + (hi[1] - lo[1]) * v, min(lo[2] + 1.6, (lo[2] + hi[2]) / 2 + 0.3))
        floor = tree.first(p, DOWN, p[2] - lo[2] + 0.35)  # lower is the roof of the next room, and the place stands outside
        if floor and floor.normal[2] > 0.5:
            out.append(p)
    return out


@lru_cache(maxsize=1)
def _directions() -> list[tuple]:
    """240 directions spread evenly."""
    out, n = [], 240
    for i in range(n):
        z = 1 - 2 * (i + 0.5) / n
        a, r = math.pi * (1 + 5 ** 0.5) * i, math.sqrt(1 - z * z)
        out.append((r * math.cos(a), r * math.sin(a), z))
    return out


def _word(way) -> str:
    return "upwards" if way[2] > 0.7 else "downwards" if way[2] < -0.7 else "to the " + ("east" if way[0] > 0 else "west") if abs(way[0]) > abs(way[1]) else \
        "to the " + ("north" if way[1] > 0 else "south")
