"""What is known about existing weapons: the bundled facts about the vanilla ones, or any folder of weapon metadata.

    t = table.bundled()                          # GTA V Legacy 1.0.3889 (the Enhanced structures are the same)
    t = table.collect(folder, table.bundled())   # plus the files in a folder: your own game files or another add-on weapon
    name = table.find("carbine rifle", t)        # -> "WEAPON_CARBINERIFLE"

A table is {"weapons": {NAME: {"info", "blob", "order", "anims", "ped"}}, "ammo", "components", "models", "sets", "names"}; the
values are schema.py trees without the fields that hold the engine's default. The bundled one also has "skeletons".
"""
from __future__ import annotations

import difflib
import gzip
import json
import re
import tempfile
from functools import lru_cache
from pathlib import Path

from .. import guides, rage
from ..util import KNOWLEDGE, ForgeError, read_text, write_bytes
from . import schema

FILE = KNOWLEDGE / "data" / "weapon_base.json.gz"
PARTS = ("weapons", "ammo", "components", "models", "sets")
LISTS = {"AimingInfos": "aiming", "TintSpecValues": "tints", "FiringPatternAliases": "patterns", "UpperBodyFixupExpressionData": "fixups"}
CLIPSETS = "CPedModelInfo__PersonalityMovementModes__MovementMode__ClipSets"


def empty() -> dict:
    return {**{p: {} for p in PARTS}, "names": {k: [] for k in [*LISTS.values(), "slots", "groups", "data"]}}


@lru_cache(maxsize=1)
def _raw() -> bytes:
    return gzip.decompress(FILE.read_bytes())


def bundled() -> dict:
    """A fresh copy each time: callers change what they get."""
    t = json.loads(_raw())
    pool = t.pop("pool")
    for w in t["weapons"].values():
        w["anims"] = {k: pool[i] for k, i in w["anims"].items()}
        w["ped"] = pool[w["ped"]] if w.get("ped") is not None else None
    return t


def _pack(t: dict) -> dict:
    """Animation and personality entries repeat across weapons, so each distinct one is stored once."""
    pool: dict[str, int] = {}

    def index(v) -> int:
        return pool.setdefault(json.dumps(v, sort_keys=True), len(pool))
    weapons = {n: {**w, "anims": {k: index(v) for k, v in w["anims"].items()}, "ped": index(w["ped"]) if w["ped"] else None}
               for n, w in t["weapons"].items()}
    return {**t, "weapons": weapons, "pool": [json.loads(k) for k in pool]}


# ---- reading files -------------------------------------------------------------------------------------------------------

def _order(path: Path) -> tuple:
    """The game's own order: base archives, DLC packs, then the update archive and its patches."""
    p = path.as_posix().lower()
    return (3 if "update.rpf" in p else 1 if "x64w" in p else 2 if "dlcpacks" in p else 0, p)


def trees(folder: Path) -> list[tuple[Path, dict]]:
    """Every weapon metadata file below a folder, in load order."""
    folder = Path(folder)
    files = [folder] if folder.is_file() else [f for f in folder.rglob("*") if f.suffix.lower() in (".meta", ".xml") or f.name.lower() == "pedpersonality.ymt"]
    out = []
    for f in sorted(files, key=_order):
        if f.suffix.lower() == ".ymt":
            with tempfile.TemporaryDirectory(prefix="forge-ped-") as td:
                names = Path(td) / "names.txt"
                names.write_text("\n".join(known_names()), encoding="utf-8")
                rage.to_xml(f, Path(td) / "p.pso.xml", names=names)
                tree, _ = schema.read(read_text(Path(td) / "p.pso.xml"), converted=True)
        else:
            text = read_text(f)
            if not any(f"<{r}" in text for r in schema.ROOTS):
                continue
            tree, _ = schema.read(text)
        if tree:
            out.append((f, tree))
    return out


def known_names() -> list[str]:
    """Every name in the bundled table: what the converter needs to print names instead of hashes."""
    return sorted(set(re.findall(r'"([A-Za-z0-9_@. ]{3,})"', _raw().decode()))) if FILE.is_file() else []


def collect(folder: Path, onto: dict | None = None) -> dict:
    """Add every weapon, ammo type, component and model found in a folder to a table; later files win."""
    t = onto or empty()
    for _, tree in trees(folder):
        add(t, tree)
    return t


