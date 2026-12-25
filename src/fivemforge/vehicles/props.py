"""Vehicle properties (colours, tuning, damage) as ox_lib, QBCore and ESX save them, and the rows that hold them.

    detect(props)                      -> "esx", "qbcore", "ox" or "" when nothing tells
    convert(props, "esx", "ox")        -> (new properties, {field: value} the other format cannot hold)
    table_of(row)                      -> the framework whose owned-vehicle table has these columns
    convert_row(row, "esx", "qbox", names) -> (new row, format of its properties, lost fields)

Every format is read into one description of the car and written from it. What a format cannot hold shows when the result is
read back. The serialisers: ox_lib resource/vehicleProperties/client.lua, qb-core client/functions.lua, esx_lib
imports/game/client.lua. Qbox, ox_core and ND_Core save what ox_lib returns.
"""
from __future__ import annotations

import json
import time

from ..util import ForgeError, joaat, signed32
from . import data

FORMAT = {"esx": "esx", "qbcore": "qbcore", "qbox": "ox", "ox": "ox", "nd": "ox"}  # framework -> how it saves properties

# Fields only one of the formats writes, those without a counterpart included.
TELLING = {
    "ox": {"tyres", "windows", "doors", "bulletProofTyres", "lockState"},
    "qbcore": {"modKit17", "modKit19", "modKit21", "modKit47", "modKit49", "tireHealth", "tireBurstState", "tireBurstCompletely", "windowStatus",
               "doorStatus", "liveryRoof"},
    "esx": {"tyreBurst", "tyreBurstComplete", "wheelHealth", "wheelsBroken", "windowsBroken", "doorsBroken", "doorsAngleRatio", "tyresCanBurst",
            "modCustomFrontWheels", "modCustomBackWheels", "customXenonColor", "customXenonColorEnabled", "modLiveryIndex", "paintFade", "roofState"},
}
MEANS_DIFFERENT = {"extras", "modLivery"}  # same name, other meaning: without a telling field the format must be named

# our name -> its name per format; a format that is missing here has no such field
RENAMED = {
    "roofLivery": {"ox": "modRoofLivery", "esx": "modRoofLivery", "qbcore": "liveryRoof"},
    "mod47": {"ox": "modDoorR", "esx": "modDoorR", "qbcore": "modKit47"},
    "mod49": {"ox": "modLightbar", "esx": "modLightbar", "qbcore": "modKit49"},
    "paintType1": {"ox": "paintType1", "esx": "paintType1"},
    "paintType2": {"ox": "paintType2", "esx": "paintType2"},
    "lockState": {"ox": "lockState"},
    "paintFade": {"esx": "paintFade"},
    "roofState": {"esx": "roofState"},
}
SWITCHES = {
    "modTurbo": dict.fromkeys(("ox", "esx", "qbcore"), "modTurbo"),
    "modSmokeEnabled": dict.fromkeys(("ox", "esx", "qbcore"), "modSmokeEnabled"),
    "modXenon": dict.fromkeys(("ox", "esx", "qbcore"), "modXenon"),
    "mod17": {"ox": "modNitrous", "esx": "modNitrous", "qbcore": "modKit17"},
    "mod19": {"ox": "modSubwoofer", "esx": "modSubwoofer", "qbcore": "modKit19"},
    "mod21": {"ox": "modHydraulics", "esx": "modHydraulics", "qbcore": "modKit21"},
    "customTyresFront": {"ox": "modCustomTiresF", "esx": "modCustomFrontWheels", "qbcore": "modCustomTiresF"},
    "customTyresBack": {"ox": "modCustomTiresR", "esx": "modCustomBackWheels", "qbcore": "modCustomTiresR"},
    "tyresCanBurst": {"ox": "bulletProofTyres", "esx": "tyresCanBurst"},  # ox_lib stores "can burst" under this name, on purpose
    "driftTyres": {"ox": "driftTyres", "esx": "driftTyres"},
}
NUMBERS = {"ox": {"modNitrous", "modSubwoofer"}, "qbcore": {"modKit17", "modKit19", "modKit21"}, "esx": set()}  # read with GetVehicleMod: -1 is none
COLOURS = ("color1", "color2", "neonColor", "tyreSmokeColor")
# A field with this value says nothing about the car, so losing it is no loss.
NOTHING = {"tyresCanBurst": True, "driftTyres": False, "paintType1": 0, "paintType2": 0, "paintFade": 0, "roofState": 0, "lockState": 1}


