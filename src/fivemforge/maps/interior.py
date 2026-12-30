"""map mlo: a described interior to a finished resource.

    {"name": "abc_bar", "at": [x, y, z], "heading": 0, "height": 3, "wall": 0.2, "materials": {"wall": "plaster #8a9a86", "floor": "wood_floor"},
     "rooms": {"bar": {"at": [0, 0], "size": [8, 6], "objects": [{"model": "prop_bar_stool_01", "at": [2, 3]}]},
               "wc": {"at": [8, 0], "size": [2.4, 3]}},
     "openings": [{"type": "door", "from": "bar", "to": "outside", "side": "south"},
                  {"type": "window", "from": "bar", "to": "outside", "side": "west", "count": 2}],
     "stairs": [...], "entity_sets": {"christmas": {"on": false, "objects": [...]}}, "outside": {"wall": "brick"}}

Positions of rooms are in metres on the middle lines of the walls, x east and y north before the heading turns everything; `at` of the interior
is where its [0, 0, 0] stands in the world.
"""
from __future__ import annotations

import json
import math
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from ..util import TEMPLATES, ForgeError, joaat, read_text
from . import bounds, build, drawable, furnish, geo, meta, models, places, props, shell, surfaces
from .package import Out, clean_name, only, read_spec
from .shell import direction, edges, inside

FIELDS = ("name", "at", "heading", "entrance", "inside", "height", "wall", "slab", "materials", "timecycle", "rooms", "openings", "stairs", "lifts", "entity_sets", "outside",
          "script", "seen", "private",
          "objects", "import", "models")
ROOM = ("at", "size", "outline", "z", "level", "height", "wall", "walls", "lower", "floor", "ceiling", "skirting", "frame", "trim", "timecycle", "flags",
        "lights", "objects", "blocks", "mesh", "origin")
OPENING = ("type", "from", "to", "side", "at", "direction", "width", "height", "sill", "count", "model", "material", "locked", "hinge")
STAIR = ("from", "to", "hole", "at", "direction", "width", "material", "rail")
LOOKS = {"wall": "plaster", "floor": "wood_floor", "ceiling": "plaster #e9e7e0", "skirting": "paint", "frame": "paint", "door": "wood",
         "metal": "metal", "glass": "glass"}
OUTSIDE = {"wall": "brick", "roof": "asphalt", "trim": "concrete", "base": 0.3, "parapet": 0.35}
SIZES = {"door": (0.96, 2.1, 0.0), "double_door": (1.7, 2.15, 0.0), "arch": (1.4, 2.25, 0.0), "window": (1.4, 1.2, 0.95)}
# openings that bring a door of the game along; two models are the left and the right leaf
READY = {"garage_door": ("door", "prop_sc1_21_g_door_01"), "big_garage_door": ("door", "prop_com_gar_door_01"), "cell_door": ("door", "v_ilev_ph_cellgate"),
         "secure_door": ("door", "v_ilev_arm_secdoor"), "vault_door": ("door", "v_ilev_cbankvauldoor01"),
         "glass_door": ("double_door", ("v_ilev_cor_doorglassa", "v_ilev_cor_doorglassb")),
         "lift_door": ("double_door", ("v_ilev_cor_doorlift01", "v_ilev_cor_doorlift02"))}
WAYS = {"east": 0, "north": 90, "west": 180, "south": 270}
ROOM_OPEN, ROOM_CLOSED = 96, 111
DOOR_FLAGS = 1 << 26 | 1 << 17 | 1 << 29  # door physics, moves, ambient scale
SWING = 7
SHELL_LOD = 120.0


@dataclass(eq=False)
class Room:
    name: str
    index: int
    outline: list
    z: float
    height: float
    looks: dict
    timecycle: str = ""
    flags: int | None = None
    lights: object = "auto"
    objects: list = field(default_factory=list)
    blocks: list = field(default_factory=list)
    skirting: bool = True
    trim: bool = True
    mesh: Path | None = None    # a model somebody made in place of the walls the forge builds, see brought.py
    origin: tuple = (0.0, 0.0, 0.0)


@dataclass(eq=False)
class Opening:
    kind: str
    a: Room
    b: Room | None          # None is the outside
    at: tuple               # middle of the opening on the middle line of the wall
    direction: tuple        # along the wall with room a on the left
    width: float
    bottom: float
    top: float
    spec: dict = field(default_factory=dict)

    @property
    def normal(self) -> tuple:
        return self.direction[1], -self.direction[0]

    def along(self, a, d) -> float:
        return d[0] * (self.at[0] - a[0]) + d[1] * (self.at[1] - a[1])

    def on(self, a, b, wall: float) -> bool:
        d = direction(a, b)
        away = abs(d[0] * (self.at[1] - a[1]) - d[1] * (self.at[0] - a[0]))
        return abs(d[0] * self.direction[1] - d[1] * self.direction[0]) < 1e-3 and away < wall / 2 + 0.01 and 0 < self.along(a, d) < math.dist(a, b)

    def corners(self) -> list:
        """Portal corners, turned so that they are seen counter-clockwise from room b."""
        (x, y), (dx, dy), h = self.at, self.direction, self.width / 2
        a, b = (x - dx * h, y - dy * h), (x + dx * h, y + dy * h)
        return [(*a, self.bottom), (*b, self.bottom), (*b, self.top), (*a, self.top)]


@dataclass(eq=False)
class Stair:
    low: Room
    high: Room
    at: tuple
    direction: tuple
    width: float
    steps: int       # treads; the floor above is the last step
    riser: float
    foot: list       # what it covers on the lower floor
    hole: list       # the opening in the upper one
    look: surfaces.Look
    rail: surfaces.Look | None
    exit: int = 1    # the side of the hole where the stair arrives

    def corners(self) -> list:
        z = (self.low.z + self.low.height + self.high.z) / 2
        return [(*p, z) for p in self.hole]


@dataclass
class Plan:
    name: str
    wall: float
    slab: float
    rooms: list
    openings: list
    stairs: list
    glass: surfaces.Look
    outside: dict | None
    door: surfaces.Look
    metal: surfaces.Look
    seen: float = SHELL_LOD   # metres from which it is drawn
    private: bool = False     # everybody is alone in it
    lifts: list = field(default_factory=list)  # [[(name of the floor, room, (x, y)), ...], ...]

    @staticmethod
    def side(a, b) -> str:
        """Compass side of the room on which a wall lies, for a counter-clockwise outline."""
        d = direction(a, b)
        turn = round(math.degrees(math.atan2(-d[0], d[1])) / 90) % 4
        return ("east", "north", "west", "south")[turn]


# ---- reading the spec --------------------------------------------------------------------------------------------------------

def number(value, where: str, lo: float, hi: float) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not lo <= value <= hi:
        raise ForgeError(f"{where}: {value!r} is out of range", f"a number from {lo:g} to {hi:g}, in metres")
    return float(value)


def pair(value, where: str) -> tuple:
    if not (isinstance(value, (list, tuple)) and len(value) == 2 and all(isinstance(c, (int, float)) and not isinstance(c, bool) for c in value)):
        raise ForgeError(f"{where}: {value!r} is not [x, y]", "two numbers in metres")
    return float(value[0]), float(value[1])


