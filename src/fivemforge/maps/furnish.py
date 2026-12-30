"""Furniture for a room that only says what it is: {"kind": "bar", "style": "worn"} becomes objects, blocks, lamps and materials of the description.

    furnish.expand(spec)      # fills every room with a "kind", in place; answers what it did and what did not fit

The lines of maps/rooms/kinds.json say what stands where:  "<place> <what> [*how many] [xhow many side by side] [name=value]"

    long, far, wall, entry, window    at a wall: the longest, the one opposite the door, any, beside the door, under a window
    corner, middle, floor             in a corner, in the middle, in rows over the free floor
    hang, top                         on the wall at z=<height>, under the ceiling

What is a model of the game or a group of maps/rooms/sets.json. Everything here is written into the description as ordinary objects, so
the finished room can be changed by hand. The same description gives the same room every time.
"""
from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from ..util import ForgeError, clip, joaat
from . import geo, models
from .floor import Space, corners

FOLDER = Path(__file__).parent / "rooms"
PLACES = ("long", "far", "wall", "entry", "window", "corner", "middle", "floor", "hang", "top")
OPTIONS = {"gap": 0.9, "z": 1.5, "turn": 0, "chance": 1.0, "off": 0.0}
FIELDS = ("kind", "style", "wear", "clutter", "furnish")
WORN, FILTHY = 0.35, 0.75


@lru_cache(maxsize=None)
def table(name: str) -> dict:
    return json.loads((FOLDER / f"{name}.json").read_text(encoding="utf-8"))


def pick(name: str, what: str, value) -> dict:
    rows = table(name)
    key = str(value).lower().replace(" ", "_").replace("-", "_")
    if key in rows:
        return rows[key]
    hits = [k for k, r in rows.items() if key in r.get("words", "").split()]
    if len(hits) == 1:
        return rows[hits[0]]
    raise ForgeError(f"no {what} {value!r}", "one of these: " + ", ".join(hits) if hits else clip(", ".join(rows), 700),
                     next="fivemforge map kinds")


# ---- things and groups of things ---------------------------------------------------------------------------------------------

@dataclass
class Part:
    model: str
    x: float          # middle of its box along the wall
    y: float          # middle of its box, away from the wall
    z: float          # its lowest point
    turn: float       # 0 = its front looks into the room


@dataclass
class Group:
    width: float
    depth: float
    height: float
    parts: list
    blocks: list = field(default_factory=list)   # [x0, y0, z0, x1, y1, z1, material]
    lamps: list = field(default_factory=list)    # {"at": [x, y, z], ...}, z below 0 = under the ceiling
    walk_over: bool = False                      # marks on the floor and small things: no way is closed by it


def front(model: str) -> float:
    """Where the front of a model looks at heading 0, in degrees from east. Nearly everything of the game looks south."""
    rows = table("fronts")
    return rows.get(model, next((v for k, v in rows.items() if k.endswith("*") and model.startswith(k[:-1])), -90))


def model_of(name: str) -> dict:
    d = models.find(name)
    if d is None:
        raise ForgeError(f"no model {name!r} in the game", "close: " + (", ".join(models.near(name, 4)) or "nothing"),
                         next=f"fivemforge vanilla find {name}")
    return d


def size(name: str, turn: float = 0.0) -> tuple:
    """(width, depth, height) of a model that looks into the room."""
    d = model_of(name)
    lo, hi = geo.world_box(d["lo"], d["hi"], (0, 0, 0), geo.from_euler(0, 0, 90 - front(name) + turn))
    return tuple(geo.sub(hi, lo))


