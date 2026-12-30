"""Names of the game in a request: `give my buddy a t20` is about a vehicle, and the command can already say which.

They come from the vehicle and weapon data the forge ships, so a new game update brings its own. A model that is also an ordinary word
(`police`, `journey`, `comet`) means the word: knowledge/route/names.json lists those.
"""
from __future__ import annotations

import gzip
import json
import re
from functools import lru_cache

from ..prepared import prepared
from ..util import KNOWLEDGE, load_json
from .words import FOLDER

DATA = KNOWLEDGE / "data"
KINDS = {"HELI": "aircraft", "PLANE": "aircraft", "BLIMP": "aircraft", "BOAT": "boat", "SUBMARINE": "boat"}
WORDS = re.compile(r"(\b[a-z0-9_]+\b)")
PED = re.compile(r"(?:[a-z]{1,3}_[mfyoc]_|mp_[mf]_)\w+")
# What stands in a command for the thing itself: a name out of the request goes there.
SLOTS = {"vehicle": ("<model>", "<game car>"), "weapon": ("<WEAPON_X>", "<weapon>"), "ped": ("<ped>", "<model>")}


@lru_cache(maxsize=1)
def tables() -> dict[str, tuple[str, str, str]]:
    """{word: (kind, what a request calls it, the name as the game writes it)}."""
    return prepared("route-names", [FOLDER, DATA / "vehicle_base.json.gz", DATA / "weapon_base.json.gz", __file__], _tables)


def _tables() -> dict[str, tuple[str, str, str]]:
    ordinary = set(load_json(FOLDER / "names.json")["ordinary"].split())
    models = json.loads(gzip.decompress((DATA / "vehicle_base.json.gz").read_bytes()))["models"]["rows"]
    out = {n: ("vehicle", KINDS.get(r.get("type", "").removeprefix("VEHICLE_TYPE_"), "vehicle"), n) for n, r in models.items() if len(n) > 2}
    for name in json.loads(gzip.decompress((DATA / "weapon_base.json.gz").read_bytes()))["weapons"]:
        short = name.removeprefix("WEAPON_").lower()
        words = [name.lower()] + ([short, short.replace("_", "")] if len(short) > 5 else [])
        out.update({w: ("weapon", "weapon", name) for w in words})
    return {w: row for w, row in out.items() if w not in ordinary}


def fold(text: str) -> tuple[str, dict[str, str]]:
    """(the request with each name replaced by what it is, {kind: the name as the game writes it})."""
    t, found = tables(), {}
    said = WORDS.split(text)     # words at the odd places, what stands between them at the even ones
    for i in range(1, len(said), 2):
        w, pair = said[i], i + 2 < len(said) and said[i + 1] == " " and said[i] + said[i + 2]
        row = t.get(pair) if pair else None     # `combat pistol`
        if row and row[0] == "weapon":
            said[i + 1] = said[i + 2] = ""
        else:
            row = ("ped", "npc", w) if PED.fullmatch(w) else t.get(w)
        if row:
            found.setdefault(row[0], row[2])
            said[i] = row[1]
    return "".join(said), found


def fill(command: str, found: dict[str, str]) -> str:
    """The name of the request in the place a command keeps for it."""
    for kind, name in found.items():
        for slot in SLOTS.get(kind, ()):
            command = command.replace(slot, name)
    return command
