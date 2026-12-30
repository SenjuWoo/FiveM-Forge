"""What the game's own vehicles look like: complete meta rows, handling, kit and siren ids, bones and model budgets.

    model("sultan")          -> the whole vehicles.meta item as plain data (see metas.py), plus dlc, label, make, txdParent
    handling("SULTAN")       -> the whole handling.meta item
    spread("fMass", "VC_SPORT") -> (5 %, median, 95 %) over the handling of that class
    find("Karin Sultan RS")  -> "sultanrs"
Tables: knowledge/data/vehicle_*.json; vehicle_base.json.gz is rebuilt by regen.py.
"""

from __future__ import annotations

import difflib
import gzip
import json
import re
from functools import lru_cache

from ..util import KNOWLEDGE, ForgeError, load_json

EXTRA = ("dlc", "label", "make", "txdParent")  # keys of a model row that are not fields of vehicles.meta
# first FiveM game build that has a DLC's cars; older packs are in every build
BUILDS = {
    "mpvinewood": 2060,
    "mpheist3": 2060,
    "mpsum": 2060,
    "mpheist4": 2189,
    "mptuner": 2372,
    "mpsecurity": 2545,
    "mpg9ec": 2612,
    "mpsum2": 2699,
    "mpchristmas3": 2802,
    "mp2023_01": 2944,
    "mp2023_02": 3095,
    "mp2024_01": 3258,
    "mp2024_02": 3407,
    "mp2025_01": 3570,
    "mp2025_02": 3751,
    "mp2026_01": 3889,
}
# vehicle type -> the sub handling the game expects
SUB_OF = {
    "VEHICLE_TYPE_CAR": "CCarHandlingData",
    "VEHICLE_TYPE_QUADBIKE": "CBikeHandlingData",
    "VEHICLE_TYPE_BIKE": "CBikeHandlingData",
    "VEHICLE_TYPE_BICYCLE": "CBikeHandlingData",
    "VEHICLE_TYPE_HELI": "CFlyingHandlingData",
    "VEHICLE_TYPE_PLANE": "CFlyingHandlingData",
    "VEHICLE_TYPE_BLIMP": "CFlyingHandlingData",
    "VEHICLE_TYPE_AUTOGYRO": "CFlyingHandlingData",
    "VEHICLE_TYPE_BOAT": "CBoatHandlingData",
    "VEHICLE_TYPE_TRAILER": "CTrailerHandlingData",
    "VEHICLE_TYPE_SUBMARINE": "CSubmarineHandlingData",
}


@lru_cache(1)
def base() -> dict:
    return json.loads(gzip.decompress((KNOWLEDGE / "data" / "vehicle_base.json.gz").read_bytes()))


@lru_cache(None)
def table(name: str) -> dict:
    """schema, fields, models, skeleton, dials, plans or kit."""
    return load_json(KNOWLEDGE / "data" / f"vehicle_{name}.json")


def _row(kind: str, name: str) -> dict:
    t = base()[kind]
    return {k: v for k, v in {**t["defaults"], **t["rows"][name]}.items() if v is not None}


def models() -> dict:
    return base()["models"]["rows"]


def handlings() -> dict:
    return base()["handling"]["rows"]


@lru_cache(None)
def model(name: str) -> dict:
    return _row("models", name.lower())


@lru_cache(None)
def handling(name: str) -> dict:
    return _row("handling", name.upper())


def min_build(name: str) -> int | None:
    return BUILDS.get(model(name).get("dlc", "").replace("_g9ec", ""))


def find(name: str) -> str:
    """A vanilla model from its spawn name or the name players know."""
    want = name.strip().lower()
    if want in models():
        return want
    plain = re.sub(r"[^a-z0-9]", "", want)
    named = {}
    for m in models():
        row = model(m)
        for text in (row["label"], row["make"] + row["label"]):
            named.setdefault(re.sub(r"[^a-z0-9]", "", text.lower()), m)
    if plain and plain in named:
        return named[plain]
    near = difflib.get_close_matches(want, models(), 4, 0.6) or [named[n] for n in difflib.get_close_matches(plain, named, 4, 0.6)]
    raise ForgeError(
        f"no game vehicle is called {name!r}", f"did you mean {', '.join(dict.fromkeys(near))}?" if near else "use a spawn name such as sultan"
    )


