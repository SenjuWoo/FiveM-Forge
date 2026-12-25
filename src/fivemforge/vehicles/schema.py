"""Every element of a vehicle meta against the types of the game's own parser: misspelled fields, broken numbers, unknown flags and enum names.

The game reads a wrong element as its default and says nothing, and its own files hold dozens of such slips: findings are warnings, not errors.
Names are compared the way the game does it, without case.
"""

from __future__ import annotations

import difflib
import re
from functools import lru_cache

from . import data, metas

# (low, high) of the whole number types
LIMITS = {"u8": (0, 255), "u16": (0, 65535), "u32": (-(2**31), 2**32 - 1), "i8": (-128, 255), "i32": (-(2**31), 2**32 - 1)}
# fields that Rockstar's own files carry although no parser reads them
HARMLESS = {"cameraxoffset", "camerapitchoffset", "altfirstpersondrivebyclipset", "propset", "configflags", "roofstate", "modelset"}


@lru_cache(None)
def _fields(struct: str) -> dict[str, tuple[str, str]]:
    return {k.lower(): (k, code) for k, code in data.table("schema")["structs"][struct].items()}


@lru_cache(None)
def _names(enum: str) -> dict[str, str]:
    return {n.lower(): n for n in data.table("schema")["enums"][enum]}


def check(meta: metas.Meta) -> list[tuple[str, int, str, str]]:
    """(level, line, problem, fix) for a whole file."""
    out: list[tuple[str, int, str, str]] = []
    if meta.root.tag in data.table("schema")["structs"]:
        _struct(meta.root, meta.root.tag, out)
    return out


def _near(word: str, known) -> str:
    hit = difflib.get_close_matches(word.lower(), list(known), 1, 0.75)
    return known[hit[0]] if hit else ""


def _struct(node: metas.Node, struct: str, out) -> None:
    fields = _fields(struct)
    seen: dict[str, int] = {}
    for kid in node.kids:
        low = kid.tag.lower()
        if low not in fields:
            if low not in HARMLESS and kid.tag != "Item":
                near = _near(kid.tag, {k: v[0] for k, v in fields.items()})
                out.append(
                    (
                        "warning",
                        kid.line,
                        f"<{kid.tag}> is not a field of {struct.split('__')[-1]}: the game skips it",
                        f"did you mean <{near}>?" if near else "remove it",
                    )
                )
            continue
        if low in seen:
            out.append(("info", kid.line, f"<{kid.tag}> is here twice (line {seen[low]})", "keep one"))
        seen[low] = kid.line
        _value(kid, fields[low][1], out)


def _value(node: metas.Node, code: str, out) -> None:
    if code.startswith("["):
        size, item = re.match(r"\[(\d*)\](.*)", code).groups()
        if item in ("f", "u8") and not node.kids:
            words = node.text.split()
            count = len(words)
            for w in words:
                _number(node, w, item, out)
        else:
            count = len(node.kids)
            for kid in node.kids:
                _value(kid, item, out)
        if size and count > int(size):
            level = "info" if node.tag == "indices" else "warning"
            out.append((level, node.line, f"<{node.tag}> has {count} entries, the game has room for {size}", f"remove {count - int(size)}"))
        return
    if code.startswith("S:"):
        kind = node.attrs.get("type")
        known = data.table("schema")["structs"]
        if kind and kind != "NULL" and kind not in known:
            if code == "S:CBaseSubHandlingData":
                near = _near(kind, {k.lower(): k for k in known if k.endswith("HandlingData")})
                out.append(
                    (
                        "error",
                        node.line,
                        f"sub handling {kind!r} does not exist",
                        f"did you mean {near}?" if near else "copy the block from a game vehicle",
                    )
                )
        elif kind != "NULL" and code != "S:CScenarioCondition":
            _struct(node, kind or code[2:], out)
        return
    if code in ("f", *LIMITS):
        text = node.attrs.get("value")
        if text is not None:
            _number(node, text, code, out)
        elif node.text.strip():
            out.append(
                (
                    "warning",
                    node.line,
                    f"<{node.tag}> has its number as text: the game reads the default",
                    f'<{node.tag} value="{node.text.strip()}" />',
                )
            )
    elif code == "b":
        if node.attrs.get("value", "true").lower() not in ("true", "false", "0", "1"):
            out.append(("warning", node.line, f"<{node.tag}> is {node.attrs['value']!r}, not true or false", ""))
    elif code in ("v2", "v3", "v4"):
        for axis in "xyzw"[: int(code[1])]:
            if axis in node.attrs:
                _number(node, node.attrs[axis], "f", out, axis)
            elif node.attrs:
                out.append(("warning", node.line, f"<{node.tag}> has no {axis}", f'{axis}="0.000000"'))
    elif code[:2] in ("e:", "F:"):
        known = _names(code[2:])
        for word in node.value.split():
            if word.lower() not in known and not re.fullmatch(r"-?(0x[0-9a-fA-F]+|\d+)", word):
                near = _near(word, known)
                out.append(
                    ("warning", node.line, f"{word} is no value of <{node.tag}>: the game ignores it", f"did you mean {near}?" if near else "")
                )


def _number(node: metas.Node, text: str, code: str, out, axis: str = "") -> None:
    where = f"<{node.tag}>" + (f" {axis}" if axis else "")
    t = text.strip()
    if code == "f":
        if not metas.is_number(t.rstrip("fF")):  # the game stops reading at the f
            out.append(("warning", node.line, f"{where}: {text!r} is not a number", "digits with one point, for example -0.060000"))
        return
    if not re.fullmatch(r"-?\d+|0[xX][0-9a-fA-F]+", t):
        out.append(("error" if node.tag == "id" else "warning", node.line, f"{where}: {text!r} is not a whole number", ""))
        return
    low, high = LIMITS[code]
    if not low <= int(t, 0) <= high and node.tag != "id":  # ids of kits, sirens and lights: checks.py knows what else they must be
        lamps = node.tag in ("sirenSettings", "lightSettings")
        out.append(("error", node.line, f"{where}: {t} does not fit, the field holds {low} to {high}",
                    "an id from 1 to 254, the same in carcols.meta: fivemforge vehicle ids <server> --apply" if lamps else ""))