def heading_of(value, where: str) -> float:
    if isinstance(value, str) and value.lower() in WAYS:
        return WAYS[value.lower()]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    raise ForgeError(f"{where}: no direction {value!r}", "north, east, south, west or degrees counter-clockwise from east")


def parse(spec: dict, base: Path, name: str) -> Plan:
    only(spec, FIELDS, "spec")
    rooms = spec.get("rooms")
    if not isinstance(rooms, dict) or not rooms:
        raise ForgeError("the spec has no rooms", 'write "rooms": {"main": {"at": [0, 0], "size": [8, 6]}}')
    if len(rooms) > 31:
        raise ForgeError(f"{len(rooms)} rooms, the format ends at 31", "join rooms, or split the interior into two")
    wall, slab = number(spec.get("wall", 0.2), "wall", 0.06, 1), number(spec.get("slab", 0.3), "slab", 0.05, 2)
    height = number(spec.get("height", 3.0), "height", 2, 40)
    only(spec.get("materials") or {}, tuple(LOOKS), "materials")
    common = {**LOOKS, **(spec.get("materials") or {})}

    def look(value):
        return surfaces.surface(value, name, base)
    made = []
    for i, (key, r) in enumerate(rooms.items(), 1):
        where = f"rooms.{key}"
        only(r, ROOM, where)
        key = clean_name(key, "the name of a room")
        if key in ("outside", "limbo"):
            raise ForgeError(f"a room cannot be called {key}", "outside stands for everything that is no room")
        if r.get("outline"):
            outline = shell.simplify([pair(p, where + ".outline") for p in r["outline"]])
            if len(outline) < 3 or abs(shell.area(outline)) < 0.5:
                raise ForgeError(f"{where}.outline is no area", "three or more [x, y] points in order around the room")
            outline = outline if shell.area(outline) > 0 else outline[::-1]
        else:
            (x, y), (w, d) = pair(r.get("at", [0, 0]), where + ".at"), pair(r.get("size"), where + ".size")
            number(min(w, d) - wall, where + ".size minus the wall", 0.6, 500)
            outline = shell.rectangle(x, y, x + w, y + d)
        tall = number(r.get("height", height), where + ".height", 2, 40)
        z = float(r["z"]) if "z" in r else number(r.get("level", 0), where + ".level", -5, 20) * (height + slab)
        looks = {k: look(r.get(k, common[k])) for k in ("wall", "floor", "ceiling")}
        for k in ("skirting", "frame"):
            looks[k] = look(common[k] if r.get(k) in (None, True, False) else r[k])
        only(r.get("walls") or {}, tuple(WAYS), where + ".walls")
        looks["walls"] = {side: look(v) for side, v in (r.get("walls") or {}).items()}
        looks["lower"] = look(r["lower"]) if r.get("lower") else None
        room = Room(key, i, outline, z, tall, looks, str(r.get("timecycle") or spec.get("timecycle") or ""), r.get("flags"), r.get("lights", "auto"),
                    list(r.get("objects") or []),
                    skirting=r.get("skirting") is not False, trim=r.get("trim") is not False)
        if r.get("mesh"):
            room.mesh, room.origin = base / r["mesh"], build.point(r.get("origin", [0, 0, 0]), where + ".origin")
            if not room.mesh.is_file():
                raise ForgeError(f"{where}: no file {room.mesh}", "fivemforge map mlo --from <model.glb> --out <folder> writes it")
            room.skirting = room.trim = False
        for n, b in enumerate(r.get("blocks") or []):
            only(b, ("from", "to", "material"), f"{where}.blocks[{n}]")
            lo, hi = geo.bounds((build.point(b.get("from"), f"{where}.blocks[{n}].from"), build.point(b.get("to"), f"{where}.blocks[{n}].to")))
            if min(geo.sub(hi, lo)) < 0.005:
                raise ForgeError(f"{where}.blocks[{n}] has no volume", "`from` and `to` are opposite corners [x, y, z], z from the floor of the room")
            room.blocks.append({"lo": (*lo[:2], lo[2] + z), "hi": (*hi[:2], hi[2] + z), "look": look(b.get("material", common["wall"]))})
        made.append(room)
    for i, a in enumerate(made):
        for b in made[:i]:
            if not (a.mesh and b.mesh) and min(a.z + a.height, b.z + b.height) - max(a.z, b.z) > 1e-3 and shell.overlap(a.outline, b.outline):
                raise ForgeError(f"rooms {b.name} and {a.name} overlap",
                                 "rooms on one level share walls, not space; `at` and `size` run along the middle of the walls")
    names = {r.name: r for r in made}
    outside = None
    if spec.get("outside", True) is not False:
        given = spec.get("outside") if isinstance(spec.get("outside"), dict) else {}
        only(given, (*OUTSIDE, "mesh"), "outside")
        shape = given.get("mesh")
        given = {k: v for k, v in given.items() if k != "mesh"}
        outside = {k: look(v) if k in ("wall", "roof", "trim") else number(v, f"outside.{k}", 0, 5) for k, v in {**OUTSIDE, **given}.items()}
        outside["panel"] = look("paint #1d2326")
        if shape:
            outside["mesh"] = base / shape
    plan = Plan(name, wall, slab, made, [], [], look(common["glass"]), outside, look(common["door"]), look(common["metal"]),
                number(spec.get("seen", SHELL_LOD), "seen", 20, 500), spec.get("private") is True)
    if plan.private and not spec.get("entrance"):
        raise ForgeError("`private` needs an `entrance`", "[x, y, z, heading]: only who comes in with a key press can be alone there; a doorway to the street is for all")
    for n, s in enumerate(spec.get("stairs") or []):
        plan.stairs.append(_stair(s, f"stairs[{n}]", names, look, common))
    for n, o in enumerate(spec.get("openings") or []):
        plan.openings += _openings(o, f"openings[{n}]", names, plan)
    plan.lifts = [_lift(s, f"lifts[{n}]", names) for n, s in enumerate(spec.get("lifts") or [])]
    _clashes(plan)
    return plan


def _lift(stops, where: str, names: dict) -> list:
    """{"Ground floor": "lift", "Roof": ["lift_up", [24, 8]]}: name of the floor, its room, and where in the room players stand."""
    if not isinstance(stops, dict) or len(stops) < 2:
        raise ForgeError(f"{where}: a lift needs two floors or more", 'write "lifts": [{"Ground floor": "lift", "First floor": "lift_up"}], each a room')
    out = []
    for label, stop in stops.items():
        room, at = (stop, None) if isinstance(stop, str) else (*stop, None)[:2] if isinstance(stop, list) and stop else (None, None)
        room = _named(room, names, f"{where}.{label}")
        spot = pair(at, f"{where}.{label}") if at else shell.centre(room.outline)
        if not inside(room.outline, spot):
            raise ForgeError(f"{where}.{label}: {list(spot)} is not in {room.name}", "[x, y] on the plan, inside that room")
        out.append((re.sub(r"[^\w .,-]", "", str(label))[:40], room, spot))
    return out


def _named(value, names: dict, where: str) -> Room:
    r = names.get(re.sub(r"[^a-z0-9_]+", "_", str(value).lower()))
    if r is None:
        raise ForgeError(f"{where}: no room {value!r}", "rooms: " + ", ".join(names) + "; and outside")
    return r


