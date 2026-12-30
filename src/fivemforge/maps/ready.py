"""map mlo --kind: from the name of a room or building to its description, and the list of what there is.

    describe("police_station", style="modern")   # maps/rooms/houses.json: several rooms with doors and stairs
    describe("bar")                              # maps/rooms/kinds.json: one room with a door to the street
"""
from __future__ import annotations

import copy

from ..util import ForgeError
from .furnish import pick, table

HOUSE, ROOM = "building", "room"


def _key(value) -> str:
    return str(value).strip().lower().replace(" ", "_").replace("-", "_")


def find(value) -> tuple[str, str]:
    """(HOUSE or ROOM, its name). A building wins when a word means both."""
    word = _key(value)
    if word.endswith("_room") and word[:-5] in table("kinds"):
        return ROOM, word[:-5]   # bank_room: only the room of a building that has the same name
    for what, name in ((HOUSE, "houses"), (ROOM, "kinds")):
        if word in table(name):
            return what, word
    for what, name in ((HOUSE, "houses"), (ROOM, "kinds")):
        hits = [k for k, r in table(name).items() if word in r.get("words", "").split()]
        if len(hits) == 1:
            return what, hits[0]
        if hits:
            raise ForgeError(f"{value!r} can be " + " or ".join(hits), "take one of them", next=f"fivemforge map kinds {hits[0]}")
    raise ForgeError(f"no room or building {value!r}", "buildings: " + ", ".join(table("houses")) + "; rooms: " + ", ".join(table("kinds")),
                     next="fivemforge map kinds")


def describe(value, style: str | None = None, name: str | None = None, at=None, heading: float | None = None, wear: float | None = None) -> dict:
    what, key = find(value)
    if style:
        pick("styles", "style", style)
    spec = {"name": name or f"my_{key}", "at": list(at or (1740.0, 3270.0, 41.1)), "heading": heading or 0}
    if what == HOUSE:
        house = copy.deepcopy(table("houses")[key])
        spec |= {k: v for k, v in house.items() if k not in ("title", "words")}
    else:
        spec |= _one_room(key, table("kinds")[key])
    if style:
        spec["style"] = _key(style)
        for r in spec["rooms"].values():
            r.pop("style", None)
    if wear is not None:
        spec["wear"] = wear
    return spec


def _one_room(key: str, kind: dict) -> dict:
    w, d = kind["size"]
    room = {"kind": key, "at": [0, 0], "size": [w, d], **({"height": kind["height"]} if "height" in kind else {})}
    way = {"type": kind.get("door", "double_door" if w >= 6 and not kind.get("dark") else "door"), "from": key, "to": "outside", "side": "south"}
    openings = [way]
    if way["type"].endswith("garage_door"):
        openings += [{"type": "door", "from": key, "to": "outside", "side": "east", "at": 1.2},
                     {"type": "window", "from": key, "to": "outside", "side": "west", "count": 2, "sill": 1.6, "height": 0.9}]
    elif not kind.get("dark"):
        if w >= 8:
            glass = {"width": 2.0, "sill": 0.6, "height": 1.7} if kind.get("shop") else {}
            openings += [{"type": "window", "from": key, "to": "outside", "side": "south", "at": round(w * part, 2), **glass} for part in (0.2, 0.8)]
        else:
            openings.append({"type": "window", "from": key, "to": "outside", "side": "west", "count": 1 if d < 5 else 2})
    return {"rooms": {key: room}, "openings": openings}


def listing(value=None) -> dict:
    """What there is, or one of them in full."""
    if value is None:
        return {"buildings": {k: r["title"] for k, r in table("houses").items()}, "rooms": {k + "_room" * (k in table("houses")): r["title"] for k, r in table("kinds").items()},
                "styles": {k: r["title"] for k, r in table("styles").items()},
                "more": "words in German and Spanish work too; one of them in full: fivemforge map kinds <name>",
                "next": "fivemforge map mlo --kind bar --style retro --name abc_bar --out resources/abc_bar"}
    what, key = find(value)
    word = key + "_room" * (what == ROOM and key in table("houses"))
    if what == HOUSE:
        r = table("houses")[key]
        rooms = {k: f"{v['kind']} {v['size'][0]:g} x {v['size'][1]:g} m" + (f", level {v['level']}" if v.get("level") else "") for k, v in r["rooms"].items()}
        shown = {"building": key, "title": r["title"], "style": r.get("style"), "rooms": rooms}
    else:
        r = table("kinds")[key]
        shown = {"room": key, "title": r["title"], "size": r["size"], "furniture": r.get("place", []), "groups": "the lines name models of the game or groups of the forge"}
    return {**shown, "styles": list(table("styles")), "next": f"fivemforge map mlo --kind {word} --name abc_{key} --out resources/abc_{key}"}