def _one(name: str, luck: random.Random, clutter: float) -> Group:
    name = luck.choice(name.split("|"))
    spec = table("sets").get(name)
    if spec is None:
        w, d, h = size(name)
        return Group(w, d + 0.02, h, [Part(name, 0.0, d / 2 + 0.02, 0.0, 0.0)])
    parts = []
    for text, x, y, *more in spec["parts"]:
        z, turn = (*more, 0, 0)[:2]
        if text[0] == "?":
            text = text[1:]
            if luck.random() > 0.65 * clutter:
                continue
        loose = text[0] == "~"
        if loose:
            text, turn = text[1:], turn + luck.uniform(-14, 14)
            x, y = x + luck.uniform(-0.03, 0.03), y + luck.uniform(-0.03, 0.03)
        parts.append(Part(luck.choice(text.split("|")), x, y, z, turn))
    for text, x0, x1, y, z, count in spec.get("rows", ()):   # things in a row on a shelf: what does not fit beside the last one is left out
        end, names = -99.0, text.split("|")
        for i in range(count):
            x, model = x0 + (x1 - x0) * i / max(count - 1, 1), luck.choice(names)
            half = size(model)[0] / 2
            if x - half >= end and luck.random() < 0.55 + 0.45 * clutter:
                parts.append(Part(model, x, y, z, luck.uniform(-4, 4)))
                end = x + half + 0.005
    blocks = [list(b) for b in spec.get("blocks", ())]
    high = max([p.z + size(p.model)[2] for p in parts] + [b[5] for b in blocks])
    return Group(*spec["size"], high, parts, blocks, [{**q, "at": list(q["at"])} for q in spec.get("lamps", ())], bool(spec.get("walk_over")))


def group(name: str, luck: random.Random, run: int = 1, clutter: float = 1.0) -> Group:
    """A set of sets.json or a single model, `run` of them side by side."""
    made = [_one(name, luck, clutter) for _ in range(run)]
    if run == 1:
        return made[0]
    whole = Group(sum(g.width + 0.01 for g in made) - 0.01, max(g.depth for g in made), max(g.height for g in made), [])
    x = -whole.width / 2
    for g in made:
        mid = x + g.width / 2
        whole.parts += [Part(p.model, p.x + mid, p.y, p.z, p.turn) for p in g.parts]
        whole.blocks += [[b[0] + mid, b[1], b[2], b[3] + mid, *b[4:]] for b in g.blocks]
        whole.lamps += [{**q, "at": [q["at"][0] + mid, *q["at"][1:]]} for q in g.lamps]
        x += g.width + 0.01
    return whole


# ---- one line of a kind --------------------------------------------------------------------------------------------------------

def read(line, where: str) -> tuple:
    """(place, what, how many, side by side, options); `a|b` is one of them by chance, `a/b` the second when the first finds no place."""
    words = str(line).split()
    if len(words) < 2 or words[0] not in PLACES:
        raise ForgeError(f"{where}: cannot read {line!r}", f'"<place> <what> [*2] [x3] [gap=1]", places: {", ".join(PLACES)}')
    many, run, given = 1, 1, dict(OPTIONS)
    for w in words[2:]:
        key, _, value = w.partition("=")
        try:
            if w == "*fill":
                many = 99
            elif w[0] == "*":
                many = int(w[1:])
            elif w[0] == "x" and w[1:].isdigit():
                run = int(w[1:])
            elif key in OPTIONS and value:
                given[key] = float(value)
            else:
                raise ValueError
        except ValueError:
            raise ForgeError(f"{where}: cannot read {w!r} in {line!r}", "*2, *fill, x3 or " + ", ".join(f"{k}=" for k in OPTIONS)) from None
    return words[0], words[1], many, run, given


