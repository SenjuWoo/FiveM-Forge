"""map info: what is in a map or an interior, as numbers and as a plan seen from above.

The plan of an interior is cut out of its collision 1.2 m above each floor, so walls, doorways and stairs are where the game has them.
"""
from __future__ import annotations

import math
from collections import Counter

from . import bounds, geo, meta, models
from .canvas import Canvas
from .check import Loaded

ROOMS = [(205, 224, 247), (214, 238, 208), (252, 226, 200), (232, 214, 243), (253, 243, 190), (204, 236, 233), (248, 211, 220), (222, 222, 210)]
INK, WALL, GRID, PROP, DOOR, GLASS, EXIT = (30, 34, 40), (52, 58, 66), (232, 234, 236), (120, 128, 138), (196, 84, 30), (32, 110, 200), (20, 140, 70)


def _r(p, n=2) -> list:
    return [round(c, n) + 0.0 for c in p]


def dims(files: Loaded, model: str) -> tuple | None:
    h = meta.name_hash(model)
    for _, m in files.types.values():
        for a in m["archetypes"]:
            if meta.name_hash(a["name"]) == h:
                return a["bbMin"], a["bbMax"]
    d = models.find(model)
    return (d["lo"], d["hi"]) if d else None


# ---- numbers -----------------------------------------------------------------------------------------------------------------

def interior(a: dict, full: bool = False) -> dict:
    rooms = a["rooms"]
    name = [r["name"] for r in rooms]
    out = {"interior": a["name"], "entities": len(a["entities"]), "models": len({e["archetypeName"] for e in a["entities"]}),
           "rooms": [{"index": i, "name": r["name"], "size": _r(geo.sub(r["bbMax"], r["bbMin"]), 1), "floor_z": round(r["bbMin"][2], 2),
                      "entities": len(r["attachedObjects"]),
                      "timecycle": r["timecycleName"], "flags": r["flags"]} for i, r in enumerate(rooms) if i][: None if full else 16], "portals": []}
    for i, p in enumerate(a["portals"][: None if full else 24]):
        c = [q[:3] for q in p["corners"]]
        if len(c) != 4:
            continue
        wide, high = sorted((math.dist(c[0], c[1]), math.dist(c[1], c[2])), key=lambda x: x)
        out["portals"].append({"index": i, "from": name[p["roomFrom"]] if p["roomFrom"] < len(rooms) else p["roomFrom"],
                               "to": name[p["roomTo"]] if p["roomTo"] < len(rooms) else p["roomTo"],
                               "size": [round(wide, 2), round(high, 2)], "at": _r(geo.scale(geo.add(geo.add(c[0], c[1]), geo.add(c[2], c[3])), 0.25)),
                               "flags": p["flags"],
                               **({"holds": [a["entities"][x]["archetypeName"] for x in p["attachedObjects"] if x < len(a["entities"])]}
                                  if p["attachedObjects"] else {})})
    if a["entitySets"]:
        out["entity_sets"] = {s["name"]: len(s["entities"]) for s in a["entitySets"][: None if full else 20]}
    more = {"rooms": len(rooms) - 1 - len(out["rooms"]), "portals": len(a["portals"]) - len(out["portals"]),
            "sets": len(a["entitySets"]) - len(out.get("entity_sets", {}))}
    if any(more.values()):
        out["not_shown"] = {k: v for k, v in more.items() if v}
    return out


def ymap(m: dict, full: bool = False) -> dict:
    count = Counter(e["archetypeName"] for e in m["entities"])
    out = {"name": m["name"], "entities": len(m["entities"]),
           "middle": _r(geo.scale(geo.add(m["entitiesExtentsMin"], m["entitiesExtentsMax"]), 0.5), 1),
           "size": _r(geo.sub(m["entitiesExtentsMax"], m["entitiesExtentsMin"]), 1), "flags": m["flags"], "contentFlags": m["contentFlags"],
           "models": len(count),
           "most_used": dict(count.most_common(None if full else 12))}
    for key, label in (("carGenerators", "cars"), ("timeCycleModifiers", "timecycle_boxes"), ("boxOccluders", "occluders"),
                       ("occludeModels", "occluder_models")):
        if m[key]:
            out[label] = len(m[key])
    if m["parent"]:
        out["parent"] = m["parent"]
    for e in m["entities"]:
        if e["_type"] == "CMloInstanceDef":
            out["interior"] = {"name": e["archetypeName"], "at": _r(e["position"], 3),
                               "heading": round(geo.heading(geo.world(e["rotation"], mlo=True)), 1),
                               "on_by_default": e["defaultEntitySets"]}
    return out


