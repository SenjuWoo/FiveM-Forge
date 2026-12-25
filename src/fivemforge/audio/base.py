"""Bundled facts about the game's own audio settings (dat151): which sounds a vanilla gun and a vanilla car use.

    settings, category = base.weapon("AUDIO_ITEM_PISTOL")     # the WeaponSettings a player's pistol uses, the mixer category of its shot
    car, engine = base.car("sultan")                          # its CarAudioSettings and VehicleEngineAudioSettings

Records are {field: value} in file order. Numbers are attributes and names are element texts in the XML; names are mostly known as hash_XXXXXXXX only.
"""
from __future__ import annotations

import gzip
import json
import xml.etree.ElementTree as ET
from collections import Counter
from functools import lru_cache
from pathlib import Path

from ..util import KNOWLEDGE, ForgeError, joaat, read_text, write_bytes

FILE = KNOWLEDGE / "data" / "audio_base.json.gz"
KINDS = {"weapon": "WeaponSettings", "car": "CarAudioSettings", "engine": "VehicleEngineAudioSettings"}


def key(name: str | None) -> int:
    """The hash of a name or of its hash_XXXXXXXX form, so both compare equal."""
    return 0 if not name else int(name[5:], 16) if name.lower().startswith("hash_") else joaat(name)


@lru_cache(maxsize=1)
def bundled() -> dict:
    return json.loads(gzip.decompress(FILE.read_bytes()))


def _whole(kind: str, record: dict) -> dict:
    return {f: record.get(f, v) for f, v in bundled()["usual"][kind].items()}


def weapon(item: str) -> tuple[dict, str]:
    row = bundled()["weapons"].get(item.upper())
    if not row:
        raise ForgeError(f"the vanilla audio item {item} is a melee, thrown or unknown one and has no shot sound", "start from a gun: --like pistol", next="fivemforge weapon list")
    return _whole("weapon", bundled()["settings"][row["settings"]]), row["category"]


def car(name: str) -> tuple[dict, dict]:
    row = bundled()["cars"].get(name.lower())
    if not row:
        import difflib
        near = difflib.get_close_matches(name.lower(), bundled()["cars"], 4)
        raise ForgeError(f"no vanilla car {name!r} with its own sound settings", f"did you mean {', '.join(near)}?" if near else "use the model name of a game car, for example sultan")
    return _whole("car", row["car"]), _whole("engine", bundled()["engines"][row["engine"]])


def fields(item: ET.Element) -> dict:
    """{name: number or text} of one dat151 item; lists inside it stay out, an own entry does not need them."""
    out = {}
    for f in item:
        if f.tag != "Name" and not len(f):
            out[f.tag] = f.get("value") if f.get("value") is not None else (f.text or "")
    return out


def xml(kind: str, name: str, record: dict) -> str:
    """One dat151 item. Whether a field is an attribute or a text is a property of the type, bundled with it."""
    texts = set(bundled()["texts"][kind])
    body = "".join(f"<{f}>{v}</{f}>" if f in texts else f'<{f} value="{v}"/>' for f, v in record.items())
    return f'<Item type="{KINDS[kind]}"><Name>{name}</Name>{body}</Item>\n'


def bundle(folder: Path, sounds: Path, audio_items: set[str], cars: dict[str, str], source: str) -> dict:
    """Rebuild the bundled file from a folder of converted *.dat151.rel.xml and the game's sounds.dat54.rel.xml. `cars`: {model: audio name}."""
    found: dict[tuple[str, int], ET.Element] = {}
    for f in sorted(folder.glob("*.xml")):
        for i in ET.fromstring(read_text(f)).iterfind("Items/Item"):
            found[(i.get("type"), key(i.findtext("Name")))] = i
    shots = {key(i.findtext("Name")): i.findtext("Header/Category") for i in ET.fromstring(read_text(sounds)).iterfind("Items/Item")}
    records: dict[str, dict[str, dict]] = {"weapon": {}, "car": {}, "engine": {}}
    weapons, vehicles = {}, {}
    for item in sorted(audio_items):
        entry = found.get(("ItemAudioSettings", key(item)))
        if entry is None:
            continue
        mine = next((w.findtext("Weapon") for w in entry.iterfind("Weapons/Item") if key(w.findtext("Category")) == joaat("player")), None) or entry.findtext("FallBackWeapon")
        settings = found.get(("WeaponSettings", key(mine)))
        if settings is None:
            continue
        category = shots.get(key(settings.findtext("FireSound"))) or shots.get(key(settings.findtext("AutoSound")))
        if category:
            records["weapon"][mine] = fields(settings)
            weapons[item.upper()] = {"settings": mine, "category": category}
    for model, name in sorted(cars.items()):
        c = found.get(("CarAudioSettings", key(name)))
        e = found.get(("VehicleEngineAudioSettings", key(c.findtext("Engine")))) if c is not None else None
        if e is not None:
            records["engine"][c.findtext("Engine")] = fields(e)
            vehicles[model] = {"car": fields(c), "engine": c.findtext("Engine")}
    records["car"] = {m: v["car"] for m, v in vehicles.items()}
    usual, texts = {}, {}
    for kind, rows in records.items():
        names = list(max(rows.values(), key=len))
        usual[kind] = {f: Counter(r[f] for r in rows.values() if f in r).most_common(1)[0][0] for f in names}
        sample = next(i for (t, _), i in found.items() if t == KINDS[kind])
        texts[kind] = [f.tag for f in sample if f.tag in usual[kind] and f.get("value") is None]

    def spare(kind, r):
        return {f: v for f, v in r.items() if usual[kind].get(f) != v}
    out = {"source": source, "usual": usual, "texts": texts, "weapons": weapons, "settings": {n: spare("weapon", r) for n, r in records["weapon"].items()},
           "engines": {n: spare("engine", r) for n, r in records["engine"].items()}, "cars": {m: {"car": spare("car", v["car"]), "engine": v["engine"]} for m, v in vehicles.items()}}
    write_bytes(FILE, gzip.compress(json.dumps(out, separators=(",", ":")).encode(), 9, mtime=0))
    bundled.cache_clear()
    return {"weapons": len(weapons), "cars": len(vehicles), "bytes": FILE.stat().st_size}
