"""Changes to an interior or map that exists, also one somebody else made: objects, doors, rooms, entity sets, its place in the world.

Walls and floors are geometry and stay what they are. The ytyp and ymap go through the converter's XML, are written again and
read back: whatever was not asked for has to come out as it went in, else nothing is written.
"""
from __future__ import annotations

import math
import re
import shutil
import tempfile
from pathlib import Path

from .. import rage
from ..assets import inspect
from ..util import ForgeError, load_json, write_text
from . import bounds, build, check, geo, meta, models, places
from .package import only
from .plan import pick_interior

SKIP = (".git", "node_modules")
WHO = ("object", "room", "portal", "set", "near", "every")
SPOT = ("at", "world", "by", "heading", "rot")
FIELDS = {
    "add": ("model", "at", "world", "heading", "rot", "room", "portal", "set", "lod", "tint", "scale", "dynamic", "static", "flags"),
    "move": (*WHO, *SPOT, "to_room"),
    "remove": WHO,
    "replace": (*WHO, "model", "tint", "lod"),
    "room": ("room", "timecycle", "secondary", "blend", "flags"),
    "portal": ("portal", "flags", "opacity", "audio"),
    "opening": ("from", "to", "between", "corners", "flags"),
    "new_room": ("name", "between", "timecycle", "secondary", "flags", "blend"),
    "set": ("set", "on", "objects", "drop"),
    "place": ("world", "heading"),
    "fit": ("model",),
}
DOES = {
    "add": 'an object: {"do": "add", "model": "prop_table_03", "room": "bar", "at": [2, 3]}; two numbers stand it on the floor, `portal` hangs a '
           'door into an opening, `set` puts it into an entity set',
    "move": '{"do": "move", "object": 12, "at": [x, y, z], "heading": 90}, or `by` [dx, dy, dz]',
    "remove": '{"do": "remove", "object": 12}',
    "replace": '{"do": "replace", "object": "prop_table_03", "every": true, "model": "prop_table_04"}',
    "room": 'light of a room: {"do": "room", "room": "bar", "timecycle": "int_extlight_small"}',
    "portal": '{"do": "portal", "portal": 3, "flags": 64}',
    "opening": 'the portal of a new opening: {"do": "opening", "from": "bar", "to": "outside", "between": [[4.5, 5.9, 0], [6, 6.1, 2.2]]}, the box '
               "that was cut into the wall",
    "new_room": 'a room for geometry that was added: {"do": "new_room", "name": "store", "between": [[4, 6, 0], [7, 9, 3]], "timecycle": "..."}',
    "set": 'an entity set: {"do": "set", "set": "christmas", "on": false, "objects": [...]}; `drop` true removes the set',
    "place": 'the whole interior: {"do": "place", "world": [x, y, z], "heading": 90}',
    "fit": 'after `asset script` made a model larger: {"do": "fit", "model": "abc_bar_shell"} takes over its new size, or it vanishes at the edge of '
           "the screen",
}
LOST = 0.35  # an object further than this outside its room is worth a word


# ---- finding ----------------------------------------------------------------------------------------------------------------

def _short(p, n=3) -> list:
    return [round(c, n) + 0.0 for c in p]


