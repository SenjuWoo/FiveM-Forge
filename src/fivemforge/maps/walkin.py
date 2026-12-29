"""map open: an interior somebody walks into from the street, behind a wall of a building the game has.

    wish = Wish(at=(100.0, -200.0, 30.0))
    look(wish)                                   # which wall, how large a room fits; nothing is written
    build(wish, "resources/abc_shop")            # the interior, the opening in every file of the building, and the proof

The interior is an ordinary one of `map mlo`: its description lies as interior.json in the resource and belongs to the user. What was wished
for is kept in the record of the resource, so `rebuild` makes everything again after a change of that file. Several openings of one resource
are always cut together, because they may meet in the same file of the game.
"""
from __future__ import annotations

import math
import os
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from ..util import ForgeError, load_json, save_json
from . import carve, geo, interior, shell
from .holes import Cutter, Hole, in_the_way, interior_of, refuse_interior, verify
from .package import RECORD, Out, clean_name, read_spec
from .site import Site, Wall, Work

DOORS = {"none": "arch", "single": "door", "double": "double_door"}
WALL = 0.2          # thickness of the walls that are made
LIFT = 0.01         # the new floor lies this much over the street, so that the two never flicker
ALONG = 4.0         # how far the door may move along the wall to where a room fits
RECESS = 0.7        # how far a front may step back and still be the front
WINDOW = (1.4, 1.2, 0.95)  # width, height, above the floor
SPARE = 0.02


@dataclass
class Wish:
    at: tuple
    width: float = 1.4
    height: float = 2.3
    heading: float | None = None      # where the door looks
    door: str = "auto"                # none, single, double
    windows: int = 0
    room: tuple = (8.0, 6.0, 3.0)     # wide, deep, high
    interior: str | None = None       # a description of the user

    def check(self) -> Wish:
        for what, value, lo, hi in (("--width", self.width, 0.7, 12), ("--height", self.height, 1.9, 8), ("--windows", self.windows, 0, 12),
                                    *zip(("the width of --room", "its depth", "its height"), self.room, (2, 2, 2.2), (40, 40, 12))):
            if not lo <= value <= hi:
                raise ForgeError(f"{what} {value:g} does not work", f"{lo:g} to {hi:g} metres" if what != "--windows" else f"{lo:g} to {hi:g}")
        return self

    def leaf(self) -> str:
        return DOORS[self.door] if self.door != "auto" else "double_door" if self.width >= 1.3 else "door"


@dataclass
class Plan:
    """An opening worked out: the room, where it stands, and what has to go."""
    wish: Wish
    site: Site
    wall: Wall
    spec: dict                # the interior
    base: Path                # folder its pictures are relative to
    at: tuple = ()
    turn: float = 0.0
    holes: list | None = None
    seen: list | None = None  # volumes to empty of what is seen, and of what is solid
    solid: list | None = None
    notes: list | None = None


# ---- the room -----------------------------------------------------------------------------------------------------------------------

def _roomy(site: Site, wall: Wall, wish: Wish) -> tuple[Wall, dict | None]:
    """The opening and the room behind it; a few steps along the wall when the building is too small just here."""
    best, most = (wall, None), 0.0
    for k in range(int(ALONG / 0.5) * 2 + 1):
        by = (k + 1) // 2 * 0.5 * (1 if k % 2 else -1)
        w = wall if k == 0 else site.beside(wall, by)
        room = site.room(w, *wish.room) if w else None
        if room:
            worth = (room["x1"] - room["x0"]) * room["depth"] / (wish.room[0] * wish.room[1]) - abs(by) * 0.08
            if best[1] is None or worth > most + 0.05:
                best, most = (w, room), worth
            if worth > 0.6:
                break
    return best


