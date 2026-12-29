"""An interior that sounds like one: echo for each room, and which way sound takes through its doors.

    room(folder, like="shop", each={"bar": "hall"})      writes data/<resource>_rooms.dat151.rel and stream/<number>.ymt

The game finds the settings by the name of the interior and each room by its name in the .ytyp. The occlusion file is found by a number made
from the name and the exact place (occlusion.py), so an interior that is moved needs this again; `check` says when it is so.
"""
from __future__ import annotations

import re
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .. import rage
from ..maps import check as maps
from ..resources import Resource
from ..util import ForgeError, joaat, read_text, save_json, shell_word, write_bytes, write_text
from . import bank, occlusion, rel
from .base import key
from .packs import declare, note

# Echo of a small, a medium and a large room (0 to 1), and the sound of a shot in it: what most of the game's own rooms of that kind have.
KINDS = {
    "dry": ((0.1, 0.0, 0.0), "hash_C3967E5B", "carpet, curtains, a studio, a bedroom"),
    "room": ((0.3, 0.0, 0.0), "hash_C3967E5B", "a living room, a back room, a small office"),
    "shop": ((0.5, 0.0, 0.0), "hash_43BD9A63", "a shop, a kitchen, a bathroom: small and hard"),
    "office": ((0.2, 0.35, 0.0), "hash_F39F0E9F", "a lobby, a bar, a large office, a corridor"),
    "garage": ((0.0, 0.4, 0.1), "hash_2EACAD78", "a garage, a workshop, a stairwell"),
    "hall": ((0.05, 0.3, 0.2), "hash_A0B9C68F", "a warehouse, a church, a club, a hangar"),
}
WORDS = {"dry": "bed bedroom schlafzimmer dormitorio studio cinema kino", "shop": "bath bathroom toilet wc bad bano kitchen kueche cocina shower shop store laden tienda",
         "office": "lobby bar corridor hallway flur pasillo reception empfang", "garage": "garage workshop werkstatt taller stairs treppe",
         "hall": "hall warehouse lager club church kirche hangar arena gym"}
WALLA = "hash_D4855127"  # the voices of a crowd in a room: this set stands in 2,048 of 2,075 rooms of the game
MARK = "rooms"


def size(room: dict) -> tuple[float, float]:
    """Floor in square metres and height."""
    a, b = room["bbMin"], room["bbMax"]
    return abs((b[0] - a[0]) * (b[1] - a[1])), abs(b[2] - a[2])


def guess(room: dict) -> str:
    """The kind a room is by a word in its name, else by its size."""
    words = set(re.findall(r"[a-z]+", room["name"].lower()))
    for kind, known in WORDS.items():
        if words & set(known.split()):
            return kind
    floor, high = size(room)
    return "hall" if floor > 250 or high > 7 else "garage" if floor > 120 else "office" if floor > 60 else "shop" if floor > 28 else "room"


def interiors(folder: Path) -> list[dict]:
    """[{"mlo", "places": [(x, y, z), ...]}] of a resource, from its own files."""
    files = maps.load(maps.files(folder), folder)
    out = []
    for _, types in files.types.values():
        for a in types["archetypes"]:
            if a["_type"] == "CMloArchetypeDef":
                places = [tuple(e["position"]) for _, m in files.maps.values() for e in m["entities"]
                          if e["_type"] == "CMloInstanceDef" and key(e["archetypeName"]) == key(a["name"])]
                out.append({"mlo": a, "places": list(dict.fromkeys(places))})
    return out


