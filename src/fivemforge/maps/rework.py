"""The larger changes of `map edit`: portals that are turned, moved or taken out, rooms with another name or size, lamps and occluders.

Each function gets the Work of edit.py, one change and the words for its errors, changes the loaded ytyp or ymap and logs what it did.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from .. import rage
from ..util import ForgeError, joaat, read_text, write_text
from . import bounds, build, geo, meta, occluders, places, surfaces
from .package import clean_name

FIELDS = {
    "flip_portal": ("portal",),
    "move_portal": ("portal", "by", "between"),
    "remove_portal": ("portal", "even_if_closed"),
    "rename_room": ("room", "name"),
    "room_box": ("room", "between"),
    "remove_room": ("room", "into"),
    "light": ("room", "at", "world", *(k for k in build.LIGHT_FIELDS if k != "at")),
    "occluder": ("number", "between", "heading", "drop"),
}
DOES = {
    "flip_portal": 'turn a portal that shows nothing: {"do": "flip_portal", "portal": 3}',
    "move_portal": '{"do": "move_portal", "portal": 3, "by": [0, 0.5, 0]}, or `between` two corners of the opening',
    "remove_portal": 'an opening that was walled up: {"do": "remove_portal", "portal": 3}',
    "rename_room": '{"do": "rename_room", "room": "room_3", "name": "office"}',
    "room_box": 'the space a room reaches over: {"do": "room_box", "room": "bar", "between": [[0, 0, 0], [8, 6, 3]]}',
    "remove_room": 'its objects go to another room: {"do": "remove_room", "room": "store", "into": "hall"}',
    "light": 'a lamp that shines: {"do": "light", "room": "bar", "at": [3, 2, 2.9], "fixture": "panel", "colour": "#ffd9a0", "intensity": 9, "reach": 7}',
    "occluder": 'a box that hides what is behind it: {"do": "occluder", "between": [[0, 0, 0], [8, 0.3, 4]]} in the world; `number` with `drop` true removes one',
}


def _portal(w, o: dict, where: str) -> tuple[int, dict]:
    n = o.get("portal")
    if not isinstance(n, int) or isinstance(n, bool) or not 0 <= n < len(w.a["portals"]):
        raise ForgeError(f"{where}: no portal {n}", f"0 to {len(w.a['portals']) - 1}; `map info <resource> --full` lists them")
    return n, w.a["portals"][n]


def _short(points) -> list:
    return [[round(c, 2) for c in p[:3]] for p in points]


def flip_portal(w, o: dict, where: str):
    n, p = _portal(w, o, where)
    p["corners"] = list(p["corners"])[::-1]
    w.log.append({"did": "flip_portal", "portal": n, "between": _ends(w, p)})


def _ends(w, p: dict) -> list:
    return [w.a["rooms"][p[k]]["name"] for k in ("roomFrom", "roomTo")]


def move_portal(w, o: dict, where: str):
    n, p = _portal(w, o, where)
    was = _short(p["corners"])
    if "by" in o:
        by = build.point(o["by"], where + ".by")
        p["corners"] = [(*geo.add(c[:3], by), *c[3:]) for c in p["corners"]]
    elif "between" in o:
        lo, hi = w.box_of(o, where)
        k = min(range(3), key=lambda i: hi[i] - lo[i])
        old = geo.normal([c[:3] for c in p["corners"]][:3])
        u, v = (i for i in range(3) if i != k)
        c = []
        for s, t in ((0, 0), (1, 0), (1, 1), (0, 1)):
            q = [0.0, 0.0, 0.0]
            q[k], q[u], q[v] = (lo[k] + hi[k]) / 2, (lo, hi)[s][u], (lo, hi)[t][v]
            c.append(tuple(q))
        if geo.dot(old, geo.normal(c[:3])) < 0:   # it goes on looking the way it looked
            c.reverse()
        p["corners"] = c
    else:
        raise ForgeError(f"{where} says not where to", DOES["move_portal"])
    if p["attachedObjects"]:
        w.notes.append(f"{where}: the door of portal {n} stays where it is, move object {', '.join(map(str, p['attachedObjects']))} as well")
    w.log.append({"did": "move_portal", "portal": n, "from": was, "to": _short(p["corners"])})


def _reached(w) -> set:
    """Rooms somebody can get to from the street."""
    ways = [(p["roomFrom"], p["roomTo"]) for p in w.a["portals"]]
    seen, stack = {0}, [0]
    while stack:
        i = stack.pop()
        for a, b in ways:
            for x, y in ((a, b), (b, a)):
                if x == i and y not in seen:
                    seen.add(y)
                    stack.append(y)
    return seen


def remove_portal(w, o: dict, where: str):
    n, p = _portal(w, o, where)
    before = _reached(w)
    ends = _ends(w, p)
    w.a["portals"].pop(n)
    lost = [w.a["rooms"][i]["name"] for i in sorted(before - _reached(w))]
    if lost and o.get("even_if_closed") is not True:
        raise ForgeError(f"{where}: portal {n} is the only way into {', '.join(lost)}, it would not be drawn any more",
                         'open another way first with "opening", or add "even_if_closed": true')
    for i in (p["roomFrom"], p["roomTo"]):
        w.a["rooms"][i]["portalCount"] -= 1
    if 0 in (p["roomFrom"], p["roomTo"]) and w.inst and not p["flags"] & 2:
        w.inst["numExitPortals"] -= 1
    if p["attachedObjects"]:
        w.gone |= set(p["attachedObjects"])
        w.notes.append(f"{where}: its door went with it; a script that locks this door finds it no more")
    w.notes.append("portals behind the removed one have a number less now; sound occlusion counts them too: fivemforge map occlusion")
    w.log.append({"did": "remove_portal", "portal": n, "between": ends})


def rename_room(w, o: dict, where: str):
    i = w.room(o.get("room"), where)
    name = clean_name(o.get("name") or "", "the new name")
    if i == 0:
        raise ForgeError(f"{where}: limbo is the outside, the game looks for that name", "rename another room")
    if any(r["name"].lower() == name for k, r in enumerate(w.a["rooms"]) if k != i):
        raise ForgeError(f"{where}: there is a room {name} already", "every room has a name of its own")
    was, w.a["rooms"][i]["name"] = w.a["rooms"][i]["name"], name
    w.notes.append(f"{was} is now {name}: scripts that ask for the name, and the sound of the rooms (fivemforge map occlusion), need the new one")
    w.log.append({"did": "rename_room", "from": was, "to": name})


def room_box(w, o: dict, where: str):
    r = w.a["rooms"][w.room(o.get("room"), where)]
    lo, hi = w.box_of(o, where)
    was = _short([r["bbMin"], r["bbMax"]])
    r["bbMin"], r["bbMax"] = lo, hi
    w.log.append({"did": "room_box", "room": r["name"], "from": was, "to": _short([lo, hi])})


def remove_room(w, o: dict, where: str):
    rooms = w.a["rooms"]
    i, into = w.room(o.get("room"), where), w.room(o.get("into"), where + ".into") if o.get("into") else None
    if i == 0:
        raise ForgeError(f"{where}: limbo is the outside and has to stay", DOES["remove_room"])
    if into == i or into is None:
        raise ForgeError(f"{where}: which room takes what is in it?", DOES["remove_room"])
    name = rooms[i]["name"]
    rooms[into]["attachedObjects"] = [*rooms[into]["attachedObjects"], *rooms[i]["attachedObjects"]]
    rooms[into]["bbMin"], rooms[into]["bbMax"] = geo.bounds([rooms[k][c] for k in (i, into) for c in ("bbMin", "bbMax")])
    target = into - (into > i)

    def new(k: int) -> int:
        return target if k == i else k - (k > i)
    rooms.pop(i)
    for p in w.a["portals"]:
        p["roomFrom"], p["roomTo"] = new(p["roomFrom"]), new(p["roomTo"])
    closed = [p for p in w.a["portals"] if p["roomFrom"] == p["roomTo"]]
    for p in closed:       # the ones between the two rooms
        w.gone |= set(p["attachedObjects"])
        w.a["portals"].remove(p)
    for k, r in enumerate(rooms):
        r["portalCount"] = sum((p["roomFrom"] == k) + (p["roomTo"] == k) for p in w.a["portals"])
    for s in w.a["entitySets"]:
        s["locations"] = [new(x) for x in s["locations"]]
    if w.inst:
        w.inst["numExitPortals"] = sum(0 in (p["roomFrom"], p["roomTo"]) and not p["flags"] & 2 for p in w.a["portals"])
    w.numbers = {old: new(k) for old, k in (w.numbers or {k: k for k in range(len(rooms) + 1)}).items()}
    w.notes.append(f"{where}: rooms behind {name} have a number less now, the floors of the collision too; a script that asks for a room by its number needs the new one")
    w.log.append({"did": "remove_room", "room": name, "into": rooms[target]["name"], "portals_gone": len(closed)})


def light(w, o: dict, where: str):
    room = w.room(o.get("room"), where)
    if room == 0:
        raise ForgeError(f"{where}: a lamp belongs to a room", DOES["light"])
    d = {k: v for k, v in o.items() if k in build.LIGHT_FIELDS and k != "at"}
    used = {meta.name_hash(a["name"]) for a in w.defined}
    name = next(n for n in (f"{w.a['name']}_light_{k}" for k in range(1, 999)) if joaat(n) not in used)
    at = o.get("at")
    if isinstance(at, (list, tuple)) and len(at) == 2:   # under the ceiling
        size, _, hangs = build.FIXTURES.get(o.get("fixture", "none"), build.FIXTURES["none"])
        at = [*at, w.a["rooms"][room]["bbMax"][2] - size[2] / 2 - hangs - 0.005]
    pos, _ = w.spot({**({"at": at} if at is not None else {}), **({"world": o["world"]} if "world" in o else {})}, where, name, room)
    model, looks = build.light_model(name, d, name)
    lo, hi, _, _ = model.box()
    w.defined.append(build.archetype(name, lo, hi, 60.0, flags=8192 | places.STATIC))
    w.own[joaat(name)] = {"name": name, "lo": lo, "hi": hi, "lod": 60.0, "kind": "prop"}
    w.lamps[name] = (model, looks)
    e = build.entity(places.Item(name, pos, geo.IDENTITY, flags=places.STATIC), None, w.own)
    e["rotation"] = geo.stored(geo.IDENTITY)
    w.a["entities"].append(e)
    w.a["rooms"][room]["attachedObjects"] = [*w.a["rooms"][room]["attachedObjects"], len(w.a["entities"]) - 1]
    w.log.append({"did": "light", "model": name, "room": w.a["rooms"][room]["name"], "object": len(w.a["entities"]) - 1, "at": _short([pos])[0]})


def lamp_files(w, folder: Path, tmp: Path) -> dict:
    """{path in the resource: built .ydr} of the lamps that were added; the textures lie inside the model."""
    out = {}
    for name, (model, looks) in w.lamps.items():
        textures = tmp / "lamps"
        model.textures = surfaces.encode(sorted(looks, key=lambda k: k.key), textures / name)
        write_text(tmp / "new" / f"{name}.ydr.xml", model.to_xml())
        rage.to_bin(tmp / "new" / f"{name}.ydr.xml", tmp / "out" / f"{name}.ydr", tex=textures)
        out[folder / f"{name}.ydr"] = tmp / "out" / f"{name}.ydr"
    return out


def floor_numbers(files, physics: set, numbers: dict, tmp: Path) -> dict:
    """{.ybn of the interior: the same with the new room numbers}. Everything else in it stays, which is read back."""
    out = {}
    for stem, (path, _) in files.bounds.items():
        if physics and meta.name_hash(stem.removeprefix("hi@")) not in physics:
            continue
        xml, made = tmp / "new" / f"{path.name}.xml", tmp / "out" / path.name
        rage.to_xml(path, xml)
        write_text(xml, re.sub(r'(<RoomID value=")(\d+)"', lambda m: f'{m[1]}{numbers.get(int(m[2]), int(m[2]))}"', read_text(xml)))
        rage.to_bin(xml, made)
        old, new = bounds.load(path)["parts"], bounds.load(made)["parts"]
        same = len(old) == len(new) and all(
            len(a.triangles) == len(b.triangles) and [numbers.get(s.room, s.room) for s in a.surfaces] == [s.room for s in b.surfaces] for a, b in zip(old, new))
        if not same:
            raise ForgeError(f"{path.name} does not read back with the new room numbers", "nothing was written; remove the room in CodeWalker")
        out[path] = made
    return out


def occluder(w, o: dict, where: str):
    if not w.m:
        raise ForgeError(f"{where}: occluders live in a ymap, there is none here", "give the resource that holds the ymap ending in _milo_")
    rows = w.m.setdefault("boxOccluders", [])
    if o.get("drop"):
        n = o.get("number")
        if not isinstance(n, int) or not 0 <= n < len(rows):
            raise ForgeError(f"{where}: no occluder {n}", f"this map has {len(rows)}, counted from 0")
        rows.pop(n)
        w.log.append({"did": "occluder", "removed": n, "left": len(rows)})
        return
    lo, hi = w.box_of(o, where)
    if hi[2] - lo[2] < 1 or max(hi[0] - lo[0], hi[1] - lo[1]) < 2:
        raise ForgeError(f"{where}: {hi[0] - lo[0]:.1f} x {hi[1] - lo[1]:.1f} x {hi[2] - lo[2]:.1f} m hides next to nothing", "2 m wide and 1 m high at least, inside a solid wall")
    mid, size = geo.scale(geo.add(lo, hi), 0.5), [math.floor((b - a) * 4) / 4 for a, b in zip(lo, hi)]   # rounded down: never larger than the wall
    if min(size) < 0.25:
        raise ForgeError(f"{where}: thinner than 0.25 m cannot be stored", "a box inside a thicker wall")
    rows.append(occluders.box(mid, size, float(o.get("heading", 0))))
    w.m["contentFlags"] |= 32
    w.notes.append("an occluder hides everything behind it, players too: it has to lie completely inside a wall without windows")
    w.log.append({"did": "occluder", "number": len(rows) - 1, "between": _short([lo, hi])})


ACTS = {"flip_portal": flip_portal, "move_portal": move_portal, "remove_portal": remove_portal, "rename_room": rename_room, "room_box": room_box,
        "remove_room": remove_room, "light": light, "occluder": occluder}
