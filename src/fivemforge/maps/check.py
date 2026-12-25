"""The rules for maps, interiors and collision, used by `map check` and by `fivemforge check` (lint/maps.py registers them).

    for f in check(load(files(folder), folder)): f.rule, f.file, f.message, f.fix

Files are read directly, binary or XML, no converter needed. A rule fires only on what the game's own files never do: every one was run
over the vanilla interiors, instance maps, exterior maps and collision files, and over published interiors.
"""
from __future__ import annotations

import math
import re
import struct
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .. import budgets, rage
from ..util import ForgeError, joaat, read_text
from . import bounds, geo, meta, models

RULES = {
    "MAP-READ": ("error", "A map file cannot be read", "The game skips it or crashes on it."),
    "MAP-FIELD": ("error", "The XML of a map has an unknown field or value",
                  "Converters do not complain: the field gets its default, a collision flag list with one wrong name becomes empty."),
    "YTYP-NAME": ("info", "The name inside a ytyp with props differs from its file name",
                  "Tools write both equal. Prop packs with two names are in use, so look here only when the props of this file do not appear."),
    "MAP-NAME": ("error", "The name inside the ytyp of an interior differs from its file name",
                 "The game finds the file by the one and registers the other."),
    "YMAP-NAME": ("info", "The name inside a ymap differs from its file name",
                  "Renamed maps are in use and load: the file name counts. Look here only when nothing of this map appears."),
    "MAP-ROTATION": ("error", "A rotation that is no unit quaternion", "The model appears stretched or not at all."),
    "MAP-EXTENTS": ("error", "Entities lie outside the streaming extents of their ymap",
                    "They appear late or never, because the map is loaded by that box."),
    "MAP-HIERARCHY": ("error", "A LOD link between entities points nowhere", "The game reads an entity that does not exist."),
    "MAP-ORPHAN": ("info", "An entity without a parent is marked as if it had one",
                   "No game file does this; published maps do, and show their props. LODTYPES_DEPTH_ORPHANHD is the level for it."),
    "MAP-CONTENT": ("warning", "contentFlags do not match what is in the ymap", "The game uses them to decide when to load the map."),
    "MAP-MODEL": ("warning", "A placed model that is neither in the game nor on this server", "Nothing appears and nothing is logged."),
    "MAP-DOUBLE": ("info", "The same model twice at the same spot", "It costs twice, flickers, and doors in it cannot be controlled."),
    "MAP-MANIFEST": ("error", "The manifest lacks a line that maps need",
                     "Without this_is_a_map new maps and collision are not registered; without DLC_ITYP_REQUEST "
                     "or an entry in _manifest.ymf the models of a ytyp do not exist."),
    "MAP-PROXY": ("warning", "INTERIOR_PROXY_ORDER_FILE is obsolete",
                  "OneSync names interiors by location. Wrong lists cause odd crashes; Cfx advises to ship none."),
    "MAP-HEI": ("warning", "A game map is replaced that has a newer copy with the prefix hei_",
                "The game uses the hei_ file since the heists update. FiveM adds a streamed file without the prefix to it, it does not take its place."),
    "MAP-SIZE": ("warning", "A streamed file is too large", "The server warns above 16 MiB of memory: it stutters on every load. Near 48 models go missing and clients crash."),
    "MLO-LIMBO": ("error", "Room 0 of an interior is not limbo", "Room 0 stands for the outside. A real room there is never drawn right."),
    "MLO-ROOM": ("error", "Entities of an interior belong to no room, or to several", "They are invisible or flicker."),
    "MLO-INDEX": ("error", "An index in an interior points at nothing", "The game crashes or drops the interior."),
    "MLO-PORTAL": ("error", "A portal that cannot work", "Rooms behind it stay black, or are drawn from one side only."),
    "MLO-PORTALCOUNT": ("warning", "portalCount of a room is wrong", "The game's own files always hold the real number."),
    "MLO-EXITS": ("info", "numExitPortals of an interior is not the number of portals to the outside",
                  "The game's own files always hold it. Many published interiors leave 0 and still work."),
    "MLO-SET": ("error", "locations and entities of an entity set differ in number", "The game reads behind the end of the list."),
    "MLO-UNREACHED": ("info", "A room without any portal", "It is only drawn while the camera is inside it, and its lights leak."),
    "MLO-INSTANCE": ("error", "An interior is placed wrongly", "A ymap holds one interior and says so with 8 in contentFlags."),
    "MLO-COLLISION": ("error", "Collision and rooms of an interior do not match",
                      "The room number in the floor tells the game in which room somebody stands. Without collision players fall through."),
    "MLO-FLOOR": ("warning", "A room or a doorway of an interior without a floor",
                  "Players fall, or count as outside and see the room disappear. Of 435 rooms of the game two have no floor with their number, of 267 "
                  "doorways one has a hole between two floors."),
    "MLO-BUDGET": ("info", "An interior is heavier than nearly all of the game's own", "Frame rate and memory in it will suffer."),
    "MLO-ENHANCED": ("warning", "A new interior in a resource crashes the Enhanced client",
                     "Reproduced by several people and open: github.com/citizenfx/rfc/discussions/457. Replacing an interior the game has works, and "
                     "so does the shell as a prop."),
    "COL-ROOT": ("error", "A collision file whose root is no composite", "The game expects a composite in every map ybn."),
    "COL-FLAGS": ("error", "A collision part with no flags", "Nothing collides with it."),
    "COL-SIZE": ("info", "One collision mesh is very large",
                 "Every contact near it is tested against far more triangles than in the game's own files."),
}