def detect(props: dict) -> str:
    hits = {f: len(TELLING[f] & props.keys()) for f in TELLING}
    best = max(hits, key=hits.get)
    return best if hits[best] and list(hits.values()).count(hits[best]) == 1 else ""


def unclear(props: dict) -> list[str]:
    """Fields whose meaning depends on the format, in properties that do not show theirs."""
    return sorted(MEANS_DIFFERENT & props.keys()) if not detect(props) else []


# ---- values -------------------------------------------------------------------------------------------------------------------

def _on(v) -> bool:
    """A BOOL as natives and JSON deliver it: true or 1, false or 0."""
    return isinstance(v, (int, float)) and v > 0


def _indexed(v) -> dict[int, object]:
    """{index: value} of a Lua table after JSON: an object with text keys, or a list that starts at 1."""
    if isinstance(v, list):
        return {i + 1: x for i, x in enumerate(v) if x is not None}
    return {int(k): x for k, x in v.items() if str(k).lstrip("-").isdigit()} if isinstance(v, dict) else {}


def _colour(v):
    """A paint number, or [r, g, b] from a list or from table.pack, which JSON turns into {"1": r, "2": g, "3": b, "n": 3}."""
    if isinstance(v, (list, dict)):
        got = _indexed(v)
        return [got[i] for i in (1, 2, 3)] if all(i in got for i in (1, 2, 3)) else None
    return v


def _text_keys(d: dict) -> dict:
    return {str(k): v for k, v in sorted(d.items())}


# ---- one car --------------------------------------------------------------------------------------------------------------------

def read(props: dict, fmt: str) -> dict:
    """The car these properties describe, in names of our own."""
    left = {k: v for k, v in props.items() if v is not None}
    car: dict = {}
    for ours, names in RENAMED.items():
        if names.get(fmt) in left:
            car[ours] = left.pop(names[fmt])
    for ours, names in SWITCHES.items():
        if names.get(fmt) in left:
            value = left.pop(names[fmt])
            car[ours] = value >= 0 if names[fmt] in NUMBERS[fmt] and type(value) in (int, float) else _on(value)
    if isinstance(left.get("model"), str):
        left["model"] = signed32(joaat(left["model"]))
    if isinstance(left.get("plate"), str):
        left["plate"] = left["plate"].strip()
    for k in COLOURS:
        if k in left:
            value = _colour(left.pop(k))
            if value is not None:
                car[k] = value
    if "neonEnabled" in left:
        lights = _indexed(left.pop("neonEnabled"))
        car["neonEnabled"] = [_on(lights.get(i)) for i in (1, 2, 3, 4)]
    if "extras" in left:
        # ox_lib turns an extra off for the number 1 only, the others for false only
        car["extras"] = {i: x is True or x != 1 if fmt == "ox" else x is not False for i, x in _indexed(left.pop("extras")).items()}
    _livery(left, car, fmt)
    _damage(left, car, fmt)
    if fmt == "qbcore" and isinstance(left.get("xenonColor"), (list, dict)):
        car["xenonCustom"] = _colour(left.pop("xenonColor"))
    if fmt == "esx":
        custom, on = left.pop("customXenonColor", None), left.pop("customXenonColorEnabled", None)
        if custom is not None and on is not False:
            car["xenonCustom"] = _colour(custom)
    return {**left, **car}


def _livery(left: dict, car: dict, fmt: str) -> None:
    """Two things are called livery: tuning slot 48, and the liveries in the car's textures. -1 is none of either."""
    kit, paint = left.pop("modLivery", None), left.pop("livery", None)
    if fmt == "ox":
        got = {"mod48": kit, "livery": paint}
    elif fmt == "esx":
        got = {"mod48": left.pop("modLiveryIndex", kit), "livery": kit if paint is None else paint}
    else:
        got = {"mod48": kit, "livery": kit}  # the setter uses the one number for both
    car.update({k: v for k, v in got.items() if v is not None})