def add(t: dict, tree: dict) -> None:
    root = tree["_root"]
    if root == "CWeaponInfoBlob":
        _blob(t, tree)
    elif root == "CWeaponComponentInfoBlob":
        for c in tree.get("Infos", []):
            t["components"][c.get("Name", "").upper()] = schema.trim(c, "CWeaponComponentInfo")
        t["names"]["data"] = sorted({*t["names"]["data"], *(d["Name"] for d in tree.get("Data", []) if d.get("Name"))})
    elif root == "CWeaponModelInfo__InitDataList":
        for m in tree.get("InitDatas", []):
            row = schema.trim(m, "CWeaponModelInfo__InitData")
            t["models"][row.pop("modelName", "").lower()] = row
    elif root == "CWeaponAnimationsSets":
        _anims(t, tree)
    elif root == "CPedModelInfo__PersonalityDataList":
        _personality(t, tree)


def _weapon(t: dict, name: str) -> dict:
    return t["weapons"].setdefault(name.upper(), {"info": None, "blob": "", "order": [], "anims": {}, "ped": None})


def _blob(t: dict, tree: dict) -> None:
    slots = [{e.get("Entry", ""): e.get("OrderNumber", 0) for e in s.get("WeaponSlots", [])}
             for s in [*tree.get("SlotNavigateOrder", []), tree.get("SlotBestOrder", {})]]
    names = t["names"]
    for field, key in LISTS.items():
        names[key] = sorted({*names[key], *(x["Name"] for x in tree.get(field, []) if x.get("Name"))})
    names["slots"] = sorted({*names["slots"], *(s for d in slots for s in d)})
    for group in tree.get("Infos", []):
        for item in group.get("Infos", []):
            name = item.get("Name", "").upper()
            if item["_type"] == "CWeaponInfo":
                w = _weapon(t, name)
                w.update(info=schema.trim(item, "CWeaponInfo"), blob=tree.get("Name", ""))
                order = [d.get(item.get("Slot"), 0) for d in slots]
                if any(order) or not w["order"]:
                    w["order"] = order
                names["groups"] = sorted({*names["groups"], item.get("Group", "")} - {""})
            else:
                t["ammo"][name] = schema.trim(item, "CItemInfo")


def _anims(t: dict, tree: dict) -> None:
    for key, s in tree.get("WeaponAnimationsSets", {}).items():
        known = t["sets"].setdefault(key, {"Fallback": "", "FPSStrafeClipSetHash": ""})
        known.update({f: s[f] for f in known if s.get(f)})
        for name, item in s.get("WeaponAnimations", {}).items():
            _weapon(t, name)["anims"][key] = schema.trim(item, "CWeaponAnimations")


def _personality(t: dict, tree: dict) -> None:
    """Per weapon: the clip for drawing it out of each state, and its action and stealth movement."""
    def ped(name):
        w = _weapon(t, name)
        w["ped"] = w["ped"] or {"unholster": {}, "modes": {}}
        return w["ped"]
    for state in tree.get("MovementModeUnholsterData", []):
        for clip in state.get("UnholsterClips", []):
            for name in clip.get("Weapons", []):
                ped(name)["unholster"][state["Name"].upper()] = clip.get("Clip", "")
    for mode in tree.get("MovementModes", []):
        if mode.get("Name", "").upper() not in ("DEFAULT_ACTION", "MP_FEMALE_ACTION"):
            continue  # the others belong to the three single player characters
        for i, moves in enumerate(mode.get("MovementModes", [])[:2]):
            for row in moves:
                for name in row.get("Weapons", []):
                    ped(name)["modes"].setdefault(mode["Name"].upper(), [None, None])[i] = [schema.trim(c, CLIPSETS) for c in row.get("ClipSets", [])]


def usable(w: dict) -> bool:
    """A weapon a ped carries, not an animal's bite or the damage of a fall."""
    flags = (w["info"] or {}).get("WeaponFlags", "").split()
    return bool(w["info"]) and "CarriedInHand" in flags and "NotAWeapon" not in flags and bool(w["info"].get("Model"))


