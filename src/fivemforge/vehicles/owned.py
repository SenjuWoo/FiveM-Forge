"""A car that belongs to a character, on every framework, and what has to be true before a model can be sold or owned.

    for_sale(name, by, shop, root)  -> (network type, notes) for a model a shop is going to sell
    give(name, fw, by, ...)         -> {"statements": [...]} for ESX and QBCore, {"lua": ...} for the frameworks that offer a function
"""
from __future__ import annotations

import difflib
import json
import re
import secrets
from pathlib import Path

from .. import content as ct
from .. import survey as sv
from ..server.cfg import parse
from ..util import ForgeError, joaat, load_json, signed32
from . import data
from . import props as vp
from .fleet import Fleet, Item

SOLD = ["`fivemforge check` passes for the resource of the car and for the file changed here",
        "a person in the game buys it with enough money, and cannot with too little",
        "stored, taken out, server restarted, taken out again: it is the same car",
        "a new colour or part is still there after storing it"]
OWNED = ["the row is there with this plate", "a person takes the car out and stores it, and it is still there after a restart of the server"]
ID = {"esx": "users.identifier, such as char1:0a1b", "qbcore": "players.citizenid", "qbox": "players.citizenid",
      "ox": "characters.charId, a number", "nd": "nd_characters.charid, a number"}
GARAGES = {"esx": ("esx_garage", "config.lua", "Garages"), "qbcore": ("qb-garages", "config.lua", "Garages"),
           "qbox": ("qbx_garages", "config/server.lua", (None, "garages"))}  # resource, file, table


def _brought(name: str, by: dict) -> Item | None:
    """The vehicles.meta entry of a resource in this folder."""
    return next((c for c in Fleet(list(by.values())).cars if c.name.lower() == name.lower()), None)


def _type(name: str, car: Item | None) -> str:
    return vp.NETWORK.get(car.text("type").replace("VEHICLE_TYPE_", ""), "automobile") if car else vp.network_type(name)


def for_sale(name: str, by: dict, shop: str, root: Path) -> tuple[str, list[str]]:
    car, notes = _brought(name, by), []
    if name in data.models():
        notes += [f"the game has a vehicle called {name} too: rename the added one"] if car else []
    elif not car:
        notes.append(f"no resource in this folder brings a vehicle called {name}, and the game has none: a shop would sell a car that cannot spawn")
    cfg = next((d / "server.cfg" for d in (root, root.parent) if (d / "server.cfg").is_file()), None) if car else None
    order = sv.config(parse(cfg.parent, cfg.name, by), list(by.values()))["order"] if cfg else []
    if order and car.res.name not in order:
        notes.append(f"server.cfg does not start {car.res.name}, which brings the model: add `ensure {car.res.name}` before the shop")
    elif shop in order and order.index(car.res.name) > order.index(shop):
        notes.append(f"server.cfg starts {car.res.name} after {shop}: the shop needs the model, move it before")
    return _type(name, car), notes


def other_shop(shop: str, by: dict, entry: str) -> str | None:
    """What to do when the framework's own dealer is not on the server: a shop of `fivemforge new vehicle-shop` has its own list."""
    if shop in by:
        return None
    for r in by.values():
        config = r.path / "config" / "shared.lua"
        if config.is_file() and all(w in config.read_text(encoding="utf-8", errors="replace") for w in ("Config.Shops", "vehicles", "counter")):
            return f"{shop} is not installed. {r.name} is the shop here and does not read this list: put {entry} into its config/shared.lua too"
    return f"{shop} is not installed, so nothing sells this list: fivemforge new vehicle-shop <name>"


# ---- giving a car -----------------------------------------------------------------------------------------------------------

def give(name: str, fw: str, by: dict, character: str | None, plate: str | None, garage: str | None, saved: str | None, kind: str | None,
         server: str) -> dict:
    if not character:
        raise ForgeError("whose car is it? --character is missing", f"on this framework: {ID[fw]}")
    if fw in ("ox", "nd") and not character.isdigit():
        raise ForgeError(f"--character {character} is not a character id", f"on this framework: {ID[fw]}")
    network, notes = _known(name, fw, by, server), []
    if fw == "esx" and network in ("heli", "plane") and not kind:
        notes.append("saved with type car: aircraft garages ask for a word of their own, give it with --type")
    plate = (plate or _plate(fw)).strip().upper()
    if not re.fullmatch(r"[A-Z0-9 ]{1,8}", plate):
        raise ForgeError(f"{plate!r} is not a plate the game can show", "1 to 8 letters, digits and spaces")
    props, lost = _saved(saved, fw)
    props = {**props, "model": signed32(joaat(name)), "plate": plate}
    garage = _garage(garage, fw, by, notes)
    out = {"plate": plate, "garage": garage, "notes": notes, **({"lost": lost} if lost else {})}
    if fw == "esx":
        row = {"owner": "p.`identifier`", "plate": ct.sql(plate), "vehicle": ct.sql(_json(props)),
               "type": ct.sql(kind or vp.ESX_TYPE.get(network, "car")), "stored": "1", "parking": ct.sql(garage)}
        return {**out, "statements": _insert("owned_vehicles", "users", "identifier", character, plate, row)}
    if fw == "qbcore":
        row = {"license": "p.`license`", "citizenid": "p.`citizenid`", "vehicle": ct.sql(name), "hash": ct.sql(str(props["model"])),
               "mods": ct.sql(_json(props)), "plate": ct.sql(plate), "garage": ct.sql(garage), "state": "1"}
        return {**out, "statements": _insert("player_vehicles", "players", "citizenid", character, plate, row)}
    table = ct.lua(props, 0, key="x")
    if fw == "qbox":
        code = (f"exports.qbx_vehicles:CreatePlayerVehicle({{ model = '{name}', citizenid = {ct.lua(character)}, garage = {ct.lua(garage)}, "
                f"props = {table} }})")
        notes.append("returns the id of the row, or nil and { code, message }: duplicate_plate when the plate is taken")
    elif fw == "ox":
        code = (f"exports.ox_core:CreateVehicle({{ model = '{name}', owner = {character}, stored = {ct.lua(garage)}, plate = '{plate}', "
                f"properties = {table} }})")
        notes.append("without a position it only writes the row; when the plate is taken ox_core makes another one, so run it once")
    else:
        code = f"exports.ND_Core:setVehicleOwned({character}, {table}, true, '{plate}')"
        notes.append("returns the id of the row; ND_Core does not look whether the plate is taken, so run it once")
    return {**out, "lua": re.sub(r"\n *", " ", code)}