def _damage(left: dict, car: dict, fmt: str) -> None:
    def broken(name, wrong=True):
        return sorted(i for i, x in _indexed(left.pop(name, None)).items() if _on(x) == wrong)
    if fmt == "ox":
        for ours, name in (("brokenDoors", "doors"), ("brokenWindows", "windows")):
            if name in left:
                car[ours] = sorted(_indexed(left.pop(name)).values())
        if "tyres" in left:
            car["tyres"] = _indexed(left.pop("tyres"))
        return
    esx = fmt == "esx"
    for ours, name, wrong in (("brokenDoors", "doorsBroken" if esx else "doorStatus", True),
                              ("brokenWindows", "windowsBroken" if esx else "windowStatus", esx)):
        if name in left:
            car[ours] = broken(name, wrong)
    burst, flat, gone = ("tyreBurst", "tyreBurstComplete", "wheelsBroken") if esx else ("tireBurstState", "tireBurstCompletely", "")
    if {burst, flat, gone} & left.keys():
        tyres = dict.fromkeys(broken(burst), 1)
        tyres.update(dict.fromkeys(broken(flat), 2))
        tyres.update(dict.fromkeys(broken(gone), 3))
        car["tyres"] = tyres
    health = _indexed(left.pop("wheelHealth" if esx else "tireHealth", None))
    if health:
        car["wheelHealth"] = health
    if esx and any(_indexed(left.get("doorsAngleRatio")).values()):
        car["openDoors"] = _indexed(left["doorsAngleRatio"])
    left.pop("doorsAngleRatio", None)


def write(car: dict, fmt: str) -> dict:
    """Properties for a format's own setter."""
    car = dict(car)
    out: dict = {}
    for table in (RENAMED, SWITCHES):
        for ours, names in table.items():
            value = car.pop(ours, None)
            if value is not None and fmt in names:
                name = names[fmt]
                number = name in NUMBERS[fmt] and name != "modSubwoofer"  # which ox_lib reads as a number and sets as a switch
                out[name] = (0 if value else -1) if number else value
    if "extras" in car:
        out["extras"] = _text_keys({i: (0 if on else 1) if fmt == "ox" else on for i, on in car.pop("extras").items()})
    kit, paint = car.pop("mod48", None), car.pop("livery", None)
    either = paint if kit in (None, -1) and paint is not None else kit
    names = {"ox": {"modLivery": kit, "livery": paint}, "qbcore": {"modLivery": either},
             "esx": {"modLivery": either, "modLiveryIndex": kit, "livery": paint}}
    out.update({k: v for k, v in names[fmt].items() if v is not None})
    custom = car.pop("xenonCustom", None)
    if custom and fmt == "qbcore":
        car["xenonColor"] = custom
    elif fmt == "esx":
        out.update({"customXenonColor": custom, "customXenonColorEnabled": True} if custom else {})
    doors, windows, tyres, health = (car.pop(k, None) for k in ("brokenDoors", "brokenWindows", "tyres", "wheelHealth"))
    opened = car.pop("openDoors", None)
    if fmt == "ox":
        found = {"doors": doors, "windows": windows, "tyres": None if tyres is None else _text_keys(tyres)}
        out.update({k: v for k, v in found.items() if v is not None})
        return {**car, **out}
    esx = fmt == "esx"
    if doors is not None:
        out["doorsBroken" if esx else "doorStatus"] = {str(i): i in doors for i in range(6)}
    if windows is not None:
        out["windowsBroken" if esx else "windowStatus"] = {str(i): (i in windows) == esx for i in range(8)}
    if tyres is not None:
        wheels = sorted({*range(8 if esx else 6), *tyres})
        out["tyreBurst" if esx else "tireBurstState"] = {str(i): tyres.get(i, 0) > 0 for i in wheels}
        out["tyreBurstComplete" if esx else "tireBurstCompletely"] = {str(i): tyres.get(i, 0) > 1 for i in wheels}
        if esx:
            out["wheelsBroken"] = {str(i): tyres.get(i) == 3 for i in wheels if i < 8}
    if health is not None:
        out["wheelHealth" if esx else "tireHealth"] = _text_keys(health)
    if opened and esx:
        out["doorsAngleRatio"] = _text_keys(opened)
    return {**car, **out}


def _called(ours: str, fmt: str) -> str:
    """The name a field of ours has in a format, for messages."""
    known = {**RENAMED, **SWITCHES, "mod48": dict.fromkeys(FORMAT.values(), "modLivery"), "openDoors": {"esx": "doorsAngleRatio"},
             "xenonCustom": {"esx": "customXenonColor", "qbcore": "xenonColor"}, "wheelHealth": {"esx": "wheelHealth", "qbcore": "tireHealth"}}
    return known.get(ours, {}).get(fmt, ours)