def default(site: Site, wall: Wall, room: dict | None, wish: Wish, name: str) -> dict:
    """The description of one plain room behind the wall."""
    if room is None:
        x, y, z = wish.at
        raise ForgeError(f"behind this wall is no space for a room: {wall.models[0] if wall.models else 'it'} is no closed building there, or too small",
                         "choose: 1. another wall of the building, stand before it and copy where you stand. 2. your own room that may stick out: --interior "
                         "<file.json>. 3. a room somewhere else with a key press at this door: --instance",
                         next=f"fivemforge map open {x:g} {y:g} {z:g} --instance --out <resource>")
    wide, deep = room["x1"] - room["x0"] - WALL, room["depth"] - WALL
    middle = -room["x0"] - WALL / 2
    door = {"type": wish.leaf(), "from": "main", "to": "outside", "side": "south", "at": round(middle, 2), "width": wall.width,
            "height": round(min(wall.height, room["height"] - 0.1), 2)}
    openings = [door, *({"type": "window", "from": "main", "to": "outside", "side": "south", "at": round(middle + x, 2), "width": WINDOW[0], "height": WINDOW[1],
                         "sill": WINDOW[2]} for x in _windows(site, wall, room, wish.windows))]
    return {"name": name, "height": room["height"], "wall": WALL, "materials": {"wall": "plaster #cfc8ba", "floor": "wood_floor", "door": "wood"},
            "rooms": {"main": {"at": [0, 0], "size": [round(wide, 2), round(deep, 2)], "objects": []}}, "openings": openings}


