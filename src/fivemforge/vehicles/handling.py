"""handling.meta: read, explain, tune, judge and write entries.

    e = Entry(data.handling("SULTAN"))          # a game car
    e = entries(metas.load("handling.meta"))[0] # an entry of a file; e.write_back() edits the file in place
    e.num("fMass"); e.change("fCamberFront", -0.05); e.flags("strHandlingFlags")
    performance(e) -> {"top_speed": 186.4, "zero_to_100": 3.9}

Maths: the top speed is the game's own estimate (GetVehicleModelEstimatedMaxSpeed), reproduced exactly for 599 drag-limited vehicles. The 0-100
time is a simulation with the known first and last gear (3.33 and 0.90), gears spaced evenly in speed, the torque fall above 80 % revs and the shift
time 0.9 / rate. It ranks cars and shows what a change does; the stopwatch in the dev resource gives the real number.
"""

from __future__ import annotations

import copy
import difflib
import math
import re

from ..util import ForgeError
from . import data, metas

G = 9.8
FLAG_FIELDS = ("strModelFlags", "strHandlingFlags", "strDamageFlags", "strAdvancedFlags")
AXES = {"x": 0, "y": 1, "z": 2}

# What a style means: field -> (low, high); a value inside the range stays. Drift copies the game's own DRIFT* cars.
STYLES = {
    "realistic": {
        "fInitialDriveForce": (0.18, 0.28),
        "fInitialDriveMaxFlatVel": (120, 145),
        "fBrakeForce": (0.6, 0.8),
        "fBrakeBiasFront": (0.60, 0.65),
        "fTractionCurveMax": (1.9, 2.2),
        "fTractionCurveMin": (1.6, 1.9),
        "fTractionCurveLateral": (20, 23),
        "fLowSpeedTractionLossMult": (1.0, 1.4),
        "fSuspensionForce": (1.6, 2.2),
        "fAntiRollBarForce": (0.4, 0.8),
        "vecCentreOfMassOffset.z": (0, 0.1),
    },
    "arcade": {
        "fInitialDriveForce": (0.32, 0.38),
        "fInitialDriveMaxFlatVel": (150, 165),
        "fBrakeForce": (0.9, 1.1),
        "fBrakeBiasFront": (0.48, 0.52),
        "fTractionCurveMax": (2.5, 2.75),
        "fTractionCurveMin": (2.35, 2.6),
        "fLowSpeedTractionLossMult": (0, 0.8),
        "fAntiRollBarForce": (0.8, 1.0),
        "vecCentreOfMassOffset.z": (-0.1, 0),
    },
    "grip": {
        "fTractionCurveMax": (2.6, 2.75),
        "fTractionCurveMin": (2.45, 2.6),
        "fTractionCurveLateral": (20, 22.5),
        "fLowSpeedTractionLossMult": (0, 0.5),
        "fTractionBiasFront": (0.48, 0.495),
        "fBrakeForce": (0.95, 1.1),
        "fAntiRollBarForce": (0.8, 1.0),
        "vecCentreOfMassOffset.z": (-0.1, 0),
    },
    "race": {
        "fInitialDriveForce": (0.36, 0.42),
        "nInitialDriveGears": (6, 7),
        "fClutchChangeRateScaleUpShift": (5, 8),
        "fClutchChangeRateScaleDownShift": (5, 8),
        "fInitialDriveMaxFlatVel": (158, 170),
        "fBrakeForce": (1.1, 1.3),
        "fBrakeBiasFront": (0.45, 0.5),
        "fTractionCurveMax": (2.75, 2.85),
        "fTractionCurveMin": (2.6, 2.75),
        "fTractionCurveLateral": (20, 22),
        "fLowSpeedTractionLossMult": (0, 0.3),
        "fSuspensionForce": (2.6, 3.2),
        "fSuspensionRaise": (0, 0),
        "fAntiRollBarForce": (0.9, 1.1),
        "vecCentreOfMassOffset.z": (-0.15, -0.05),
    },
    "drag": {
        "fInitialDriveForce": (0.6, 1.0),
        "nInitialDriveGears": (4, 6),
        "fInitialDriveMaxFlatVel": (180, 220),
        "fInitialDragCoeff": (4, 6),
        "fDriveBiasFront": (0, 0),
        "fTractionCurveMax": (2.8, 3.0),
        "fTractionCurveMin": (2.6, 2.8),
        "fTractionCurveLateral": (15, 18),
        "fLowSpeedTractionLossMult": (0, 0.3),
        "vecCentreOfMassOffset.y": (-0.2, -0.1),
        "vecCentreOfMassOffset.z": (-0.15, -0.05),
        "fSuspensionRaise": (0, 0),
    },
    "offroad": {
        "fInitialDriveForce": (0.22, 0.30),
        "fInitialDriveMaxFlatVel": (120, 135),
        "fTractionLossMult": (0, 0.3),
        "fTractionCurveMax": (2.0, 2.2),
        "fTractionCurveMin": (1.8, 2.0),
        "fSuspensionForce": (1.5, 2.5),
        "fSuspensionUpperLimit": (0.15, 0.25),
        "fSuspensionLowerLimit": (-0.25, -0.15),
        "fDriveBiasFront": (0.3, 0.5),
        "vecCentreOfMassOffset.z": (-0.3, -0.1),
    },
    "heavy": {
        "fMass": (6000, 20000),
        "fInitialDriveForce": (0.10, 0.18),
        "nInitialDriveGears": (4, 6),
        "fInitialDriveMaxFlatVel": (90, 120),
        "fBrakeForce": (0.2, 0.35),
        "fTractionCurveMax": (1.5, 1.7),
        "fTractionCurveMin": (1.3, 1.5),
        "fSteeringLock": (32, 42),
        "vecCentreOfMassOffset.z": (-0.5, -0.2),
        "fCollisionDamageMult": (0.2, 0.5),
    },
}
STYLE_FLAGS = {
    "offroad": {"strHandlingFlags": ["HF_TYRES_CAN_CLIP", "HF_TYRES_RAISE_SIDE_IMPACT_THRESHOLD"]},
    "drift": {
        "strHandlingFlags": ["HF_TYRES_CAN_CLIP"],
        "strAdvancedFlags": ["CF_ASSIST_TRACTION_CONTROL", "CF_FIX_OLD_BUGS", "CF_REDUCE_BODY_ROLL_WITH_SUSPENSION_MODS"],
    },
}
DRIFT_FIELDS = (
    "fInitialDragCoeff",
    "fDriveBiasFront",
    "fInitialDriveForce",
    "fClutchChangeRateScaleUpShift",
    "fClutchChangeRateScaleDownShift",
    "fInitialDriveMaxFlatVel",
    "fBrakeForce",
    "fBrakeBiasFront",
    "fHandBrakeForce",
    "fSteeringLock",
    "fTractionCurveMax",
    "fTractionCurveMin",
    "fTractionCurveLateral",
    "fLowSpeedTractionLossMult",
    "fTractionBiasFront",
    "fSuspensionForce",
    "fAntiRollBarForce",
    "fAntiRollBarBiasFront",
)
DRIVES = {"rwd": 0.0, "fwd": 1.0, "awd": 0.5}
WHOLE = re.compile(r"[iu]\d+")  # the schema's kinds of whole numbers: gears are a u8, monetary value a u32