def _shared(a: Room, b: Room | None, rooms: list) -> list:
    """Stretches of a's outline that border on b, or on no room at all: (start, end)."""
    out = []
    for p, q in edges(a.outline):
        d, wide = direction(p, q), math.dist(p, q)
        spans = []
        for r in [b] if b else [r for r in rooms if r is not a and min(r.z + r.height, a.z + a.height) - max(r.z, a.z) > 0.5]:
            for u, v in edges(r.outline):
                e = direction(u, v)
                if d[0] * e[0] + d[1] * e[1] < -0.9999 and abs(d[0] * (u[1] - p[1]) - d[1] * (u[0] - p[0])) < 0.02:
                    s, t = sorted((shell.direction_length(p, d, u), shell.direction_length(p, d, v)))
                    if min(t, wide) - max(s, 0) > 0.05:
                        spans.append((max(s, 0.0), min(t, wide)))
        if b is None:
            free, at = [], 0.0
            for s, t in sorted(spans):
                free.append((at, s))
                at = max(at, t)
            spans = [(s, t) for s, t in [*free, (at, wide)] if t - s > 0.05]
        out += [((p[0] + d[0] * s, p[1] + d[1] * s), (p[0] + d[0] * t, p[1] + d[1] * t)) for s, t in spans]
    return out


def _openings(o: dict, where: str, names: dict, plan: Plan) -> list:
    only(o, OPENING, where)
    kind = o.get("type", "door")
    if kind in READY:
        o = {**o, "model": o.get("model", READY[kind][1])}
        kind = READY[kind][0]
    if kind not in SIZES:
        raise ForgeError(f"{where}: no type {kind!r}", ", ".join((*SIZES, *READY)))
    ends = [o.get("from"), o.get("to", "outside")]
    if str(ends[0]).lower() == "outside":
        ends.reverse()
    a = _named(ends[0], names, where)
    b = None if str(ends[1]).lower() == "outside" else _named(ends[1], names, where)
    label = f"{where} ({a.name} to {b.name if b else 'outside'})"
    free = o.get("direction") is not None
    if free:   # an opening in a wall the forge did not build: its middle and the way the wall runs are given
        x, y = pair(o.get("at"), where + ".at")
        run = math.radians(heading_of(o["direction"], where + ".direction"))
        d, half = (math.cos(run), math.sin(run)), number(o.get("width", SIZES[kind][0]), where + ".width", 0.3, 40) / 2 + 0.2
        if _left(a, (x, y), d) < _left(a, (x, y), (-d[0], -d[1])):
            d = (-d[0], -d[1])
        stretches = [((x - d[0] * half, y - d[1] * half), (x + d[0] * half, y + d[1] * half))]
        o = {k: v for k, v in o.items() if k not in ("at", "direction", "side")}
    else:
        stretches = _shared(a, b, plan.rooms)
    side = o.get("side")
    if side is not None:
        if side not in WAYS:
            raise ForgeError(f"{label}: no side {side!r}", ", ".join(WAYS))
        stretches = [s for s in stretches if plan.side(*s) == side]
    if not stretches:
        what = f"a wall on the {side} side" if side else "a wall"
        raise ForgeError(f"{label}: they do not share {what}",
                         "rooms touch when their middle lines coincide: the east wall of one at the same x as the west wall of the other")
    wide, tall, sill = SIZES[kind]
    leaf = _leaf_size(o, where) if o.get("model") else None
    if leaf:
        wide, tall = leaf[0] * (2 if kind == "double_door" else 1) + 0.02, leaf[1] + 0.02
    wide, tall = number(o.get("width", wide), where + ".width", 0.3, 40), number(o.get("height", tall), where + ".height", 0.3, 30)
    if leaf and abs(wide - leaf[0] * (2 if kind == "double_door" else 1)) > 0.12:
        raise ForgeError(f"{label}: {o['model']} is {leaf[0]:.2f} m wide and the opening {wide:.2f}",
                         "leave out width and height, they then follow the model")
    floor = max(a.z, b.z) if b else a.z
    bottom = floor + number(o.get("sill", sill), where + ".sill", 0, 30)
    room_top = min(a.z + a.height, b.z + b.height) if b else a.z + a.height
    if bottom + tall > room_top - 0.04 and not free:
        raise ForgeError(f"{label}: the opening ends {bottom + tall - floor:.2f} m above the floor, the room is {room_top - floor:.2f} m high",
                         "lower the height or the sill, or raise the room")
    at, count = o.get("at"), int(number(o.get("count", 1), where + ".count", 1, 50))
    if isinstance(at, (list, tuple)):
        p = pair(at, where + ".at")
        s = min(stretches, key=lambda s: _away(p, *s))
    else:
        s = max(stretches, key=lambda s: math.dist(*s))
    d, long = direction(*s), math.dist(*s)
    margin = plan.wall / 2 + (shell.TRIM if a.trim else 0) + 0.01
    if isinstance(at, (list, tuple)):
        middles = [shell.direction_length(s[0], d, p)]
    elif at is not None:
        # measured from the west or south end, whichever way the outline runs
        at = number(at, where + ".at", 0, 500)
        middles = [at if d[0] + d[1] > 0 else long - at]
    else:
        middles = [long * (i + 0.5) / count for i in range(count)]
    room = (long - 2 * margin) / count if at is None else 2 * min(middles[0] - margin, long - margin - middles[0])
    if room < wide - 1e-6:
        raise ForgeError(f"{label}: {count} opening{'s' * (count > 1)} of {wide:.2f} m do{'es' * (count == 1)} not fit into {long:.2f} m of wall"
                         + (f" at {o['at']}" if at is not None else ""),
                         f"at most {max(room, 0):.2f} m wide there; `at` is the middle of the opening")
    return [Opening(kind, a, b, (s[0][0] + d[0] * m, s[0][1] + d[1] * m), d, wide, bottom, bottom + tall, {**o, "where": where}) for m in middles]


def _left(room: Room, p, d) -> float:
    """How much of the room lies left of a line through p: the side a wall of its own would have it on."""
    lo, hi = geo.bounds(shell.offset(room.outline, 0.0))
    mid = shell.centre(room.outline)
    near = (p[0] - d[1] * 0.4, p[1] + d[0] * 0.4)
    return (100.0 if inside(room.outline, near) else 0.0) + (d[0] * (mid[1] - p[1]) - d[1] * (mid[0] - p[0])) / max(math.dist(lo, hi), 1)


def _away(p, a, b) -> float:
    d = direction(a, b)
    t = min(max(shell.direction_length(a, d, p), 0), math.dist(a, b))
    return math.dist(p, (a[0] + d[0] * t, a[1] + d[1] * t))


def _leaf_size(o: dict, where: str) -> tuple:
    if isinstance(o["model"], (list, tuple)):
        one, other = (_leaf_size({**o, "model": m}, where) for m in o["model"])
        return (one[0] + other[0]) / 2, max(one[1], other[1])
    m = models.find(o["model"])
    if not m:
        near = models.near(o["model"], 4)
        raise ForgeError(f"{where}: no door model {o['model']!r} in the game",
                         "close: " + ", ".join(near) if near else "leave `model` out and a door is made")
    if m["kind"] != "door":
        raise ForgeError(f"{where}: {o['model']} is a {m['kind']}, it would not swing",
                         "pick a model with door physics, e.g. v_ilev_ph_gendoor004, or leave `model` out")
    return m["hi"][0] - m["lo"][0], m["hi"][2] - m["lo"][2]