class Furnisher:
    """One room: tries every line of its kind and keeps what leaves the ways free."""

    def __init__(self, plan, room, style: dict, clutter: float, wear: float):
        self.plan, self.room, self.style = plan, room, style
        self.space = Space(plan, room)
        self.luck = random.Random(joaat(f"{plan.name} {room.name}"))
        self.clutter, self.wear = clutter, wear
        self.objects, self.blocks, self.lamps, self.missed = [], [], [], []

    def line(self, line, where: str):
        place, what, many, run, o = read(line, where)
        if self.luck.random() > o["chance"]:
            return
        for this in what.split("/"):    # a smaller one when the large one finds no place
            this = "|".join(self.style.get("swap", {}).get(m, m) for m in this.split("|"))
            done = 0
            if place == "floor":
                done = self._rows(this, many, run, o)
            else:
                while done < many and self._somewhere(place, this, run, o):
                    done += 1
            if done:
                return
        self.missed.append(what.split("|")[0].split("/")[0])

    def _somewhere(self, place: str, what: str, run: int, o: dict) -> bool:
        while run:
            g = group(what, self.luck, run, self.clutter)
            low = o["z"] if place == "hang" else self.room.height - g.height if place == "top" else 0.0
            for x, y, turn in self.space.spots(place, g.width, g.depth, self.luck):
                x, y = x - math.sin(math.radians(turn)) * o["off"], y + math.cos(math.radians(turn)) * o["off"]
                if self.space.take(corners(x, y, turn, g.width, g.depth), low, low + g.height, walk=place not in ("hang", "top") and not g.walk_over):
                    self.put(g, x, y, turn, low, o["turn"])
                    return True
            run -= 1
        return False

    def _rows(self, what: str, many: int, run: int, o: dict) -> int:
        best = []
        for turn in (self.space.look + o["turn"], self.space.look + o["turn"] + 90):
            g = group(what, random.Random(1), run, self.clutter)
            rows = self.space.rows(g.width, g.depth, turn, o["gap"])
            if len(rows) > len(best) * 1.3:
                best = rows
        done = 0
        for x, y, turn in best:
            if done == many:
                break
            g = group(what, self.luck, run, self.clutter)
            if self.space.take(corners(x, y, turn, g.width, g.depth), 0.0, g.height, walk=not g.walk_over):
                self.put(g, x, y, turn, 0.0)
                done += 1
        return done

    def put(self, g: Group, x: float, y: float, turn: float, low: float, extra: float = 0.0):
        """A group whose back middle stands at x, y; `turn` is the direction of its x axis."""
        ax = (math.cos(math.radians(turn)), math.sin(math.radians(turn)))

        def at(u, v):
            return x + ax[0] * u - ax[1] * v, y + ax[1] * u + ax[0] * v
        for p in g.parts:
            d, yaw = model_of(p.model), 90 - front(p.model) + p.turn + turn + extra
            mid = geo.rotate(geo.from_euler(0, 0, yaw), geo.scale(geo.add(d["lo"], d["hi"]), 0.5))
            px, py = at(p.x, p.y)
            self.objects.append({"model": p.model, "at": [round(px - mid[0], 3), round(py - mid[1], 3), round(low + p.z - d["lo"][2] + 0.003, 3)],
                                 "heading": round(yaw % 360, 1)})
        for x0, y0, z0, x1, y1, z1, look in g.blocks:
            a, b = at(x0, y0), at(x1, y1)
            self.blocks.append({"from": [round(a[0], 3), round(a[1], 3), round(low + z0, 3)], "to": [round(b[0], 3), round(b[1], 3), round(low + z1, 3)],
                                "material": self.style.get("materials", {}).get(look, look)})
        for q in g.lamps:
            u, v, z = q["at"]
            px, py = at(u, v)
            self.lamps.append({**q, "at": [round(px, 2), round(py, 2), *([round(low + z, 2)] if z > 0 else [])]})

    def light(self, given: list, colour: str | None):
        """["panel", 3.0, {...}]: the fixture, metres from lamp to lamp, and whatever else a lamp can say."""
        fixture, step, *more = given
        (x0, y0), (x1, y1) = geo.bounds(self.space.outline)
        nx, ny = max(1, round((x1 - x0) / step)), max(1, round((y1 - y0) / step))
        lamp = {"fixture": fixture, "colour": colour or "#ffe2bd", "intensity": 9, "reach": round(self.room.height * 1.9 + 0.8, 1),
                **(more[0] if more else {}), **self.style.get("lamp", {})}
        spots = [(x0 + (x1 - x0) * (i + 0.5) / nx, y0 + (y1 - y0) * (j + 0.5) / ny) for i in range(nx) for j in range(ny)]
        for n, p in enumerate(p for p in spots if self.space.open_above(p)):
            one = {**lamp, "at": [round(p[0], 2), round(p[1], 2)]}
            if n == 0:
                one["shadows"] = True   # one lamp of a room throws shadows: enough to ground the furniture, cheap for the game
            elif self.wear >= FILTHY and self.luck.random() < 0.25:
                one |= {"flashiness": 3, "intensity": lamp["intensity"] * 0.6}
            self.lamps.append(one)


