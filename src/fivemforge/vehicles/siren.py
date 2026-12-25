"""Emergency lights: a sirenSettings entry for a car, made from where its lamps are.

    row = settings("County Tahoe", {"siren1": (-.5, .1, .9), ...}, "double", ["red", "blue"], id=200)
    strip(row)          # one line of text per lamp: when it is on during one round

Item n of the list drives bone siren<n>, at most 20 of them. A round has 32 steps, a bit each, and one step lasts 60 / bpm seconds.
Values other than pattern, colour and direction are the ones of the game's own police car (siren settings 13) and, for turning beacons, its
ambulance (4): lamps look away from the car (delta 0 front, pi/2 left, pi rear, 3 pi/2 right), the outermost two cast light on the street, the
others only glow.
"""

from __future__ import annotations

import math
import re

from ..util import ForgeError

# what the left half of the car does, the right half does the other
PATTERNS = {
    "alternate": ("11110000" * 4, "00001111" * 4),
    "double": ("1010000010100000" * 2, "0000101000001010" * 2),
    "triple": ("1010100000000000" * 2, "0000000010101000" * 2),
    "strobe": ("10" * 16, "01" * 16),
    "slow": ("1" * 16 + "0" * 16, "0" * 16 + "1" * 16),
    "sweep": ("", ""),  # a light that runs over the car and back
    "rotate": ("1" * 32, "1" * 32),  # turning beacons
    "steady": ("1" * 32, "1" * 32),
}
COLOURS = {"red": "FF0A0A", "blue": "000AFF", "amber": "FF8C00", "white": "FFFFFF", "green": "00FF1E", "purple": "8C00FF"}
MOST = 20


def lamps(bones) -> dict[int, tuple]:
    """{number: position} of the siren bones of a model."""
    return {
        int(m[1]): bones[b]["pos"] if isinstance(bones[b], dict) else bones[b]
        for b in bones
        if (m := re.fullmatch(r"siren(\d+)", b)) and 0 < int(m[1]) <= MOST
    }


def colour(text: str) -> str:
    """AARRGGBB from a name or RRGGBB."""
    low = text.strip().lower().lstrip("#")
    if low in COLOURS:
        return "0xFF" + COLOURS[low]
    if re.fullmatch(r"[0-9a-f]{6}", low):
        return "0xFF" + low.upper()
    raise ForgeError(f"no colour {text!r}", f"use {', '.join(COLOURS)}, or six hex digits such as ff8c00")