def info(files: Loaded, full: bool = False) -> dict:
    out: dict = {}
    interiors = [a for _, m in files.types.values() for a in m["archetypes"] if a["_type"] == "CMloArchetypeDef"]
    if interiors:
        out["interiors"] = [interior(a, full) for a in interiors[: None if full else 2]]
        if len(interiors) > 2 and not full:
            out["more_interiors"] = {"count": len(interiors) - 2, "names": [a["name"] for a in interiors[2:42]]}
    maps = [m for _, m in files.maps.values()]
    if maps:
        out["ymaps"] = [ymap(m, full) for m in maps[: None if full else 6]]
        if len(maps) > 6 and not full:
            out["more_ymaps"] = {"count": len(maps) - 6, "names": [m["name"] for m in maps[6:40]]}
    own = [a for _, m in files.types.values() for a in m["archetypes"] if a["_type"] != "CMloArchetypeDef"]
    if own:
        out["models"] = [{"name": a["name"], "size": _r(geo.sub(a["bbMax"], a["bbMin"])), "lod": round(a["lodDist"]),
                          **({"door": True} if a["flags"] & 1 << 26 else {})} for a in own[: None if full else 14]]
        if len(own) > 14 and not full:
            out["more_models"] = len(own) - 14
    if files.bounds:
        out["collision"] = [{"file": n, "parts": len(b["parts"]), "polygons": sum(p.polygons for p in b["parts"]),
                             "size": _r(geo.sub(b["hi"], b["lo"]), 1),
                             "materials": sorted({s.material for p in b["parts"] for s in p.surfaces})[:10]}
                            for n, (_, b) in list(files.bounds.items())[: None if full else 4]]
    return out


# ---- pictures ------------------------------------------------------------------------------------------------------------------

class Sheet:
    """A canvas with a scale: world metres to pixels, north up."""

    def __init__(self, canvas: Canvas, x: float, y: float, wide: float, high: float, lo, hi):
        self.c, self.lo, self.hi = canvas, lo, hi
        self.k = min(wide / max(hi[0] - lo[0], 0.1), high / max(hi[1] - lo[1], 0.1))
        self.x = x + (wide - (hi[0] - lo[0]) * self.k) / 2
        self.y = y + (high + (hi[1] - lo[1]) * self.k) / 2

    def p(self, p) -> tuple:
        return self.x + (p[0] - self.lo[0]) * self.k, self.y - (p[1] - self.lo[1]) * self.k

    def grid(self):
        span = max(self.hi[0] - self.lo[0], self.hi[1] - self.lo[1])
        step = next(s for s in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 5000) if span / s <= 14 or s == 5000)
        for axis in (0, 1):
            v = math.ceil(self.lo[axis] / step) * step
            while v <= self.hi[axis]:
                a, b = ((v, self.lo[1]), (v, self.hi[1])) if axis == 0 else ((self.lo[0], v), (self.hi[0], v))
                self.c.line(self.p(a), self.p(b), GRID)
                x, y = self.p(a)
                self.c.text(x if axis == 0 else x - 30, y + 12 if axis == 0 else y, f"{v:g}", (150, 154, 160), 1, centred=True)
                v += step

    def box(self, lo, hi, pos, q, colour, width=1.0, fill=None):
        ring = [self.p(geo.add(pos, geo.rotate(q, (x, y, 0.0)))) for x, y in ((lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1]))]
        if fill:
            self.c.polygon(ring, fill)
        self.c.outline(ring, colour, width)


def picture(files: Loaded, out) -> dict | None:
    """The first interior, or else all ymaps together."""
    interiors = [a for _, m in files.types.values() for a in m["archetypes"] if a["_type"] == "CMloArchetypeDef"]
    if interiors:
        return _interior(files, interiors[0], out)
    maps = [m for _, m in files.maps.values() if m["entities"] or m["carGenerators"]]
    return _maps(files, maps, out) if maps else None