def _stair(s: dict, where: str, names: dict, look, common) -> Stair:
    only(s, STAIR, where)
    a, b = _named(s.get("from"), names, where), _named(s.get("to"), names, where)
    low, high = (a, b) if a.z < b.z else (b, a)
    rise = high.z - low.z
    if rise < 0.3:
        raise ForgeError(f"{where}: {a.name} and {b.name} are on one level", 'give the upper room "level": 1 or a "z"')
    if high.z < low.z + low.height + 0.05:
        raise ForgeError(f"{where}: {high.name} starts below the ceiling of {low.name}",
                         "a stair joins a room with the one above it; raise z of the upper room")
    if s.get("hole"):   # the stair is in the model, only the way through the floor is needed
        hole = [pair(p, where + ".hole") for p in s["hole"]]
        if len(hole) != 4:
            raise ForgeError(f"{where}.hole has {len(hole)} corners", "four [x, y] points around the hole in the upper floor")
        hole = hole if shell.area(hole) > 0 else hole[::-1]
        return Stair(low, high, hole[0], (1.0, 0.0), 1.0, 0, rise, hole, hole, look(common["floor"]), None)
    at, turn = pair(s.get("at"), where + ".at"), heading_of(s.get("direction", "north"), where + ".direction")
    width = number(s.get("width", 1.1), where + ".width", 0.6, 20)
    d = (math.cos(math.radians(turn)), math.sin(math.radians(turn)))
    d = tuple(round(c, 9) for c in d)
    count = math.ceil(rise / shell.RISER - 1e-6)
    riser, steps = rise / count, count - 1
    end = steps * shell.TREAD
    first = max(0, math.floor((low.height - shell.HEADROOM) / riser) - 1) * shell.TREAD
    side, h = (-d[1], d[0]), width / 2

    def p(run, across):
        return (at[0] + d[0] * run + side[0] * across, at[1] + d[1] * run + side[1] * across)
    foot, hole = [p(0, -h), p(end, -h), p(end, h), p(0, h)], [p(first, -h), p(end, -h), p(end, h), p(first, h)]
    for room, points, what in ((low, [p(-0.7, -h), p(-0.7, h), *foot[1:3]], "the stair with the space in front of it"),
                               (high, [*hole, p(end + 0.7, -h), p(end + 0.7, h)], "its opening and landing")):
        if not all(_near_inside(room.outline, q) for q in points):
            raise ForgeError(f"{where}: {what} does not fit into {room.name}",
                             f"the stair starts at {list(at)}, is {width:.2f} m wide, runs {end:.2f} m and needs 0.7 m free at both ends; move `at`, "
                             f"turn it or enlarge the room")
    rail = None if s.get("rail") is False else look("paint #2a2d30" if s.get("rail") in (None, True) else s["rail"])
    return Stair(low, high, at, d, width, steps, riser, foot, hole, look(s.get("material", common["floor"])), rail)


def _near_inside(poly, p) -> bool:
    return inside(poly, p) and min(_away(p, a, b) for a, b in edges(poly)) > 0.09


def _clashes(plan: Plan):
    for i, a in enumerate(plan.openings):
        for b in plan.openings[:i]:
            d = a.direction
            if abs(d[0] * b.direction[1] - d[1] * b.direction[0]) < 1e-3 and abs(d[0] * (b.at[1] - a.at[1]) - d[1] * (b.at[0] - a.at[0])) < 0.05 \
                    and math.dist(a.at, b.at) < (a.width + b.width) / 2 + 0.1 and a.bottom < b.top and b.bottom < a.top:
                raise ForgeError(f"{a.spec['where']} and {b.spec['where']} overlap in the wall between {a.a.name} and "
                                 f"{a.b.name if a.b else 'outside'}",
                                 "give them an `at` in metres along the wall")


def _blocked(plan: Plan) -> list[str]:
    """Doorways that a stair or its opening stands in front of."""
    out = []
    for o in plan.openings:
        if o.kind == "window":
            continue
        (dx, dy), (nx, ny), h = o.direction, o.normal, o.width / 2 - 0.05
        for room, way in ((o.a, -1), (o.b, 1)):
            near, far = way * (plan.wall / 2 + 0.05), way * (plan.wall / 2 + 0.6)
            strip = [(o.at[0] + dx * a + nx * b, o.at[1] + dy * a + ny * b) for a, b in ((-h, near), (h, near), (h, far), (-h, far))]
            for s in plan.stairs:
                body = s.foot if s.low is room else s.hole if s.high is room else None
                if body and shell.overlap(strip if shell.area(strip) > 0 else strip[::-1], body):
                    out.append(f"{o.spec['where']}: the {o.kind.replace('_', ' ')} in {room.name} opens onto a "
                               f"stair{'' if s.low is room else ' opening, people fall in'}; "
                               "move one of them")
    return out


# ---- what stands inside -------------------------------------------------------------------------------------------------------

def world_of(at, heading: float, p, q=geo.IDENTITY) -> tuple:
    turn = geo.from_euler(0, 0, heading)
    return geo.add(at, geo.rotate(turn, p)), geo.mul(turn, q)


def room_at(plan: Plan, p) -> Room | None:
    for r in plan.rooms:
        if r.z - 0.3 <= p[2] <= r.z + r.height + 0.3 and inside(r.outline, p):
            return r
    return None


def _placed(o: dict, where: str, plan: Plan, room: Room | None, own: dict) -> tuple:
    """(item, room) of an object of the spec. With two coordinates it stands on the floor; with three the height counts from the floor of
    its room, or from the zero of the plan when no room is named."""
    if not isinstance(o, dict):
        raise ForgeError(f"{where} is no object", 'write {"model": "prop_table_03", "at": [2, 3], "heading": 90}')
    o = dict(o)
    named = o.pop("room", None)
    room = _named(named, {r.name: r for r in plan.rooms}, where) if named else room
    at = o.get("at")
    if isinstance(at, (list, tuple)) and len(at) == 2:
        x, y = pair(at, where + ".at")
        room = room or next((r for r in sorted(plan.rooms, key=lambda r: r.z) if inside(r.outline, (x, y))), None)
        if room is None:
            raise ForgeError(f"{where}: {at} is in no room", "coordinates are those of the plan, before `at` and `heading` of the interior")
        d = build.dims(places.model_name(o.get("model", "")), own)
        o["at"] = [x, y, room.z - (d["lo"][2] if d else 0.0)]
    elif room and isinstance(at, (list, tuple)) and len(at) == 3:
        x, y, z = build.point(at, where + ".at")
        o["at"] = [x, y, z + room.z]
    only({k.lower(): v for k, v in o.items()}, places.OBJECT_KEYS, where)
    item = places._entry(o, None)
    if not item:
        raise ForgeError(f"{where} needs a model and a position", 'write {"model": "prop_table_03", "at": [2, 3], "heading": 90}')
    build.point(item.pos, where + ".at")
    room = room or room_at(plan, item.pos)
    if room is None:
        raise ForgeError(f"{where}: {item.model} at {[round(c, 2) for c in item.pos]} is in no room", 'move it, or name its room with "room"')
    return item, room


