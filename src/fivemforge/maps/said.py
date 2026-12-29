"""What somebody typed behind an action of `fivemforge map`: a place, a size, and the same call again to be copied."""
from __future__ import annotations

import re

from ..util import ForgeError

STAND = "stand in the game one step before the wall and copy your coordinates"
OPEN = "fivemforge map open <x> <y> <z>"
OPTIONS = ("heading", "width", "height", "door", "windows", "room", "interior", "sill", "depth", "radius")
SWITCHES = ("instance", "private", "replace")


def quoted(p) -> str:
    return f'"{p}"' if " " in str(p) else str(p)


def numbers(words: list, example: str) -> list[float]:
    """The numbers of a place, also when somebody pastes vector4(1.0, 2.0, 3.0, 90.0) or { x = 1.0, y = 2.0, z = 3.0 } out of a script."""
    text = re.sub(r"(?i)\b(?:vector|vec)[234]?\b|\b(?:x|y|z|w|h|heading)\b\s*[=:]", " ", " ".join(map(str, words)))
    if re.search(r"[A-Za-z]", re.sub(r"-?\d+(?:\.\d*)?", " ", text)):
        raise ForgeError(f"{text.strip()!r} is no place", f"x y z in metres: {STAND}", next=example)
    return [float(n) for n in re.findall(r"-?\d+(?:\.\d*)?", text)]


def spots(found: list, example: str) -> list[tuple]:
    if len(found) < 3 or len(found) % 3:
        raise ForgeError(f"{len(found)} numbers are no places", "x y z for every opening", next=example)
    return [tuple(found[i:i + 3]) for i in range(0, len(found), 3)]


def one_spot(words: list, heading: float | None, example: str, looks_in: bool = True) -> tuple[tuple, float | None]:
    """(x, y, z) and a heading: the option, else a fourth number, which is how the player stood. Who faces a wall looks in, a door looks out."""
    found = numbers(words, example)
    if len(found) == 2:
        raise ForgeError("the height is missing: x y z", "this tells the ground there", next=f"fivemforge vanilla at {found[0]:g} {found[1]:g}")
    if len(found) not in (3, 4):
        raise ForgeError("this needs one place, x y z" + (f", got {len(found)} numbers" if found else ""),
                         STAND, next=example)
    if heading is None and len(found) == 4:
        heading = (found[3] + 180) % 360 if looks_in else found[3]
    return tuple(found[:3]), heading


def size(text: str | None) -> tuple:
    if not text:
        return 8.0, 6.0, 3.0
    found = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)]
    if len(found) not in (2, 3):
        raise ForgeError(f"--room {text!r} is no size", "width x depth x height in metres, e.g. --room 8x6x3")
    return (*found, 3.0)[:3]


def again(a, *words, heading: float | None = None) -> str:
    """The same call with its options, to be copied."""
    out = [f"fivemforge map {a.action}", *(f"{w:g}" if isinstance(w, float) else quoted(w) for w in words)]
    for name in OPTIONS:
        value = heading if name == "heading" and heading is not None else getattr(a, name, None)
        if value is not None:
            out.append(f"--{name} {value:g}" if isinstance(value, (int, float)) else f"--{name} {quoted(value)}")
    return " ".join([*out, *(f"--{n}" for n in SWITCHES if getattr(a, n, False))])
