"""map open --instance: the classic kind of interior. The building stays as it is; a key press at its door takes players to a room that
stands under the map, or high over it near the sea, and back.

    build(Wish(at=(100.0, -200.0, 30.0)), "resources/abc_room", private=True)

`private` gives everybody the room alone: the server puts a player into a routing bucket of his own while he is inside.
"""
from __future__ import annotations

import contextlib
from dataclasses import asdict
from pathlib import Path

from .. import place, vanilla
from ..util import ForgeError, load_json, save_json
from . import interior
from .package import RECORD, clean_name, read_spec
from .site import Site, Work
from .walkin import Wish, short

COVER = 4.0      # metres of earth over the room
SEA = 2.0        # below this height water may stand in the room
SKY = 1200.0


def spot(x: float, y: float, ground: float, side: float, tall: float) -> tuple[float, str]:
    """(height of the floor, why there) of a free space below a place, or over the city where there is none."""
    _, taken = place.solid(x, y, side)
    for low, high in place.gaps(taken, ground + 0.01, tall + 2 * COVER):
        floor = round(min(high, ground) - COVER - tall, 1)
        if floor > max(low + 1.0, SEA):
            return floor, "under the ground, nothing else is there"
    return SKY, "high over the city: below this place is no free space above the level of the sea"


def _default(wish, name: str) -> dict:
    wide, deep, tall = wish.room
    return {"name": name, "height": tall, "materials": {"wall": "plaster #cfc8ba", "floor": "wood_floor", "door": "wood"},
            "rooms": {"main": {"at": [0, 0], "size": [wide, deep], "objects": []}},
            "openings": [{"type": "door", "from": "main", "to": "outside", "side": "south", "locked": True}], "inside": [round(wide / 2, 2), 1.4]}


def build(wish, out, *, name: str | None = None, private: bool = False, edition: str = "legacy", keep_xml=None, force: bool = False) -> dict:
    wish.check()
    if not vanilla.ready():
        raise ForgeError("this needs the index of your game", "about a minute, once; the game is only read", next="fivemforge vanilla index")
    root = Path(out).resolve()
    name = clean_name(name or root.name)
    source = Path(wish.interior).resolve() if wish.interior else root / ("interior.json" if name == clean_name(root.name) else f"{name}.json")
    fresh = not source.is_file()
    spec, base = (_default(wish, name), root) if fresh else read_spec(source)
    made = interior.parse({**spec, "outside": False}, base, name)
    lo, hi = _size(made)
    side = max(hi[0] - lo[0], hi[1] - lo[1]) + 2
    x, y, z = wish.at
    heading, wall = wish.heading, None
    with Work() as work:
        site = Site(wish.at, work)
        ground = site.ground(x, y, z)
        with contextlib.suppress(ForgeError):  # a gate or a hatch has no wall, and needs none
            wall = site.wall(wish.at, 1.0, 2.0, wish.heading)
    if ground is None:
        raise ForgeError(f"no ground to stand on at {x:g} {y:g} {z:g}", "stand at the door in the game and copy your coordinates",
                         next=f"fivemforge vanilla at {x:g} {y:g}")
    if heading is None:
        heading = wall.frame.heading if wall else 0.0
    floor, why = spot(x, y, ground, side, hi[2] - lo[2])
    middle = [(a + b) / 2 for a, b in zip(lo, hi)]
    if fresh:
        save_json(source, spec, indent=1)
    entrance = [round(x, 3), round(y, 3), round(ground, 3), round(heading, 1)]
    done = interior.generate(source, root, edition=edition, keep_xml=keep_xml, force=force, given={
        "name": name, "at": [round(x - middle[0], 2), round(y - middle[1], 2), round(floor - lo[2], 2)], "heading": 0, "outside": False, "entrance": entrance,
        **({"private": True} if private else {})})
    path = root / RECORD
    record = load_json(path)
    record["instance"] = {**record.get("instance", {}), name: {**asdict(wish), "interior": short(root, source), "private": private}}
    save_json(path, record, indent=1)
    notes = done.pop("notes", [])
    windows = [o for o in made.openings if o.b is None and o.kind in ("window", "arch")]
    if windows:
        notes.append(f"{len(windows)} windows or open doorways lead outside, and there is nothing to see out there: take them out of {source.name}")
    if spec.get("entrance") and list(spec["entrance"])[:3] != entrance[:3]:
        notes.append(f"`entrance` of {source.name} does not count here: players go in at the place of this call")
    return {"kind": "a room elsewhere, by key press", "alone": private, **done, "entrance": entrance, "room_at": [round(x, 1), round(y, 1), floor], "there_because": why,
            "interior": str(source), "notes": [n for n in notes if "Enhanced" not in n]}


def rebuild(out, *, name: str | None = None, edition: str = "legacy", keep_xml=None, force: bool = False) -> dict:
    """Makes a room again, after its description was changed."""
    kept = load_json(Path(out) / RECORD)["instance"]
    if name and name not in kept:
        raise ForgeError(f"no room {name!r} in {out}", "there are: " + ", ".join(kept))
    w = dict(kept[name or next(iter(kept))])
    private = w.pop("private")
    wish = Wish(**{**w, "at": tuple(w["at"]), "room": tuple(w["room"]), "interior": str(Path(out).resolve() / w["interior"])})
    return build(wish, out, name=name or next(iter(kept)), private=private, edition=edition, keep_xml=keep_xml, force=force)


def _size(made: interior.Plan) -> tuple[list, list]:
    points = [(*p, z) for r in made.rooms for p in r.outline for z in (r.z, r.z + r.height)]
    return [min(p[i] for p in points) for i in range(3)], [max(p[i] for p in points) for i in range(3)]

