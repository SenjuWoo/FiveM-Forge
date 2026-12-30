"""What a vehicle that is made from a mesh, or from nothing, is meant to be: car, bike, trailer or boat, its body plan, the game vehicle behind it.

choose(None, "suv", None, own=False)       -> Choice(base="baller2", options={"kind": "car", "dials": "VDT_CAVALCADE"})
choose(None, None, "motorbike", own=True)  -> Choice(base="bati", options={"kind": "bike", "dials": "VDT_SPORTBK"})
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..util import ForgeError
from . import convert, data

# kind -> (what people call it, the game vehicle it starts from)
OTHERS = {
    "bike": (("bike", "motorbike", "motorcycle", "motorrad", "moto"), "bati"),
    "trailer": (("trailer", "flatbed trailer", "anhaenger", "anhänger", "remolque"), "trailersmall"),
    "boat": (("boat", "motorboat", "motor boat", "boot", "barco", "lancha"), "suntrap"),
}
PLAN_OF_CLASS = {
    "VC_COMPACT": "hatch",
    "VC_COMPACTS": "hatch",
    "VC_COUPE": "coupe",
    "VC_SPORT": "coupe",
    "VC_SPORT_CLASSIC": "coupe",
    "VC_SUPER": "super",
    "VC_MUSCLE": "muscle",
    "VC_SUV": "suv",
    "VC_OFF_ROAD": "pickup",
    "VC_VAN": "van",
    "VC_COMMERCIAL": "truck",
    "VC_INDUSTRIAL": "truck",
}
KIND_OF_CLASS = {"VC_MOTORCYCLE": "bike", "VC_BOAT": "boat"}
# no body plan, but the game has one to copy
COPY = {
    "bus": ("bus", "autobus", "city bus"),
    "coach": ("coach", "reisebus"),
    "stratum": ("estate", "wagon", "station wagon", "kombi", "station", "ranchera"),
    "zion2": ("convertible", "cabrio", "cabriolet", "roadster", "descapotable"),
    "rhino": ("tank", "panzer", "tanque"),
    "blazer": ("quad", "atv", "quadbike"),
    "maverick": ("helicopter", "heli", "chopper", "hubschrauber", "helicoptero"),
    "luxor": ("plane", "jet", "airplane", "aircraft", "flugzeug", "avion"),
    "bmx": ("bicycle", "fahrrad", "bicicleta"),
}
BY_HAND = "helicopters, aircraft, tanks, quads and bicycles are not built from a mesh yet: start from a copy of the game's own"


@dataclass
class Choice:
    base: str  # the game vehicle that gives layout, cameras, handling
    options: dict = field(default_factory=dict)  # for convert.build


def kind_named(text: str) -> tuple[str, str | None]:
    """(kind, body plan) from a word for a kind of vehicle."""
    want = re.sub(r"[^\w]+", " ", text.lower()).strip()
    for kind, (names, _) in OTHERS.items():
        if want in names:
            return kind, None
    for name, names in COPY.items():
        if want in names:
            raise ForgeError(
                f"the forge does not draw a {want} itself",
                f"start from the game's {name} under a name of your own",
                next=f"fivemforge vehicle new my{name} {name}",
            )
    try:
        return "car", data.plan(want)["name"]
    except ForgeError as e:
        raise ForgeError(str(e), f"{e.fix}; {'; '.join(OTHERS)}") from None


def choose(like: str | None, vclass: str | None, body: str | None, own: bool) -> Choice:
    """`own` = there is no model, the forge draws the vehicle itself."""
    base = data.find(like) if like else None
    vclass = data.class_name(vclass) if vclass else None
    kind, plan = kind_named(body) if body else (None, None)
    if base:
        of_base = convert.KINDS.get(data.model(base)["type"])
        if of_base is None:
            raise ForgeError(f"{base} is a {data.model(base)['type'][13:].lower()}", BY_HAND, next=f"fivemforge vehicle new my{base} {base}")
        if kind and kind != of_base:
            raise ForgeError(f"--body {body} and --like {base} do not fit together", f"{base} is a {of_base}; leave one of the two out")
        kind = of_base
    kind = kind or KIND_OF_CLASS.get(vclass or "", "car")
    if kind != "car":
        base = base or OTHERS[kind][1]
        return Choice(base, {"kind": kind, "dials": style(base)})
    plan = plan or PLAN_OF_CLASS.get(vclass or (data.model(base)["vehicleClass"] if base else ""), "saloon")
    row = data.plan(plan)
    base = base or ("police" if vclass == "VC_EMERGENCY" else row["base"])
    return Choice(base, {"kind": "car", "dials": style(base) or "VDT_" + row["dials"], **({"plan": plan} if own else {})})


def style(base: str) -> str | None:
    """The gauges of the game vehicle, when the forge knows the texture they are drawn into."""
    now = data.model(base).get("dashboardType")
    return now if now in data.table("dials")["styles"] else None


def fits(base: str, model) -> list[str]:
    """What a player will notice when this model takes the place of a game vehicle: the game keeps its own data about it."""
    out = []
    seats = [b for b in data.base()["layouts"].get(data.model(base).get("layout", ""), []) if b not in model.bones]
    if seats:
        out.append(
            f"the game seats people of a {base} on {', '.join(seats)}, and the new model has no such bone: --metas and a --like with fewer seats"
        )
    kits = [k for k in data.base()["variations"].get(base, {}).get("kits", []) if not k.startswith("0_")]
    if kits:
        out.append(f"{base} has tuning parts of its own ({', '.join(kits)}): made for the old shape, they will not fit the new one")
    return out