@dataclass
class Finding:
    rule: str
    file: str
    message: str
    fix: str = ""

    @property
    def level(self) -> str:
        return RULES[self.rule][0]


def _some(rows, n: int = 4) -> str:
    rows = [str(r) for r in rows]
    return ", ".join(rows[:n]) + (f" and {len(rows) - n} more" if len(rows) > n else "")


def _at(p) -> str:
    return "[" + ", ".join(f"{c:.1f}" for c in p[:3]) + "]"


# ---- one file ------------------------------------------------------------------------------------------------------------

def entities(m: dict, rel: str) -> list[Finding]:
    """What holds for the entities of ymaps and interiors alike."""
    out = []
    bad = [e for e in m["entities"] if abs(math.sqrt(sum(c * c for c in e["rotation"])) - 1) > 0.02]
    if bad:
        out.append(Finding("MAP-ROTATION", rel,
                           f"{len(bad)} rotations are no unit quaternion, the first is {bad[0]['archetypeName']} with "
                           f"{[round(c, 3) for c in bad[0]['rotation']]}",
                           "write x y z w of length 1; `map build` takes degrees"))
    seen = Counter((e["archetypeName"], tuple(round(c, 2) for c in e["position"]), tuple(round(c, 2) for c in e["rotation"])) for e in m["entities"])
    twice = [k for k, n in seen.items() if n > 1]
    if twice:
        out.append(Finding("MAP-DOUBLE", rel, f"{len(twice)} entities exist twice: {_some(f'{n} at {_at(p)}' for n, p, _ in twice)}",
                           "delete one of each"))
    return out


def problems(m: dict, rel: str) -> list[Finding]:
    return [Finding("MAP-FIELD", rel, f"{p['at']}: {p['message']}", p.get("fix", "")) for p in m.get("_problems", [])[:20]]


SUNK = -500.0  # editors put what they cannot delete far below the map


def _same_name(inside: str, stem: str) -> bool:
    """Some exporters hash a name with its capitals, the game never does: that is no other name."""
    return meta.name_hash(inside) in (meta.name_hash(stem), joaat(stem, lower=False))


