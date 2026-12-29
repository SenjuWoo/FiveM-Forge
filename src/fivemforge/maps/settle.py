"""map place: an interior or a model of one's own at a place of the city, on the ground and with nothing of the game standing in it.

    s = Settle("abc_bar/interior.json", (100.0, -200.0, 30.0), heading=90.0)
    look(s); build(s, "resources/abc_bar_placed")

The point is the middle of what is placed. An interior stands so that its door looks along `heading` and its floor meets the street there;
earth that rises inside goes, below lower ground the outer walls reach further down. Loose objects of the game in the way are taken out of
every copy of their maps. A building in the way is a question, not a detail: it only goes when somebody says so.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

from .. import vanilla
from ..util import ForgeError, load_json, save_json
from . import blind, carve, check, edit, geo, interior, judge, lot, models, view, walkin
from . import build as builder
from .holes import Cutter, Hole, Written, interior_of, loose, reaches, refuse_interior, verify
from .package import RECORD, Out, clean_name, read_spec
from .pull import LARGEST, House, earth
from .site import UP, Piece, Site, Work, skin

STEEP = 3.0     # metres the ground may differ under a building before it is no place for one
STEP = 1.2      # metres: what is lower is no wall
SPARE = 0.05
ON_FOOT = {"entrance": None, "private": False}  # who walks in from the street needs no marker to be brought in, and is never alone


@dataclass
class Settle:
    what: str                       # interior.json, a resource with an interior, or the name of a model
    at: tuple
    heading: float | None = None    # where somebody looks who walks out of the door; of a model: how it is turned
    replace: bool = False           # take buildings away that stand there


@dataclass
class Thing:
    """What is placed, in its own space: where its door is and how far it reaches."""
    kind: str                       # rooms, resource or model
    lo: tuple
    hi: tuple
    door: tuple | None = None       # (foot, direction to the outside, width, height)
    spec: dict | None = None
    base: Path = field(default_factory=Path)
    plan: interior.Plan | None = None
    name: str = ""
    bare: bool = False              # nothing around it: it was made to stand below the ground or far away


@dataclass
class Spot:
    """Where it stands, and what is in the way."""
    site: Site
    at: tuple
    turn: float
    volumes: list
    low: float                      # the lowest ground under it, below its floor
    high: float
    loose: list[Piece]
    houses: list[Piece]
    notes: list
    house: House | None = None      # the one that goes for it


# ---- what is placed ----------------------------------------------------------------------------------------------------------------------

def thing(what: str, name: str) -> Thing:
    path = Path(what)
    if path.suffix.lower() == ".json" and path.is_file():
        spec, base = read_spec(path)
        if "rooms" not in spec:
            raise ForgeError(f"{path.name} describes no rooms", "a list of objects goes into the world with `map build`", next=f"fivemforge map build {path} --out <resource>")
        spec |= ON_FOOT
        made = interior.parse(spec, base, name)
        points = [(*p, z) for r in made.rooms for p in r.outline for z in (r.z, r.z + r.height + made.slab)]
        lo, hi = geo.bounds(points)
        way = next((o for o in walkin.ways_out(made) if o.kind != "window"), None)
        door = way and ((way.at[0] + way.normal[0] * made.wall / 2, way.at[1] + way.normal[1] * made.wall / 2, way.bottom), (*way.normal, 0.0), way.width, way.top - way.bottom)
        return Thing("rooms", lo, hi, door, spec, base, made, bare=not made.outside)
    if path.is_dir():
        found = check.files(path)
        inside = view.interiors(found)
        if len(inside) != 1:
            raise ForgeError(f"{len(inside)} interiors in {path.name}", "map place moves a resource with one interior" if inside else
                             "give the folder of an MLO with its .ytyp and .ymap, an interior.json, or the name of a model",
                             next=None if inside else f"fivemforge map check {path}")
        if (path / RECORD).is_file() and "instance" in load_json(path / RECORD):
            raise ForgeError(f"{path.name} is entered by a teleport, its scripts know where it stands", "place the description it was built from",
                             next=f"fivemforge map place {path / 'interior.json'} <x y z> --out <resource>")
        a = inside[0]
        ways = [(way, p) for p in a["portals"] if (way := judge.walkable(p, a))]
        door = None
        if ways:
            (foot, n, wide), p = ways[0]
            door = foot, n, wide, max(c[2] for c in p["corners"]) - foot[2]
        rooms = a["rooms"][1:] or [a]
        alone = (path / RECORD).is_file() and not any("_ext" in f for p in load_json(path / RECORD)["parts"].values() for f in p["files"])
        return Thing("resource", tuple(min(r["bbMin"][k] for r in rooms) for k in range(3)), tuple(max(r["bbMax"][k] for r in rooms) for k in range(3)), door, name=a["name"], bare=alone)
    if path.suffix or "/" in what or "\\" in what:
        raise ForgeError(f"no file or folder {what}", "an interior.json, the folder of an interior, or the name of a model")
    d = models.find(what)
    if d is None:
        raise ForgeError(f"no model {what!r} in the game", "close: " + ", ".join(near) if (near := models.near(what, 6) or vanilla.near(what)) else "a model of your own: `map prop` or "
                         "`map build` place it", next=f"fivemforge vanilla find {what}")
    return Thing("model", tuple(d["lo"]), tuple(d["hi"]), name=d["name"])


# ---- where it stands ------------------------------------------------------------------------------------------------------------------------

def _pose(t: Thing, s: Settle, z: float) -> tuple[tuple, float]:
    """(where [0, 0, 0] of it stands, its turn): the middle of its footprint over the point, the door in the direction that was asked for."""
    turn = s.heading or 0.0
    if t.door and s.heading is not None:
        turn = (s.heading + 90 - math.degrees(math.atan2(t.door[1][1], t.door[1][0]))) % 360
    middle = geo.rotate(geo.from_euler(0, 0, turn), ((t.lo[0] + t.hi[0]) / 2, (t.lo[1] + t.hi[1]) / 2, 0.0))
    return (round(s.at[0] - middle[0], 3), round(s.at[1] - middle[1], 3), round(z, 3)), round(turn, 3)


def _reach(t: Thing) -> float:
    return math.dist(t.lo[:2], t.hi[:2]) / 2


def _volumes(t: Thing, at: tuple, turn: float) -> list[carve.Volume]:
    if t.plan:
        return walkin.volumes(t.plan, at, turn, -0.01)  # up to the middle of the walls, where its own floor begins: no gap in the door
    return [blind.block(t.lo, t.hi, at, geo.from_euler(0, 0, turn), t.name)]


def spot(t: Thing, s: Settle, work: Work) -> Spot:
    site = Site(s.at, work, _reach(t) + 4)
    at, turn = _pose(t, s, 0)
    q = geo.from_euler(0, 0, turn)
    under = []
    for i in range(6):
        for k in range(6):
            x, y, _ = geo.add(at, geo.rotate(q, (t.lo[0] + (t.hi[0] - t.lo[0]) * i / 5, t.lo[1] + (t.hi[1] - t.lo[1]) * k / 5, 0.0)))
            under.append((x, y, earth(site, x, y, s.at[2])))
    known = [z for *_, z in under if z is not None]
    floating = len(known) < len(under) * 0.6  # a house has no ground under it, and neither has a wrong height
    if floating:
        known = _around(site, s.at, _reach(t)) or [s.at[2]]
    level, notes = (max(known) if t.kind != "model" else sorted(known)[len(known) // 2]), []
    if t.door:
        front = geo.add(at, geo.rotate(q, geo.add(t.door[0], geo.scale(t.door[1], 0.7))))
        here = earth(site, front[0], front[1], s.at[2])
        level = here if here is not None else level
    z = level + (walkin.LIFT if t.kind != "model" else 0.0) - (t.door[0][2] if t.door else t.lo[2])
    at = (*at[:2], round(z, 3))
    volumes = _volumes(t, at, turn)
    refuse_interior(site, volumes)
    movable, houses = _in_the_way(site, volumes, level)
    if floating and not houses:
        raise ForgeError(f"under most of it is no ground at {s.at[0]:g} {s.at[1]:g} {s.at[2]:g}", "check the height: stand there in the game and copy your coordinates",
                         next=f"fivemforge vanilla at {s.at[0]:g} {s.at[1]:g}")
    if houses and not floating:  # what goes is no ground
        known = [z for x, y, z in under if z is not None and not any(h.box[0][0] <= x <= h.box[1][0] and h.box[0][1] <= y <= h.box[1][1] for h in houses)] or [level]
    low, high = max(0.0, level - min(known)), max(0.0, max(known) - level)
    if max(low, high) > STEEP and t.kind != "model" and (s.replace or not houses):
        raise ForgeError(f"the ground differs by {max(low, high):.1f} m under it", "a flatter place, another --heading, or a smaller interior", next=
                         f"fivemforge vanilla view {s.at[0]:g} {s.at[1]:g} {s.at[2]:g} --radius 25 --out views")
    if high > 0.1:
        notes.append(f"the ground rises up to {high:.1f} m over the {'floor' if t.kind != 'model' else 'foot of it'}" + (": it is cut out inside" if t.kind != "model" else ""))
    if low > 0.3:
        notes.append(f"the ground falls {low:.1f} m under it" + (": the outer walls reach down to it" if t.plan and t.plan.outside else ": on that side it stands in the air"))
    if t.bare:
        notes.append("this interior has no outside walls: from the street one looks through it. Place its interior.json, which builds them")
    return Spot(site, at, turn, volumes, low, high, movable, houses, notes)


def _around(site: Site, at: tuple, reach: float) -> list[float]:
    """Heights of the ground on a circle around a place, the first circle that has some."""
    for more in (0.5, 2.0, 3.5):
        found = [z for a in range(0, 360, 30) if (z := earth(site, at[0] + math.cos(math.radians(a)) * (reach + more),
                                                             at[1] + math.sin(math.radians(a)) * (reach + more), at[2])) is not None]
        if len(found) > 3:
            return found
    return []


def _in_the_way(site: Site, volumes: list, floor: float) -> tuple[list[Piece], list[Piece]]:
    """(loose objects, buildings) of which something stands in one of the volumes. Paving and kerbs often belong to the model of a building:
    what stays low is cut like the ground."""
    from ..place import house
    movable, houses = [], []
    raised = [carve.Volume([carve.Plane(p.normal, p.distance - (0.25 if p.normal[2] < -0.9 else SPARE)) for p in v], v.name) for v in volumes]
    for p in site.meeting([v.box() for v in raised]):
        inside, top = 0.0, -1e9
        for t, _ in site.surfaces(p):
            for v in raised:
                part = carve.subtract(list(t), v)[1]
                if part:
                    inside, top = inside + carve.area(part), max(top, *(c[2] for c in part))
        if inside < 0.05 and not (p.kind == "yft" and reaches(p, raised)):
            continue
        if loose(p):
            movable.append(p)
        elif house(p.model, "prop", [b - a for a, b in zip(*p.box)]) and inside > 1.0 and top > floor + STEP:
            houses.append(p)
    middle = geo.scale(geo.add(*geo.bounds(c for v in raised for c in v.box())), 0.5)
    if not houses and site.within(middle):  # it stands in a hall and touches no wall of it
        houses = [site.shell.first(middle, UP, 200.0).what]
    return movable, houses


# ---- all of it --------------------------------------------------------------------------------------------------------------------------------

def _told(t: Thing, p: Spot) -> dict:
    size = [round(b - a, 1) for a, b in zip(t.lo, t.hi)]
    out = {"places": {"rooms": "an interior from its description", "resource": f"the interior {t.name}", "model": t.name}[t.kind], "size": size,
           "at": [round(c, 2) for c in p.at], "turn": p.turn}
    if t.door:
        foot = geo.add(p.at, geo.rotate(geo.from_euler(0, 0, p.turn), t.door[0]))
        out["door"] = {"at": [round(c, 2) for c in foot], "looks": round(math.degrees(math.atan2(-_out(t, p)[0], _out(t, p)[1])) % 360, 1)}
    if p.loose:
        out["goes_away"] = [x.model for x in p.loose][:20]
    if p.houses:
        out["buildings_in_the_way"] = [x.model for x in p.houses][:8]
    return out | ({"notes": p.notes} if p.notes else {})


def _out(t: Thing, p: Spot) -> tuple:
    return geo.rotate(geo.from_euler(0, 0, p.turn), t.door[1])


def _refuse(p: Spot, s: Settle, call: str) -> None:
    x, y, z = s.at
    raise ForgeError(f"a building of the game stands there: {', '.join(h.model for h in p.houses[:4])}",
                     "choose: 1. another place. 2. take that building away, also from a distance: --replace. 3. leave it and put the interior behind its wall, "
                     "with a door to the street: map open", next=f"{call} --replace" if not s.replace else f"fivemforge map open {x:g} {y:g} {z:g}")


def look(s: Settle, call: str) -> dict:
    """What `build` would do. Nothing is written."""
    t = thing(s.what, "preview")
    with Work() as work:
        p = spot(t, s, work)
        told = _told(t, p)
    if p.houses and not s.replace:
        _refuse(p, s, call)
    return told


def build(s: Settle, out, *, name: str | None = None, edition: str = "legacy", keep_xml=None, force: bool = False, call: str = "") -> dict:
    root = Path(out).resolve()
    name = clean_name(name or root.name)
    t = thing(s.what, name)
    with Work() as work:
        p = spot(t, s, work)
        if p.houses and not s.replace:
            _refuse(p, s, call)
        if p.houses:  # all of the house, not only its corner
            p.site = Site(s.at, work, _reach(t) + LARGEST, up=120.0)
            p.house = House(p.site, p.volumes, p.at[2])
            refuse_interior(p.site, p.house.blocks())
        made = _write_thing(t, s, p, root, name, edition, keep_xml, force, work.folder / "job.json")
        pack = Out(root, f"{clean_name(root.name)[:40]}_place", edition, keep_xml, force)
        cutter, changed = Cutter(work, pack), {}
        p.site.seen  # noqa: B018  as it was before anything went
        if p.house:
            changed = lot.clear(cutter, pack, p.site, p.house, p.at[2], p.volumes)
        if t.kind == "model":
            loose_ = {id(x) for x in p.loose}
            more = cutter.cut(p.site, [], p.volumes, [], [], only=lambda x: id(x) in loose_)
        else:
            more = cutter.cut(p.site, [], p.volumes)
        for k, rows in more.items():
            changed[k] = rows if k not in changed else [*changed[k], *rows] if isinstance(rows, list) else {**changed[k], **rows}
        if changed:
            cutter.finish()
            files = pack.write()["files"]
        else:
            files = []
        record = pack.record()
        record["place"] = {name: {"what": walkin.short(root, Path(s.what).resolve()) if t.kind != "model" else s.what, "at": list(s.at), "heading": s.heading, "replace": s.replace}}
        save_json(root / RECORD, record, indent=1)
        proof = _proof(t, p, root, name)
    wrong = [f"{what}: {text}" for what, text in proof.items() if text != "ok"]
    return {**_told(t, p), "resource": str(root), "files": sorted({*made, *files}), "changed": changed, "checked": {k: v == "ok" for k, v in proof.items()},
            **({"wrong": wrong} if wrong else {}), "notes": list(dict.fromkeys([*p.notes, *changed.get("notes", [])]))}


def _write_thing(t: Thing, s: Settle, p: Spot, root: Path, name: str, edition: str, keep_xml, force: bool, job: Path) -> list[str]:
    """`job` is a file for the description another part of the forge gets."""
    if t.kind == "rooms":
        given = {"name": name, "at": list(p.at), "heading": p.turn, **ON_FOOT}
        if t.plan.outside:
            old = t.spec["outside"] if isinstance(t.spec.get("outside"), dict) else {}
            given["outside"] = {**old, "base": min(5.0, max(float(old.get("base", 0.3)), round(p.low + 0.3, 2)))}
        return interior.generate(s.what, root, edition=edition, keep_xml=keep_xml, force=force, given=given)["files"]
    save_json(job, {"changes": [{"do": "place", "world": list(p.at), "heading": p.turn}]} if t.kind == "resource" else
              {"name": name, "objects": [{"model": t.name, "at": list(p.at), "heading": p.turn}]})
    if t.kind == "resource":
        kept = load_json(root / RECORD) if (root / RECORD).is_file() else {}
        done = edit.run(s.what, job, root, force=force or "place" in kept)
        if part := kept.get("parts", {}).get(f"{clean_name(root.name)[:40]}_place"):  # the fresh copy knows nothing of what was cut around it
            fresh = load_json(root / RECORD) if (root / RECORD).is_file() else {"parts": {}}
            fresh["parts"][f"{clean_name(root.name)[:40]}_place"] = part
            save_json(root / RECORD, fresh, indent=1)
        return done["files"]
    return builder.build(job, root, edition=edition, keep_xml=keep_xml, force=force)["files"]


def _proof(t: Thing, p: Spot, root: Path, name: str) -> dict:
    """Read back from what was written: is the place empty, for the eye and for the feet, and does the floor meet the street?"""
    if t.kind == "model":
        return {}
    inner, lined = interior_of(root / "stream", name if t.kind == "rooms" else t.name, lot.new_ground(p.house, root) if p.house else ())
    less = [carve.Volume([carve.Plane(q.normal, q.distance - 0.06) for q in v], v.name) for v in p.volumes]
    holes = []
    if t.door:
        foot = geo.add(p.at, geo.rotate(geo.from_euler(0, 0, p.turn), t.door[0]))
        n = _out(t, p)
        holes = [Hole(foot, math.degrees(math.atan2(-n[0], n[1])), t.door[2], t.door[3], back=0.0)]
    proof = verify(p.site, holes, root / "stream", inner, less, lined)
    w = Written(p.site, root / "stream")

    def left(rows) -> dict:
        out: dict = {}
        for corners, what in rows:
            for v in less:
                part = carve.subtract(list(corners), v)[1]
                if part:
                    out[what] = out.get(what, 0.0) + carve.area(part)
        return {k: a for k, a in out.items() if a > 0.05}
    seen = left(w.surfaces())
    hard = left((c, f"{n}.ybn") for n, f in p.site.collision.items() for c in skin(w.own.get(f"{n}.ybn", f)) if p.site.here(c))
    proof["nothing_in_sight"] = "; ".join(f"{k} still stands in the rooms" for k in seen) or proof["nothing_in_sight"]
    proof["nothing_solid"] = "; ".join(f"{k} is still solid in the rooms" for k in hard) or proof["nothing_solid"]
    return proof | (lot.proof(p.site, p.house, root) if p.house else {})


def rebuild(out, *, edition: str = "legacy", keep_xml=None, force: bool = False) -> dict:
    """Places the same thing again, after its description was changed."""
    name, kept = next(iter(load_json(Path(out) / RECORD)["place"].items()))
    source = Path(out).resolve() / kept["what"]
    s = Settle(str(source) if source.exists() else kept["what"], tuple(kept["at"]), kept["heading"], kept["replace"])
    return build(s, out, name=name, edition=edition, keep_xml=keep_xml, force=force, call="")