def _says_nothing(name: str, value) -> bool:
    if name in ("mod48", "livery"):
        return value == -1
    if name == "wheelHealth":
        return all(isinstance(v, (int, float)) and v >= 1000 for v in value.values())
    return name in NOTHING and value == NOTHING[name]


def convert(props: dict, old: str, new: str) -> tuple[dict, dict]:
    """The same car in another format, read back: what differs then is lost."""
    if not isinstance(props, dict):
        raise ForgeError("vehicle properties are a JSON object", "give what the vehicle column holds: `vehicle` on ESX, `mods` on QBCore and Qbox")
    car = read(props, old)
    out = write(car, new)
    back = read(out, new)
    return out, {_called(k, old): v for k, v in car.items() if back.get(k) != v and not _says_nothing(k, v)}


# ---- rows of the owned-vehicle tables ----------------------------------------------------------------------------------------------

TABLES = {"esx": "owned_vehicles", "qbcore": "player_vehicles", "qbox": "player_vehicles", "ox": "vehicles", "nd": "nd_vehicles"}
PROPS_COLUMN = {"esx": "vehicle", "qbcore": "mods", "qbox": "mods", "ox": "data", "nd": "properties"}
SHOWN_BY = {"esx": {"owner", "vehicle", "stored"}, "qbcore": {"citizenid", "mods"}, "ox": {"vin", "data"}, "nd": {"properties", "impounded"}}
SEEN = {"esx": {"owner", "plate", "vehicle", "type", "stored", "parking", "pound"},
        "qbcore": {"id", "license", "citizenid", "vehicle", "hash", "mods", "plate", "garage", "fuel", "engine", "body", "state"},
        "ox": {"id", "plate", "vin", "owner", "model", "class", "data", "stored"},
        "nd": {"id", "owner", "plate", "properties", "stored", "impounded"}}
SEEN["qbox"] = SEEN["qbcore"]
# type of vehicles.meta -> the one CreateVehicleServerSetter takes; else automobile
NETWORK = {"BIKE": "bike", "BICYCLE": "bike", "BOAT": "boat", "HELI": "heli", "BLIMP": "heli", "PLANE": "plane", "SUBMARINE": "submarine",
           "TRAILER": "trailer", "TRAIN": "train"}
ESX_TYPE = {"boat": "boat", "submarine": "boat"}  # -> owned_vehicles.type; else car, and aircraft garages each ask for a word of their own
LONGEST_MODEL = {"esx": 60, "qbcore": 50, "qbox": 50, "ox": 20, "nd": 60}


def table_of(row: dict) -> str:
    """The framework this row comes from; player_vehicles belongs to QBCore and Qbox, its `mods` show which."""
    return next((fw for fw, columns in SHOWN_BY.items() if columns <= row.keys()), "")


def network_type(name: str) -> str:
    """The type a game vehicle is spawned with."""
    return NETWORK.get(data.model(name)["type"].replace("VEHICLE_TYPE_", ""), "automobile") if name in data.models() else "automobile"


def names_of(extra=()) -> dict[int, str]:
    """{hash: model name} of the game's vehicles and any others."""
    return {signed32(joaat(n)): n for n in (*data.models(), *(x.lower() for x in extra))}


def _json(value, column: str) -> dict:
    if isinstance(value, dict):
        return value
    try:
        got = json.loads(value or "{}")
    except (TypeError, ValueError):
        raise ForgeError(f"`{column}` is not JSON", "export the table again without shortening long texts")
    return got if isinstance(got, dict) else {}