def ymap(m: dict, rel: str, stem: str) -> list[Finding]:
    out = problems(m, rel) + entities(m, rel)
    if m["name"] and not _same_name(m["name"], Path(rel).name.split(".")[0]) and (m["entities"] or m["carGenerators"]):
        out.append(Finding("YMAP-NAME", rel, f"the file is called {stem}, the map inside is called {m['name']}", "make them equal"))
    n = len(m["entities"])
    if not m["flags"] & 2:
        lost = [e for e in m["entities"] if not e["flags"] & 8 and e["parentIndex"] >= n]
        if lost:
            out.append(Finding("MAP-HIERARCHY", rel, f"{len(lost)} entities have a parentIndex beyond the {n} entities of the map",
                               "set parentIndex -1 and lodLevel LODTYPES_DEPTH_ORPHANHD"))
    alone = [e for e in m["entities"] if e["lodLevel"] == "LODTYPES_DEPTH_HD" and e["parentIndex"] < 0]
    if alone:
        out.append(Finding("MAP-ORPHAN", rel,
                           f"{len(alone)} entities are LODTYPES_DEPTH_HD without a parent: {_some(sorted({e['archetypeName'] for e in alone}))}",
                           "LODTYPES_DEPTH_ORPHANHD is the level of an entity without a parent"))
    lo, hi = m["streamingExtentsMin"], m["streamingExtentsMax"]
    away = [e for e in m["entities"] if e["position"][2] > SUNK
            and any(not a - 10 <= c <= b + 10 for a, b, c in zip(lo, hi, e["position"]))]
    if away:
        out.append(Finding("MAP-EXTENTS", rel,
                           f"{len(away)} of {n} entities are outside the box in which the map is loaded, e.g. {away[0]['archetypeName']} at "
                           f"{_at(away[0]['position'])}",
                           "calculate the extents again (CodeWalker: Calculate Extents; `map build` does it)"))
    instances = [e for e in m["entities"] if e["_type"] == "CMloInstanceDef"]
    if len(instances) > 1:
        out.append(Finding("MLO-INSTANCE", rel, f"{len(instances)} interiors in one ymap",
                           "one ymap per interior; the game's own files never hold two"))
    for e in instances:
        if not m["contentFlags"] & 8:
            out.append(Finding("MLO-INSTANCE", rel, f"contentFlags {m['contentFlags']} lack 8, the bit for an interior",
                               "contentFlags 9, or 73 with physicsDictionaries"))
    if m["entities"] and not m["contentFlags"] & 0x1F:
        out.append(Finding("MAP-CONTENT", rel, f"contentFlags is {m['contentFlags']} although the map has {n} entities",
                           "1 for props, 9 or 73 for an interior"))
    if m["physicsDictionaries"] and not m["contentFlags"] & 64:
        out.append(Finding("MAP-CONTENT", rel, "the map names physicsDictionaries and contentFlags lack 64", "add 64"))
    return out


def interior(a: dict, rel: str) -> list[Finding]:
    """One CMloArchetypeDef."""
    out, name = entities(a, rel), a["name"]
    rooms, portals, n = a["rooms"], a["portals"], len(a["entities"])

    def add(rule, message, fix=""):
        out.append(Finding(rule, rel, f"{name}: {message}", fix))
    if not rooms or rooms[0]["name"].lower() != "limbo" and meta.name_hash(rooms[0]["name"]) != meta.name_hash("limbo"):
        add("MLO-LIMBO", f"room 0 is {rooms[0]['name'] if rooms else 'missing'}",
            "insert a room called limbo at the start and move every room number up by one")
    homes, wrong = defaultdict(list), []
    for i, r in enumerate(rooms):
        for x in r["attachedObjects"]:
            homes[x].append(f"room {r['name']}")
            if x >= n:
                wrong.append(f"room {r['name']} lists entity {x}")
    for i, p in enumerate(portals):
        for x in p["attachedObjects"]:
            homes[x].append(f"portal {i}")
            if x >= n:
                wrong.append(f"portal {i} lists entity {x}")
        for key in ("roomFrom", "roomTo"):
            if p[key] >= len(rooms):
                wrong.append(f"portal {i} has {key} {p[key]}")
    if wrong:
        add("MLO-INDEX", f"{_some(wrong)}; there are {n} entities and {len(rooms)} rooms", "entities, rooms and portals count from 0")
    lost = [i for i in range(n) if i not in homes]
    if lost:
        add("MLO-ROOM", f"{len(lost)} of {n} entities are in no room and on no portal: {_some(a['entities'][i]['archetypeName'] for i in lost)}",
            "put their index into attachedObjects of the room they stand in; doors and glass go on their portal")
    double = [i for i, h in homes.items() if i < n and len({x for x in h if x.startswith("room")}) > 1]
    if double:
        add("MLO-ROOM", f"{len(double)} entities are in several rooms, e.g. {a['entities'][double[0]]['archetypeName']} in {_some(homes[double[0]])}",
            "keep one room; an entity in a doorway goes on the portal")
    for i, p in enumerate(portals):
        for text, fix in portal(p, rooms):
            add("MLO-PORTAL", f"portal {i} ({_room(rooms, p['roomFrom'])} to {_room(rooms, p['roomTo'])}) {text}", fix)
    touching = Counter(x for p in portals for x in {p["roomFrom"], p["roomTo"]})
    off = [f"{r['name']} says {r['portalCount']}, has {touching[i]}" for i, r in enumerate(rooms) if r["portalCount"] != touching[i]]
    if off:
        add("MLO-PORTALCOUNT", f"portalCount: {_some(off)}", "the number of portals that name the room in roomFrom or roomTo")
    alone = [r["name"] for i, r in enumerate(rooms) if i and not touching[i]]
    if alone and portals:
        add("MLO-UNREACHED", f"no portal leads to {_some(alone)}", "every doorway, window and stair opening needs a portal")
    for s in a["entitySets"]:
        if len(s["locations"]) != len(s["entities"]):
            add("MLO-SET", f"set {s['name']} has {len(s['entities'])} entities and {len(s['locations'])} locations",
                "one location per entity: the index of its room")
        bad = [x for x in s["locations"] if (x & 0x7FFFFFFF) >= (len(portals) if x & 0x80000000 else len(rooms))]
        if bad:
            add("MLO-INDEX", f"set {s['name']} points at room or portal {_some(b & 0x7FFFFFFF for b in bad)}",
                "a location is a room index, or a portal index with bit 31 set")
        out += [Finding(f.rule, f.file, f"{name}, set {s['name']}: {f.message}", f.fix) for f in entities(s, rel)]
    unique = len({e["archetypeName"] for e in a["entities"]})
    over = budgets.judge("interior", "models", unique)
    if over:
        add("MLO-BUDGET", over[1], "reuse props, split the interior")
    return out


