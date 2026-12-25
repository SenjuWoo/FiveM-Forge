"""A new weapon from an existing one: the metadata trees, without files or models.

    new = make(table, "WEAPON_CARBINERIFLE", "WEAPON_MYGUN", label="My Gun", changes={...}, model="w_ar_mygun")
    new["trees"]    # {root: tree} to merge into a resource (pack.py)
"""
from __future__ import annotations

import copy
import re

from ..util import ForgeError
from . import schema, stats

SINGLE_PLAYER = re.compile(r"Michael|Franklin|Trevor")
SKINS = re.compile(r"_VARMOD_|_CAMO|MK2_UPGRADE")  # these swap in the base weapon's own model
CLASS = {"GROUP_PISTOL": "pi", "GROUP_STUNGUN": "pi", "GROUP_SMG": "sb", "GROUP_RIFLE": "ar", "GROUP_MG": "mg", "GROUP_SHOTGUN": "sg", "GROUP_SNIPER": "sr",
         "GROUP_HEAVY": "lr", "GROUP_THROWN": "ex", "GROUP_MELEE": "me"}


def weapon_name(text: str) -> str:
    name = re.sub(r"[^A-Z0-9_]", "", re.sub(r"[\s-]+", "_", text.strip().upper()))
    name = name if name.startswith("WEAPON_") else "WEAPON_" + name
    if not re.fullmatch(r"WEAPON_[A-Z0-9_]{2,40}", name):
        raise ForgeError(f"{text!r} is not a usable weapon name", "use 2 to 40 letters, digits or _")
    return name


def model_name(weapon: str, info: dict) -> str:
    """The game's own scheme: w_ar_mygun for a rifle, w_me_ for melee, w_ex_ for thrown."""
    return f"w_{CLASS.get(info.get('Group', ''), 'ar')}_{weapon.removeprefix('WEAPON_').lower()}"


def _free(number: int, taken: set[int]) -> int:
    while number in taken:
        number += 1
    return number


