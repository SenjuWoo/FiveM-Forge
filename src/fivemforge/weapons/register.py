"""Entries for the inventories: ox_inventory (written on request), qb-core, qbx_core and es_extended (as lines to paste)."""
from __future__ import annotations

import re
from pathlib import Path

from .. import luaparse as lp
from ..util import ForgeError
from . import stats
from .pack import lua_string

# GTA ammo type -> ox_inventory's ammo item, where its own weapon list agrees on one
OX_AMMO = {"AMMO_PISTOL": "ammo-9", "AMMO_SMG": "ammo-9", "AMMO_RIFLE": "ammo-rifle", "AMMO_MG": "ammo-rifle2", "AMMO_SHOTGUN": "ammo-shotgun", "AMMO_SNIPER": "ammo-sniper",
           "AMMO_GRENADELAUNCHER": "ammo-grenade", "AMMO_RPG": "ammo-rocket", "AMMO_HOMINGLAUNCHER": "ammo-rocket", "AMMO_MINIGUN": "ammo-rifle2", "AMMO_FIREWORK": "ammo-firework",
           "AMMO_FLAREGUN": "ammo-flare", "AMMO_RAILGUN": "ammo-railgun", "AMMO_RAILGUNXM3": "ammo-railgun", "AMMO_EMPLAUNCHER": "ammo-emp"}
QB_TYPE = {"GROUP_PISTOL": "Pistol", "GROUP_SMG": "Submachine Gun", "GROUP_RIFLE": "Assault Rifle", "GROUP_SHOTGUN": "Shotgun", "GROUP_MG": "Light Machine Gun",
           "GROUP_SNIPER": "Sniper Rifle", "GROUP_HEAVY": "Heavy Weapons", "GROUP_THROWN": "Throwable", "GROUP_MELEE": "Melee"}


def _find(text: str, name: str) -> tuple[int, str] | None:
    """(offset, body) of ['NAME'] = { ... } in a Lua table."""
    m = re.search(rf"\[\s*['\"]{re.escape(name)}['\"]\s*\]\s*=\s*\{{", text)
    if not m:
        return None
    depth, i = 1, m.end()
    while i < len(text) and depth:
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        i += 1
    return m.start(), text[m.end():i - 1]


def ox_weapon(weapon: str, label: str, info: dict, base: str = "", data: str = "") -> str:
    """The entry for Weapons in data/weapons.lua. With the server's own file the ammo, weight and wear of the base weapon are taken from it."""
    row = {"label": lua_string(label)}
    known = _find(data, base) if data and base else None
    found = dict(re.findall(r"(\w+)\s*=\s*('[^']*'|\"[^\"]*\"|[\d.]+|true|false)", re.sub(r"\{[^}]*\}", "", known[1]))) if known else {}
    thrown, melee = info.get("Group") == "GROUP_THROWN", stats.get(info, "FireType") == "MELEE"
    row["weight"] = found.get("weight") or {"GROUP_PISTOL": "1100", "GROUP_SMG": "2700", "GROUP_THROWN": "400", "GROUP_MELEE": "900"}.get(info.get("Group", ""), "3400")
    if thrown:
        row["throwable"] = "true"
    else:
        row["durability"] = found.get("durability") or ("0.1" if melee else "0.03")
        ammo = found.get("ammoname") or (lua_string(OX_AMMO[info["AmmoInfo"]]) if info.get("AmmoInfo") in OX_AMMO else "")
        if ammo and not melee:
            row["ammoname"] = ammo
    return f"['{weapon}'] = {{\n" + "".join(f"\t{k} = {v},\n" for k, v in row.items()) + "},"


def ox_component(name: str, label: str, kind: str, item: str) -> str:
    ty = {"clip": "magazine", "scope": "sight", "suppressor": "muzzle", "flashlight": "flashlight", "grip": "grip"}[kind]
    return f"['{item}'] = {{\n\tlabel = {lua_string(label)},\n\tweight = 280,\n\ttype = '{ty}',\n\tclient = {{ component = {{ `{name}` }}, usetime = 2500 }}\n}},"


def ox_file(folder: Path) -> Path:
    folder = Path(folder)
    for p in (folder / "data" / "weapons.lua", folder / "weapons.lua"):
        if p.is_file():
            return p
    raise ForgeError(f"{folder} has no data/weapons.lua", "give the folder of ox_inventory")


def ox_insert(path: Path, table: str, key: str, entry: str) -> dict:
    """Put an entry first in Weapons, Components or Ammo of data/weapons.lua; the rest of the file stays as it is."""
    text = path.read_bytes().decode("utf-8")  # not read_text: the line endings must stay
    if _find(text, key):
        return {"file": str(path), "changed": False, "note": f"{key} is already in it; nothing was changed"}
    m = re.search(rf"^([ \t]*){table}\s*=\s*\{{[ \t]*\r?\n", text, re.M)
    if not m:
        raise ForgeError(f"{path.name} has no {table} table", "add the entry by hand")
    eol = "\r\n" if "\r\n" in text else "\n"
    pad = m[1] + ("\t" if "\t" in m[1] or not m[1] else m[1])
    new = text[:m.end()] + eol.join(pad + line if line else line for line in entry.split("\n")) + eol + eol + text[m.end():]
    try:
        lp.parse(new)
    except lp.LuaSyntaxError as e:
        raise ForgeError(f"{path.name} would not parse any more: {e}", "add the entry by hand") from None
    path.write_bytes(new.encode("utf-8"))
    return {"file": str(path), "changed": True}


def lines(weapon: str, label: str, info: dict, base: str) -> dict:
    """What the other frameworks need, as lines for their files."""
    low, name = weapon.lower(), lua_string(label)
    ammo = info.get("AmmoInfo", "")
    melee = stats.get(info, "FireType") == "MELEE"
    quoted = "nil" if melee or not ammo else f"'{ammo}'"
    comps = [c["Name"] for p in info.get("AttachPoints", []) for c in p.get("Components", [])]
    return {
        "qb-core and qbx_core, shared/weapons.lua": f"[`{low}`] = {{ name = '{low}', label = {name}, weapontype = '{QB_TYPE.get(info.get('Group', ''), 'Pistol')}', ammotype = {quoted}, "
                                                    "damagereason = 'Killed' },",
        "qb-core, shared/items.lua": f"{low} = {{ name = '{low}', label = {name}, weight = 1000, type = 'weapon', ammotype = {quoted}, image = '{low}.png', unique = true, "
                                     f"useable = false, description = {name} }},",
        "qb-weapons, config.lua, Config.DurabilityMultiplier": f"{low} = 0.15,",
        "es_extended, shared/config/weapons.lua (servers without ox_inventory)":
            f'{{ name = "{weapon}", label = {name}, ' + (f'ammo = {{ label = "rounds", hash = `{ammo}` }}, ' if ammo and not melee else "")
            + "components = {" + ("" if not comps else " " + ", ".join(f'{{ name = "{_short(c)}", label = "{_short(c)}", hash = `{c}` }}' for c in comps[:8]) + " ") + "} },"}


def _short(component: str) -> str:
    return re.sub(r"^COMPONENT_(AT_)?", "", component).lower()