def _astray(what: str, room: Room, lo, hi) -> list[str]:
    """A note when a box lies outside the room it belongs to: the game draws it together with that room only."""
    if hi[2] < room.z - 0.3:
        how = f"{room.z - hi[2]:.1f} m below the floor"
    elif lo[2] > room.z + room.height + 0.3:
        how = f"{lo[2] - room.z - room.height:.1f} m above the ceiling"
    else:
        away = [_away(p, a, b) for p in ((x, y) for x in (lo[0], hi[0]) for y in (lo[1], hi[1])) for a, b in edges(room.outline)]
        if any(inside(room.outline, (x, y)) for x in (lo[0], (lo[0] + hi[0]) / 2, hi[0]) for y in (lo[1], (lo[1] + hi[1]) / 2, hi[1])) \
                or min(away) < 0.3:
            return []
        how = f"{min(away):.1f} m beside the walls"
    return [f"{what} is {how} of {room.name}: it disappears whenever that room is not drawn. x and y are those of the plan, heights count from the floor of the room"]


def _lamps(room: Room, plan: Plan) -> list[dict]:
    """The lamps of a room as light specs in plan space."""
    top = room.z + room.height
    hangs = {k: size[2] / 2 + down for k, (size, _, down) in build.FIXTURES.items()}   # how far below the ceiling the middle of a lamp is
    if room.lights in ("none", False, None):
        return []
    if room.lights != "auto":
        if not isinstance(room.lights, list):
            raise ForgeError(f"rooms.{room.name}.lights: {room.lights!r}",
                             '"auto", "none" or a list of {"at": [x, y], "colour": "#ffd9a0", "reach": 6}')
        out = []
        for d in room.lights:
            at = d.get("at")
            if isinstance(at, (list, tuple)) and len(at) == 2:
                at = [*pair(at, f"rooms.{room.name}.lights.at"), round(top - 0.003 - hangs.get(d.get("fixture", "panel"), 0.02), 3)]
            else:
                x, y, z = build.point(at, f"rooms.{room.name}.lights.at")
                at = [x, y, z + room.z]
            out.append({"fixture": "panel", "reach": round(room.height * 1.9, 1), **d, "at": at})
        return out
    (x0, y0), (x1, y1) = geo.bounds(room.outline)
    nx, ny = max(1, round((x1 - x0) / 3.4)), max(1, round((y1 - y0) / 3.4))
    spots = [(x0 + (x1 - x0) * (i + 0.5) / nx, y0 + (y1 - y0) * (j + 0.5) / ny) for i in range(nx) for j in range(ny)]
    holes = [s.hole for s in plan.stairs if s.low is room]
    spots = [p for p in spots if inside(room.outline, p) and min(_away(p, a, b) for a, b in edges(room.outline)) > 0.4
             and not any(inside(shell.offset(h, 0.35), p) for h in holes)] or [shell.centre(room.outline)]
    return [{"at": [*p, top - 0.02], "fixture": "panel", "kind": "spot", "intensity": 14, "reach": round(room.height * 1.9, 1), "cone": [35, 85],
             "colour": "#ffe2bd"}
            for p in spots if inside(room.outline, p)]


@dataclass
class _Door:
    label: str
    locked: bool
    leaves: list  # (model, position, world rotation in plan space)
    portal: int = 0


def _doors(plan: Plan, pack: Out, archetypes: list, own: dict, used: dict) -> list[_Door]:
    out = []
    for o in plan.openings:
        if o.kind not in ("door", "double_door"):
            continue
        count = 2 if o.kind == "double_door" else 1
        look = surfaces.surface(o.spec["material"], plan.name) if o.spec.get("material") else plan.door
        d, half, yaw = o.direction, o.width / 2, math.degrees(math.atan2(o.direction[1], o.direction[0]))
        model = o.spec.get("model")
        if not model:
            size = (round(o.width / count - 0.012, 3), round(o.top - o.bottom - 0.012, 3))
            far = plan.seen if o.b is None else 60.0  # a door to the street is seen as long as the room behind it is
            key = (size, look, far)
            if key not in used:
                model = f"{plan.name}_door{len(used) + 1 if used else ''}"
                leaf = shell.door(model, *size, look, plan.metal)
                lo, hi, _, _ = leaf.box()
                archetypes.append(build.archetype(model, lo, hi, far, flags=DOOR_FLAGS, textures=f"{plan.name}_txd", physics=model, special=SWING))
                own[joaat(model)] = {"name": model, "lo": lo, "hi": hi, "lod": far, "kind": "door"}
                pack.add(f"{model}.ydr", leaf.to_xml())
                used[key] = model
            model = used[key]
        both, leaves = model if isinstance(model, (list, tuple)) else (model, model), []
        for left in ([True, False] if count == 2 else [o.spec.get("hinge", "left") != "right"]):
            model = places.model_name(both[0 if left else 1])
            m = build.dims(model, own)
            lo, hi, reversed_leaf = m["lo"], m["hi"], abs(m["lo"][0]) > abs(m["hi"][0]) + 0.01
            gap, z = (o.width - (hi[0] - lo[0]) * count) / 2, o.bottom - lo[2] + 0.006
            # the hinge edge of the leaf goes to its end of the opening, the leaf points to the other end
            along = (half - gap + (-hi[0] if reversed_leaf else lo[0])) * (-1 if left else 1)
            turn = yaw + (0 if left else 180) + (180 if reversed_leaf else 0)
            leaves.append((model, (o.at[0] + d[0] * along, o.at[1] + d[1] * along, z), geo.from_euler(0, 0, turn)))
        out.append(_Door(f"{o.a.name} to {o.b.name if o.b else 'outside'}", bool(o.spec.get("locked", False)), leaves, plan.openings.index(o)))
    return out


# ---- the resource -----------------------------------------------------------------------------------------------------------------