def dials(style: str | None) -> dict | None:
    """A style of gauges from SULTAN, vdt_sultan or a word of its description: {style, texture, words, size, area}."""
    if not style:
        return None
    known, want = table("dials")["styles"], re.sub(r"^vdt_", "", style.strip().lower())
    key = "VDT_" + want.upper().replace(" ", "_").replace("-", "_")
    if key not in known:
        said = [k for k, v in known.items() if re.search(rf"\b{re.escape(want)}", v["words"].lower())]
        if len(said) != 1:
            rows = said or list(known)
            raise ForgeError(
                f"no gauges are called {style!r}",
                "use one of these: " + "; ".join(f"{k[4:].lower()} ({known[k]['words'].split(':')[0]})" for k in rows),
            )
        key = said[0]
    return {"style": key, **known[key]}


def plan(name: str | None) -> dict:
    """A body plan of the generated cars: {name, base, axles, top ...}."""
    known = table("plans")["plans"]
    want = re.sub(r"[^a-z0-9]+", " ", (name or "saloon").lower()).strip()
    for key, row in known.items():
        if want in (key, *row["names"]):
            return {"name": key, **row}
    raise ForgeError(f"no body plan is called {name!r}", "use one of these: " + "; ".join(f"{k} ({v['words']})" for k, v in known.items()))


def class_name(text: str) -> str:
    """VC_SPORT from sport, Sport or VC_SPORT."""
    want = "VC_" + re.sub(r"^vc_", "", text.strip().lower().replace(" ", "_").replace("-", "_")).upper()
    known = table("schema")["enums"]["eVehicleClass"]
    alias = {w: w.rstrip("S") for w in (want,) if w.rstrip("S") in known}
    want = want if want in known else alias.get(want, want)
    if want not in known:
        near = difflib.get_close_matches(want, known, 1, 0)
        raise ForgeError(f"no vehicle class {text!r}", f"closest: {near[0][3:].lower()}; all: {', '.join(k[3:].lower() for k in known)}")
    return want


@lru_cache(None)
def class_handlings(vclass: str) -> tuple[str, ...]:
    """Handling ids used by the vehicles of a class."""
    return tuple(dict.fromkeys(m["handlingId"].upper() for m in map(model, models()) if m["vehicleClass"].replace("COMPACTS", "COMPACT") == vclass))


def users(handling_id: str) -> list[str]:
    return [m for m in models() if model(m)["handlingId"].upper() == handling_id.upper()]


@lru_cache(1)
def layout_types() -> dict[str, set[str]]:
    """Layout name -> the vehicle types the game uses it for."""
    out: dict[str, set[str]] = {}
    for m in map(model, models()):
        out.setdefault(m.get("layout", ""), set()).add(m["type"])
    return out


@lru_cache(None)
def values(field: str) -> frozenset[str]:
    """Every value the game's vehicles have in a field, upper case."""
    return frozenset(model(m).get(field, "").upper() for m in models())


@lru_cache(1)
def label_keys() -> set[str]:
    """Text keys of names and makes that the game itself has."""
    return {m.get(k, "").upper() for m in map(model, models()) for k in ("gameName", "vehicleMakeName")}


@lru_cache(1)
def audio_names() -> set[str]:
    """Engine sounds of the game: every model name plus what audioNameHash names."""
    return set(models()) | {model(m).get("audioNameHash", "").lower() for m in models()}


def number(row: dict, field: str) -> float | None:
    v = row.get(field + "=")
    return float(v) if v is not None else None


@lru_cache(None)
def spread(field: str, vclass: str) -> tuple[float, float, float] | None:
    values = sorted(v for h in class_handlings(vclass) if (v := number(handling(h), field)) is not None)
    if not values:
        return None

    def at(p):
        i = p * (len(values) - 1)
        lo = values[int(i)]
        return round(lo + (values[min(int(i) + 1, len(values) - 1)] - lo) * (i - int(i)), 4)

    return at(0.05), at(0.5), at(0.95)


@lru_cache(1)
def drift_medians() -> dict[str, float]:
    """The game's own drift cars (DRIFT*): the recipe to copy."""
    rows = [handling(h) for h in handlings() if h.startswith("DRIFT")]
    out = {}
    for key in rows[0]:
        if key.endswith("="):
            values = sorted(float(r[key]) for r in rows if key in r)
            out[key[:-1]] = values[len(values) // 2]
    return out