def _room(rooms, i) -> str:
    return rooms[i]["name"] if i < len(rooms) else str(i)


def portal(p: dict, rooms: list) -> list[tuple]:
    c = [tuple(float(x) for x in q[:3]) for q in p["corners"]]
    if p["roomFrom"] == 0 and p["roomTo"] < len(rooms):
        return [("starts in limbo", "roomFrom is the room, roomTo is 0 for the outside; turn the order of the corners as well")]
    if len(c) != 4:
        return [(f"has {len(c)} corners", "the game reads exactly 4; build a larger opening from several portals")]
    n = geo.normal(c[:3])
    size = geo.length(n)
    if size < 1e-6:
        return [("has no area: three of its corners are on one line", "give it the four corners of the opening, or delete it")]
    n = geo.scale(n, 1 / size)
    off = abs(geo.dot(n, geo.sub(c[3], c[0])))
    if off > 0.5:
        return [(f"is not flat: the fourth corner is {off:.2f} m beside the plane of the others", "move the corners into one plane")]
    turns = [geo.dot(geo.cross(geo.sub(c[(i + 1) % 4], c[i]), geo.sub(c[(i + 2) % 4], c[(i + 1) % 4])), n) for i in range(4)]
    if min(turns) < -1e-3 * max(map(abs, turns)):
        return [("has crossed corners", "list them in order around the opening")]
    return _direction(p, rooms, c, n)


def _direction(p, rooms, c, n) -> list[tuple]:
    """The corners run counter-clockwise for whoever looks out of roomTo, so their normal points from roomFrom to roomTo. Judged only
    where the portal lies flat on a side of a room box; of 118 such portals in the game's interiors none is turned round."""
    if p["flags"] & 4 or p["roomFrom"] == p["roomTo"] or max(map(abs, n)) < 0.98:
        return []
    mid = geo.scale(geo.add(geo.add(c[0], c[1]), geo.add(c[2], c[3])), 0.25)
    votes = []
    for i, way in ((p["roomFrom"], 1), (p["roomTo"], -1)):
        if not 0 < i < len(rooms):
            continue
        lo, hi = rooms[i]["bbMin"], rooms[i]["bbMax"]
        ahead, behind = (max(geo.dot(geo.sub(q, mid), geo.scale(n, s)) for q in geo.corners(lo, hi)) for s in (way, -way))
        if all(a - 0.3 <= m <= b + 0.3 for a, m, b in zip(lo, mid, hi)) and min(ahead, behind) < 0.3 and max(ahead, behind) > 1:
            votes.append(ahead > behind)
    return [("faces the wrong way",
             "reverse the order of its corners, or swap roomFrom and roomTo")] if votes and all(votes) and len(votes) == (2 if p["roomTo"]
                                                                                                                          else 1) else []