def bundle(folder: Path, source: str, stand_in: dict[str, str], skeletons: dict) -> dict:
    """Write knowledge/data/weapon_base.json.gz from a folder of extracted game files (for the forge's maintainers).
    `stand_in`: hash_XXXXXXXX -> a named equivalent, for clip sets whose name is not known (text metadata cannot hold a hash).
    `skeletons`: model -> {"min", "max", "sig": the four unnamed skeleton values, "bones": [[name, tag, parent, x, y, z, qx, qy, qz, qw, main]]} in the parent's space."""
    t = collect(folder)
    t["weapons"] = {n: w for n, w in sorted(t["weapons"].items()) if n.startswith("WEAPON_") and usable(w)}
    ammo = {w["info"].get("AmmoInfo", "").upper() for w in t["weapons"].values()}
    parts = {c["Name"].upper() for w in t["weapons"].values() for p in w["info"].get("AttachPoints", []) for c in p.get("Components", [])}
    t["ammo"] = {n: a for n, a in sorted(t["ammo"].items()) if n in ammo}
    t["components"] = {n: c for n, c in sorted(t["components"].items()) if n in parts}
    models = {m.lower() for m in _models(t)}
    t["models"] = {n: m for n, m in sorted(t["models"].items()) if n in models}
    held = {w["info"]["Model"].lower() for w in t["weapons"].values()}
    t["skeletons"] = {m: s for m, s in sorted(skeletons.items()) if m in held}
    data = json.dumps({"source": source, **_pack(t)}, separators=(",", ":"), ensure_ascii=False)
    data = re.sub(r"hash_[0-9A-F]{8}", lambda m: stand_in[m[0]], data).encode()
    write_bytes(FILE, gzip.compress(data, 9, mtime=0))
    _raw.cache_clear()
    return {"weapons": len(t["weapons"]), "ammo": len(t["ammo"]), "components": len(t["components"]), "models": len(t["models"]),
            "bytes": FILE.stat().st_size, "unpacked": len(data)}


def _models(t: dict):
    for w in t["weapons"].values():
        yield w["info"].get("Model", "")
    for part in ("ammo", "components"):
        for x in t[part].values():
            yield x.get("Model", "")


# ---- finding a weapon ----------------------------------------------------------------------------------------------------

# What players call the game's version of a real weapon.
SLANG = {"ak47": "assaultrifle", "ak": "assaultrifle", "m4": "carbinerifle", "m4a1": "carbinerifle", "ar15": "carbinerifle", "g36": "specialcarbine",
         "deagle": "pistol50", "deserteagle": "pistol50", "glock": "combatpistol", "colt1911": "heavypistol", "m1911": "heavypistol", "tec9": "machinepistol",
         "uzi": "microsmg", "mp5": "smg", "p90": "assaultsmg", "awp": "heavysniper", "remington": "pumpshotgun", "taser": "stungun"}


def find(text: str, t: dict) -> str:
    """The weapon someone means: WEAPON_CARBINERIFLE, carbinerifle, "carbine rifle", w_ar_carbinerifle, m4."""
    want = re.sub(r"[^a-z0-9]", "", text.lower())
    flat = {re.sub(r"[^a-z0-9]", "", n.lower().removeprefix("weapon_")): n for n in t["weapons"] if t["weapons"][n]["info"]}
    key = SLANG.get(want.removeprefix("weapon"), want.removeprefix("weapon"))
    if key in flat:
        return flat[key]
    model = next((n for n in flat.values() if t["weapons"][n]["info"].get("Model", "").lower() == text.lower()), None)
    if model:
        return model
    ask = set(guides.words(text))
    near = [n for f, n in flat.items() if key and (key in f or f in key)] or \
           [n for n in flat.values() if ask & set(guides.words(n.replace("_", " ") + " " + t["weapons"][n]["info"].get("Group", "").replace("_", " ")))]
    if len(near) == 1:
        return near[0]
    typo = [] if near else [flat[f] for f in difflib.get_close_matches(key, flat, 4, 0.7)]
    if typo:
        raise ForgeError(f"no weapon {text!r}", f"did you mean {', '.join(typo)}", next=f"fivemforge weapon show {typo[0]}")
    raise ForgeError(f"no weapon {text!r}" if not near else f"{text!r} fits several weapons",
                     f"choose one of {', '.join(near[:12])}" if near else "fivemforge weapon list shows the weapons to start from",
                     next="fivemforge weapon list")