def _insert(table: str, people: str, key: str, character: str, plate: str, row: dict) -> list[str]:
    """The owner comes from the character's own row, so nothing is written for a character that does not exist."""
    who, sign = ct.sql(character), ct.sql(plate)
    insert = (f"INSERT INTO `{table}` ({', '.join(f'`{k}`' for k in row)})\n  SELECT {', '.join(row.values())}\n"
              f"  FROM `{people}` p WHERE p.`{key}` = {who}\n  AND NOT EXISTS (SELECT 1 FROM `{table}` v WHERE v.`plate` = {sign});")
    look = ("-- Shows the car. No row: there is no such character. Another owner: the plate was taken.\n"
            f"SELECT * FROM `{table}` WHERE `plate` = {sign};")
    return [insert, look]


def _json(props: dict) -> str:
    return json.dumps(props, separators=(",", ":"))


def _known(name: str, fw: str, by: dict, server: str) -> str:
    """The network type, after making sure that game and framework know the model."""
    car = _brought(name, by)
    if not car and name not in data.models():
        near = difflib.get_close_matches(name, data.models(), 3, 0.7)
        raise ForgeError(f"no vehicle {name!r} in the game, and no resource here brings one",
                         f"did you mean {', '.join(near)}?" if near else "give the spawn name; for an added car --server must hold its resource")
    if len(name) > vp.LONGEST_MODEL[fw]:
        raise ForgeError(f"the model name has {len(name)} characters, the table holds {vp.LONGEST_MODEL[fw]}", "rename the model")
    if fw in ("qbcore", "qbox"):
        core, table = ("qb-core", ("Vehicles", "model")) if fw == "qbcore" else ("qbx_core", (None,))
        listed = ct.table_keys(by[core].path / "shared" / "vehicles.lua", *table)
        if listed and name not in listed:
            raise ForgeError(f"{core}/shared/vehicles.lua does not list {name}, and garages look it up there", "add it, then restart the server",
                             next=f"fivemforge add vehicle {name} --server {server} --price 0")
    if fw == "ox":
        path = by["ox_core"].path / "common" / "data" / "vehicles.json"
        if path.is_file() and name not in load_json(path):
            raise ForgeError(f"ox_core does not know {name} and refuses to create it",
                             "with debug on, an admin runs /parsevehicles in the game: it measures the new models and rewrites "
                             "common/data/vehicles.json")
    return _type(name, car)


def _plate(fw: str) -> str:
    """Random, in the pattern the framework's own shop uses."""
    pattern = "AAA 111" if fw == "esx" else "1AA111AA"
    return "".join(secrets.choice("ABCDEFGHJKLMNPRSTUVWXYZ") if c == "A" else secrets.choice("0123456789") if c == "1" else c for c in pattern)


def _saved(path: str | None, fw: str) -> tuple[dict, dict]:
    """Saved properties in the format of this framework, and what it cannot hold."""
    if not path:
        return {}, {}
    if not Path(path).is_file():
        raise ForgeError(f"no such file: {path}", "a JSON file with vehicle properties, as the vehicle or mods column holds them")
    try:
        props = load_json(Path(path))
    except ValueError as e:
        raise ForgeError(f"{path} is not JSON: {e}", "save the text of the vehicle or mods column alone")
    if not isinstance(props, dict):
        raise ForgeError(f"{path} holds no vehicle properties", 'a JSON object such as {"color1": 12, "modEngine": 3}')
    if vp.unclear(props):
        raise ForgeError(f"{' and '.join(vp.unclear(props))} mean something else in each format, and nothing here shows which one it is",
                         "convert the file first and say which framework saved it",
                         next=f"fivemforge convert-props {path} --from <framework> --to {fw} --out props.json")
    old, new = vp.detect(props), vp.FORMAT[fw]
    return (props, {}) if old in ("", new) else vp.convert(props, old, new)


def _garage(wanted: str | None, fw: str, by: dict, notes: list[str]) -> str | None:
    """Where it stands: the wanted garage when the garage resource knows it, else that resource's first one."""
    if fw == "nd":
        notes += ["ND_Core stores no name of a garage: --garage is not used"] if wanted else []
        return None
    name, file, table = GARAGES.get(fw, ("", "", ""))
    known = list(ct.table_keys(by[name].path / file, table)) if name in by else []
    if wanted:
        if known and wanted not in known:
            raise ForgeError(f"{name} has no garage {wanted!r}", "one of: " + ", ".join(known[:30]))
        notes += [] if known else [f"no list of garages was found here: {wanted!r} is not checked"]
        return wanted
    if fw == "esx":
        return None  # offered at every garage
    if known:
        notes.append(f"no --garage given: {known[0]}, the first one of {name}")
        return known[0]
    if fw == "ox":
        notes.append("no --garage given: stored as `impound`, where ox_core puts cars that got lost")
        return "impound"
    raise ForgeError("a stored car is found by its garage: --garage is missing", "a name from the config of the garage resource")
