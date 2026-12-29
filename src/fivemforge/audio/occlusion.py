"""The occlusion file of an interior: which way sound takes from room to room, through which doors and windows.

    number(archetype, position)        1690616543: the name of the file and the start of every key in it
    build(mlo, position)               {"number", "xml", "portals", "paths"} from an MLO archetype as maps/meta.py reads it

The file is <number>.ymt.pso.xml, as binary <number>.ymt, and belongs in stream/. The number holds the place of the interior to the centimetre:
one that is moved, turned into another archetype name or given other rooms or portals needs a new file, or the game does without.
How keys and paths hang together was read from the game's own files and from gtav-audio-occlusion (MIT, see THIRD-PARTY.md).
"""
from __future__ import annotations

import struct

from ..util import joaat
from .base import key

MIRROR = 1 << 2        # a portal that only shows a mirror: sound does not pass, and the game does not count it
DIRECT, LONGEST = 3, 5  # paths of up to three portals are listed by length, longer ones only where nothing shorter exists
SHUT = 0.7             # what a closed door takes away in the game's own files, 0 to 1; glass alone has 0 there


def _float(v: float) -> float:
    return struct.unpack("<f", struct.pack("<f", v))[0]


def number(archetype: str, position) -> int:
    """The game's number of an interior. Cut off, not rounded, in the game's 32 bit floats."""
    out = key(archetype)
    for v in position:
        out ^= int(_float(_float(v) * 100)) & 0xFFFFFFFF
    return out


def signed(v: int) -> int:
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >> 31 else v


def room_key(interior: int, room: str) -> int:
    """The number of a room; the world outside is one for all interiors."""
    return joaat("outside") if room.lower() == "limbo" else interior ^ key(room)


def links(portals: list[dict], rooms: int) -> list[dict]:
    """Each portal seen from both of its rooms: [{"room", "to", "index" (counted within the room), "portal"}], in the order of the file."""
    out = []
    for room in range(rooms):
        index = 0
        for n, p in enumerate(portals):
            ends = (p["roomFrom"], p["roomTo"])
            if p["flags"] & MIRROR or room not in ends:
                continue
            out.append({"room": room, "to": ends[1] if ends[0] == room else ends[0], "index": index, "portal": n})
            index += 1
    return out


def paths(ways: list[dict], rooms: int) -> dict[tuple[int, int, int], list[tuple]]:
    """{(from, to, length): [((next, to, length - 1) or None, number of the link)]}: the first step of every way of at most that length."""
    out: dict[tuple[int, int, int], list[tuple]] = {}
    leave: dict[int, list[tuple[int, int]]] = {r: [] for r in range(rooms)}
    for i, w in enumerate(ways):
        leave[w["room"]].append((i, w["to"]))
    for length in range(1, LONGEST + 1):
        for a in range(rooms):
            for b in range(rooms):
                if a == b or length > DIRECT and (a, b, DIRECT) in out:
                    continue
                steps = []
                for i, step in leave[a]:
                    if step == b:
                        if length <= DIRECT:
                            steps.append((None, i))
                    elif (step, b, length - 1) in out and (0 in (a, b) or step != 0):  # from room to room nobody goes round through the street
                        steps.append(((step, b, length - 1), i))
                if steps:
                    out[(a, b, length)] = steps
    return out


def build(mlo: dict, position) -> dict:
    """`mlo`: a CMloArchetypeDef as maps/meta.py reads it. Doors and glass are known by the words in their model names."""
    rooms = [r["name"] for r in mlo["rooms"]]
    own = number(mlo["name"], position)
    ways = links(mlo["portals"], len(rooms))
    keys = [joaat("outside") if n == 0 else room_key(own, r) for n, r in enumerate(rooms)]
    found = paths(ways, len(rooms))

    def name(path) -> int:
        a, b, length = path
        return signed(signed(keys[a] - keys[b]) + length)
    body, doors = [], 0
    for w in ways:
        things = []
        for e in mlo["portals"][w["portal"]]["attachedObjects"]:
            model = mlo["entities"][e]["archetypeName"] if e < len(mlo["entities"]) else ""
            door, glass = ("door" in model.lower() or "gate" in model.lower()), ("glass" in model.lower() or "window" in model.lower())
            if not door and not glass:
                continue
            doors += door
            things.append(f'<Item><LinkType value="1"/><MaxOcclusion value="{SHUT if door else 0}"/><EntityModelHashkey value="{signed(key(model))}"/>'
                          f'<IsDoor value="{str(door).lower()}"/><IsGlass value="{str(glass).lower()}"/></Item>')
        body.append(f'<Item><InteriorProxyHash value="{signed(own)}"/><PortalIdx value="{w["index"]}"/><RoomIdx value="{w["room"]}"/><DestInteriorHash value="{signed(own)}"/>'
                    f'<DestRoomIdx value="{w["to"]}"/><PortalEntityList itemType="naOcclusionPortalEntityMetadata">{"".join(things)}</PortalEntityList></Item>')
    nodes = []
    for path, steps in found.items():
        children = "".join(f'<Item><PathNodeKey value="{name(s) if s else 0}"/><PortalInfoIdx value="{i}"/></Item>' for s, i in steps)
        nodes.append(f'<Item><Key value="{name(path)}"/><PathNodeChildList itemType="naOcclusionPathNodeChildMetadata">{children}</PathNodeChildList></Item>')
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<naOcclusionInteriorMetadata>\n<PortalInfoList itemType="naOcclusionPortalInfoMetadata">\n' + "\n".join(body)
           + '\n</PortalInfoList>\n<PathNodeList itemType="naOcclusionPathNodeMetadata">\n' + "\n".join(nodes) + "\n</PathNodeList>\n</naOcclusionInteriorMetadata>\n")
    return {"number": own, "xml": xml, "portals": len(ways), "paths": len(found), "doors": doors}