def collision(b: dict, rel: str, rooms: int | None = None, room_name: str = "") -> list[Finding]:
    out = []
    for text in b["problems"][:6]:
        out.append(Finding("COL-ROOT" if text.startswith("the root") else "MAP-FIELD", rel, text,
                           "export it as a composite" if text.startswith("the root") else "check the spelling"))
    silent = [p for p in b["parts"] if not p.flags[0] and not p.flags[1]]
    if silent and not (len(b["parts"]) == 1 and b["problems"]) and "ma@" not in rel:
        out.append(Finding("COL-FLAGS", rel, f"{len(silent)} of {len(b['parts'])} parts have no collision flags",
                           "a static map uses MAP_WEAPON, MAP_DYNAMIC, MAP_ANIMAL, MAP_COVER, MAP_VEHICLE and what may touch it"))
    big = [p for p in b["parts"] if p.points > 20000 or p.polygons > 24000]
    if big:
        out.append(Finding("COL-SIZE", rel,
                           f"a part has {max(p.points for p in big)} vertices and {max(p.polygons for p in big)} polygons; the largest vanilla part "
                           f"has 13,686 vertices",
                           "simplify it or split it into parts of about 4,000 polygons"))
    if rooms is not None:
        used = {s.room for p in b["parts"] for s in p.surfaces}
        if max(used, default=0) >= rooms:
            out.append(Finding("MLO-COLLISION", rel, f"a material carries room {max(used)}, {room_name} has rooms 0 to {rooms - 1}",
                               "the room number is the index in the ytyp, limbo is 0"))
        elif rooms > 1 and used <= {0}:
            out.append(Finding("MLO-COLLISION", rel, f"no material carries a room number, although {room_name} has {rooms - 1} rooms",
                               "give the floor of each room its room number, or players inside count as outside"))
    return out


def floors(a: dict, b: dict, rel: str) -> list[Finding]:
    """Rooms without a floor that carries their number, and doorways where the floor stops between two rooms. `b` is read with detail."""
    flat, rooms = [], a["rooms"]
    for part in b["parts"]:
        for i, j, k, s in part.triangles:
            p, q, r = part.vertices[i], part.vertices[j], part.vertices[k]
            n = geo.cross(geo.sub(q, p), geo.sub(r, p))
            if abs(n[2]) > 0.6 * geo.length(n) > 0:
                flat.append((p, q, r, part.surfaces[s].room if s < len(part.surfaces) else 0))
    if not flat:
        return []  # another file may hold the floor
    out, carried = [], {f[3] for f in flat}
    bare = [r["name"] for i, r in enumerate(rooms) if i and i not in carried]
    if bare and carried - {0}:
        out.append(Finding("MLO-FLOOR", rel, f"{a['name']}: no floor carries the number of {_some(bare)}",
                           "give the floor material of each room the index of the room; is there a floor at all?"))

    def under(x, y, z) -> bool:
        for p, q, r, _ in flat:
            d = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
            u = ((x - p[0]) * (r[1] - p[1]) - (y - p[1]) * (r[0] - p[0])) / d
            v = ((q[0] - p[0]) * (y - p[1]) - (q[1] - p[1]) * (x - p[0])) / d
            if u >= -1e-4 and v >= -1e-4 and u + v <= 1.0001 and z - 1.0 <= p[2] + u * (q[2] - p[2]) + v * (r[2] - p[2]) <= z + 0.6:
                return True
        return False
    holes = []
    for i, portal_ in enumerate(a["portals"]):
        c = [p[:3] for p in portal_["corners"]]
        n = geo.normal(c[:3]) if len(c) == 4 else (0, 0, 0)
        low, size = min((p[2] for p in c), default=0), geo.length(n)
        if size < 1e-6 or abs(n[2]) > 0.3 * size or max(p[2] for p in c) - low < 1.7:
            continue  # a window, a stair opening, or damaged
        x, y = (sum(p[k] for p in c) / 4 for k in (0, 1))
        steps = [under(x + n[0] / size * s, y + n[1] / size * s, low) for s in (-0.6, -0.3, 0, 0.3, 0.6)]
        if steps[0] and steps[4] and not all(steps):
            holes.append(f"portal {i} ({_room(rooms, portal_['roomFrom'])} to {_room(rooms, portal_['roomTo'])})")
    if holes:
        out.append(Finding("MLO-FLOOR", rel, f"{a['name']}: the floor has a hole in the doorway of {_some(holes)}",
                           "let the floors of both rooms meet in the middle of the wall"))
    return out