class Work:
    """One interior with its ymap, or one plain ymap, while it is being changed. Numbers of objects stay those of the file until the end."""

    def __init__(self, a: dict | None, m: dict | None, own: dict, ground: list):
        self.a, self.m, self.own, self.ground = a, m, own, ground
        self.defined: list[dict] = []
        self.folder = Path()
        self.inst = next((e for e in (m or {}).get("entities", []) if a and e["_type"] == "CMloInstanceDef"
                          and meta.name_hash(e["archetypeName"]) == meta.name_hash(a["name"])), None)
        self.host = a or m
        self.gone: set[int] = set()
        self.touched: set[int] = set()
        self.log: list[dict] = []
        self.notes: list[str] = []

    # places
    def to_world(self, p):
        if not self.inst:
            return p
        return geo.add(self.inst["position"], geo.rotate(geo.world(self.inst["rotation"], mlo=True), p))

    def from_world(self, p):
        if not self.a:
            return p
        if not self.inst:
            raise ForgeError(f"no ymap here places {self.a['name']}, so world coordinates mean nothing", "use `at`, the coordinates of `map info`")
        return geo.rotate(geo.conj(geo.world(self.inst["rotation"], mlo=True)), geo.sub(p, self.inst["position"]))

    def turn(self) -> float:
        return geo.heading(geo.world(self.inst["rotation"], mlo=True)) if self.inst else 0.0

    # rooms
    def room(self, value, where: str) -> int:
        rooms = self.a["rooms"] if self.a else []
        if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < len(rooms):
            return value
        text = str(value).lower()
        exact = [i for i, r in enumerate(rooms) if r["name"].lower() == text]
        hits = exact or [i for i, r in enumerate(rooms) if r["name"].lower().endswith("_" + text)] \
            or [i for i, r in enumerate(rooms) if text in r["name"].lower()]
        if len(hits) != 1:
            raise ForgeError(f"{where}: {'several rooms fit' if hits else 'no room'} {value!r}",
                             "rooms: " + ", ".join(f"{i} {r['name']}" for i, r in enumerate(rooms) if i) if rooms else "a plain map has no rooms")
        return hits[0]

    def room_at(self, p) -> int:
        """The smallest room around a point, 0 when it is in none."""
        best, size = 0, math.inf
        for i, r in enumerate(self.a["rooms"]):
            lo, hi = r["bbMin"], r["bbMax"]
            if i and all(lo[k] - 0.3 <= p[k] <= hi[k] + 0.3 for k in range(3)):
                volume = math.prod(hi[k] - lo[k] for k in range(3))
                if volume < size:
                    best, size = i, volume
        return best

    def home(self, i: int) -> tuple[str, int] | None:
        for kind, rows in (("room", self.a["rooms"]), ("portal", self.a["portals"])):
            for n, r in enumerate(rows):
                if i in r["attachedObjects"]:
                    return kind, n
        return None

    def floor(self, x: float, y: float, room: int) -> float:
        """Height of the highest floor below eye level at a spot of a room, from the collision."""
        r = self.a["rooms"][room]
        low, best = r["bbMin"][2], None
        for p, q, s in self.ground:
            d = (q[0] - p[0]) * (s[1] - p[1]) - (q[1] - p[1]) * (s[0] - p[0])
            if abs(d) < 1e-9:
                continue
            u = ((x - p[0]) * (s[1] - p[1]) - (y - p[1]) * (s[0] - p[0])) / d
            v = ((q[0] - p[0]) * (y - p[1]) - (q[1] - p[1]) * (x - p[0])) / d
            if u >= -1e-4 and v >= -1e-4 and u + v <= 1.0001:
                z = p[2] + u * (q[2] - p[2]) + v * (s[2] - p[2])
                if low - 0.5 <= z <= min(low + 1.2, r["bbMax"][2]) and (best is None or abs(z - low) < abs(best - low)):
                    best = z
        if best is None:
            self.notes.append(f"no collision under {_short((x, y), 2)} in {r['name']}: its height is the lower edge of the room, look at the picture")
        return low if best is None else best

    # objects
    def objects(self, o: dict, where: str) -> tuple[list, list[int], dict | None]:
        """(the list they are in, their numbers, the entity set) for what a change names."""
        rows, group = self.host["entities"], None
        if "set" in o:
            group = self.group(o["set"], where)
            rows = group["entities"]
        gone = self.gone if group is None else group.setdefault("_gone", set())
        live = [i for i in range(len(rows)) if i not in gone and rows[i]["_type"] != "CMloInstanceDef"]
        want = o.get("object")
        if want is None:
            raise ForgeError(f"{where} names no object", 'write "object": 12 or "object": "prop_table_03"; `map info <resource> --room <name>` lists them')
        if isinstance(want, int) and not isinstance(want, bool):
            if want not in live:
                raise ForgeError(f"{where}: there is no object {want}", "the numbers are those `map info <resource> --room <name>` prints")
            return rows, [want], group
        h = meta.name_hash(places.model_name(want))
        hits = [i for i in live if meta.name_hash(rows[i]["archetypeName"]) == h]
        if "room" in o and self.a:
            r = self.room(o["room"], where)
            hits = [i for i in hits if (group["locations"][i] == r if group else self.home(i) == ("room", r))]
        if "portal" in o and self.a and not group:
            hits = [i for i in hits if self.home(i) == ("portal", o["portal"])]
        if "near" in o:
            p = build.point(o["near"], where + ".near")
            hits = sorted(hits, key=lambda i: math.dist(rows[i]["position"], p))[: len(hits) if o.get("every") else 1]
        if not hits:
            raise ForgeError(f"{where}: no {want} here", "`map info <resource> --room <name>` lists the objects of a room")
        if len(hits) > 1 and not o.get("every"):
            raise ForgeError(f"{where}: {len(hits)} times {want}",
                             'say which: "object": <number>, "near": [x, y, z], or "every": true. They are '
                             + ", ".join(f"{i} at {_short(rows[i]['position'], 1)}" for i in hits[:8]))
        return rows, hits, group

    def group(self, name, where: str, make: bool = False) -> dict:
        if not self.a:
            raise ForgeError(f"{where}: entity sets belong to interiors", "leave `set` out")
        h = meta.name_hash(str(name).lower())
        for s in self.a["entitySets"]:
            if meta.name_hash(s["name"]) == h:
                return s
        if not make:
            raise ForgeError(f"{where}: no entity set {name!r}", "sets: " + (", ".join(s["name"] for s in self.a["entitySets"]) or "none"))
        s = meta.new("CMloEntitySet", name=str(name).lower())
        self.a["entitySets"].append(s)
        return s

    # changes
    def spot(self, o: dict, where: str, model: str, room: int | None) -> tuple:
        """(position, room) from `at` or `world`; two numbers put the model on the floor."""
        if ("at" in o) == ("world" in o):
            raise ForgeError(f"{where} needs `at` or `world`", "`at` counts as `map info` does, `world` is a place in the game")
        if "world" in o:
            return self.from_world(build.point(o["world"], where + ".world")), room
        at = o["at"]
        if not (isinstance(at, (list, tuple)) and len(at) == 2 and all(isinstance(c, (int, float)) for c in at)):
            return build.point(at, where + ".at"), room
        if not self.a:
            raise ForgeError(f"{where}: a map outside needs a height", '`at`: [x, y, z]; `fivemforge vanilla at <x> <y>` tells the ground')
        if room is None:
            fits = [i for i, r in enumerate(self.a["rooms"]) if i and all(r["bbMin"][k] <= at[k] <= r["bbMax"][k] for k in (0, 1))]
            if len(fits) != 1:
                raise ForgeError(f"{where}: {'several rooms are' if fits else 'no room is'} at {list(at)}", 'name the room: "room": "bar"')
            room = fits[0]
        d = build.dims(model, self.own)
        if not d:
            self.notes.append(f"{where}: the size of {model} is unknown, its middle now lies on the floor")
        return (float(at[0]), float(at[1]), self.floor(*at, room) - (d["lo"][2] if d else 0.0)), room

    def rotation(self, o: dict, where: str):
        """The rotation in the space of the interior; `heading` beside `world` is the one of the world."""
        if "rot" in o:
            r = build.point(o["rot"], where + ".rot")
            q = geo.from_euler(*r)
        else:
            q = geo.from_euler(0, 0, float(o.get("heading", 0)))
        return geo.mul(geo.conj(geo.world(self.inst["rotation"], mlo=True)), q) if "world" in o and self.inst else q

    def known(self, model: str, where: str):
        if not build.dims(model, self.own) and not models.known(model):
            near = models.near(model)
            self.notes.append(f"{where}: {model} is neither in this resource nor in the game" + (f"; close: {', '.join(near[:4])}" if near else "")
                              + ". From another resource it works when that one starts first")

    def add(self, o: dict, where: str):
        model = places.model_name(o.get("model", ""))
        if not model:
            raise ForgeError(f"{where} names no model", DOES["add"])
        self.known(model, where)
        room = self.room(o["room"], where) if "room" in o else None
        portal = o.get("portal")
        if portal is not None and not (self.a and isinstance(portal, int) and 0 <= portal < len(self.a["portals"])):
            raise ForgeError(f"{where}: no portal {portal}", "`map info <resource> --full` lists the portals")
        pos, room = self.spot(o, where, model, room)
        q = self.rotation(o, where)
        item = places._entry({k: v for k, v in o.items() if k not in ("room", "portal", "set", "world", "heading", "rot")} | {"at": list(pos)}, None)
        item.rot = q
        e = build.entity(item, None, self.own)
        entry = {"did": "add", "model": model, "at": _short(pos), "world": _short(self.to_world(pos))}
        if not self.a:
            self.m["entities"].append(e)
            self.touched.add(len(self.m["entities"]) - 1)
            self.log.append({**entry, "object": len(self.m["entities"]) - 1})
            return
        if room is None and portal is None:
            room = self.room_at(pos)
            if not room:
                raise ForgeError(f"{where}: {_short(pos, 2)} is in no room", 'name the room, or correct the position; "room": 0 is the outside')
        if portal is None:
            self.stray(pos, room, where, model)
        if "set" in o:
            s = self.group(o["set"], where, make=True)
            s["entities"].append(e)
            s["locations"].append(room or 0)
            self.log.append({**entry, "set": s["name"], "room": self.a["rooms"][room or 0]["name"]})
            return
        n = len(self.a["entities"])
        self.a["entities"].append(e)
        self.touched.add(n)
        holder = self.a["portals"][portal] if portal is not None else self.a["rooms"][room]
        holder["attachedObjects"].append(n)
        d = build.dims(model, self.own)
        if d and d["kind"] == "door" and portal is None:
            self.notes.append(f"{where}: {model} is a door; in an opening it belongs to the portal (`portal`: number), or it vanishes with its room")
        self.log.append({**entry, "object": n, **({"portal": portal} if portal is not None else {"room": self.a["rooms"][room]["name"]})})

    def stray(self, pos, room: int, where: str, model: str):
        r = self.a["rooms"][room]
        if room and any(not r["bbMin"][k] - LOST <= pos[k] <= r["bbMax"][k] + LOST for k in range(3)):
            there = self.room_at(pos)
            self.notes.append(f"{where}: {model} at {_short(pos, 2)} is outside {r['name']}"
                              + (f", in {self.a['rooms'][there]['name']}" if there else "") + ": it is only drawn while its room is seen")

    def move(self, o: dict, where: str):
        rows, hits, group = self.objects(o, where)
        if not set(o) & {"at", "world", "by", "heading", "rot", "to_room"}:
            raise ForgeError(f"{where} says nothing to change", DOES["move"])
        if len(hits) > 1 and not ("by" in o):
            raise ForgeError(f"{where}: {len(hits)} objects cannot stand in one place", "move several with `by` [dx, dy, dz]")
        for i in hits:
            e = rows[i]
            if e["numChildren"] or e["parentIndex"] >= 0 and not self.a:
                self.notes.append(f"{where}: {e['archetypeName']} has a coarse version for the distance, which stays where it was")
            before, room = e["position"], None
            if group is None:
                self.touched.add(i)
            if "to_room" in o:
                room = self.room(o["to_room"], where)
            elif self.a and not group and (at := self.home(i)) and at[0] == "room":
                room = at[1]
            elif group:
                room = group["locations"][i]
            if "by" in o:
                e["position"] = geo.add(before, build.point(o["by"], where + ".by"))
            elif "at" in o or "world" in o:
                e["position"], _ = self.spot(o, where, e["archetypeName"], room)
            if "heading" in o or "rot" in o:
                q = self.rotation(o, where)
                e["rotation"] = geo.stored(q)
                pitch, roll, _ = geo.to_euler(q)
                if abs(pitch) > 0.01 or abs(roll) > 0.01:
                    e["flags"] |= places.FULL_ROTATION
            if self.a and room is not None:
                now = room if "to_room" in o or not room else self.room_at(e["position"]) or room
                if group:
                    group["locations"][i] = now
                elif (at := self.home(i)) and at != ("room", now):
                    (self.a["rooms"] if at[0] == "room" else self.a["portals"])[at[1]]["attachedObjects"].remove(i)
                    self.a["rooms"][now]["attachedObjects"].append(i)
                self.stray(e["position"], now, where, e["archetypeName"])
            self.log.append({"did": "move", "object": i, "model": e["archetypeName"], "from": _short(before), "at": _short(e["position"]),
                             "world": _short(self.to_world(e["position"])),
                             **({"room": self.a["rooms"][now]["name"]} if self.a and room is not None else {})})
            self.door(e["archetypeName"], where)

    def door(self, model: str, where: str):
        d = build.dims(model, self.own)
        if d and d["kind"] == "door":
            self.notes.append(f"{where}: {model} is a door; door locks know it by its model and place, change them there too")

    def remove(self, o: dict, where: str):
        rows, hits, group = self.objects(o, where)
        for i in hits:
            e = rows[i]
            if not self.a and (e["numChildren"] or e["parentIndex"] >= 0):
                raise ForgeError(f"{where}: {e['archetypeName']} belongs to a chain of distance models that count each other",
                                 "hide it instead with `remove` of `fivemforge map build`, as in fivemforge guide maps")
            (self.gone if group is None else group["_gone"]).add(i)
            self.log.append({"did": "remove", "object": i, "model": e["archetypeName"], "at": _short(e["position"])})
            self.door(e["archetypeName"], where)

    def replace(self, o: dict, where: str):
        rows, hits, _ = self.objects(o, where)
        model = places.model_name(o.get("model", ""))
        if not model:
            raise ForgeError(f"{where} names no new model", DOES["replace"])
        self.known(model, where)
        new = build.dims(model, self.own)
        for i in hits:
            e = rows[i]
            old = build.dims(e["archetypeName"], self.own)
            self.door(e["archetypeName"], where)
            self.touched.add(i)
            self.log.append({"did": "replace", "object": i, "model": e["archetypeName"], "with": model, "at": _short(e["position"])})
            if old and new and abs(old["lo"][2] - new["lo"][2]) > 0.02 and abs(e["rotation"][0]) + abs(e["rotation"][1]) < 1e-3:
                x, y, z = e["position"]
                e["position"] = (x, y, z + (old["lo"][2] - new["lo"][2]) * e["scaleZ"])
                self.log[-1]["now_at"] = _short(e["position"])
            e["archetypeName"] = model
            if "tint" in o:
                e["tintValue"] = int(o["tint"])
            if "lod" in o or new and new["lod"] > 0:
                e["lodDist"] = float(o.get("lod") or new["lod"])
            if new and new["kind"] == "door":
                e["flags"] &= ~places.STATIC

    def light(self, o: dict, where: str):
        r = self.a["rooms"][self.room(o.get("room"), where)]
        was = {}
        for key, field in (("timecycle", "timecycleName"), ("secondary", "secondaryTimecycleName"), ("blend", "blend"), ("flags", "flags")):
            if key in o:
                was[key] = [r[field], o[key]]
                r[field] = float(o[key]) if key == "blend" else o[key]
        if not was:
            raise ForgeError(f"{where} says nothing to change", DOES["room"])
        self.notes += models.timecycle_notes(o[k] for k in ("timecycle", "secondary") if o.get(k))
        self.log.append({"did": "room", "room": r["name"], **was})

    def opening(self, o: dict, where: str):
        n = o.get("portal")
        if not isinstance(n, int) or not 0 <= n < len(self.a["portals"]):
            raise ForgeError(f"{where}: no portal {n}", "`map info <resource> --full` lists the portals")
        was = {}
        for key, field in (("flags", "flags"), ("opacity", "opacity"), ("audio", "audioOcclusion")):
            if key in o:
                was[key] = [self.a["portals"][n][field], int(o[key])]
                self.a["portals"][n][field] = int(o[key])
        if not was:
            raise ForgeError(f"{where} says nothing to change", DOES["portal"])
        self.log.append({"did": "portal", "portal": n, **was})

    def fit(self, o: dict, where: str):
        h = meta.name_hash(places.model_name(o.get("model", "")))
        a = next((x for x in self.defined if meta.name_hash(x["name"]) == h and x["_type"] != "CMloArchetypeDef"), None)
        file = next((p for p in self.folder.rglob("*.ydr") if meta.name_hash(p.stem.lower()) == h and "stream_enhanced" not in p.parts), None)
        if not a or not file:
            raise ForgeError(f"{where}: {o.get('model')!r} is not a model of this interior with a .ydr beside it", DOES["fit"])
        lo, hi = inspect([file])[0]["models"][0]["box"]
        self.log.append({"did": "fit", "model": a["name"], "was": [_short(a["bbMin"], 2), _short(a["bbMax"], 2)], "now": [_short(lo, 2), _short(hi, 2)]})
        a["bbMin"], a["bbMax"], a["bsCentre"] = tuple(lo), tuple(hi), geo.scale(geo.add(lo, hi), 0.5)
        a["bsRadius"] = math.dist(lo, hi) / 2

    def _between(self, o: dict, where: str) -> tuple:
        rows = o.get("between")
        if not isinstance(rows, (list, tuple)) or len(rows) != 2:
            raise ForgeError(f"{where} needs `between`: two corners of a box", DOES[o["do"]])
        lo, hi = geo.bounds(build.point(p, where + ".between") for p in rows)
        if any(b - a < 0.01 for a, b in zip(lo, hi)):
            raise ForgeError(f"{where}: the box is flat", "`between` holds two opposite corners, each [x, y, z]")
        return lo, hi

    def cut_open(self, o: dict, where: str):
        rooms = self.a["rooms"]
        one, two = (0 if str(o.get(k, "")).lower() in ("outside", "0", "limbo") else self.room(o.get(k), f"{where}.{k}") for k in ("from", "to"))
        if one == two:
            raise ForgeError(f"{where}: an opening joins two rooms, or a room and `outside`", DOES["opening"])
        if not one:
            one, two = two, one  # the way outside always ends in limbo
        if "corners" in o:
            c = [build.point(p, where + ".corners") for p in o["corners"]]
            if len(c) != 4:
                raise ForgeError(f"{where}: a portal has four corners", DOES["opening"])
        else:
            lo, hi = self._between(o, where)
            k = min(range(3), key=lambda i: hi[i] - lo[i])
            u, v = (i for i in range(3) if i != k)
            c = []
            for s, t in ((0, 0), (1, 0), (1, 1), (0, 1)):
                p = [0.0, 0.0, 0.0]
                p[k], p[u], p[v] = (lo[k] + hi[k]) / 2, (lo, hi)[s][u], (lo, hi)[t][v]
                c.append(tuple(p))
        middle, front = geo.scale(geo.add(geo.add(c[0], c[1]), geo.add(c[2], c[3])), 0.25), geo.unit(geo.normal(c[:3]))

        def side(i: int) -> float:
            """Which side of the opening a room lies on: positive in front of it."""
            r = rooms[i]
            nearest = tuple(max(a, min(b, x)) for a, b, x in zip(r["bbMin"], r["bbMax"], middle))
            if math.dist(nearest, middle) > 1.0:
                self.notes.append(f"{where}: {r['name']} is {math.dist(nearest, middle):.1f} m away from this opening")
            return geo.dot(front, geo.sub(geo.scale(geo.add(r["bbMin"], r["bbMax"]), 0.5), middle))
        if side(two) < 0 if two else side(one) > 0:  # the front of a portal looks into the room it leads to
            c.reverse()
        n = len(self.a["portals"])
        self.a["portals"].append(meta.new("CMloPortalDef", roomFrom=one, roomTo=two, flags=int(o.get("flags", 0)), corners=c))
        for i in (one, two):
            rooms[i]["portalCount"] += 1
        if 0 in (one, two) and self.inst and not int(o.get("flags", 0)) & 2:
            self.inst["numExitPortals"] += 1
        self.log.append({"did": "opening", "portal": n, "from": rooms[one]["name"], "to": rooms[two]["name"], "corners": [_short(p, 2) for p in c]})

    def another_room(self, o: dict, where: str):
        lo, hi = self._between(o, where)
        name = str(o.get("name") or "")
        if not name or any(r["name"].lower() == name.lower() for r in self.a["rooms"]):
            raise ForgeError(f"{where}: a new room needs a name of its own", DOES["new_room"])
        like = self.a["rooms"][min(1, len(self.a["rooms"]) - 1)]
        light = o.get("timecycle", like["timecycleName"])
        self.a["rooms"].append(meta.new("CMloRoomDef", name=name, bbMin=lo, bbMax=hi, blend=float(o.get("blend", 1.0)), timecycleName=light,
                                        secondaryTimecycleName=o.get("secondary", ""), flags=int(o.get("flags", like["flags"])),
                                        floorId=like["floorId"], exteriorVisibiltyDepth=-1))
        self.notes += models.timecycle_notes([light])
        self.log.append({"did": "new_room", "room": name, "index": len(self.a["rooms"]) - 1, "timecycle": light})
        self.notes.append(f"{where}: the floor of {name} in the collision has to carry room {len(self.a['rooms']) - 1}, and it needs an opening")

    def sets(self, o: dict, where: str):
        name = str(o.get("set") or "").lower()
        if not name:
            raise ForgeError(f"{where} names no set", DOES["set"])
        if o.get("drop"):
            s = self.group(name, where)
            self.a["entitySets"].remove(s)
            self.switch(s["name"], False)
            self.log.append({"did": "drop the set", "set": s["name"], "objects": len(s["entities"])})
            return
        self.group(name, where, make=bool(o.get("objects")))
        for n, x in enumerate(o.get("objects") or []):
            at = f"{where}.objects[{n}]"
            if not isinstance(x, dict):
                raise ForgeError(f"{at} is no object", DOES["add"])
            only(x, FIELDS["add"], at)
            self.add({**x, "set": name}, at)
        if "on" in o:
            if not self.inst:
                raise ForgeError(f"{where}: no ymap here places the interior, and that is where a set is on by default", "leave `on` out")
            self.switch(name, bool(o["on"]))
            self.log.append({"did": "set", "set": name, "on_by_default": bool(o["on"])})
            self.notes.append(f"set {name}: a script that switches it (ActivateInteriorEntitySet) has the last word")

    def switch(self, name: str, on: bool):
        if self.inst:
            h = meta.name_hash(name)
            rest = [x for x in self.inst["defaultEntitySets"] if meta.name_hash(x) != h]
            self.inst["defaultEntitySets"] = [*rest, name] if on else rest

    def place(self, o: dict, where: str):
        if not self.inst:
            raise ForgeError(f"{where}: no ymap here places an interior", "give the resource that holds the ymap ending in _milo_")
        before, turn = self.inst["position"], self.turn()
        if "world" in o:
            self.inst["position"] = build.point(o["world"], where + ".world")
        if "heading" in o:
            self.inst["rotation"] = geo.stored(geo.from_euler(0, 0, float(o["heading"])), mlo=True)
        boxes = [p for i, r in enumerate(self.a["rooms"]) if i for p in (r["bbMin"], r["bbMax"])]
        if boxes:
            lo, hi = geo.world_box(*geo.bounds(boxes), self.inst["position"], geo.world(self.inst["rotation"], mlo=True))
            self.m["entitiesExtentsMin"], self.m["entitiesExtentsMax"] = lo, hi
            self.m["streamingExtentsMin"], self.m["streamingExtentsMax"] = geo.grow(lo, hi, max(self.inst["lodDist"], 100.0))
        self.log.append({"did": "place", "from": [*_short(before), round(turn, 1)], "to": [*_short(self.inst["position"]), round(self.turn(), 1)]})
        self.notes.append("what stays behind: collision in a ymap of its own, holes cut into the game's map, sound occlusion (.ymt), doors, targets "
                          "and teleports in scripts")

    # the end
    def cover(self, touched: list):
        """Let both boxes of a map reach around what is new. They never shrink: models unknown here had a say in them."""
        part = {**self.m, "entities": [self.m["entities"][i] for i in touched], "carGenerators": [], "timeCycleModifiers": []}
        if not touched:
            return
        build.extents(part, self.own)
        for kind in ("entities", "streaming"):
            lo, hi = f"{kind}ExtentsMin", f"{kind}ExtentsMax"
            if self.m[lo] != self.m[hi]:
                part[lo], part[hi] = geo.bounds([part[lo], part[hi], self.m[lo], self.m[hi]])
            self.m[lo], self.m[hi] = part[lo], part[hi]

    def finish(self):
        """Take the removed objects out and count every reference anew."""
        def compact(rows, gone):
            new = {old: k for k, old in enumerate(i for i in range(len(rows)) if i not in gone)}
            return [e for i, e in enumerate(rows) if i not in gone], new
        for s in (self.a or {}).get("entitySets", []):
            gone = s.pop("_gone", set())
            s["locations"] = [x for i, x in enumerate(s["locations"]) if i not in gone]
            s["entities"], _ = compact(s["entities"], gone)
        self.host["entities"], new = compact(self.host["entities"], self.gone)
        if self.a:
            for holder in (*self.a["rooms"], *self.a["portals"]):
                holder["attachedObjects"] = [new[i] for i in holder["attachedObjects"] if i in new]
        else:
            self.cover([new[i] for i in sorted(self.touched) if i in new])
            self.m["contentFlags"] |= build.content_flags(self.m)
        if self.gone and any(x["did"] in ("add", "move", "replace") for x in self.log):
            self.notes.append("objects were removed, so numbers above them have changed: list them again before the next edit")

    def placement_warnings(self) -> list[str]:
        """Check newly added or moved interior entities for portal blocking, heavy overlap, or floating."""
        if not self.a or not self.touched:
            return []
        warnings: list[str] = []
        entities = self.a["entities"]

        def box_of(e: dict):
            d = build.dims(e["archetypeName"], self.own)
            if not d:
                return None
            return geo.world_box(d["lo"], d["hi"], e["position"], geo.world(e["rotation"]), e.get("scaleXY", 1.0), e.get("scaleZ", 1.0))

        def overlap_vol(b1, b2) -> float:
            ox = min(b1[1][0], b2[1][0]) - max(b1[0][0], b2[0][0])
            oy = min(b1[1][1], b2[1][1]) - max(b1[0][1], b2[0][1])
            oz = min(b1[1][2], b2[1][2]) - max(b1[0][2], b2[0][2])
            return ox * oy * oz if ox > 0 and oy > 0 and oz > 0 else 0.0

        def vol(b) -> float:
            return max(0.0, (b[1][0] - b[0][0]) * (b[1][1] - b[0][1]) * (b[1][2] - b[0][2]))

        live_boxes = {i: box_of(e) for i, e in enumerate(entities) if i not in self.gone}
        for i in sorted(self.touched):
            if i in self.gone or i >= len(entities):
                continue
            e = entities[i]
            b = live_boxes.get(i)
            if not b:
                continue
            h = b[1][2] - b[0][2]
            if h < 0.08:  # thin rug, mat or decal
                continue
            home = self.home(i)
            # 1. Portal blocking (skip doors attached to that portal)
            for p_idx, p in enumerate(self.a["portals"]):
                if i in p["attachedObjects"] or len(p["corners"]) != 4:
                    continue
                p_lo, p_hi = geo.bounds([c[:3] for c in p["corners"]])
                # thicken portal plane slightly so perpendicular props trigger
                p_lo = (p_lo[0] - 0.15, p_lo[1] - 0.15, p_lo[2])
                p_hi = (p_hi[0] + 0.15, p_hi[1] + 0.15, p_hi[2])
                if overlap_vol(b, (p_lo, p_hi)) > 0.02:
                    warnings.append(f"object {i} ({e['archetypeName']}) blocks portal {p_idx}")
                    if len(warnings) >= 20:
                        return warnings
            # 2. Prop-on-prop overlap in same room (> 50% of smaller volume)
            if home and home[0] == "room":
                room_objs = self.a["rooms"][home[1]]["attachedObjects"]
                bv = vol(b)
                for j in room_objs:
                    if j == i or j in self.gone or j >= len(entities):
                        continue
                    ob = live_boxes.get(j)
                    if not ob or (ob[1][2] - ob[0][2]) < 0.08:
                        continue
                    # skip room shells (> 6m wide)
                    if max(ob[1][0] - ob[0][0], ob[1][1] - ob[0][1]) > 6.0:
                        continue
                    small = min(bv, vol(ob))
                    if small > 0.005 and overlap_vol(b, ob) > 0.5 * small:
                        warnings.append(f"object {i} ({e['archetypeName']}) overlaps object {j} ({entities[j]['archetypeName']})")
                        if len(warnings) >= 20:
                            return warnings
            # 3. Floating check (against collision floor when available, and not resting on another prop)
            if self.ground and home and home[0] == "room":
                mid_x, mid_y = (b[0][0] + b[1][0]) / 2, (b[0][1] + b[1][1]) / 2
                fl_z = self.floor(mid_x, mid_y, home[1])
                gap = b[0][2] - fl_z
                if gap > 0.25:
                    resting = any(
                        j != i and (ob := live_boxes.get(j)) is not None
                        and ob[0][0] - 0.1 <= mid_x <= ob[1][0] + 0.1
                        and ob[0][1] - 0.1 <= mid_y <= ob[1][1] + 0.1
                        and abs(b[0][2] - ob[1][2]) <= 0.15
                        for j in self.a["rooms"][home[1]]["attachedObjects"]
                        if j not in self.gone and j < len(entities)
                    )
                    if not resting:
                        warnings.append(f"object {i} ({e['archetypeName']}) floats {gap:.2f} m above floor")
                        if len(warnings) >= 20:
                            return warnings
        return warnings