# ---- a whole description --------------------------------------------------------------------------------------------------------

def expand(spec: dict, base: Path = Path(".")) -> dict:
    """Fill the rooms that have a kind. Doors and stairs have to be known first, so the empty plan is read once before."""
    from . import interior
    rooms = spec.get("rooms")
    if not isinstance(rooms, dict) or not any(k in part for part in (spec, *(r for r in rooms.values() if isinstance(r, dict))) for k in FIELDS):
        return {}
    general = {k: spec.pop(k) for k in FIELDS if k in spec}
    if general.get("furnish"):
        raise ForgeError('"furnish" belongs to a room', 'rooms: {"bar": {"kind": "bar", "furnish": ["wall prop_jukebox_02"]}}')
    chosen, said = {}, {}
    for key, r in rooms.items():
        if not isinstance(r, dict):
            continue
        own = {**general, **{k: r.pop(k) for k in FIELDS if k in r}}
        kind = pick("kinds", "kind of room", own["kind"]) if own.get("kind") else {}
        style = pick("styles", "style", own["style"]) if own.get("style") else {}
        wear = interior.number(own.get("wear", kind.get("wear", style.get("wear", 0))), f"rooms.{key}.wear", 0, 1)
        dress(r, kind, style, wear)
        if own.get("kind") or own.get("furnish"):
            chosen[interior.clean_name(key, "the name of a room")] = (r, own, kind, style, wear)
    if general.get("style"):
        style = pick("styles", "style", general["style"])
        spec["materials"] = {**{k: v for k, v in style["looks"].items() if k in ("door", "metal", "skirting", "frame", "floor")}, **(spec.get("materials") or {})}
        if spec.get("outside", True) is not False:
            spec["outside"] = {**style.get("outside", {}), **(spec["outside"] if isinstance(spec.get("outside"), dict) else {})}
    plan = interior.parse(spec, base, interior.clean_name(spec.get("name") or "interior"))
    for room in plan.rooms:
        if room.name not in chosen:
            continue
        r, own, kind, style, wear = chosen[room.name]
        f = Furnisher(plan, room, style, interior.number(own.get("clutter", 1), f"rooms.{room.name}.clutter", 0, 1), wear)
        for o in r.get("objects") or []:
            f.space.reserve(o)
        for n, line in enumerate([*(own.get("furnish") or []), *kind.get("place", [])]):
            f.line(line, f"rooms.{room.name}, line {n + 1} of its furniture")
        if "lights" not in r and kind:
            f.light(kind.get("lamps", ["panel", 3.2]), kind.get("light"))
        if f.lamps:
            r["lights"] = [*(r["lights"] if isinstance(r.get("lights"), list) else []), *f.lamps]
        r["objects"] = [*(r.get("objects") or []), *f.objects]
        if f.blocks:
            r["blocks"] = [*(r.get("blocks") or []), *f.blocks]
        said[room.name] = {"kind": own.get("kind") or "own list", "objects": len(f.objects), "lamps": len(f.lamps),
                           **({"no_place_for": sorted(set(f.missed))[:12]} if f.missed else {})}
    return said


def dress(r: dict, kind: dict, style: dict, wear: float):
    """Materials and mood: what the room says itself wins, then what its kind needs, then the style, then the kind's own taste."""
    looks = {**kind.get("looks", {}), **style.get("looks", {}), **kind.get("fixed", {})}
    if "wall" in r:
        looks.pop("lower", None)   # who chose the wall chose all of it
    for k in ("wall", "lower", "floor", "ceiling", "skirting", "frame"):
        if looks.get(k) and k not in r:
            r[k] = looks[k] if k in ("skirting", "frame") else worn(looks[k], wear)
    if kind.get("walls") and "walls" not in r and "wall" not in style.get("looks", {}):
        r["walls"] = {k: worn(v, wear) for k, v in kind["walls"].items()}
    if kind.get("timecycle"):
        r.setdefault("timecycle", kind["timecycle"])


def worn(look, wear: float):
    return look if wear < WORN or not isinstance(look, str) else f"{look} {'filthy' if wear >= FILTHY else 'worn'}"