# ---- a set of files --------------------------------------------------------------------------------------------------------

def sort(paths) -> dict[str, dict[str, Path]]:
    """{extension: {name: path}}. A CodeWalker x.ymap.xml counts as x.ymap; the first of two equal names stays."""
    out: dict = {}
    for f in paths:
        name = f.name.lower()
        if name.endswith(".xml"):
            name = name.removesuffix(".xml").removesuffix(".pso")
        if "." in name:
            stem, ext = name.rsplit(".", 1)
            # A _manifest.ymf per folder, and client and server scripts, share one name.
            key = str(f) if ext in ("ymf", "lua", "json") else stem
            out.setdefault(ext, {}).setdefault(key, f)
    return out


def files(path) -> dict[str, dict[str, Path]]:
    """What lies in a resource or folder, without the Enhanced copies; or one file."""
    root = Path(path)
    if not root.exists():
        raise ForgeError(f"no file or folder {path}", "give a resource, a folder or a .ymap, .ytyp or .ybn file")
    return sort([root] if root.is_file()
                else sorted(p for p in root.rglob("*") if p.is_file() and not {"stream_enhanced", ".git", "node_modules"} & set(p.parts)))


@dataclass
class Loaded:
    """Files of one resource or folder, read once."""
    root: Path
    maps: dict          # file name: (path, CMapData)
    types: dict         # file name: (path, CMapTypes)
    bounds: dict        # file name: (path, collision)
    findings: list
    names: set          # hashes of the archetypes defined here
    drawables: set = field(default_factory=set)     # hashes of the .ydr, .ydd and .yft files here
    manifests: list = field(default_factory=list)   # content of each _manifest.ymf

    def rel(self, p: Path) -> str:
        return p.relative_to(self.root).as_posix() if p != self.root and self.root in p.parents else p.name

    def listed(self, name: str) -> bool:
        """A _manifest.ymf names it: such a ytyp loads together with the ymap that needs it."""
        return any(struct.pack(">I", meta.name_hash(name)) in m or f">{name}<".encode() in m.lower() for m in self.manifests)


def escrowed(path: Path) -> bool:
    with path.open("rb", buffering=0) as f:
        return f.read(4) == b"FXAP"


def texts(found: dict) -> dict[int, str]:
    """What the hashes in these files stand for, as far as anybody can know."""
    known = models.names() | models.timecycles()
    for f in [*found.get("lua", {}).values(), *found.get("json", {}).values()]:  # a script or the spec of the map gives a name away
        if f.stat().st_size < 300_000:
            known |= {meta.name_hash(w): w for w in re.findall(r"[\"'`]([A-Za-z_]\w{2,60})[\"'`]", read_text(f))}
    return known | {meta.name_hash(n): n for ext in ("ydr", "ytyp", "ymap", "ytd", "ybn", "yft") for n in found.get(ext, {})}


def load(found: dict, root) -> Loaded:
    out, known = Loaded(Path(root), {}, {}, {}, [], set()), texts(found)
    for ext, store, kind in (("ytyp", out.types, "CMapTypes"), ("ymap", out.maps, "CMapData")):
        for stem, path in found.get(ext, {}).items():
            if escrowed(path):
                continue
            try:
                m = meta.load(path, known)
                if m["_type"] != kind:
                    raise ForgeError(f"it holds {m['_type']}, not {kind}", "the extension does not fit the content")
                store[stem] = (path, m)
            except ForgeError as e:
                out.findings.append(Finding("MAP-READ", out.rel(path), str(e), e.fix or ""))
    for stem, path in found.get("ybn", {}).items():
        if escrowed(path):
            continue
        try:
            out.bounds[stem] = (path, bounds.load(path, detail=False))
        except ForgeError as e:
            out.findings.append(Finding("MAP-READ", out.rel(path), str(e), e.fix or ""))
    out.manifests = [f.read_bytes() for f in found.get("ymf", {}).values()]
    out.names = {meta.name_hash(a["name"]) for _, m in out.types.values() for a in m["archetypes"]}
    out.drawables = {meta.name_hash(n) for ext in ("ydr", "ydd", "yft") for n in found.get(ext, {})}
    return out