def generate(source, out, *, edition: str = "legacy", keep_xml=None, force: bool = False, given: dict | None = None) -> dict:
    """`given` goes over the fields of the file: `map open` decides where the interior stands."""
    spec, base = read_spec(source)
    spec |= given or {}
    if "rooms" not in spec and "objects" in spec:
        raise ForgeError("this spec places objects and has no rooms", "fivemforge map build makes placement maps",
                         next=f"fivemforge map build {source} --out {out}")
    name = clean_name(spec.get("name") or Path(source).stem)
    furnished = furnish.expand(spec, base)
    plan = parse(spec, base, name)
    pack = Out(out, name, edition, keep_xml, force)
    if given is None and any(name in pack.record().get(kind, {}) for kind in ("open", "instance", "place")):
        raise ForgeError(f"{name} was placed by another command, which knows where it stands", "the same description, built again at its place",
                         next=f"fivemforge map {'place' if name in pack.record().get('place', {}) else 'open'} {out}")
    at, turn = build.point(spec.get("at"), "at (where the interior stands in the world)"), float(spec.get("heading", 0))
    own, notes, archetypes, looks = build.resource_dims(pack.root), [], [], set()
    with tempfile.TemporaryDirectory(prefix="forge-mlo-") as td:
        tmp = Path(td)
        converted = build._custom_models(spec, base, pack, archetypes, own, notes, tmp)
        entities, home, doors_of = [], [], {}   # home: room index of an entity, None when it hangs on a portal
        hits, triangles = [], 0

        def put(model, pos, rot, room, *, dynamic=None, lod=None, flags=None, tint=0, scale=(1.0, 1.0)):
            d = build.dims(model, own)
            e = build.entity(places.Item(model, pos, rot, lod=lod, flags=flags, dynamic=bool(dynamic), tint=tint, scale=scale), None, own)
            e["rotation"] = geo.stored(rot)
            if d and lod is None:
                e["lodDist"] = float(min(max(d["lod"], 15.0), plan.seen))
            return e, room

        def stray(i, where, room):
            d = build.dims(i.model, own)
            box = geo.world_box(d["lo"], d["hi"], i.pos, i.rot, *i.scale) if d else (i.pos, i.pos)
            return _astray(f"{where} {i.model}", room, *box)

        def add(*args, **kw):
            e, room = put(*args, **kw)
            entities.append(e)
            home.append(room)
            return len(entities) - 1
        for r in plan.rooms:
            if r.mesh:
                done_, extra = _brought(r, name, pack, archetypes, own, notes, looks, hits, tmp)
                triangles += done_
                for model, origin in extra:
                    add(model, origin, geo.IDENTITY, r.index, lod=plan.seen, flags=places.SHADOWS | places.STATIC)
                continue
            part = shell.Shell(r, plan).build()
            mid = shell.centre(r.outline)
            origin = (round(mid[0], 1), round(mid[1], 1), r.z)
            model = drawable.Drawable(f"{name}_{r.name}")
            model.lods["High"] = moved(part.mesh, origin)
            lo, hi, _, _ = model.box()
            archetypes.append(build.archetype(model.name, lo, hi, plan.seen, textures=f"{name}_txd"))
            own[joaat(model.name)] = {"name": model.name, "lo": lo, "hi": hi, "lod": plan.seen, "kind": "prop"}
            pack.add(f"{model.name}.ydr", model.to_xml())
            looks |= part.mesh.looks
            triangles += part.mesh.triangles
            hits += [m for m in (part.hit, part.stairs, part.ramp) if m.triangles]
            add(model.name, origin, geo.IDENTITY, r.index, lod=plan.seen, flags=places.SHADOWS | places.STATIC)
        lamp_kinds: dict = {}
        for r in plan.rooms:
            for d in _lamps(r, plan):
                item = _lamp(d, name, pack, archetypes, own, looks, lamp_kinds)
                x, y, z = d["at"]
                notes += _astray(f"rooms.{r.name}.lights: the light at {[round(c, 2) for c in (x, y, z - r.z)]}", r, d["at"], d["at"])
                add(item, tuple(d["at"]), geo.IDENTITY, r.index, flags=places.STATIC)
        listed = [(o, f"rooms.{r.name}.objects[{n}]", r) for r in plan.rooms for n, o in enumerate(r.objects)]
        listed += [(o, f"objects[{n}]", None) for n, o in enumerate(spec.get("objects") or [])]
        for o, where, r in listed:
            i, room = _placed(o, where, plan, r, own)
            notes += stray(i, where, room)
            add(i.model, i.pos, i.rot, room.index, dynamic=i.dynamic, lod=i.lod, flags=i.flags, tint=i.tint, scale=i.scale)
        lost = 0
        for file in [spec["import"]] if isinstance(spec.get("import"), str) else spec.get("import") or []:
            back = geo.conj(geo.from_euler(0, 0, turn))
            for i in places.read(base / file).items:  # a scene saved in the world goes back to plan space
                pos = geo.rotate(back, geo.sub(i.pos, at))
                room = room_at(plan, pos)
                if room is None or i.kind != "prop":
                    lost += 1
                    continue
                add(i.model, pos, geo.mul(back, i.rot), room.index, dynamic=i.dynamic, lod=i.lod, flags=i.flags, tint=i.tint)
        if lost:
            notes.append(f"{lost} imported objects are in no room and were left out")
        doors = _doors(plan, pack, archetypes, own, {})
        looks.add(plan.door)
        looks |= {plan.metal} | {surfaces.surface(o.spec["material"], name) for o in plan.openings if o.spec.get("material")}
        for d in doors:
            for model, pos, rot in d.leaves:
                doors_of.setdefault(d.portal, []).append(add(model, pos, rot, None))
        sets = []
        for key, s in (spec.get("entity_sets") or {}).items():
            s = {"objects": s} if isinstance(s, list) else s
            only(s, ("on", "objects"), f"entity_sets.{key}")
            rows = []
            for n, o in enumerate(s.get("objects") or []):
                i, room = _placed(o, f"entity_sets.{key}.objects[{n}]", plan, None, own)
                notes += stray(i, f"entity_sets.{key}.objects[{n}]", room)
                rows.append(put(i.model, i.pos, i.rot, room.index, dynamic=i.dynamic, lod=i.lod, flags=i.flags, tint=i.tint, scale=i.scale))
            if not rows:
                raise ForgeError(f"entity_sets.{key} has no objects", "a set is a list of objects that can be switched on and off together")
            sets.append((clean_name(key), bool(s.get("on", True)), rows))
        portals = [(o, o.corners(), o.a.index, o.b.index if o.b else 0, 64 if o.kind in ("door", "double_door") else 0, doors_of.get(n, []))
                   for n, o in enumerate(plan.openings)]
        portals += [(s, s.corners(), s.low.index, s.high.index, 0, []) for s in plan.stairs]
        reached = _reachable(plan)
        for r in plan.rooms:
            if r.index not in reached:
                notes.append(f"room {r.name} has no way to it: without a portal it is only drawn while the camera is inside")
        way_in = _way_in(spec, plan)
        if not any(o.b is None and o.kind != "window" for o in plan.openings) and not way_in["entrance"]:
            notes.append("no doorway leads outside, so players have no way in: a door or arch to outside, or `entrance` [x, y, z, heading] in the "
                         "world, where a key press takes them in and out")
        notes += _blocked(plan) + models.timecycle_notes(r.timecycle for r in plan.rooms)
        archetypes.append(_archetype(name, plan, entities, home, portals, sets))
        pack.add(f"{name}.ybn", bounds.to_xml(hits))
        if plan.outside:
            triangles += _building(plan, name, pack, archetypes, looks, at, turn, notes, tmp)
        folder = tmp / f"{name}_txd"
        pack.add(f"{name}_txd.ytd", drawable.dictionary_xml(surfaces.encode(sorted(looks, key=lambda k: k.key), folder)), tmp)
        pack.add(f"{name}.ytyp", meta.to_xml(meta.new("CMapTypes", name=name, archetypes=archetypes)))
        pack.ityps.append(name)
        ymap = f"{name}_milo_"
        pack.add(f"{ymap}.ymap", meta.to_xml(_instance(ymap, name, plan, at, turn, sets, portals)))
        pack.imaps[ymap] = [name]
        pack.interiors[name] = [name]
        if spec.get("script", True) is not False:
            _scripts(pack, plan, name, at, turn, doors, sets, Path(source).name, way_in, bool(given))
        done = pack.write()
    everything = [*entities, *(e for _, _, rows in sets for e, _ in rows)]
    unknown = sorted({e["archetypeName"] for e in everything if not build.dims(e["archetypeName"], own) and not models.known(e["archetypeName"])})
    result = {**done, "interior": name, "rooms": [
        {"name": r.name, "clear": _clear(r, plan), "floor_z": round(r.z, 3), "entities": home.count(r.index)} for r in plan.rooms],
        "portals": len(portals), "doors": [{"id": n + 1, "between": d.label, "locked": d.locked, "model": d.leaves[0][0], "coords": [
            [round(c, 3) for c in world_of(at, turn, p)[0]] for _, p, _ in d.leaves]} for n, d in enumerate(doors)],
        "entity_sets": [s[0] for s in sets], "triangles": triangles}
    if furnished:
        result["furnished"] = furnished
    if converted:
        result["models"] = dict(list(converted.items())[:12])
    if unknown:
        result["unknown_models"] = [{"model": u, "close": models.near(u, 3)} for u in unknown[:10]]
    if edition == "both":
        notes.append("a new interior in a resource crashes the Enhanced client (open, github.com/citizenfx/rfc/discussions/457): try it there before "
                     "you ship it")
    if notes:
        result["notes"] = notes
    result["next"] = f"fivemforge map info {_quoted(out)} --picture plan.png"
    return result