def room(folder: Path, like: str | None = None, each: dict[str, str] | None = None) -> dict:
    folder, res = Path(folder), Resource(Path(folder))
    own, stem = note(folder), bank.ident(folder.name)
    before = own.get(MARK, {})
    like, each = like or before.get("like"), {k.lower(): v for k, v in (each or {}).items()}
    for kind in filter(None, [like, *each.values()]):
        if kind not in KINDS:
            raise ForgeError(f"no kind of room {kind!r}", "; ".join(f"{k}: {v[2]}" for k, v in KINDS.items()))
    found = interiors(folder)
    if not found:
        locked = any(f.endswith(".ytyp") and maps.escrowed(folder / f) for f in res.files)
        raise ForgeError(f"{folder.name} has no interior the forge can read", "its .ytyp is encrypted: only its maker can do this" if locked
                         else "it needs a .ytyp with rooms and a .ymap with the place", next=f"fivemforge map info {shell_word(folder)}")
    names = {r["name"].lower() for i in found for r in i["mlo"]["rooms"]}
    each = {n if n in names else next((r for r in sorted(names) if r.endswith(f"_{n}")), n): k for n, k in each.items()}  # hall is enough for loft_hall
    odd = [n for n in each if n not in names]
    if odd:
        raise ForgeError(f"no room called {', '.join(odd)}", f"rooms are {', '.join(sorted(names - {'limbo'})[:30])}")
    each = {**{n: k for n, k in before.get("each", {}).items() if n in names}, **each}  # what was said the last time, for rooms that are still there
    items, said, wanted, ways = [], [], {}, {}
    for i in found:
        mlo = i["mlo"]
        inside = mlo["rooms"][1:]  # the first one is the world outside
        rows = {r["name"]: each.get(r["name"].lower()) or like or guess(r) for r in inside}
        named = {n: f"{mlo['name'].lower()}_{k + 1}" for k, n in enumerate(rows)}
        wanted[mlo["name"]] = named
        items.append(f'<Item type="InteriorSettings"><Name>{mlo["name"]}</Name><Flags value="0xAAAAA044"/><InteriorWallaSoundSet>{WALLA}</InteriorWallaSoundSet><InteriorReflections/>'
                     f'<Rooms>{"".join(f"<Item>{v}</Item>" for v in named.values())}</Rooms></Item>\n')
        items += [_room(named[n], n, kind) for n, kind in rows.items()]
        for r in inside:
            floor, high = size(r)
            said.append({"room": r["name"], "sounds_like": rows[r["name"]], "floor_m2": round(floor), "height_m": round(high, 1)})
        for place in i["places"]:
            made = occlusion.build(mlo, place)
            ways[made["number"]] = {**made, "at": [round(v, 3) for v in place]}
    old = set(before.get("occlusion", []))
    theirs = [f for f in _numbered(res) if int(Path(f).stem) in ways and f not in old]  # made by somebody with more care than a path search
    kept = {int(Path(f).stem) for f in theirs}
    files = {f"stream/{n}.ymt": _binary(made) for n, made in ways.items() if n not in kept}
    out = folder / "data" / f"{stem}_rooms.dat151.rel"
    bank.write_rel("Dat151", "".join(items), [], out)
    _same(out, wanted)
    for f, raw in files.items():
        write_bytes(folder / f, raw)
    for f in old - set(files):  # the interior was moved: the file of its old place is of no use
        (folder / f).unlink(missing_ok=True)
    declare(folder, [f"data/{out.name}"], [("AUDIO_GAMEDATA", f"data/{stem}_rooms.dat")])
    own[MARK] = {"like": like, "each": each, "occlusion": list(files)}
    save_json(folder / ".fivemforge.json", own, indent=2)
    return {"interiors": [i["mlo"]["name"] for i in found], "rooms": said, "files": [f"data/{out.name}", *files],
            "ways": [{"file": f"stream/{n}.ymt", "at": m["at"], "doorways": m["portals"] // 2, "doors": m["doors"]} for n, m in ways.items()],
            "kept": theirs, "no_place": [i["mlo"]["name"] for i in found if not i["places"]]}


def _numbered(res: Resource) -> list[str]:
    return [f for f in res.files if f.endswith(".ymt") and Path(f).stem.isdigit() and "stream" in Path(f).parts]


def _room(name: str, room_name: str, kind: str) -> str:
    (small, medium, large), shot, _ = KINDS[kind]
    return (f'<Item type="InteriorRoom"><Name>{name}</Name><Flags value="0xAAAAAAAA"/><RoomName>hash_{key(room_name):08X}</RoomName><AmbientZone/><InteriorType value="0"/>'
            f'<ReverbSmall value="{small}"/><ReverbMedium value="{medium}"/><ReverbLarge value="{large}"/><RoomToneSound>null_sound</RoomToneSound><RainType value="0"/>'
            '<ExteriorAudibility value="0"/><RoomOcclusionDamping value="0"/><NonMarkedPortalOcclusion value="0.7"/><DistanceFromPortalForOcclusion value="0"/>'
            f'<DistanceFromPortalFadeDistance value="50"/><WeaponMetrics>{shot}</WeaponMetrics><InteriorWallaSoundSet>{WALLA}</InteriorWallaSoundSet></Item>\n')


def _same(out: Path, wanted: dict) -> None:
    """Every interior is there with its rooms, and every room under the hash of its name."""
    have = {n: (k, body) for n, k, body in rel.items(out)}
    for mlo, named in wanted.items():
        kind, body = have.get(key(mlo), (0, b""))
        rooms = {n: have.get(joaat(v), (0, b"")) for n, v in named.items()}
        if kind != rel.INTERIOR or rel.hashes(body, 12) != [joaat(v) for v in named.values()] or any(k != rel.ROOM or rel.room_name(b) != key(n) for n, (k, b) in rooms.items()):
            raise ForgeError(f"{out.name}: the rooms of {mlo} do not read back as they were written", "report it: a forge bug", code=3)


def _binary(made: dict) -> bytes:
    """The occlusion file as the game reads it, compared with what was asked for."""
    with tempfile.TemporaryDirectory(prefix="forge-audio-") as td:
        x = Path(td) / f"{made['number']}.ymt.pso.xml"
        write_text(x, made["xml"])
        path = Path(td) / f"{made['number']}.ymt"
        bank.convert(x, path)
        rage.to_xml(path, Path(td) / "back.xml")
        raw = path.read_bytes()
        back, sent = _numbers(read_text(Path(td) / "back.xml")), _numbers(made["xml"])
    if back != sent:
        raise ForgeError(f"{path.name} does not read back as it was written", "report it: a forge bug", code=3)
    return raw


def _numbers(xml: str) -> list[tuple[str, float]]:
    """All values in their order. Hashes come back signed or unsigned."""
    out = []
    for e in ET.fromstring(xml).iter():
        v = e.get("value")
        if v is not None:
            out.append((e.tag, int(v) & 0xFFFFFFFF if re.fullmatch(r"-?\d+", v) else v if v.isalpha() else round(float(v), 3)))
    return out


# ---- for the checks -----------------------------------------------------------------------------------------------------------

def findings(res: Resource) -> list[tuple]:
    """Occlusion files whose number fits no interior here, and settings for rooms the interior does not have."""
    from .check import declared
    numbered, settings = _numbered(res), {}
    for f in [f for r in declared(res) if r["type"] == "AUDIO_GAMEDATA" for f in r["files"]]:
        rows = {n: (k, body) for n, k, body in rel.items(res.path / f) if k in (rel.INTERIOR, rel.ROOM)}
        if rows:
            settings[f] = rows
    if not (numbered or settings) or not any(f.endswith(".ytyp") for f in res.files):
        return []
    found, out = interiors(res.path), []
    fits = {occlusion.number(i["mlo"]["name"], p) for i in found for p in i["places"]}
    for f in numbered if found and all(i["places"] for i in found) else []:  # one that is placed by another resource cannot be judged here
        if int(Path(f).stem) not in fits:
            out.append(("AUDIO-OCCLUSION", f, 1, f"no interior here has the number {Path(f).stem}: it was moved or renamed, so the game does not use this file",
                        f"the right number is {', '.join(map(str, sorted(fits)[:3]))}; write it again: fivemforge audio room {shell_word(res.path)}"))
    for f, rows in settings.items():
        for i in found:
            mlo = i["mlo"]
            kind, body = rows.get(key(mlo["name"]), (0, b""))
            if kind != rel.INTERIOR:
                continue
            have = {rel.room_name(rows[h][1]) for h in rel.hashes(body, 12) if h in rows}
            lost = have - {key(r["name"]) for r in mlo["rooms"]}
            bare = [r["name"] for r in mlo["rooms"][1:] if key(r["name"]) not in have]
            if lost or bare:
                said = [f"{len(lost)} of its rooms do not exist in the interior"] if lost else []
                said += [f"nothing for {', '.join(bare[:4])}"] if bare else []
                out.append(("AUDIO-ROOM", f, 1, f"the sound settings of {mlo['name']} do not fit: {'; '.join(said)}", f"fivemforge audio room {shell_word(res.path)}"))
    return out