def make(t: dict, base: str, weapon: str, label: str, changes: dict | None = None, model: str = "", magazine: str = "", own_ammo: bool = False,
         extras: tuple = ()) -> dict:
    """`model`: name of the weapon's own model; without it the base weapon's is used. `magazine`: name of its own magazine model."""
    if weapon in t["weapons"] and t["weapons"][weapon]["info"]:
        raise ForgeError(f"{weapon} already exists", "choose another name; to change a vanilla weapon use fivemforge weapon patch")
    src = t["weapons"][base]
    info, short, notes, texts = copy.deepcopy(src["info"]), weapon.removeprefix("WEAPON_"), [], {}
    old_model = info["Model"]
    known = set(schema.enum("CWeaponInfoFlags__Flags"))  # the double action revolver carries a flag the game does not know
    info["WeaponFlags"] = " ".join(f for f in info.get("WeaponFlags", "").split() if f in known)
    info.update(Name=weapon, Slot=f"SLOT_{short}", HumanNameHash=f"WT_{short}", StatName=short[:12])
    texts[f"WT_{short}"] = label
    changes = dict(changes or {})
    if model:
        info["Model"] = model
    done = stats.apply(info, changes)

    points, parts = [], []
    for point in info.get("AttachPoints", []):
        keep = [c for c in point.get("Components", []) if not SKINS.search(c["Name"].upper())]
        clips = [c for c in keep if t["components"].get(c["Name"].upper(), {}).get("_type") == "CWeaponComponentClipInfo"]
        if clips and (model or magazine or "ClipSize" in changes):
            old = copy.deepcopy(t["components"][next((c for c in clips if c.get("Default")), clips[0])["Name"].upper()])
            clip = {**old, "Name": f"COMPONENT_{short}_CLIP_01", "ClipSize": stats.get(info, "ClipSize"), "bShownOnWheel": False}
            if magazine:
                clip["Model"] = magazine
            elif model:
                clip.pop("Model", None)  # as on the vanilla pump shotgun: a clip without a visible magazine
            parts.append(clip)
            keep = [{"Name": clip["Name"], "Default": True}]
            if len(clips) > 1:
                notes.append(f"the {len(clips) - 1} larger magazines of {base} are left out; add your own with fivemforge weapon part")
        if keep:
            points.append({**point, "Components": keep})
    if points:
        info["AttachPoints"] = points
    else:
        info.pop("AttachPoints", None)

    trees, ammo_items = {}, []
    ammo_name = info.get("AmmoInfo", "").upper()
    ammo = t["ammo"].get(ammo_name)
    thrown = bool(ammo) and ammo["_type"] == "CAmmoThrownInfo"
    if own_ammo or thrown and model:
        if not ammo:
            raise ForgeError(f"{base} uses no ammo type of its own", "leave out --ammo own")
        ammo = copy.deepcopy(ammo)
        ammo["Name"] = f"AMMO_{short}"
        if model and ammo.get("Model", "").lower() == old_model.lower():
            ammo["Model"] = model
        info["AmmoInfo"] = ammo["Name"]
        ammo_items.append(ammo)

    order = src["order"] or [500, 500, 500]
    taken = [{w["order"][i] for w in t["weapons"].values() if w.get("order")} for i in range(3)]
    slot = [{"WeaponSlots": [{"OrderNumber": _free(order[i], taken[i]), "Entry": info["Slot"]}]} for i in range(3)]
    trees["CWeaponInfoBlob"] = {"SlotNavigateOrder": slot[:2], "SlotBestOrder": slot[2], "Infos": [{"Infos": ammo_items}, {"Infos": [info]}, {}, {}],
                                "Name": f"DLC - {short}"}
    if parts:
        trees["CWeaponComponentInfoBlob"] = {"Infos": parts, "InfoBlobName": f"DLC - {short}"}
    models = [m for m in (model, magazine) if m]
    if models:
        row = {k: v for k, v in t["models"].get(old_model.lower(), {"lodDist": 50}).items() if not k.startswith("Expression")}
        trees["CWeaponModelInfo__InitDataList"] = {"InitDatas": [{**row, "modelName": m, "txdName": m, "ptfxAssetName": row.get("ptfxAssetName", "null")} for m in models]}
    trees["CWeaponAnimationsSets"] = {"WeaponAnimationsSets": {
        key: {**{k: v for k, v in t["sets"].get(key, {}).items() if v}, "WeaponAnimations": {weapon: copy.deepcopy(item)}}
        for key, item in src["anims"].items() if not SINGLE_PLAYER.search(key)}}
    if not src["anims"]:
        raise ForgeError(f"{base} has no animations to copy", "start from another weapon", next="fivemforge weapon list")
    if src["ped"]:
        trees["CPedModelInfo__PersonalityDataList"] = _personality(src["ped"], weapon)
    else:
        notes.append(f"{base} has no draw and action animations of its own, so the new weapon has none either")
    trees.update(_extras(info, short, weapon, extras, texts))
    return {"trees": trees, "info": info, "texts": texts, "changed": done, "notes": notes, "ammo": ammo, "parts": parts}


def _personality(ped: dict, weapon: str) -> dict:
    return {"MovementModeUnholsterData": [{"Name": state, "UnholsterClips": [{"Weapons": [weapon], "Clip": clip}]} for state, clip in ped["unholster"].items()],
            "MovementModes": [{"Name": mode, "MovementModes": [[{"Weapons": [weapon], "ClipSets": copy.deepcopy(rows)}] if rows else [] for rows in pair]}
                              for mode, pair in ped["modes"].items()]}


def _extras(info: dict, short: str, weapon: str, extras: tuple, texts: dict) -> dict:
    """The files Rockstar ships too and FiveM servers rarely need: pickups for dropped weapons, NPC loadouts, the shop entry."""
    out = {}
    ammo = info.get("AmmoInfo", "")
    if "pickup" in extras:
        rewards = [{"_type": "CPickupRewardWeapon", "Name": f"REWARD_WEAPON_{short}", "WeaponRef": weapon, "Equip": True}]
        if ammo:
            rewards.append({"_type": "CPickupRewardAmmo", "Name": f"REWARD_AMMO_{short}", "AmmoRef": ammo, "Amount": max(1, stats.get(info, "ClipSize"))})
        out["CPickupDataManager"] = {
            "pickupData": [{"_type": "CPickupData", "Name": f"PICKUP_WEAPON_{short}", "Model": info["Model"], "GenerationRange": 80.0, "RegenerationTime": 60.0,
                            "CollectionRadius": 1.0, "CollectionRadiusFirstPerson": 2.0, "Scale": 1.0, "LoopingAudioRef": "NULL_SOUND",
                            "GlowRed": 1.0, "GlowGreen": 0.225, "GlowIntensity": 0.5, "GlowRange": 2.0, "DarkGlowIntensity": 0.5, "MPGlowIntensity": 0.5,
                            "MPDarkGlowIntensity": 3.0, "AttachmentBone": "BONETAG_ROOT", "PickupFlags": "CollectableOnFoot ManualPickUp",
                            "OnFootPickupActions": ["ACTION_GROUP_ONFOOT"], "Rewards": [*(r["Name"] for r in rewards), "REWARD_STAT_WEAPON"]}],
            "rewardData": rewards}
        info["PickupHash"] = f"PICKUP_WEAPON_{short}"
    if "loadout" in extras:
        out["CPedInventoryLoadOutManager"] = {"LoadOuts": [{"Name": f"LOADOUT_{short}", "Items": [
            {"_type": "CLoadOutWeapon", "WeaponName": weapon, "Ammo": 9999, "Flags": "MPOnly", "ComponentNames": []}]}]}
    if "shop" in extras:
        texts[f"WTD_{short}"] = texts[f"WT_{short}"]
        out["WeaponShopItemArray"] = {"nameHash": f"DLC_{short}", "weaponShopItems": [
            {"lockHash": "", "cost": 1000, "textLabel": f"WT_{short}", "ammoCost": 50, "nameHash": weapon, "weaponDesc": f"WTD_{short}", "weaponTT": f"WTT_{short}",
             "weaponUppercase": f"WTU_{short}", "weaponComponents": [], "availableInSP": False}]}
    return out