# ---- files ------------------------------------------------------------------------------------------------------------------

def _source(path: Path, names: Path, tmp: Path) -> dict:
    """The file through the converter's XML, which keeps grass, lights and blocks this package only counts."""
    if meta.is_xml(path.read_bytes()):
        m = meta.load(path)
    else:
        xml = tmp / f"{path.name}.xml"
        rage.to_xml(path, xml, names=names)
        m = meta.from_xml(xml.read_text(encoding="utf-8-sig"))
        if m["_type"] == "CMapData":  # empty parts that an old exporter described wrongly or not at all
            real = meta.load(path)
            m |= {k: None for k in meta.RAW if real[k] is None and (k != "block" or "<error" in (m[k] or ""))}
    left = [p for p in m["_problems"] if not re.search(r"/padding\d+$", p["at"])]  # filler between fields, which some older files spell out
    if left:
        p = left[0]
        raise ForgeError(f"{path.name}: {p['message']} ({p['at']})", "this file cannot be edited without a loss: " + p["fix"])
    return m


def _same(a, b, where: str = "") -> str:
    """The first place where two files differ, names compared as the hashes the game sees."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in a.keys() | b.keys():
            if not k.startswith("_") or k == "_type":
                if k not in a or k not in b:
                    return f"{where}.{k}"
                if d := _same(a[k], b[k], f"{where}.{k}"):
                    return d
        return ""
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if len(a) != len(b):
            return f"{where}: {len(a)} and {len(b)}"
        return next((d for i, (x, y) in enumerate(zip(a, b)) if (d := _same(x, y, f"{where}[{i}]"))), "")
    if isinstance(a, str) and isinstance(b, str):
        return "" if a == b or "".join(a.split()) == "".join(b.split()) or meta.name_hash(a) == meta.name_hash(b) else where
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return "" if a == b or abs(a - b) <= 1e-5 * max(1.0, abs(a), abs(b)) or isinstance(a, int) and (a - b) % (1 << 32) == 0 else where
    return "" if a == b else where


def _write(m: dict, file: str, names: Path, tmp: Path) -> Path:
    xml, out = tmp / "new" / f"{file}.xml", tmp / "out" / file
    write_text(xml, meta.to_xml(m))
    r = rage.to_bin(xml, out)
    if r.get("not_imported"):
        raise ForgeError(f"{file}: the converter ignored {r['not_imported'][:3]}", "nothing was written; edit this file in CodeWalker")
    if d := _same(m, _source(out, names, tmp / "back")):
        raise ForgeError(f"{file} does not read back as it was written: {d}", "nothing was written; edit this file in CodeWalker")
    return out


def _pick(files: check.Loaded, spec: dict) -> tuple:
    """(interior's ytyp stem, archetype number, ymap stem) the changes are about."""
    inside = {meta.name_hash(a["name"]): (stem, n, a["name"]) for stem, (_, m) in files.types.items() for n, a in enumerate(m["archetypes"])
              if a["_type"] == "CMloArchetypeDef"}
    want, plain = spec.get("interior"), spec.get("map")
    if want and plain:
        raise ForgeError("changes are for one interior or one map", "two files of changes, one after the other")
    if want:
        if meta.name_hash(str(want).lower()) not in inside:
            raise ForgeError(f"no interior {want!r} here", "interiors: " + (", ".join(x[2] for x in inside.values()) or "none"))
        stem, n, _ = inside[meta.name_hash(str(want).lower())]
    elif inside and not plain:
        if len(inside) > 1:
            raise ForgeError(f"{len(inside)} interiors are here", 'say which: "interior": one of ' + ", ".join(x[2] for x in inside.values()))
        stem, n, _ = next(iter(inside.values()))
    else:
        maps = {s: m for s, (_, m) in files.maps.items()}
        name = str(plain or "").lower().removesuffix(".ymap")
        if plain and name not in maps or not plain and len(maps) != 1:
            raise ForgeError(f"no map {plain!r} here" if plain else f"{len(maps)} maps are here",
                             'say which: "map": one of ' + ", ".join(sorted(maps)[:20]) if maps else "give a resource with a .ymap or .ytyp")
        return None, None, name or next(iter(maps))
    h = meta.name_hash(files.types[stem][1]["archetypes"][n]["name"])
    at = [s for s, (_, m) in files.maps.items() if any(e["_type"] == "CMloInstanceDef" and meta.name_hash(e["archetypeName"]) == h
                                                       for e in m["entities"])]
    return stem, n, at[0] if at else None


def _ground(files: check.Loaded, names: set) -> list:
    """The flat triangles of the interior's collision, as three corners each."""
    out = []
    for stem, (path, _) in files.bounds.items():
        if names and meta.name_hash(stem.removeprefix("hi@")) not in names:
            continue
        for part in bounds.load(path)["parts"]:
            for i, j, k, _ in part.triangles:
                p, q, r = part.vertices[i], part.vertices[j], part.vertices[k]
                n = geo.cross(geo.sub(q, p), geo.sub(r, p))
                if abs(n[2]) > 0.8 * geo.length(n) > 0:
                    out.append((p, q, r))
    return out


def read_changes(path) -> dict:
    path = Path(path)
    if not path.is_file():
        raise ForgeError(f"no file {path}", 'write {"changes": [{"do": "add", ...}]}; fivemforge guide mlo-edit')
    try:
        spec = load_json(path)
    except ValueError as e:
        raise ForgeError(f"{path.name} is not valid JSON: {e}", "fix the JSON") from e
    spec = {"changes": spec} if isinstance(spec, list) else spec
    if not isinstance(spec, dict) or not isinstance(spec.get("changes"), list) or not spec["changes"]:
        raise ForgeError(f"{path.name} lists no changes", 'write {"changes": [{"do": "add", ...}]}')
    only(spec, ("interior", "map", "changes"), path.name)
    for n, o in enumerate(spec["changes"]):
        if not isinstance(o, dict) or o.get("do") not in FIELDS:
            raise ForgeError(f"changes[{n}] does nothing known", "`do` is one of " + ", ".join(FIELDS) + "; " + DOES["add"])
        only(o, ("do", *FIELDS[o["do"]]), f"changes[{n}]")
    return spec


def run(source, changes, out=None, *, force: bool = False) -> dict:
    """Apply a file of changes to a resource, folder or file. Without `out` nothing is written: the answer says what would happen."""
    source, spec = Path(source), read_changes(changes)
    base = source if source.is_dir() else source.parent
    files = check.load(check.files(source), base)
    stem, number, place = _pick(files, spec)
    before = {(f.rule, f.file, f.message) for f in check.check(files)}
    with tempfile.TemporaryDirectory(prefix="forge-edit-") as td:
        tmp = Path(td)
        known = tmp / "names.txt"
        write_text(known, "\n".join(sorted({n for n in check.texts(check.files(source)).values()} | {
            a["name"] for _, m in files.types.values() for a in m["archetypes"]})))
        (tmp / "back").mkdir()
        types = _source(files.types[stem][0], known, tmp) if stem else None
        ymap = _source(files.maps[place][0], known, tmp) if place else None
        a = types["archetypes"][number] if types else None
        physics = {meta.name_hash(x) for x in [a["physicsDictionary"] if a else "", *(ymap or {}).get("physicsDictionaries", [])] if x}
        needs_ground = a and any(
            isinstance(o.get("at"), list) and len(o["at"]) == 2 or o.get("do") in ("add", "move")
            for c in spec["changes"] for o in [c, *(c.get("objects") or [])] if isinstance(o, dict)
        )
        ground = (_ground(files, physics) or _ground(files, set())) if needs_ground else []
        work = Work(a, ymap, build.resource_dims(base), ground)
        work.defined, work.folder = (types or {}).get("archetypes", []), base
        was = {f: meta.to_xml(m) for f, m in ((stem, types), (place, ymap)) if m}
        acts = {"add": work.add, "move": work.move, "remove": work.remove, "replace": work.replace, "room": work.light, "portal": work.opening,
                "opening": work.cut_open, "new_room": work.another_room, "set": work.sets, "place": work.place, "fit": work.fit}
        for n, o in enumerate(spec["changes"]):
            if not a and o["do"] not in ("add", "move", "remove", "replace"):
                raise ForgeError(f"changes[{n}]: `{o['do']}` is for interiors, {place} is a plain map", "use add, move, remove or replace")
            acts[o["do"]](o, f"changes[{n}]")
        placement_warnings = work.placement_warnings()
        work.finish()
        result = {"interior": a["name"]} if a else {"map": place}
        result["changes"] = work.log
        if work.notes:
            result["notes"] = list(dict.fromkeys(work.notes))
        if placement_warnings:
            result["placement_warnings"] = placement_warnings
        jobs = [(m, files_[f][0]) for f, m, files_ in ((stem, types, files.types), (place, ymap, files.maps)) if m and meta.to_xml(m) != was[f]]
        made = {path: _write(m, path.name.removesuffix(".xml"), known, tmp) for m, path in jobs}
        if out is None:
            return {"ok": True, "written": False, **result, "would_write": [files.rel(p) for p in made]}
        return {"ok": True, "written": True, **result, **_deliver(source, Path(out), made, before, force)}


def _deliver(source: Path, out: Path, made: dict, before: set, force: bool) -> dict:
    """Copy the resource, put the new files into the copy, and say what the checks find that was not there before."""
    source, here = source.resolve(), out.resolve() == source.resolve()
    if here and not force:
        raise ForgeError("that would replace the files of the original", "another --out for a changed copy, or --force; keep a backup or a git commit")
    if source.is_file():
        if out.is_dir() or not out.suffix:
            out = out / source.name
        if out.exists() and not force:
            raise ForgeError(f"{out} exists already", "another name, or --force")
        pairs = {next(iter(made), source): out}
        if len(made) > 1:
            raise ForgeError("the changes touch the ytyp and the ymap", "give the folder or resource that holds both")
    else:
        if out.exists() and any(out.iterdir()) and not force:
            raise ForgeError(f"{out} is not empty", "a new folder, or --force to write over it")
        if source in out.resolve().parents:
            raise ForgeError("the copy cannot lie inside the original", "choose a folder outside it")
        if not here:
            shutil.copytree(source, out, dirs_exist_ok=True, ignore=shutil.ignore_patterns(*SKIP))
        pairs = {p: out / p.resolve().relative_to(source) for p in made}
    written, notes = [], []
    for old, new in pairs.items():
        if old not in made:
            continue
        twins = [] if source.is_file() else [p for p in out.rglob(new.name) if p != new and "stream_enhanced" in p.parts]
        original = old.read_bytes()
        for p in [new, *twins]:
            if p in twins and p.read_bytes() != original:
                notes.append(f"{p.relative_to(out).as_posix()} was a different file and is unchanged: edit it on its own")
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(made[old], p)
            written.append(p.relative_to(out).as_posix() if out.is_dir() else p.name)
    files = check.load(check.files(out), out if out.is_dir() else out.parent)
    fresh = [f for f in check.check(files) if (f.rule, f.file, f.message) not in before and f.level != "info"]
    return {"out": str(out), "files": written, **({"left_alone": notes} if notes else {}),
            "read_back": "as written; everything else as before",
            "new_findings": [{"rule": f.rule, "at": f.file, "message": f.message} for f in fresh[:10]] or "none"}


def listing(files: check.Loaded, room: str, full: bool = False, interior: str | None = None) -> dict:
    """The objects of one room with their numbers and places, for `map info --room`."""
    all_mlos = [a for _, m in files.types.values() for a in m["archetypes"] if a["_type"] == "CMloArchetypeDef"]
    if not all_mlos:
        raise ForgeError("no interior here", "--room is for interiors (.ytyp)")
    candidates = [pick_interior(all_mlos, interior)] if interior else all_mlos
    out = []
    for a in candidates:
        ymap = next((y for _, y in files.maps.values() if any(meta.name_hash(e["archetypeName"]) == meta.name_hash(a["name"])
                                                              for e in y["entities"])), None)
        work = Work(a, ymap, {}, [])
        try:
            n = work.room(int(room) if room.isdigit() else room, a["name"])
        except ForgeError as e:
            out.append(e)
            continue

        def row(i, e, **more):
            pitch, roll, yaw = geo.to_euler(geo.world(e["rotation"]))
            turn = {"heading": round(yaw % 360, 1)} if abs(pitch) + abs(roll) < 0.05 else {"rot": _short((pitch, roll, yaw), 1)}
            return {"object": i, "model": e["archetypeName"], "at": _short(e["position"]), **turn,
                    **({"world": _short(work.to_world(e["position"]), 2)} if work.inst else {}), **more}
        r = a["rooms"][n]
        rows = [row(i, a["entities"][i]) for i in r["attachedObjects"] if i < len(a["entities"])]
        rows += [row(i, a["entities"][i], portal=k) for k, p in enumerate(a["portals"]) if n in (p["roomFrom"], p["roomTo"])
                 for i in p["attachedObjects"] if i < len(a["entities"])]
        rows += [row(i, e, set=s["name"]) for s in a["entitySets"] for i, e in enumerate(s["entities"]) if s["locations"][i: i + 1] == [n]]
        shown = rows if full else rows[:40]
        return {"interior": a["name"], "room": {"index": n, "name": r["name"], "from": _short(r["bbMin"], 2), "to": _short(r["bbMax"], 2),
                                                "timecycle": r["timecycleName"], "flags": r["flags"]},
                "objects": shown, **({"not_shown": f"{len(rows) - 40} more: --full"} if len(rows) > len(shown) else {})}
    raise out[0]