class Entry:
    """One <Item type="CHandlingData">."""

    def __init__(self, row: dict, node: metas.Node | None = None, meta: metas.Meta | None = None):
        self.row, self.node, self.meta = copy.deepcopy(row), node, meta
        self.before = copy.deepcopy(self.row)

    @property
    def name(self) -> str:
        return self.row.get("handlingName", "")

    # -- lookup: a field name finds its key in the main block or in a sub handling
    def subs(self, row=None) -> list[dict]:
        items = (row or self.row).get("SubHandlingData")
        return [s for s in items if isinstance(s, dict) and s.get("!", "NULL") != "NULL"] if isinstance(items, list) else []

    def _blocks(self, row=None):
        return [row or self.row, *self.subs(row)]

    def _slot(self, field: str, row=None) -> tuple[dict, str] | None:
        want = field.lower()
        for block in self._blocks(row):
            for key in block:
                if key.rstrip("=@").lower() == want:
                    return block, key
        return None

    def raw(self, field: str, row=None) -> str | None:
        slot = self._slot(field, row)
        return slot[0][slot[1]] if slot else None

    def num(self, field: str, default: float = 0.0) -> float:
        name, _, axis = field.partition(".")
        v = self.raw(name)
        if v is None or not isinstance(v, str):
            return default
        parts = v.split()
        try:
            return float(parts[AXES[axis]] if axis else parts[0])
        except (ValueError, IndexError):
            return default

    def flags(self, field: str) -> list[str]:
        value = metas.hex_flags(self.raw(field) or "0") or 0
        known = {b: n for b, n, _ in data.table("fields")["flags"][field]}
        return [known.get(b, f"bit {b}") for b in range(32) if value >> b & 1]

    # -- change
    def change(self, field: str, value) -> None:
        """`field` as spelled in the file, a vector part (vecCentreOfMassOffset.z), or a flag field with a list of names."""
        name, _, axis = field.partition(".")
        kind, owner = field_kind(name)
        slot = self._slot(name)
        if slot is None:
            block = self.row if owner == "CHandlingData" else next((s for s in self.subs() if s["!"] == owner), None)
            if block is None:
                have = ", ".join(s["!"] for s in self.subs()) or "none"
                raise ForgeError(
                    f"{self.name} has no {owner}, so {name} has no place", f"sub handling here: {have}; start from a vehicle of the right type"
                )
            key = name if kind in ("s", "flags") else name + ("@" if kind == "v3" else "=")
            _insert(block, key, owner)
            slot = block, key
        block, key = slot
        if kind == "flags":
            block[key] = f"{_flag_value(name, value):X}"
        elif kind == "v3":
            parts = (block.get(key) or "0.0 0.0 0.0").split() if axis else None
            if axis:
                parts[AXES[axis]] = metas.fmt(float(value))
            else:
                parts = [metas.fmt(float(v)) for v in (value.split(",") if isinstance(value, str) else value)]
                if len(parts) != 3:
                    raise ForgeError(f"{name} needs three numbers", f"{name}=0,0.05,-0.1")
            block[key] = " ".join(parts)
        elif kind == "s":
            block[key] = str(value)
        else:
            number = _number(name, value)
            if WHOLE.fullmatch(kind) and number != int(number):
                raise ForgeError(f"{name} is a whole number, not {value}", f"{name}={round(number)}")
            block[key] = str(int(number)) if WHOLE.fullmatch(kind) else metas.fmt(float(number))

    def changes(self) -> list[tuple[str, str, str]]:
        """(field, before, after) of everything that differs."""
        out = []
        old = [self.before, *self.subs(self.before)]
        for i, block in enumerate(self._blocks()):
            was = old[i] if i < len(old) else {}
            for key, value in block.items():
                if key != "SubHandlingData" and value != was.get(key):
                    out.append((key.rstrip("=@"), was.get(key), value))
        return out

    # -- output
    def patch(self) -> str:
        """The changed elements as XML, to paste over the old lines."""
        keys, out = {f for f, _, _ in self.changes()}, []
        for i, block in enumerate(self._blocks()):
            lines = [metas.render(k, v) for k, v in block.items() if k.rstrip("=@") in keys]
            out += [f"<!-- in SubHandlingData, {block['!']} -->"] * bool(i and lines) + lines
        return "\n".join(out)

    def item(self, indent: int = 0) -> str:
        return metas.render("Item", self.row, indent)

    def write_back(self) -> None:
        """Queue the changes as edits of the file this entry came from."""
        blocks = [self.node, *[i for i in self.node.items("SubHandlingData") if i.attrs.get("type", "NULL") != "NULL"]]
        old = [self.before, *self.subs(self.before)]
        for i, block in enumerate(self._blocks()):
            last = None
            for key, value in block.items():
                if key in ("!", "SubHandlingData"):
                    continue
                name = key.rstrip("=@")
                node = blocks[i].get(name) or next((k for k in blocks[i] if k.tag.lower() == name.lower()), None)
                if node and value != old[i].get(key):
                    if key.endswith("@"):
                        self.meta.set_vector(node, [float(v) for v in value.split()])
                    else:
                        self.meta.set(node, value)
                elif not node and value != old[i].get(key):
                    self.meta.insert_after(last or blocks[i].kids[0], metas.render(key, value))
                last = node or last

    def live(self) -> list[str]:
        """The changes as client Lua for the car the player sits in."""
        out = []
        for field, _, value in self.changes():
            kind, owner = field_kind(field)
            if kind == "f":
                out.append(f"SetVehicleHandlingFloat(veh, '{owner}', '{field}', {value})")
            elif kind == "v3":
                out.append(f"SetVehicleHandlingVector(veh, '{owner}', '{field}', vector3({', '.join(value.split())}))")
            elif kind == "flags":
                out.append(f"SetVehicleHandlingInt(veh, '{owner}', '{field}', 0x{value})")
            elif WHOLE.fullmatch(kind):
                out.append(f"SetVehicleHandlingInt(veh, '{owner}', '{field}', {value})")
        return out