def _bits(pattern: str, left: bool, rank: int, count: int) -> str:
    if pattern != "sweep":
        return PATTERNS[pattern][0 if left else 1]
    way = [*range(count), *range(count - 2, 0, -1)] or [0]  # there and back
    return "".join("1" if way[(i // 2) % len(way)] == rank else "0" for i in range(32))


def _direction(p, reach: float) -> float:
    """Where a lamp looks: to the front or the rear when it sits near that end, else to its side."""
    if p[1] > 0.55 * reach:
        return 0.0
    if p[1] < -0.35 * reach:
        return math.pi
    return math.pi / 2 if p[0] < 0 else 3 * math.pi / 2


def settings(name: str, bones: dict[int, tuple], pattern: str, colours: list[str], id: int, bpm: int = 600, wigwag: bool = True) -> dict:
    """One entry for carcols.meta in the plain form of metas.obj. `bones` = {number: (x, y, z)} from lamps()."""
    if not bones:
        raise ForgeError(
            "this model has no siren bones",
            "sirens need lamps: name objects siren1 to siren20 in the source model and build it again. The forge's own car gets a light bar "
            "when it is made with --class emergency",
        )
    if not 60 <= bpm <= 1500:
        raise ForgeError(
            f"--bpm {bpm}: use 60 to 1500", "one step of the 32 lasts 60 / bpm seconds; the game's police cars use 220, most packs 500 to 900"
        )
    if not 1 <= len(colours) <= 3:
        raise ForgeError("give one, two or three colours", "one for all lamps, two for left and right, three for left, middle and right")
    hues = [colour(c) for c in colours]
    order = sorted(bones, key=lambda n: (bones[n][0], n))
    columns = sorted({round(bones[n][0], 2) for n in order})
    reach = max((abs(p[1]) for p in bones.values()), default=1) or 1
    widest = {order[0], order[-1]}
    rows = []
    for n in range(1, max(bones) + 1):
        p = bones.get(n)
        if p is None:
            rows.append(_lamp("0" * 32, "0xFF000000", 0, False, False, False, dark=True))
            continue
        rank = columns.index(round(p[0], 2))
        left = p[0] < 0 if abs(p[0]) >= 0.06 else n % 2 == 1
        hue = hues[rank * 3 // len(columns)] if len(hues) == 3 and len(columns) > 2 else hues[0] if left else hues[-1]
        rows.append(_lamp(_bits(pattern, left, rank, len(columns)), hue, _direction(p, max(reach, 1.0)), not left, n in widest, pattern == "rotate"))
    beat = [str(int(x, 2)) for x in (PATTERNS["alternate"] if wigwag else ("0" * 32, "0" * 32))]
    return {
        "id=": str(id),
        "name": name,
        "timeMultiplier=": "1.0",
        "lightFalloffMax=": "10.0",
        "lightFalloffExponent=": "10.0",
        "lightInnerConeAngle=": "2.29061",
        "lightOuterConeAngle=": "70.0",
        "lightOffset=": "0.0",
        "textureName": "VehicleLight_sirenlight",
        "sequencerBpm=": str(bpm),
        "leftHeadLight": {"sequencer=": beat[0]},
        "rightHeadLight": {"sequencer=": beat[1]},
        "leftTailLight": {"sequencer=": beat[1]},
        "rightTailLight": {"sequencer=": beat[0]},
        "leftHeadLightMultiples=": "1",
        "rightHeadLightMultiples=": "1",
        "leftTailLightMultiples=": "1",
        "rightTailLightMultiples=": "1",
        "useRealLights=": "true" if wigwag else "false",
        "sirens": rows,
    }


def _lamp(bits: str, hue: str, delta: float, right: bool, light: bool, turning: bool, dark: bool = False) -> dict:
    on = str(int(bits, 2))
    return {
        "rotation": {
            "delta=": "0.0",
            "start=": "0.0",
            "speed=": "1.0",
            "sequencer=": on,
            "multiples=": "1",
            "direction=": str(right).lower(),
            "syncToBpm=": "true",
        },
        "flashiness": {
            "delta=": f"{delta:.6g}",
            "start=": "0.0",
            "speed=": "1.0" if light else "0.0",
            "sequencer=": on,
            "multiples=": "1",
            "direction=": "true",
            "syncToBpm=": "true",
        },
        "corona": {
            "intensity=": "0.0" if dark else "50.0",
            "size=": "0.0" if dark else "1.5" if turning else "1.1",
            "pull=": "0.2",
            "faceCamera=": "false",
        },
        "color=": hue,
        "intensity=": "0.0" if dark else "1.0",
        "lightGroup=": str(int(right)),
        "rotate=": str(turning).lower(),
        "scale=": str(not dark and not turning).lower(),
        "scaleFactor=": "0" if dark or turning else "2",
        "flash=": str(not turning and not dark).lower(),
        "light=": str(light).lower(),
        "spotLight=": str(not dark).lower(),
        "castShadows=": "false",
    }


def strip(row: dict) -> dict[str, str]:
    """{lamp: '#' where it is on, '.' where it is off} for the lamps that do something."""
    out = {}
    for n, lamp in enumerate(row["sirens"], 1):
        if lamp["color="] != "0xFF000000":
            bits = f"{int(lamp['flashiness']['sequencer=']) & 0xFFFFFFFF:032b}"
            out[f"siren{n}"] = (
                f"{bits.replace('1', '#').replace('0', '.')} {next((k for k, v in COLOURS.items() if v == lamp['color='][4:]), lamp['color='][4:])}"
            )
    return out
