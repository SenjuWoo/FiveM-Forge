"""Resolve freemode pieces by collection and local index. A prop with localIndex -1 clears that anchor.

Omitting tattoos leaves decorations alone; an empty list explicitly clears them.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .. import place, vanilla
from ..util import ForgeError
from . import body, names, numbers, pack

# In native order, including the spellings used in illenium-appearance saves.
FEATURES = (
    "noseWidth", "nosePeakHigh", "nosePeakSize", "noseBoneHigh", "nosePeakLowering", "noseBoneTwist",
    "eyeBrownHigh", "eyeBrownForward", "cheeksBoneHigh", "cheeksBoneWidth", "cheeksWidth", "eyesOpening",
    "lipsThickness", "jawBoneWidth", "jawBoneBackSize", "chinBoneLowering", "chinBoneLenght", "chinBoneSize", "chinHole", "neckThickness",
)
FIELDS = {"gender", "packs", "head", "hair", "skin", "headBlend", "faceFeatures", "tattoos", "components", "props"}
GUIDE = "fivemforge guide ped-appearance"


@dataclass(frozen=True)
class Part:
    slot: str
    model: Path
    texture: Path | None


def _bad(reason: str, fix: str = "check the appearance JSON and its collection-local numbers") -> ForgeError:
    return ForgeError(reason, fix, next=GUIDE)


def _object(value, fields, where: str) -> dict:
    if not isinstance(value, dict):
        raise _bad(f"{where} must be an object")
    for key in value:
        if key not in fields:
            raise _bad(f"unknown {where} field {key!r}", "allowed fields: " + ", ".join(sorted(fields)))
    return value


def _array(data: dict, field: str) -> list:
    value = data.get(field, [])
    if not isinstance(value, list):
        raise _bad(f"{field} must be a list")
    return value


def _index(value, high: int, where: str) -> int:
    if type(value) is not int or not 0 <= value <= high:
        raise _bad(f"{where} must be an integer from 0 to {high}")
    return value


def _amount(value, low: int, where: str) -> float:
    if type(value) not in (float, int) or not low <= value <= 1:
        raise _bad(f"{where} must be a number from {low} to 1")
    return float(value)


def _name(value, where: str) -> str:
    if not isinstance(value, str) or not re.fullmatch("[a-zA-Z0-9_-]+", value):
        raise _bad(f"{where} needs a name made of letters, numbers, underscores or hyphens")
    return value


def _piece(raw, where: str, fixed: str = "", prop: bool = False) -> tuple[str, dict]:
    slots, key = (names.PROPS, "prop_id") if prop else (names.COMPONENTS, "component_id")
    fields = {"slot", key, "collection", "localIndex", "texture"}
    if fixed == "hair":
        fields.update(("color", "highlight"))
    raw = _object(raw, fields, where)
    slot = fixed
    if "slot" in raw:
        word = raw["slot"]
        word = word.strip().lower() if isinstance(word, str) else word
        named = names.WORD.get(word, word) if isinstance(word, str) else None
        if named not in slots or (slot and slot != named):
            raise _bad(f"wrong slot {word!r} for {where}", "choose one of " + ", ".join(slots))
        slot = named
    if key in raw:
        numbered = slots[_index(raw[key], len(slots) - 1, f"{where}.{key}")]
        if slot and numbered != slot:
            raise _bad(f"{where}.{key} selects {numbered}, conflicting with {slot}")
        slot = numbered
    if not slot:
        raise _bad(f"{where} needs a slot or {key}")
    collection = raw.get("collection", "")
    if collection != "":
        collection = _name(collection, f"{where}.collection").lower()
    local = raw.get("localIndex")
    texture = _index(raw.get("texture", 0), pack.TEXTURES - 1, f"{where}.texture")
    if prop and type(local) is int and local == -1:
        if collection or texture:
            raise _bad(f"{where} clears a prop; omit collection and texture")
    else:
        local = _index(local, pack.LIMIT - 1, f"{where}.localIndex")
    return slot, {
        key: names.slot_id(slot), "collection": collection, "drawable": 0, "collectionDrawable": 0,
        "localIndex": local, "texture": texture,
    }


def _blend(data: dict, base: int, last: int) -> dict:
    skin = _index(data.get("skin", base), last, "skin")
    result = {
        "shapeFirst": base, "shapeSecond": 0, "shapeThird": 0,
        "skinFirst": skin, "skinSecond": 0, "skinThird": 0,
        "shapeMix": 0.0, "skinMix": 0.0, "thirdMix": 0.0,
    }
    for key, value in _object(data.get("headBlend", {}), result, "headBlend").items():
        field = f"headBlend.{key}"
        result[key] = _amount(value, 0, field) if key.endswith("Mix") else _index(value, last, field)
    if "skin" in data and result["skinFirst"] != skin:
        raise _bad("skin and headBlend.skinFirst disagree", "give one skin index")
    return result


def _unique(pairs: list) -> dict:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise _bad(f"duplicate JSON key {key!r}")
        obj[key] = value
    return obj


def _read(spec: Path) -> tuple[dict, dict, list, dict, set]:
    try:
        data = json.loads(spec.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique)
    except (OSError, ValueError, RecursionError) as e:
        raise _bad(f"cannot read appearance JSON {spec}: {e}") from e
    _object(data, FIELDS, "appearance")
    if data.get("gender") not in ("male", "female"):
        raise _bad("gender must be male or female")
    sex = data["gender"][0]
    ped = names.PEDS[sex]
    game = dict(numbers.loaded(ped))
    paths = []
    for path in _array(data, "packs"):
        if not isinstance(path, str) or not path.strip() or "\x00" in path:
            raise _bad("packs must contain paths to clothing resources")
        paths.append(spec.parent / path)
    chosen = {}
    for field in ("head", "hair"):
        if field in data:
            chosen[field] = _piece(data[field], field, field)[1]
    for group in ("components", "props"):
        for i, raw in enumerate(_array(data, group)):
            slot, item = _piece(raw, f"{group}[{i}]", prop=group == "props")
            if slot in chosen:
                raise _bad(f"duplicate selection for {slot}", "choose each slot only once, including head and hair")
            chosen[slot] = item
    explicit = set(chosen)
    head = chosen.get("head", {})
    base = body.BARE[sex]["head"] if head.get("collection") else head.get("localIndex", body.BARE[sex]["head"])
    blend = _blend(data, base, len(game[""]["head"]) - 1)
    # Female feet 0 have high heels and need the game's height adjustment. Use flat shoes for a static pose.
    defaults = {"head": blend["shapeFirst"], "hair": 1, "uppr": 0, "lowr": 0, "feet": 1 if sex == "f" else 0, "jbib": 0}
    for slot, local in defaults.items():
        if slot not in chosen:
            chosen[slot] = _piece({"localIndex": local}, slot, slot)[1]
    for slot, item in chosen.items():
        col, local = item["collection"], item["localIndex"]
        if local == -1:
            continue
        if col in game:
            rows = game[col].get(slot, [])
            if local >= len(rows):
                raise _bad(f"{ped} {col or 'base game'} has {len(rows)} {slot} drawables; localIndex {local} is out of range")
            _texture(item, slot, int(rows[local].rstrip("r")))
        elif any(col == name for rows in numbers.base()["collections"].values() for name, _ in rows):
            raise _bad(f"{col} is not a collection for {ped}")
    hair = {k: v for k, v in chosen["hair"].items() if k not in ("component_id", "drawable")}
    hair["style"] = 0
    for key in ("color", "highlight"):
        hair[key] = _index(data.get("hair", {}).get(key, 0), 63, f"hair.{key}")
    features = _object(data.get("faceFeatures", {}), FEATURES, "faceFeatures")
    tattoos = []
    for i, raw in enumerate(_array(data, "tattoos")):
        where = f"tattoos[{i}]"
        fields = ("collection", "overlay")
        _object(raw, fields, where)
        tattoos.append({key: _name(raw.get(key), f"{where}.{key}") for key in fields})
    look = {
        "model": ped, "headBlend": blend, "hair": hair,
        **({"tattoos": tattoos} if "tattoos" in data else {}),
        "faceFeatures": {k: _amount(v, -1, f"faceFeatures.{k}") for k, v in features.items()},
        "components": [chosen[s] for s in names.COMPONENTS if s in chosen],
        "props": [chosen[s] for s in names.PROPS if s in chosen],
    }
    return look, chosen, paths, game, explicit


def _texture(item: dict, slot: str, count: int) -> None:
    if item["texture"] >= max(1, count):
        raise _bad(f"{item['collection'] or 'base game'} {slot} {item['localIndex']} has {count} textures; texture {item['texture']} is out of range")


def payload(spec: Path) -> dict:
    """Validate the JSON and built-in number ranges without requiring the game or opening custom packs."""
    return _read(spec)[0]


def _custom(paths: list, ped: str, game: dict) -> dict:
    result = {}
    for path in paths:
        if not path.is_dir():
            raise _bad(f"no clothing resource at {path}", "packs are folders relative to the appearance JSON")
        found = pack.read(path)
        if not found.collections:
            raise _bad(f"no readable clothing collection in {path}", "use a built clothing resource with its .ymt and stream files")
        for col in found.collections:
            if col.ped != ped:
                continue
            if col.name in game or col.name in result:
                raise _bad(f"duplicate collection {col.name!r} for {ped}", "give each clothing collection a unique name")
            result[col.name] = col.items
    return result


def resolve(spec: Path) -> tuple[dict, list[Part], list[str]]:
    """Read the actual .ydd and selected .ytd paths, extracting all game files in one pass."""
    look, chosen, paths, game, explicit = _read(spec)
    ped = look["model"]
    custom = _custom(paths, ped, game)
    parts, pending = {}, {}
    for slot, item in chosen.items():
        col, local, tex = item["collection"], item["localIndex"], item["texture"]
        if local == -1:
            continue
        label = f"{ped} {col or 'base game'} {slot} {local}"
        if col in game:
            row = numbers.item(ped, col, slot, local, game[col][slot][local])
            files = [row["model"]]
            if row["textures"]:
                owner = names.owner(ped, col, slot)
                files.append(f"{owner}^{names.texture(slot, local, tex, row['skin'])}.ytd")
            pending[slot] = [(file, vanilla.file(*file.rsplit(".", 1))) for file in files]
            continue
        if col not in custom:
            raise _bad(f"no collection {col!r} for {ped}", "check gender and collection, then add its clothing resource folder to packs")
        rows = custom[col].get(slot, [])
        if local >= len(rows):
            raise _bad(f"{label} unavailable; collection has {len(rows)} items in this slot")
        source = rows[local]
        _texture(item, slot, len(source.textures))
        texture = source.textures[tex] if source.textures else None
        if not source.model or (source.textures and not texture):
            raise _bad(f"{label} is missing its model or texture {tex}", "check the pack with fivemforge clothing check")
        parts[slot] = Part(slot, source.model, texture)

    def missing(slot, file):
        label = "selected" if slot in explicit else "default"
        raise ForgeError(f"missing {label} {slot} file {file}", "check the installed GTA V Legacy build and refresh its index",
                         next="fivemforge vanilla index")

    places = []
    for slot, files in pending.items():
        for file, entry in files:
            if not entry:
                missing(slot, file)
            places.append(entry["at"])
    try:
        got = place.fetch(places) if places else {}
    except (OSError, StopIteration) as e:
        raise ForgeError("cannot extract freemode files", "refresh the installed game index", next="fivemforge vanilla index") from e
    for slot, files in pending.items():
        paths = []
        for file, entry in files:
            if entry["at"] not in got:
                missing(slot, file)
            paths.append(got[entry["at"]])
        parts[slot] = Part(slot, paths[0], paths[1] if len(paths) == 2 else None)
    notes = ["Static pieces use the selected head and diffuse textures. Head blending, face sliders, skin and hair tints, and tattoos need the game.",
             "Clothing alternates, fit, movement and clipping need an in-game check."]
    if defaults := [s for s in names.SLOTS if s in parts and s not in explicit]:
        notes.append("Base game defaults: " + ", ".join(defaults))
    return look, [parts[s] for s in names.SLOTS if s in parts], notes