def _insert(block: dict, key: str, owner: str) -> None:
    """Put a new field where the game's schema has it."""
    order = list(data.table("schema")["structs"][owner])
    at = order.index(key.rstrip("=@"))
    keys = list(block)
    place = next((i for i, k in enumerate(keys) if k.rstrip("=@") in order and order.index(k.rstrip("=@")) > at), len(keys))
    items = list(block.items())
    block.clear()
    block.update([*items[:place], (key, ""), *items[place:]])


def field_kind(name: str) -> tuple[str, str]:
    """(type code, struct) of a handling field; an unknown name raises with the closest one."""
    structs = data.table("schema")["structs"]
    if name in FLAG_FIELDS:
        return "flags", "CCarHandlingData" if name == "strAdvancedFlags" else "CHandlingData"
    pool = {}
    for owner in (
        "CHandlingData",
        "CCarHandlingData",
        "CBikeHandlingData",
        "CFlyingHandlingData",
        "CBoatHandlingData",
        "CTrailerHandlingData",
        "CSubmarineHandlingData",
        "CSeaPlaneHandlingData",
        "CVehicleWeaponHandlingData",
        "CSpecialFlightHandlingData",
    ):
        for field, code in structs[owner].items():
            pool.setdefault(field, (code, owner))
    if name not in pool or pool[name][0].startswith(("[", "S:")):
        near = difflib.get_close_matches(name, pool, 3, 0.55) or [f for f in pool if name.lower() in f.lower()][:3]
        raise ForgeError(
            f"no single-value handling field {name!r}",
            f"closest: {', '.join(near)}" if near else "list them: fivemforge vehicle handling sultan --full",
        )
    code, owner = pool[name]
    return ("s" if code.startswith("e:") else code), owner