KINDS = {"clip": ("CWeaponComponentClipInfo", "WAPClip", "AAPClip", "mag2"), "scope": ("CWeaponComponentScopeInfo", "WAPScop", "AAPScop", "scope"),
         "suppressor": ("CWeaponComponentSuppressorInfo", "WAPSupp", "AAPSupp", "supp"), "flashlight": ("CWeaponComponentFlashLightInfo", "WAPFlshLasr", "AAPFlsh", "flsh"),
         "grip": ("CWeaponComponentInfo", "WAPGrip", "AAPGrip", "afgrip")}
LIKE = {"clip": "COMPONENT_CARBINERIFLE_CLIP_02", "scope": "COMPONENT_AT_SCOPE_MEDIUM", "suppressor": "COMPONENT_AT_AR_SUPP", "flashlight": "COMPONENT_AT_AR_FLSH",
        "grip": "COMPONENT_AT_AR_AFGRIP"}


def part(t: dict, info: dict, kind: str, name: str, model: str, label: str, clip: int = 0, like: str = "") -> dict:
    """A weapon component of its own: the component entry, its archetype when it has a model, and the attach point on the weapon."""
    ty, bone, root, _ = KINDS[kind]
    src = t["components"].get((like or LIKE[kind]).upper())
    if not src or src["_type"] != ty:
        raise ForgeError(f"{like} is not a {kind}", f"leave out --like, or name a vanilla {kind} component")
    short = name.removeprefix("COMPONENT_")
    comp = {**copy.deepcopy(src), "Name": name, "LocName": f"WCT_{short}", "LocDesc": f"WCD_{short}"}
    if kind == "clip":
        if clip < 1:
            raise ForgeError("a magazine needs its size", "add --set clip=60")
        comp["ClipSize"] = clip
    if model:
        comp["Model"] = model
        comp["AttachBone"] = root
    elif like == "" and kind == "clip":
        comp.pop("Model", None)
    points = info.setdefault("AttachPoints", [])
    point = next((p for p in points if any(t["components"].get(c["Name"].upper(), {}).get("_type") == ty for c in p.get("Components", []))
                  or p.get("AttachBone", "").lower() == bone.lower()), None)
    if point is None:
        if len(points) >= 7:
            raise ForgeError("the weapon already has 7 attach points, the most the game reads", "remove one from AttachPoints in weapons.meta")
        point = {"AttachBone": bone, "Components": []}
        points.append(point)
    if any(c["Name"].upper() == name for c in point["Components"]):
        raise ForgeError(f"{name} is already on this weapon", "choose another name")
    if len(point["Components"]) >= 12:
        raise ForgeError(f"{point['AttachBone']} already has 12 components, the most the game reads", "remove one first")
    point["Components"].append({"Name": name, "Default": False})
    trees = {"CWeaponComponentInfoBlob": {"Infos": [comp], "InfoBlobName": f"DLC - {short}"}}
    if model:
        trees["CWeaponModelInfo__InitDataList"] = {"InitDatas": [{"modelName": model, "txdName": model, "ptfxAssetName": "null", "lodDist": 50.0}]}
    return {"trees": trees, "component": comp, "bone": point["AttachBone"], "texts": {f"WCT_{short}": label, f"WCD_{short}": label}}