def levels(a: dict) -> list[tuple]:
    """[(floor z, [room index])], rooms whose floors are less than a metre apart together."""
    rows = sorted((r["bbMin"][2], i) for i, r in enumerate(a["rooms"]) if i)
    out: list = []
    for z, i in rows:
        if out and z - out[-1][0] < 1.0:
            out[-1][1].append(i)
        else:
            out.append((z, [i]))
    return out


def _slice(part, z) -> list:
    """Lines where the triangles of a collision part cross a height."""
    out = []
    v = part.vertices
    for a, b, c, _ in part.triangles:
        pts = []
        for p, q in ((v[a], v[b]), (v[b], v[c]), (v[c], v[a])):
            if (p[2] > z) != (q[2] > z):
                f = (z - p[2]) / (q[2] - p[2])
                pts.append((p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f))
        if len(pts) == 2:
            out.append(pts)
    return out


def _interior(files: Loaded, a: dict, out) -> dict:
    physics = {meta.name_hash(a["physicsDictionary"]), meta.name_hash(a["name"])}
    parts = []
    for stem, (path, _) in files.bounds.items():
        if meta.name_hash(stem) in physics or len(files.bounds) == 1:
            parts = bounds.load(path)["parts"]
    floors = levels(a)
    points = [q for r in a["rooms"][1:] for q in (r["bbMin"], r["bbMax"])]
    lo, hi = geo.bounds(points)
    lo, hi = (lo[0] - 1, lo[1] - 1), (hi[0] + 1, hi[1] + 1)
    shown = floors[:4]
    cols = 1 if len(shown) == 1 else 2
    cw = 1200 if cols == 1 else 900
    ch = round(min(max((cw - 80) * (hi[1] - lo[1]) / (hi[0] - lo[0]), 260), cw * 0.9)) + 70
    c = Canvas(cw * cols, (ch + 40) * math.ceil(len(shown) / cols), (255, 255, 255))
    for n, (z, rooms) in enumerate(shown):
        ox, oy = (n % cols) * cw, (n // cols) * (ch + 40)
        s = Sheet(c, ox + 50, oy + 40, cw - 80, ch - 70, lo, hi)
        s.grid()
        c.text(ox + 12, oy + 10,
               f"{a['name']}  floor at z {z:.2f}" + (f"  ({len(floors)} levels, {len(shown)} shown)" if len(floors) > 4 and n == 0 else ""), INK, 2)
        for i in rooms:
            r, colour = a["rooms"][i], ROOMS[(i - 1) % len(ROOMS)]
            drawn = False
            for p in parts:
                for t in p.triangles:
                    if t[3] < len(p.surfaces) and p.surfaces[t[3]].room == i:
                        q = [p.vertices[k] for k in t[:3]]
                        if max(x[2] for x in q) < r["bbMin"][2] + 1.0 and geo.normal(q)[2] > 1e-6:
                            c.polygon([s.p(x) for x in q], colour)
                            drawn = True
            if not drawn:
                s.box(r["bbMin"], r["bbMax"], (0, 0, 0), geo.IDENTITY, (150, 160, 170), 1, colour)
        top = z + 3.0
        for e in a["entities"]:
            d = dims(files, e["archetypeName"])
            if not d or not z - 0.2 <= e["position"][2] + d[0][2] < top or d[1][2] - d[0][2] < 0.02 or e["position"][2] + d[0][2] > z + 2.2:
                continue
            size = geo.sub(d[1], d[0])
            if max(size[:2]) < 6:  # the shells of the rooms are entities too
                s.box(*d, e["position"], geo.world(e["rotation"]), PROP, 1)
        for p in parts:
            for x, y in _slice(p, z + 1.2):
                c.line(s.p(x), s.p(y), WALL, 3)
        for i, p in enumerate(a["portals"]):
            q = [x[:3] for x in p["corners"]]
            if len(q) != 4 or not {p["roomFrom"], p["roomTo"]} & set(rooms):
                continue
            low, high = min(x[2] for x in q), max(x[2] for x in q)
            if high - low > 0.3:
                ends = max(((x, y) for x in q for y in q), key=lambda e: math.dist(e[0][:2], e[1][:2]))
                colour = DOOR if p["attachedObjects"] else GLASS if low > z + 0.3 else EXIT
                c.line(s.p(ends[0]), s.p(ends[1]), colour, 5)
                mid = s.p(geo.scale(geo.add(*ends), 0.5))
            else:
                c.outline([s.p(x) for x in q], EXIT, 2)
                mid = s.p(geo.scale(geo.add(q[0], q[2]), 0.5))
            c.text(mid[0], mid[1] - 11, str(i), INK, 1, centred=True, paper=(255, 255, 255))
        for i in rooms:
            r = a["rooms"][i]
            x, y = s.p(geo.scale(geo.add(r["bbMin"], r["bbMax"]), 0.5))
            size = geo.sub(r["bbMax"], r["bbMin"])
            label = f"{i} {r['name']}"
            c.text(x, y - 8, label[:int(max(size[0] * s.k / 6, 9))], INK, 2 if size[0] * s.k > len(label) * 12 + 10 else 1, centred=True)
            c.text(x, y + 10, f"{size[0]:.1f} x {size[1]:.1f} m", (90, 96, 104), 1, centred=True)
    return {"file": c.save(out), "scale": "north up, metres; thick lines are walls 1.2 m above the floor",
            "portals": "orange = holds a door, blue = window, green = open"}


def _maps(files: Loaded, maps: list, out) -> dict:
    boxes, cars = [], []
    for m in maps:
        for e in m["entities"]:
            d = dims(files, e["archetypeName"])
            boxes.append((e, *(d or ((-0.3, -0.3, 0), (0.3, 0.3, 0)))))
        cars += m["carGenerators"]
    points = [p for e, lo, hi in boxes
              for p in geo.world_box(lo, hi, e["position"],
                                     geo.world(e["rotation"], mlo=e["_type"] == "CMloInstanceDef"))] + [c["position"] for c in cars]
    lo, hi = geo.bounds(points)
    pad = max(hi[0] - lo[0], hi[1] - lo[1], 4) * 0.05
    c = Canvas(1300, 1000)
    s = Sheet(c, 60, 40, 1190, 900, (lo[0] - pad, lo[1] - pad), (hi[0] + pad, hi[1] + pad))
    s.grid()
    c.text(12, 10, f"{maps[0]['name']}" + (f" and {len(maps) - 1} more" if len(maps) > 1
                                           else "") + f"  {len(boxes)} entities, z {lo[2]:.1f} to {hi[2]:.1f}", INK, 2)
    colours = {n: ROOMS[i % len(ROOMS)] for i, (n, _) in enumerate(Counter(e["archetypeName"] for e, _, _ in boxes).most_common())}
    for e, a, b in sorted(boxes, key=lambda x: x[0]["position"][2]):
        s.box(a, b, e["position"], geo.world(e["rotation"]), WALL, 1, colours[e["archetypeName"]])
    for g in cars:
        x, y = g["orientX"], g["orientY"]
        n = max(math.hypot(x, y), 1e-6)
        d, side, p = (x / n, y / n), (y / n, -x / n), g["position"]
        c.polygon([s.p((p[0] + d[0] * u + side[0] * v, p[1] + d[1] * u + side[1] * v))
                   for u, v in ((2.4, 0), (1.4, 1), (-2.3, 1), (-2.3, -1), (1.4, -1))], EXIT)
    placed: list = []
    for e, a, b in sorted(boxes, key=lambda x: -math.dist(x[1], x[2])):
        x, y = s.p(e["position"])
        text = e["archetypeName"][:26]
        wide = len(text) * 6
        if len(placed) < 60 and not any(abs(x - u) < (wide + w) / 2 + 4 and abs(y - v) < 11 for u, v, w in placed):
            c.text(x, y, text, INK, 1, centred=True, paper=(255, 255, 255))
            placed.append((x, y, wide))
    return {"file": c.save(out), "scale": "north up, world coordinates in metres; green arrows are parked cars"}