def _quoted(p) -> str:
    return f'"{p}"' if " " in str(p) else str(p)


def _clear(r: Room, plan: Plan) -> list:
    lo, hi = geo.bounds(shell.offset(r.outline, -plan.wall / 2))
    return [round(hi[0] - lo[0], 2), round(hi[1] - lo[1], 2), round(r.height, 2)]


def moved(mesh: drawable.Mesh, origin) -> drawable.Mesh:
    out = drawable.Mesh()
    out.looks = mesh.looks
    for s, (verts, tris, _) in mesh.parts.items():
        out.parts[s] = ([(geo.sub(p, origin), n, c, uv) for p, n, c, uv in verts], tris, {})
    return out


def _lamp(d: dict, name: str, pack: Out, archetypes: list, own: dict, looks: set, kinds: dict) -> str:
    key = repr(sorted((k, v) for k, v in d.items() if k != "at"))
    if key not in kinds:
        model = f"{name}_lamp_{len(kinds)}"
        lamp, seen = build.light_model(model, d, name)
        lo, hi, _, _ = lamp.box()
        archetypes.append(build.archetype(model, lo, hi, 60.0, flags=8192 | places.STATIC, textures=f"{name}_txd"))
        own[joaat(model)] = {"name": model, "lo": lo, "hi": hi, "lod": 60.0, "kind": "prop"}
        pack.add(f"{model}.ydr", lamp.to_xml())
        looks |= seen
        kinds[key] = model
    return kinds[key]


def _reachable(plan: Plan) -> set:
    links = [(o.a.index, o.b.index if o.b else 0) for o in plan.openings] + [(s.low.index, s.high.index) for s in plan.stairs]
    return {i for pair_ in links for i in pair_}


def _archetype(name: str, plan: Plan, entities: list, home: list, portals: list, sets: list) -> dict:
    touching = [i for p in portals for i in (p[2], p[3])]
    outer = {p[2] for p in portals if p[3] == 0}
    rooms = [meta.new("CMloRoomDef", name="limbo", portalCount=touching.count(0), flags=0, blend=1.0, floorId=0, exteriorVisibiltyDepth=-1)]
    for r in plan.rooms:
        lo, hi = geo.bounds(r.outline)
        light = r.timecycle or ("int_extlight_small" if r.index in outer else "int_extlight_none")
        rooms.append(meta.new("CMloRoomDef", name=f"{name}_{r.name}"[:60], bbMin=(*lo, r.z), bbMax=(*hi, r.z + r.height), blend=1.0,
                              timecycleName=light,
                              flags=r.flags if r.flags is not None else ROOM_OPEN if r.index in outer else ROOM_CLOSED,
                              portalCount=touching.count(r.index),
                              floorId=round(r.z / (r.height + plan.slab)), exteriorVisibiltyDepth=-1,
                              attachedObjects=[i for i, h in enumerate(home) if h == r.index]))
    ports = [meta.new("CMloPortalDef", roomFrom=a, roomTo=b, flags=flags, corners=[tuple(c) for c in corners], attachedObjects=attached)
             for _, corners, a, b, flags, attached in portals]
    made = [meta.new("CMloEntitySet", name=key, locations=[room for _, room in rows], entities=[e for e, _ in rows]) for key, _, rows in sets]
    return meta.new("CMloArchetypeDef", name=name, assetName=name, assetType="ASSET_TYPE_ASSETLESS", lodDist=plan.seen, hdTextureDist=5.0, flags=0,
                    physicsDictionary=name,
                    entities=entities, rooms=rooms, portals=ports, entitySets=made)


def _instance(ymap: str, name: str, plan: Plan, at, turn: float, sets: list, portals: list) -> dict:
    q = geo.from_euler(0, 0, turn)
    e = meta.new("CMloInstanceDef", archetypeName=name, flags=places.SHADOWS, position=at, rotation=geo.stored(q, mlo=True), lodDist=plan.seen,
                 guid=joaat(ymap),
                 defaultEntitySets=[key for key, on, _ in sets if on], numExitPortals=sum(1 for p in portals if p[3] == 0 and not p[4] & 2))
    points = [(*p, z) for r in plan.rooms for p in r.outline for z in (r.z, r.z + r.height)]
    lo, hi = geo.world_box(*geo.bounds(points), at, q)
    s_lo, s_hi = geo.grow(lo, hi, plan.seen)
    return meta.new("CMapData", name=ymap, contentFlags=73, entities=[e], physicsDictionaries=[name], entitiesExtentsMin=lo, entitiesExtentsMax=hi,
                    streamingExtentsMin=s_lo, streamingExtentsMax=s_hi)


def _building(plan: Plan, name: str, pack: Out, archetypes: list, looks: set, at, turn: float, notes: list, tmp: Path) -> int:
    if plan.outside.get("mesh"):
        made = props.convert(plan.outside["mesh"], f"{name}_ext", tmp / "brought", origin="keep", triangles=60000, collision="mesh", collision_triangles=6000, lod=400)
        model = made["model"]
        lo, hi, _, _ = model.box()
        archetypes.append(made["archetype"])
        pack.add(f"{model.name}.ydr", made["xml"], made["textures"])
        count = made["report"]["triangles"]["High"]
        notes += [f"outside: {n}" for n in made["notes"]]
    else:
        part = shell.Outside(plan).build()
        model = drawable.Drawable(f"{name}_ext", {"High": part.mesh, "Medium": part.far}, {"High": SHELL_LOD * 0.6, "Medium": 400.0})
        model.collision = [part.hit]
        lo, hi, _, _ = model.box()
        archetypes.append(build.archetype(model.name, lo, hi, 400.0, textures=f"{name}_txd", physics=model.name))
        looks |= part.mesh.looks | part.far.looks
        pack.add(f"{model.name}.ydr", model.to_xml())
        count = part.mesh.triangles
    q = geo.from_euler(0, 0, turn)
    e = meta.new("CEntityDef", archetypeName=model.name, flags=places.SHADOWS | places.STATIC, position=at, rotation=geo.stored(q), lodDist=400.0,
                 guid=joaat(model.name))
    m = meta.new("CMapData", name=model.name, entities=[e], contentFlags=1)
    m["entitiesExtentsMin"], m["entitiesExtentsMax"] = geo.world_box(lo, hi, at, q)
    m["streamingExtentsMin"], m["streamingExtentsMax"] = geo.grow(m["entitiesExtentsMin"], m["entitiesExtentsMax"], 400.0)
    pack.add(f"{model.name}.ymap", meta.to_xml(m))
    pack.imaps[model.name] = [name]
    return count