def _number(value, default=0):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _read_row(row: dict, fw: str) -> dict:
    row = {k: None if v in ("NULL", "") else v for k, v in row.items()}
    props = _json(row.get(PROPS_COLUMN[fw]), PROPS_COLUMN[fw])
    if fw == "ox":
        props = props.get("properties") or {}
        props = props if isinstance(props, dict) else {}
    car = {"owner": row.get("citizenid" if fw in ("qbcore", "qbox") else "owner"), "props": props,
           "plate": str(row.get("plate") or props.get("plate") or "").strip(),
           "model": {"qbcore": row.get("vehicle"), "qbox": row.get("vehicle"), "ox": row.get("model")}.get(fw)}
    stored = row.get("stored")
    if fw == "esx":
        car["garage"] = row.get("parking")
        car["where"] = "impound" if row.get("pound") else "garage" if _number(stored) else "out"
        car["impound"] = row.get("pound")
    elif fw == "ox":
        car["where"] = "out" if stored is None else "impound" if stored == "impound" else "garage"
        car["garage"] = stored if car["where"] == "garage" else None
    elif fw == "nd":
        car["where"] = "impound" if _number(row.get("impounded")) else "garage" if _number(stored) else "out"
    else:
        car["garage"] = row.get("garage")
        car["where"] = {0: "out", 2: "impound"}.get(_number(row.get("state"), 1), "garage")
        for ours, column in (("fuelLevel", "fuel"), ("engineHealth", "engine"), ("bodyHealth", "body")):
            if row.get(column) is not None and ours not in props:
                car["props"] = {**car["props"], ours: _number(row[column])}
    return car


def _vin(name: str, count: int) -> str:
    """As ox_core makes them: digit, two letters of the maker, two of the model, two random characters, the time in seconds."""
    make = (data.model(name).get("make") if name in data.models() else "") or "OX"
    return f"1{make[:2].upper():X<2}{name[:2].upper():X<2}0A{int(time.time()) - count:010d}"[:17]


def convert_row(row: dict, old: str, new: str, names: dict[int, str], assume: str = "", garage: str = "", count: int = 0) -> tuple[dict, str, dict]:
    """(row for the other framework's table, the format its properties had, what is lost). `names` comes from names_of, `assume` is
    the format of properties that do not show theirs, `count` keeps the VINs ox_core needs apart."""
    car = _read_row(row, old)
    fmt = detect(car["props"]) or assume
    if not fmt and unclear(car["props"]):
        raise ForgeError(f"{' and '.join(unclear(car['props']))} mean something else in each format, and nothing shows which one it is", "say --from")
    fmt = fmt or FORMAT[new]
    props, lost = convert(car["props"], fmt, FORMAT[new])
    if TABLES[old] == TABLES[new]:
        column = PROPS_COLUMN[new]
        return {**row, column: _dumps({"properties": props} if new == "ox" else props)}, fmt, lost
    name = str(car["model"]).lower() if car["model"] else names.get(_number(props.get("model"), None), "")
    if not name:
        raise ForgeError(f"no name for the model {props.get('model', '(none)')}",
                         "--models with the names of the added cars, or --server with their resources")
    if len(name) > LONGEST_MODEL[new]:
        raise ForgeError(f"the model name {name} is longer than {LONGEST_MODEL[new]} characters", "rename the model")
    plate = car["plate"]
    if not plate or len(plate) > 8:
        raise ForgeError(f"the plate {plate!r} is not 1 to 8 characters long", "the game cuts longer ones, and two cars would share it")
    where, garage = car["where"], garage or car.get("garage")
    if where == "garage" and not garage and new not in ("esx", "nd"):
        raise ForgeError("the row names no garage, and this framework finds a stored car by it", "--garage NAME puts the cars into one")
    props = {**props, "model": signed32(joaat(name)), "plate": plate}
    if new == "esx":
        out = {"owner": car["owner"], "plate": plate, "vehicle": _dumps(props), "type": ESX_TYPE.get(network_type(name), "car"),
               "stored": int(where == "garage" or bool(car.get("impound"))), "parking": garage if where == "garage" else None,
               "pound": car.get("impound")}
    elif new in ("qbcore", "qbox"):
        out = {"license": None, "citizenid": car["owner"], "vehicle": name, "hash": str(props["model"]), "mods": _dumps(props),
               "plate": plate, "garage": garage,
               "fuel": _number(props.get("fuelLevel"), 100), "engine": props.get("engineHealth", 1000), "body": props.get("bodyHealth", 1000),
               "state": {"out": 0, "garage": 1, "impound": 2}[where]}
    elif new == "ox":
        out = {"plate": plate, "vin": _vin(name, count), "owner": car["owner"], "model": name, "data": _dumps({"properties": props}),
               "stored": {"out": None, "garage": garage, "impound": "impound"}[where]}
    else:
        out = {"owner": car["owner"], "plate": plate, "properties": _dumps(props), "stored": int(where == "garage"),
               "impounded": int(where == "impound")}
    return out, fmt, lost


def _dumps(value) -> str:
    return json.dumps(value, separators=(",", ":"))