def _number(name: str, value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ForgeError(f"{name}: {value!r} is not a number", f"{name}=1.25") from None


def _flag_value(field: str, value) -> int:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        n = metas.hex_flags(value)
        if n is None:
            raise ForgeError(f"{field}: {value!r} is not hexadecimal", "flags are hex without 0x, for example 440010")
        return n
    return sum(1 << flag_bit(n)[1] for n in dict.fromkeys(value))


def flag_bit(name: str) -> tuple[str, int]:
    """(field, bit) of a handling flag by name, with or without its prefix."""
    want = name.strip().upper()
    names = {}
    for field, rows in data.table("fields")["flags"].items():
        for bit, full, _ in rows:
            names[full] = field, bit
    if want in names:
        return names[want]
    ends = [n for n in names if n.split("_", 1)[-1] == want]
    if len(ends) == 1:
        return names[ends[0]]
    near = ends or difflib.get_close_matches(want, names, 3, 0.5)
    raise ForgeError(f"no handling flag {name!r}", f"closest: {', '.join(near)}" if near else "list them: fivemforge vehicle handling sultan --full")


def entries(meta: metas.Meta) -> list[Entry]:
    if meta.kind != "handling":
        raise ForgeError(f"{meta.path.name} is not a handling file (its root is <{meta.root.tag}>)", "pass the handling.meta")
    return [Entry(metas.obj(n)[1], n, meta) for n in meta.items("HandlingData") if n.kids]


# ---- what the numbers do ------------------------------------------------------------------------------


def top_speed(force: float, drag: float, flat: float) -> float:
    """The game's own estimate in km/h: the speed where drag eats the drive force, but at most 1.2 x flat velocity."""
    a, b, c = drag * 1e-4, 0.02, 0.01 - G * force
    if c >= 0:
        return 0.0
    v = -c / b if a <= 0 else (-b + math.sqrt(b * b - 4 * a * c)) / (2 * a)
    return 3.6 * min(v, 1.2 * flat / 3.6)


def drag_for(force: float, top: float) -> float:
    v = top / 3.6
    return 1e4 * (G * force - 0.02 * v - 0.01) / (v * v)


def sprint(force, drag, flat, gears, shift, grip, driven, target=100.0) -> float | None:
    """Seconds from standstill to `target` km/h, or None when the car never gets there."""
    limit, gears = 1.2 * flat / 3.6, max(1, int(gears))
    speeds = [1 / 3.33 + (1 / 0.9 - 1 / 3.33) * i / (gears - 1) for i in range(gears)] if gears > 1 else [1 / 0.9]
    v = t = 0.0
    gear, wait, dt, goal = 0, 0.0, 0.01, target / 3.6
    while t < 60:
        revs = v / (limit * speeds[gear])
        pull = force / speeds[gear] * (1 if revs < 0.8 else 1 - 2 * (min(revs, 1) - 0.8)) if revs < 1 else 0.0
        if wait > 0:
            wait, pull = wait - dt, 0.0
        elif gear + 1 < gears:
            up = v / (limit * speeds[gear + 1])
            if pull <= force / speeds[gear + 1] * (1 if up < 0.8 else 1 - 2 * (up - 0.8)):
                gear, wait = gear + 1, 0.9 / max(shift, 0.05)
        a = min(pull, grip * driven) * G - drag * 1e-4 * v * v - 0.02 * v - 0.01
        v, t = max(0.0, v + a * dt), t + dt
        if v >= goal:
            return round(t, 2)
    return None


def driven_share(bias: float) -> float:
    """Part of the car's weight on driven wheels: half for two-wheel drive, all of it for four."""
    return 0.5 if bias < 0.1 or bias > 0.9 else 1.0


def performance(e: Entry, force: float | None = None, drag: float | None = None, flat: float | None = None) -> dict:
    force = e.num("fInitialDriveForce") if force is None else force
    drag = e.num("fInitialDragCoeff") if drag is None else drag
    flat = e.num("fInitialDriveMaxFlatVel") if flat is None else flat
    t = sprint(
        force,
        drag,
        flat,
        e.num("nInitialDriveGears", 1),
        e.num("fClutchChangeRateScaleUpShift", 1),
        e.num("fTractionCurveMax", 1),
        driven_share(e.num("fDriveBiasFront")),
    )
    return {"top_speed": round(top_speed(force, drag, flat), 1), "zero_to_100": t}


def kind_of(e: Entry) -> str:
    """car, bike, boat, air, trailer or submarine, from the sub handling."""
    types = {s["!"] for s in e.subs()}
    for name, kind in (
        ("CTrailerHandlingData", "trailer"),
        ("CFlyingHandlingData", "air"),
        ("CBoatHandlingData", "boat"),
        ("CSubmarineHandlingData", "submarine"),
        ("CBikeHandlingData", "bike"),
    ):
        if name in types and "CCarHandlingData" not in types:
            return kind
    return "car"


def aim(e: Entry, top: float | None = None, sprint_time: float | None = None) -> None:
    """Set drive force, drag and gear length so the car reaches `top` km/h and 0-100 in `sprint_time` seconds. What is not asked for stays as
    it was, as far as the other target allows it."""
    if kind_of(e) not in ("car", "bike"):
        raise ForgeError(
            f"{e.name} is not driven by its wheels: the forge cannot predict its speed",
            "change its force and test it: --set fThrust=*1.1 for aircraft, --set fInitialDriveForce=*1.1 for boats",
        )
    if top is not None and not 20 <= top <= 1100:
        raise ForgeError(f"{top:g} km/h is outside what the game can do", "20 to 1100 km/h")
    was, wish = performance(e), sprint_time
    speed = top or was["top_speed"]
    want = wish or (was["zero_to_100"] if speed > 100 else None)
    drag, flat = None, round(speed / 1.1, 1)

    def result(force):
        return performance(e, force, max(drag_for(force, speed), 0.0) if drag is None else drag, flat)["zero_to_100"]

    force = e.num("fInitialDriveForce")
    if want:
        steps = [0.02 * 1.08**i for i in range(60)]  # up to 1.9; past some force the drag for the same top speed eats the gain, so look at all of it
        hit, times = _first(steps, result, want)
        if hit is None and top is None:  # the top speed has to give
            drag, flat = e.num("fInitialDragCoeff"), e.num("fInitialDriveMaxFlatVel")
            hit, times = _first(steps, result, want)
        if hit is None and wish:
            best = min((t for t in times if t), default=None)
            raise ForgeError(
                f"0-100 in {wish:g} s is out of reach: at any power {e.name} needs {f'{best} s' if best else 'more than a minute'}",
                f"grip {e.num('fTractionCurveMax'):g} g on {driven_share(e.num('fDriveBiasFront')):.0%} of the weight and "
                f"{0.9 / max(e.num('fClutchChangeRateScaleUpShift', 1), 0.05):.2f} s per shift are the limit: "
                f"--drive awd, --set fTractionCurveMax=2.7 or "
                "--set fClutchChangeRateScaleUpShift=6",
            )
        if hit is not None:
            lo, hi = (steps[hit - 1] if hit else 0.0), steps[hit]
            for _ in range(20):
                mid = (lo + hi) / 2
                got = result(mid)
                lo, hi = (lo, mid) if got is not None and got <= want else (mid, hi)
            force = round(hi, 4)
    if drag is None:
        least = round(
            (0.02 * speed / 3.6 + 0.01 + 2e-4 * (speed / 3.6) ** 2) / G + 5e-5, 4
        )  # below it the car needs less air drag than any car of the game
        if force < least:
            force = least
            if wish and top:  # that much power is too quick, so it loses the time while shifting
                rates = [r for r in (e.num("fClutchChangeRateScaleUpShift", 1) * 0.97**i for i in range(150)) if r >= 0.8]
                for rate in rates:
                    e.change("fClutchChangeRateScaleUpShift", round(rate, 2))
                    if (slowest := result(force)) is None or slowest >= wish:
                        break
                else:
                    raise ForgeError(
                        f"{e.name} at {top:g} km/h needs a drive force of {least:g}, and with it 0-100 takes {result(least)} s at most, not {wish:g}",
                        f"--zero-to-100 {result(least)} or less, or a lower --top-speed",
                    )
        e.change("fInitialDragCoeff", round(drag_for(force, speed), 4))
    e.change("fInitialDriveMaxFlatVel", flat)
    e.change("fInitialDriveForce", force)


def _first(steps, result, want):
    """(index of the first force that is quick enough or None, times seen on the way)"""
    times = []
    for i, force in enumerate(steps):
        times.append(result(force))
        if times[-1] is not None and times[-1] <= want:
            return i, times
    return None, times


def apply_style(e: Entry, style: str) -> None:
    if kind_of(e) != "car":
        raise ForgeError(f"styles are made for cars; {e.name} is a {kind_of(e)}", "use --set, --top-speed and --zero-to-100")
    if style == "drift":
        medians = data.drift_medians()
        for field in DRIFT_FIELDS:
            e.change(field, medians[field])
    else:
        for field, (low, high) in STYLES[style].items():
            now = e.num(field)
            if not low <= now <= high:
                e.change(field, low if now < low else high)
    for field, names in STYLE_FLAGS.get(style, {}).items():
        if field != "strAdvancedFlags" or any(s["!"] == "CCarHandlingData" for s in e.subs()):
            e.change(field, [*[n for n in e.flags(field) if not n.startswith("bit ")], *names])


def set_text(e: Entry, text: str) -> None:
    """One --set: field=value, field=*1.1, field=+0.05, vecCentreOfMassOffset.z=-0.1, strHandlingFlags=20002."""
    m = re.fullmatch(r"\s*([\w.]+)\s*=\s*(.+?)\s*", text)
    if not m:
        raise ForgeError(f"--set {text!r}: expected field=value", "--set fBrakeForce=1.1 or --set fMass=*1.2")
    field, value = m[1], m[2]
    kind, _ = field_kind(field.partition(".")[0])
    if "." in field and (kind != "v3" or field.partition(".")[2] not in AXES):
        raise ForgeError(f"{field}: only vectors have parts", "vecCentreOfMassOffset.z=-0.1")
    if value[0] in "*+" and kind != "flags":
        now, by = e.num(field), _number(field, value[1:])
        value = now * by if value[0] == "*" else now + by
    e.change(field, value)


def set_flag(e: Entry, text: str) -> None:
    """One --flag: NAME or +NAME sets it, -NAME or no-NAME clears it."""
    off = text.startswith("-") or text.lower().startswith("no-")
    field, bit = flag_bit(re.sub(r"^(\+|-|no-)", "", text, flags=re.I))
    value = metas.hex_flags(e.raw(field) or "0") or 0
    e.change(field, value & ~(1 << bit) if off else value | 1 << bit)


def tune(
    e: Entry,
    style: str | None = None,
    drive: str | None = None,
    top: float | None = None,
    sprint_time: float | None = None,
    values=(),
    flags=(),
    want: str | None = None,
) -> list[dict]:
    """Everything `vehicle new` and `vehicle handling` can change, in the order in which it has to happen: single values come before the
    targets, because grip, gears and drive decide what a target needs. -> how the words in `want` were understood"""
    now, said = performance(e) if want and kind_of(e) in ("car", "bike") else {"top_speed": 0, "zero_to_100": None}, []
    if style:
        apply_style(e, style)
    if drive:
        e.change("fDriveBiasFront", DRIVES[drive])
    if want:
        from .wishes import apply  # it changes entries with the functions of this module

        said, targets = apply(e, want, now)
        top, sprint_time = top or targets["top"], sprint_time or targets["sprint_time"]
    for text in values:
        for one in re.split(r",(?=\s*[A-Za-z]\w+(?:\.\w)?\s*=)", text):
            set_text(e, one)
    for text in flags:
        for one in text.split(","):
            set_flag(e, one.strip())
    if top is not None or sprint_time is not None:
        aim(e, top, sprint_time)
    return said


# ---- judging --------------------------------------------------------------------------------------------


def review(e: Entry, vehicle_type: str | None = None) -> list[tuple[str, str, str, str]]:
    """(level, field, problem, fix). The entries of the game itself give no error and one warning (a bulldozer)."""
    out: list[tuple[str, str, str, str]] = []

    def say(level, field, problem, fix):
        out.append((level, field, problem, fix))

    kind = kind_of(e)
    ground = kind in ("car", "bike")
    top, low = e.num("fTractionCurveMax"), e.num("fTractionCurveMin")
    if e.num("fMass") <= 0:
        say("error", "fMass", "the mass is 0 or missing", "copy the mass of a similar car: a missing field counts as 0")
    needed = (
        "fInitialDriveForce",
        "fInitialDriveMaxFlatVel",
        "fBrakeForce",
        "fTractionCurveMax",
        "fTractionCurveMin",
        "fTractionCurveLateral",
        "fSuspensionForce",
        "nInitialDriveGears",
        "vecInertiaMultiplier",
    )
    gone = [f for f in needed if e.raw(f) is None]
    if gone and ground:
        say("error", gone[0], f"missing: {', '.join(gone)}", "a missing field counts as 0; copy it from a similar car")
    if ground and low > top and e.raw("fTractionCurveMin") is not None:
        say(
            "warning",
            "fTractionCurveMin",
            f"{low:g} is above fTractionCurveMax {top:g}: grip grows while sliding",
            f"set it to {top * 0.92:.2f} (85 to 98 % of the maximum)",
        )
    if ground and top > 3.2:
        say(
            "warning",
            "fTractionCurveMax",
            f"{top:g} g of grip rolls the car over in corners; the game stops at 2.95",
            "2.7 is already the best sports car; lower the centre of mass instead",
        )
    if 0 < e.num("fDriveBiasFront") < 0.1 or 0.9 < e.num("fDriveBiasFront") < 1:
        near = "rear" if e.num("fDriveBiasFront") < 0.5 else "front"
        say("info", "fDriveBiasFront", f"{e.num('fDriveBiasFront'):g} is snapped to pure {near}-wheel drive", "all-wheel drive needs 0.1 to 0.9")
    if kind == "car" and e.num("vecCentreOfMassOffset.z") < -0.96:
        say(
            "warning",
            "vecCentreOfMassOffset",
            f"z {e.num('vecCentreOfMassOffset.z'):g} puts the mass below the ground: it lands and flips oddly",
            "stay above -0.2 on a car, -0.5 on a truck",
        )
    if kind == "car" and e.num("fSuspensionRaise") > 0.2:
        say(
            "warning",
            "fSuspensionRaise",
            f"{e.num('fSuspensionRaise'):g} m lifts the body off its wheels",
            "move the wheel bones in the model; keep this below 0.05",
        )
    if ground and e.num("fSuspensionLowerLimit") > 0:
        say("warning", "fSuspensionLowerLimit", "travel down has to be negative", f"use {-e.num('fSuspensionLowerLimit'):g}")
    if e.num("nInitialDriveGears", 1) > 10:
        say("error", "nInitialDriveGears", f"{e.num('nInitialDriveGears'):g} gears; the game has room for 10", "4 to 8")
    for field in FLAG_FIELDS:
        text = e.raw(field)
        if text is None or not isinstance(text, str):
            continue
        value = metas.hex_flags(text)
        if value is None:
            say("error", field, f"{text!r} is not hexadecimal", "flags are hex digits without 0x")
        elif value > 0xFFFFFFFF or field == "strDamageFlags" and value > 0x3F:
            say("warning", field, f"{text} sets bits that do not exist", "it may be a decimal number: write it in hex")
    model = metas.hex_flags(e.raw("strModelFlags") or "0") or 0
    for axle, bits in (("front", (16, 17, 18)), ("rear", (20, 21, 22))):
        if sum(model >> b & 1 for b in bits) > 1:
            say("info", "strModelFlags", f"{axle} axle has two suspension types", "keep one of TORSION, SOLID and MCPHERSON")
    want = data.SUB_OF.get(vehicle_type or "")
    have = {s["!"] for s in e.subs()}
    if want and want not in have and want != "CCarHandlingData":
        say(
            "warning" if "QUAD" in vehicle_type else "error",
            "SubHandlingData",
            f"a {vehicle_type[13:].lower()} needs a {want}, this has {', '.join(sorted(have)) or 'none'}",
            "copy the whole entry of a game vehicle of that type",
        )
    return out