def _brought(r: Room, name: str, pack: Out, archetypes: list, own: dict, notes: list, looks: set, hits: list, tmp: Path) -> tuple:
    """The mesh of one room of a model: (triangles, [(model, where it stands)]). Its collision keeps every triangle and the number of the room."""
    from .brought import ROOMS_TRIANGLES, sound
    made = props.convert(r.mesh, f"{name}_{r.name}", tmp / "brought", origin="keep", collision="none", triangles=ROOMS_TRIANGLES)
    a = made["archetype"]
    archetypes.append(a)
    own[joaat(a["name"])] = {"name": a["name"], "lo": a["bbMin"], "hi": a["bbMax"], "lod": a["lodDist"], "kind": "prop"}
    model = made["model"]
    for mesh in model.lods.values():   # red is the daylight of the open sky, a room has none; green and blue are its own light
        for part, (verts, tris, more) in mesh.parts.items():
            mesh.parts[part] = ([(p, n, (0, round(shell.INDOOR[1] * c[0] / 255), round(shell.INDOOR[2] * c[0] / 255), 255), uv) for p, n, c, uv in verts], tris, more)
    pack.add(f"{a['name']}.ydr", model.to_xml(), made["textures"])
    notes += [f"{r.name}: {n}" for n in made["notes"]]
    hit = bounds.Mesh()
    for material, rows in json.loads(read_text(r.mesh.with_suffix(".json")))["solids"].items():
        surface = bounds.Surface(sound(material)[0], r.index)
        for t in rows:
            hit.polygon([tuple(t[:3]), tuple(t[3:6]), tuple(t[6:])], surface)
    if hit.triangles:
        hits.append(hit)
    out, count = [(a["name"], r.origin)], made["report"]["triangles"]["High"]
    if r.blocks:      # counters and shelves of its furniture: the forge builds these
        part = shell.Shell.__new__(shell.Shell)
        part.room, part.mesh, part.hit = r, drawable.Mesh(), bounds.Mesh()
        for b in r.blocks:
            shell.block(part.mesh, b["lo"], b["hi"], b["look"], lambda *_: (0, *shell.INDOOR[1:]), collision=part.hit, room=r.index)
        model = drawable.Drawable(f"{name}_{r.name}_fit")
        model.lods["High"] = moved(part.mesh, r.origin)
        lo, hi, _, _ = model.box()
        archetypes.append(build.archetype(model.name, lo, hi, 60.0, textures=f"{name}_txd"))
        own[joaat(model.name)] = {"name": model.name, "lo": lo, "hi": hi, "lod": 60.0, "kind": "prop"}
        pack.add(f"{model.name}.ydr", model.to_xml())
        looks |= part.mesh.looks
        hits.append(part.hit)
        out.append((model.name, r.origin))
        count += part.mesh.triangles
    return count, out


# ---- scripts ------------------------------------------------------------------------------------------------------------------------

def _vec(p) -> str:
    return "vec3(" + ", ".join(f"{c:.3f}" for c in p) + ")"


def _way_in(spec: dict, plan: Plan) -> dict:
    """{entrance: (x, y, z, heading) in the world or None, inside: point of the plan where players arrive}."""
    entrance, room, spot = spec.get("entrance"), plan.rooms[0], spec.get("inside")
    if entrance is not None:
        if not (isinstance(entrance, (list, tuple)) and len(entrance) == 4 and isinstance(entrance[3], (int, float))):
            raise ForgeError(f"entrance: {entrance!r} is no place", "[x, y, z, heading] in the world: where players stand before they go in, z at the ground")
        entrance = (*build.point(entrance, "entrance"), float(entrance[3]))
    if spot is not None:
        spot = pair(spot, "inside")
        room = next((r for r in sorted(plan.rooms, key=lambda r: r.z) if inside(r.outline, spot)), None)
        if room is None:
            raise ForgeError(f"inside: {list(spot)} is in no room", "[x, y] on the plan, free of furniture: players arrive there")
    else:
        middle = shell.centre(room.outline)
        spot = middle if inside(room.outline, middle) else room.outline[0]
    return {"entrance": entrance, "inside": (*spot, room.z + 1.0)}


def data_file(plan: Plan, name: str, at, turn: float, doors: list, sets: list, source: str, way_in: dict, placed: bool) -> str:
    entry = next((o for o in plan.openings if o.b is None and o.kind != "window"), None)
    rows = [f"-- Generated by fivemforge map {'open' if placed else 'mlo'} from {source}. Change that file and build again; edits here are lost.", "Interior = {",
            f"    name = '{name}',",
            f"    coords = {_vec(world_of(at, turn, way_in['inside'])[0])},"]
    if way_in["entrance"]:
        x, y, z, look = way_in["entrance"]
        rows += [f"    entrance = vec4({x:.3f}, {y:.3f}, {z + 1.0:.3f}, {look % 360:.1f}),",
                 "    teleport = true, -- a key press at the entrance takes players in, one at coords takes them out"]
        if plan.private:
            rows.append("    private = true, -- everybody who goes in has the interior alone (a routing bucket for each player)")
    elif entry:
        p = world_of(at, turn, (entry.at[0] + entry.normal[0] * 1.5, entry.at[1] + entry.normal[1] * 1.5, entry.bottom + 1.0))[0]
        look = math.degrees(math.atan2(entry.normal[0], -entry.normal[1])) + turn
        rows.append(f"    entrance = vec4({p[0]:.3f}, {p[1]:.3f}, {p[2]:.3f}, {look % 360:.1f}),")
    if plan.lifts:
        rows.append("    lifts = { -- press the key in one: the next floor")
        for stops in plan.lifts:
            rows.append("        {")
            rows += [f"            {{ name = '{label}', coords = {_vec(world_of(at, turn, (*spot, room.z + 1.0))[0])} }}," for label, room, spot in stops]
            rows.append("        },")
        rows.append("    },")
    rows.append("    -- in the order of the spec: number, name, on by default")
    rows += ["    sets = {", *[f"        {{ name = '{key}', on = {str(on).lower()} }}," for key, on, _ in sets], "    },", "    doors = {"]
    for n, d in enumerate(doors, 1):
        rows.append(f"        {{ label = '{d.label}', locked = {str(d.locked).lower()}, leaves = {{")
        rows += [f"            {{ hash = `{name}_door_{n}_{k}`, model = {build.lua_model(model)}, coords = {_vec(world_of(at, turn, pos)[0])} }},"
                 for k, (model, pos, _) in enumerate(d.leaves, 1)]
        rows.append("        } },")
    return "\n".join([*rows, "    },", "}", ""])


def _scripts(pack: Out, plan: Plan, name: str, at, turn: float, doors: list, sets: list, source: str, way_in: dict, placed: bool):
    pack.scripts["shared/interior.lua"] = data_file(plan, name, at, turn, doors, sets, source, way_in, placed)
    for side in ("client", "server"):
        pack.starters[f"{side}/interior.lua"] = read_text(TEMPLATES / "mlo" / "files" / side / "interior.lua")
    pack.shared.append("shared/interior.lua")
    pack.client.append("client/interior.lua")
    pack.server.append("server/interior.lua")