def _windows(site: Site, wall: Wall, room: dict, count: int) -> list[float]:
    """Places along the wall for windows: where its front is flat, the nearest to the door first."""
    wide, tall, sill = WINDOW
    out: list[float] = []
    first = wall.width / 2 + wide / 2 + 0.35
    for k in range(200):
        x = (first + k // 2 * 0.2) * (1 if k % 2 else -1)
        if len(out) >= count:
            break
        if not room["x0"] + wide / 2 + 0.35 < x < room["x1"] - wide / 2 - 0.35 or any(abs(x - o) < wide + 0.4 for o in out):
            continue
        f = wall.frame
        there = site.front(carve.Frame(f.world(x, 0, sill), f.heading), wide, tall)
        if there["full"] > 0.9 and there["out"] < 0.15 and there["deep"] < 0.15:
            out.append(round(x, 2))
    return out


# ---- where it stands ------------------------------------------------------------------------------------------------------------------

def seat(plan: interior.Plan, door: interior.Opening, wall: carve.Frame, gap: float) -> tuple[tuple, float]:
    """(where [0, 0, 0] of the interior stands, its heading) so that this doorway lies in the wall. `gap` moves it back into the building."""
    n = door.normal
    turn = (math.degrees(math.atan2(wall.out[1], wall.out[0])) - math.degrees(math.atan2(n[1], n[0]))) % 360
    front = (door.at[0] + n[0] * plan.wall / 2, door.at[1] + n[1] * plan.wall / 2, door.bottom)
    p = interior.world_of((0.0, 0.0, 0.0), turn, front)[0]
    x, y, z = wall.world(0, -gap, LIFT)
    return (round(x - p[0], 4), round(y - p[1], 4), round(z - p[2], 4)), round(turn, 4)


def ways_out(plan: interior.Plan) -> list:
    return [o for o in plan.openings if o.b is None]


def _entry(plan: interior.Plan) -> interior.Opening:
    door = next((o for o in ways_out(plan) if o.kind != "window"), None)
    if door is None:
        raise ForgeError("this interior has no doorway to the outside", 'add one: {"type": "double_door", "from": "<room>", "to": "outside", "side": "south"}',
                         next="fivemforge guide mlo")
    return door


def holes_of(plan: interior.Plan, at, turn: float, gap: float, site: Site) -> tuple[list[Hole], list[str]]:
    """A hole for every opening that leads outside and has a front of the building before it."""
    holes, notes = [], []
    for o in ways_out(plan):
        n = o.normal
        foot = interior.world_of(at, turn, (o.at[0] + n[0] * plan.wall / 2, o.at[1] + n[1] * plan.wall / 2, o.bottom))[0]
        out = geo.rotate(geo.from_euler(0, 0, turn), (*n, 0.0))
        f = carve.Frame(foot, math.degrees(math.atan2(-out[0], out[1])))
        there = site.front(carve.Frame(f.world(0, gap, 0), f.heading), o.width, o.top - o.bottom)
        if there["full"] < 0.3 and o is not _entry(plan):
            notes.append(f"{o.spec['where']} ({o.kind}): no front of the building before it, so it looks at the inside of the building. Another place, or leave it out")
            continue
        holes.append(Hole(tuple(round(c, 4) for c in f.world(0, gap, 0)), f.heading, o.width, o.top - o.bottom, back=round(gap + plan.wall / 2, 3),
                          depth=max(1.0, round(gap + plan.wall + 0.3, 2)), door=o.kind != "window"))
    return holes, notes


def volumes(plan: interior.Plan, at, turn: float, by: float, name: str = "room") -> list[carve.Volume]:
    """The rooms as blocks in the world; `by` is where their sides lie, measured from the middle of the walls to the outside."""
    out = []
    for r in plan.rooms:
        around = shell.offset(r.outline, by)
        for piece in shell.cells(around):
            points = [interior.world_of(at, turn, (*p, 0.0))[0][:2] for p in piece]
            out.append(carve.prism(points, at[2] + r.z - SPARE, at[2] + r.z + r.height + SPARE, f"{name} {r.name}"))
    return out


# ---- all of it --------------------------------------------------------------------------------------------------------------------------

def plan(wish: Wish, work: Work, name: str, spec: dict | None = None, base: Path | None = None) -> Plan:
    """Works out one opening. With `spec` the interior is given, else it is made as large as the building allows."""
    wish.check()
    if spec is None:
        reach = max(wish.room[:2]) + 3
    else:
        rough = interior.parse({**spec, "outside": False}, base, name)
        lo, hi = geo.bounds(p for r in rough.rooms for p in r.outline)
        reach = math.dist(lo, hi) + 3
    site = Site(wish.at, work, max(9.0, reach))
    wide, tall = wish.width, wish.height
    if spec is not None:
        door = _entry(rough)
        wide, tall = door.width, door.top - door.bottom
    wall = site.wall(wish.at, wide, tall, wish.heading)
    if spec is None:
        wall, room = _roomy(site, wall, wish)
        spec = default(site, wall, room, wish, name)
    p = Plan(wish, site, wall, spec, base or Path())
    made = interior.parse({**p.spec, "outside": False}, p.base, name)
    door = _entry(made)
    p.at, p.turn = seat(made, door, wall.frame, 0.0)
    steps = _recess(site, wall, made, p.at, p.turn)
    gap = round(max(0.0, steps - made.wall + 0.03), 2)
    p.at, p.turn = seat(made, door, wall.frame, gap)
    gap = round(max(gap, _rim(site, ways_out(made), door, p, made.wall, gap) - 0.02), 2)  # else the frame of the door stands out before the wall
    p.at, p.turn = seat(made, door, wall.frame, gap)
    p.holes, p.notes = holes_of(made, p.at, p.turn, gap, site)
    p.notes = [*wall.notes, *p.notes]
    if gap:
        p.notes.append(f"the front steps back by {steps:.2f} m beside the door: the room stands {gap:.2f} m behind it")
    p.seen = volumes(made, p.at, p.turn, -made.wall / 2 + 0.01)
    p.solid = volumes(made, p.at, p.turn, -made.wall / 2 + 0.01)
    refuse_interior(site, p.seen)
    out = _outside(site, made, p.at, p.turn)
    if out:
        p.notes.append(out)
    return p


def _recess(site: Site, wall: Wall, made: interior.Plan, at, turn: float) -> float:
    """How far the front of the building steps back before the rooms, windows and niches included."""
    f, deep = wall.frame, 0.0
    for r in made.rooms:
        points = [f.local(interior.world_of(at, turn, (*p, r.z))[0]) for p in r.outline]
        front = max(p[1] for p in points)
        if front < -made.wall:  # does not stand at the front
            continue
        x0, x1 = min(p[0] for p in points) + 0.15, max(p[0] for p in points) - 0.15
        n, up = max(3, round((x1 - x0) / 0.25)), max(3, round(r.height / 0.3))
        for i in range(n + 1):
            for k in range(up):
                p = f.world(x0 + (x1 - x0) * i / n, 0.9, points[0][2] + 0.1 + (r.height - 0.2) * k / (up - 1))
                hit = site.seen.first(p, geo.scale(f.out, -1), 0.9 + RECESS)
                if hit:
                    deep = max(deep, hit.distance - 0.9)
    return deep


def _rim(site: Site, ways: list, door, p: Plan, wall: float, gap: float) -> float:
    """How deep behind the plane of the entry the wall lies at the edges of the openings beside it."""
    deep = 0.0
    for o in (o for o in ways if o.normal == door.normal):
        foot = interior.world_of(p.at, p.turn, (o.at[0] + o.normal[0] * wall / 2, o.at[1] + o.normal[1] * wall / 2, o.bottom))[0]
        f, wide, tall = carve.Frame(foot, p.wall.frame.heading), o.width / 2 + 0.04, o.top - o.bottom
        for x, z in ((-wide, tall * 0.3), (-wide, tall * 0.8), (wide, tall * 0.3), (wide, tall * 0.8), (0.0, tall + 0.04), (-wide / 2, tall + 0.04), (wide / 2, tall + 0.04)):
            hit = site.seen.first(f.world(x, 0.5 + gap, z), geo.scale(f.out, -1), 0.5 + RECESS)
            deep = max(deep, hit.distance - 0.5) if hit else deep
    return deep


def _outside(site: Site, made: interior.Plan, at, turn: float) -> str:
    """Says how much of the rooms is not inside the building."""
    spots = []
    for r in made.rooms:
        lo, hi = geo.bounds(shell.offset(r.outline, -made.wall))
        for i in range(5):
            for k in range(5):
                x, y = lo[0] + (hi[0] - lo[0]) * i / 4, lo[1] + (hi[1] - lo[1]) * k / 4
                if shell.inside(r.outline, (x, y)):
                    spots.append((r.name, site.within(interior.world_of(at, turn, (x, y, r.z + r.height - 0.05))[0])))
    names = sorted({n for n, ok in spots if not ok})
    share = sum(not ok for _, ok in spots) / max(1, len(spots))
    return f"{share:.0%} of the rooms ({', '.join(names)}) lie outside the building, by its walls and roof: from the street they are not seen, but somebody can bump " \
           f"into them" if share > 0.04 else ""


def look(wish: Wish, picture=None, *, force: bool = False) -> dict:
    """What `build` would do here. Nothing is written but a picture of the wall with the openings drawn on it."""
    with Work() as work:
        p = plan(wish, work, "preview", *_given(wish))
        goes = in_the_way(p.site, p.holes, p.seen)
        told = _told(p) | ({"goes_away": goes} if goes else {}) | ({"notes": p.notes} if p.notes else {})
    if picture:
        from . import scene
        told["picture"] = scene.on_the_wall(p.holes, picture, force)
    return told


def _given(wish: Wish) -> tuple:
    if not wish.interior:
        return None, None
    spec, base = read_spec(wish.interior)
    if "rooms" not in spec:
        raise ForgeError(f"{Path(wish.interior).name} describes no rooms", "an interior starts with: fivemforge new mlo <name>", next="fivemforge guide mlo")
    return spec, base


def _told(p: Plan) -> dict:
    f, w = p.wall.frame, p.wall
    rooms = {n: [round(b - a, 2) for a, b in zip(*geo.bounds(interior.parse({**p.spec, "outside": False}, p.base, "x").rooms[i].outline))] for i, n in enumerate(p.spec["rooms"])}
    return {"building": w.models[0] if w.models else "unknown", "wall": {"at": [round(c, 2) for c in f.foot], "door_looks": round(f.heading, 1), "from_your_point_m": w.away},
            "opening": [w.width, w.height], "rooms": rooms, "windows": sum(not h.door for h in p.holes),
            "closed_from_m": round(max((x.lod for x in p.site.pieces if x.model in w.models), default=0))}


def build(wish: Wish, out, *, name: str | None = None, edition: str = "legacy", keep_xml=None, force: bool = False) -> dict:
    """Makes the resource, or makes it again with this opening in it."""
    root = Path(out).resolve()
    name = clean_name(name or root.name)
    record = load_json(root / RECORD) if (root / RECORD).is_file() else {"parts": {}}
    wishes = {n: Wish(**{**w, "at": tuple(w["at"]), "room": tuple(w["room"])}) for n, w in record.get("open", {}).items()}
    source = Path(wish.interior).resolve() if wish.interior else root / ("interior.json" if name == clean_name(root.name) else f"{name}.json")
    wishes[name] = replace(wish, interior=str(source))
    with Work() as work:
        pack = Out(root, f"{clean_name(root.name)[:40]}_opening", edition, keep_xml, force)
        cutter, plans, changed = Cutter(work, pack), {}, {}
        for n, w in wishes.items():
            path = root / w.interior
            given = _given(replace(w, interior=str(path))) if path.is_file() else (None, None)
            plans[n] = p = plan(w, work, n, *given)
            p.site.seen  # noqa: B018  what stood there before anything was cut
            changed[n] = cutter.cut(p.site, p.holes, p.seen, p.solid, hidden=volumes(interior.parse({**p.spec, "outside": False}, p.base, n), p.at, p.turn, 0.0))
        cutter.finish()
        done = pack.write()
        p = plans[name]
        fresh = not source.is_file()
        if fresh:
            save_json(source, p.spec, indent=1)
        others = [n for n, part in pack.record()["parts"].items() if n != name and "shared/interior.lua" in part["files"]]
        seen = max(120.0, *(x.lod for x in p.site.pieces if x.model in p.wall.models[:1]))
        made = interior.generate(source, root, edition=edition, keep_xml=keep_xml, force=force,
                                 given={"name": name, "at": list(p.at), "heading": p.turn, "outside": False, "seen": min(seen + 10, 500.0),
                                        **({"script": False} if others else {})})
        record = pack.record()
        record["open"] = {n: {**asdict(w), "interior": short(root, w.interior)} for n, w in wishes.items()}
        save_json(root / RECORD, record, indent=1)
        proof = {}
        for n, q in plans.items():
            if (root / "stream" / f"{n}.ybn").is_file():
                inner, lined = interior_of(root / "stream", n)
                empty = volumes(interior.parse({**q.spec, "outside": False}, q.base, n), q.at, q.turn, -0.05)
                proof[n] = verify(q.site, q.holes, root / "stream", inner, empty, lined)
    notes = [*p.notes, *changed[name].get("notes", []), *(x for x in made.get("notes", []) if "Enhanced" not in x)]
    if others:
        notes.append(f"the lock script of this resource belongs to {others[0]}: the doors of {name} are open. A resource of its own gives them locks")
    bad = [f"{n}: {what}: {text}" if len(proof) > 1 else f"{what}: {text}" for n, tests in proof.items() for what, text in tests.items() if text != "ok"]
    return {**_told(p), "resource": str(root), "interior": str(source), "files": sorted({*done["files"], *made["files"]}), "changed": changed[name],
            "doors": made["doors"], "walked_through": {what: all(t[what] == "ok" for t in proof.values()) for what in proof[name]},
            **({"wrong": bad} if bad else {}), **({"notes": list(dict.fromkeys(notes))} if notes else {}), "kilobytes": made["kilobytes"]}


def short(root: Path, path) -> str:
    """A path as it stands in the record of a resource: from there, so that it says nothing about the PC and moves with the folder."""
    p = (root / path).resolve()
    try:
        return Path(os.path.relpath(p, root)).as_posix()
    except ValueError:  # another drive
        return str(p)


def rebuild(out, *, edition: str = "legacy", keep_xml=None, force: bool = False, name: str | None = None) -> dict:
    """Makes a resource of `build` again, after its interior.json was changed."""
    path = Path(out) / RECORD
    kept = load_json(path).get("open", {}) if path.is_file() else {}
    if not kept:
        raise ForgeError(f"{out} was not made by `map open`", "give the place of the wall: three numbers", next="fivemforge map open <x> <y> <z> --out <resource>")
    if name and name not in kept:
        raise ForgeError(f"no opening {name!r} in {out}", "there are: " + ", ".join(kept))
    first = name or next(iter(kept))
    w = kept[first]
    source = w["interior"] if Path(w["interior"]).is_absolute() else str(Path(out).resolve() / w["interior"])
    wish = Wish(**{**w, "at": tuple(w["at"]), "room": tuple(w["room"]), "interior": source if Path(source).is_file() else None})
    return build(wish, out, name=first, edition=edition, keep_xml=keep_xml, force=force)