def check(files: Loaded) -> list[Finding]:
    """Everything that can be said about the files themselves."""
    out, rel = list(files.findings), files.rel
    interiors = {}
    for stem, (path, m) in files.types.items():
        out += problems(m, rel(path))
        if m["name"] and meta.name_hash(m["name"]) != meta.name_hash(stem):
            rule = "MAP-NAME" if any(a["_type"] == "CMloArchetypeDef" for a in m["archetypes"]) else "YTYP-NAME"
            out.append(Finding(rule, rel(path), f"the file is called {stem}, the name inside is {m['name']}", "make them equal"))
        for a in m["archetypes"]:
            if a["_type"] == "CMloArchetypeDef":
                interiors[meta.name_hash(a["name"])] = (a, path)
                out += interior(a, rel(path))
    owned = {}
    for stem, (path, m) in files.maps.items():
        out += ymap(m, rel(path), stem)
        for e in m["entities"]:
            if e["_type"] != "CMloInstanceDef" or meta.name_hash(e["archetypeName"]) not in interiors:
                continue
            a, _ = interiors[meta.name_hash(e["archetypeName"])]
            exits = sum(1 for p in a["portals"] if 0 in (p["roomFrom"], p["roomTo"]) and not p["flags"] & 2)
            if e["numExitPortals"] != exits:
                out.append(Finding("MLO-EXITS", rel(path), f"numExitPortals is {e['numExitPortals']}, {a['name']} has {exits} portals to the outside",
                                   f"set it to {exits}"))
            physics = {meta.name_hash(x) for x in m["physicsDictionaries"]} | {meta.name_hash(a["physicsDictionary"])}
            mine = [s for s in files.bounds if meta.name_hash(s) in physics or meta.name_hash(s.removeprefix("hi@")) in physics]
            if not files.bounds and not any(models.vanilla("ybn", x) for x in [a["physicsDictionary"], *m["physicsDictionaries"]]):
                out.append(Finding("MLO-COLLISION", rel(path), f"there is no .ybn for {a['name']}",
                                   "players fall through the floor: export the collision, one floor material per room"))
            owned |= {s: a for s in mine}
    for stem, (path, b) in files.bounds.items():
        a = owned.get(stem) if not stem.startswith("hi@") else None  # the fine collision carries no rooms
        out += collision(b, rel(path), len(a["rooms"]) if a else None, a["name"] if a else "")
        if a and len([s for s in owned if owned[s] is a and not s.startswith("hi@")]) == 1:
            out += floors(a, bounds.load(path) if path.is_file() else b, rel(path))
    return out


def missing_models(files: Loaded, elsewhere: set) -> list[Finding]:
    """Placed models nobody defines, files with the same ones together. `elsewhere` holds what other resources of the server add."""
    found: dict[tuple, list] = {}
    for store in (files.maps, files.types):
        for path, m in store.values():
            rows = m["entities"] if "entities" in m else [e for a in m["archetypes"] if a["_type"] == "CMloArchetypeDef"
                                                          for e in [*a["entities"], *(x for s in a["entitySets"] for x in s["entities"])]]
            lost = Counter(e["archetypeName"] for e in rows if e["archetypeName"] and (h := meta.name_hash(e["archetypeName"])) not in files.names
                           and h not in elsewhere and not models.known(e["archetypeName"]))
            for here in (True, False):  # its .ydr lies here and only the line in a ytyp is missing, or there is nothing at all
                names = tuple(sorted(n for n in lost if (meta.name_hash(n) in files.drawables) == here))
                if names:
                    found.setdefault((here, names), []).append((files.rel(path), sum(lost[n] for n in names)))
    out = []
    for (here, names), places in found.items():
        one, times = len(names) == 1, sum(n for _, n in places)
        what = f"{names[0]} is" if one else f"{len(names)} models are"
        where = (f", placed {times} times" if times > len(names) else "") + (f" in {len(places)} files" if len(places) > 1 else "")
        rest = "" if one else f": {_some(names, 6)}"
        if here:
            text = f"{what} streamed here, but no ytyp defines {'it' if one else 'them'}{where}{rest}"
            fix = f"add {'it' if one else 'them'} to a ytyp of this resource, with bounding box and LOD distance"
        else:
            close = next((c for n in names if not meta.is_hash(n) for c in models.near(n, 1)), None)
            text = f"{what} neither in the game nor on this server{where}{rest}"
            fix = (f"did you mean {close}? Else " if close else "") + "stream the .ydr with a .ytyp, or start the resource that has " + \
                ("it" if one else "them")
        out.append(Finding("MAP-MODEL", places[0][0], text, fix))
    return out


def enhanced(files: Loaded) -> list[Finding]:
    """Interiors at a place where the game has none, for a resource that is to run on Enhanced."""
    return [Finding("MLO-ENHANCED", files.rel(path), f"it places the interior {e['archetypeName']}",
                    "test it on Enhanced before you offer it there, or ship it for Legacy only")
            for stem, (path, m) in files.maps.items() if not models.vanilla("ymap", stem) for e in m["entities"] if e["_type"] == "CMloInstanceDef"]


def sizes(found: dict, root) -> list[Finding]:
    out = []
    for ext, rows in found.items():
        for path in rows.values():
            if ext not in ("ydr", "ytd", "ybn", "ymap", "ytyp") or path.suffix == ".xml":
                continue
            head = rage.header(path)  # each half of the file is counted by itself, as the server does
            size = max(head["virtual"], head["physical"]) if "virtual" in head else path.stat().st_size
            if size > budgets.SERVER[0] * 1048576:
                rel = path.relative_to(root).as_posix() if Path(root) in path.parents else path.name
                usual = budgets.usual("prop_textures" if ext == "ytd" else "prop", "mib")
                out.append(Finding("MAP-SIZE", rel, f"{size / 1048576:.0f} MiB in one file; {usual}", "split it, or halve the largest textures"))
    return out


def manifest(files: Loaded, says_map: bool, item_types: list[str], proxies: bool) -> list[Finding]:
    """Lines of fxmanifest.lua. `item_types` are the paths of its DLC_ITYP_REQUEST entries."""
    out = []
    requested = {Path(p).stem.lower() for p in item_types}
    if any("*" in p for p in item_types):
        requested |= set(files.types)
    fresh = [s for s in files.types if s not in requested and not models.vanilla("ytyp", s) and not files.listed(s)]
    if fresh:
        out.append(Finding("MAP-MANIFEST", "fxmanifest.lua",
                           f"{_some(f'{s}.ytyp' for s in fresh)} is not requested, so its models do not exist in the game",
                           "\n".join(f"data_file 'DLC_ITYP_REQUEST' '{files.rel(files.types[s][0])}'" for s in fresh[:6])))
    if not says_map and (files.maps or files.bounds):
        what = next(iter(files.maps or files.bounds))
        out.append(Finding("MAP-MANIFEST", "fxmanifest.lua", f"this_is_a_map is missing, and {what} is only registered with it",
                           "this_is_a_map 'yes'"))
    if proxies:
        out.append(Finding("MAP-PROXY", "fxmanifest.lua", "data_file 'INTERIOR_PROXY_ORDER_FILE' is set", "remove the line and the file"))
    for ext, store in (("ymap", files.maps), ("ybn", files.bounds)):
        old = [stem for stem in store if not stem.startswith("hei_") and "hei_" + stem not in store and models.vanilla(ext, stem)
               and models.vanilla(ext, "hei_" + stem)]
        if old:
            what = f"{old[0]}.{ext}" if len(old) == 1 else f"{len(old)} maps ({_some((f'{s}.{ext}' for s in old), 3)})"
            out.append(Finding("MAP-HEI", files.rel(store[old[0]][0]),
                               f"the game has a newer copy of {what} with the prefix hei_ and keeps it: what was removed here still stands there, "
                               f"what was moved is there twice",
                               f"make the same change in hei_{old[0]}.{ext}{'' if len(old) == 1 else ' and the others'} and stream that instead"))
    return out
