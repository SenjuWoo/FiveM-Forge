"""Weapon metadata as plain Python trees, checked against the game's own structure definitions.

    tree, problems = read(xml_text)          # {"_root": "CWeaponInfoBlob", ...}; problems: [(line, level, message)]
    text = write(tree)

A structure is a dict with its fields, a polymorphic item has "_type", a reference is the plain name, a map is a dict. Fields
left at the engine's default may be missing in a tree; write(..., full=True) puts them back so that every value can be edited.
"""
from __future__ import annotations

import re
from functools import lru_cache
from xml.parsers import expat
from xml.sax.saxutils import escape

from ..util import KNOWLEDGE, load_json

ROOTS = ("CWeaponInfoBlob", "CWeaponComponentInfoBlob", "CWeaponModelInfo__InitDataList", "CWeaponAnimationsSets", "CPedModelInfo__PersonalityDataList",
         "CPedInventoryLoadOutManager", "WeaponShopItemArray", "CPickupDataManager")
AXES = "xyzw"


@lru_cache(maxsize=1)
def schema() -> dict:
    return load_json(KNOWLEDGE / "data" / "weapon_schema.json")


@lru_cache(maxsize=None)
def fields(struct: str) -> dict[str, tuple]:
    """{field: (kind, default)} with the inherited fields first, in the order the game writes them."""
    s = schema()["structs"][struct]
    out = dict(fields(s["base"])) if s.get("base") else {}
    for row in s["fields"]:
        out[row[0]] = (row[1], row[2] if len(row) > 2 else None)
    return out


@lru_cache(maxsize=None)
def children(struct: str) -> set[str]:
    """The structure and everything derived from it: what a polymorphic item may be."""
    out = {struct}
    for name, s in schema()["structs"].items():
        if s.get("base") == struct:
            out |= children(name)
    return out


def enum(name: str) -> list[str]:
    return schema()["enums"][name]


def leftover(what: str, name: str) -> bool:
    """A tag, flag or value the parser does not know although the game's own files carry it: copied along, never a mistake of the author."""
    return name in schema()["leftovers"][what]


def default(struct: str, field: str):
    kind, value = fields(struct)[field]
    if value is not None:
        return enum(kind[2:])[value] if kind[0] == "e" and isinstance(value, int) and 0 <= value < len(enum(kind[2:])) else value
    head = kind[0]
    if head == "e":
        return enum(kind[2:])[0]
    return {"f": 0.0, "i": 0, "c": 0, "b": False, "s": "", "r": "", "B": ""}.get(head)


# ---- XML -> tree ---------------------------------------------------------------------------------------------------------

class El:
    """An XML element that knows its line."""
    __slots__ = ("tag", "attrib", "text", "kids", "line")

    def __init__(self, tag, attrib, line):
        self.tag, self.attrib, self.line, self.text, self.kids = tag, attrib, line, "", []

    def get(self, name, default=None):
        return self.attrib.get(name, default)

    def __iter__(self):
        return iter(self.kids)

    def __len__(self):
        return len(self.kids)


def parse(text: str) -> El:
    """The root element. Raises expat.ExpatError."""
    p, stack, root = expat.ParserCreate(), [], []

    def begin(tag, attrs):
        el = El(tag, attrs, p.CurrentLineNumber)
        (stack[-1].kids if stack else root).append(el)
        stack.append(el)

    def chars(data):
        stack[-1].text += data
    p.StartElementHandler, p.EndElementHandler, p.CharacterDataHandler = begin, lambda _: stack.pop(), chars
    p.Parse(re.sub(r"^\ufeff?\s*<\?xml[^>]*\?>", lambda m: "\n" * m[0].count("\n"), text), True)
    return root[0]


class _Reader:
    def __init__(self, converted: bool):
        self.converted = converted
        self.problems: list[tuple[int, str, str]] = []

    def bad(self, el, message: str, level: str = "error") -> None:
        self.problems.append((el.line, level, message))

    def number(self, el, path: str, whole: bool):
        raw = el.get("value")
        if raw is None:
            self.bad(el, f"{path} needs value=\"...\"")
            return None
        try:
            return int(raw, 0) if whole else float(raw)
        except ValueError:
            pass
        try:
            v = float(raw)
        except ValueError:
            self.bad(el, f"{path}: {raw!r} is not a number")
            return None
        self.bad(el, f"{path} takes a whole number, got {raw!r}", "warning")
        return int(v)

    def value(self, el, kind: str, path: str):
        head = kind[0]
        if head in "fi":
            return self.number(el, path, head == "i")
        if head == "c":
            return el.get("value") or 0
        if head == "b":
            raw = (el.get("value") or "").lower()
            if raw not in ("true", "false"):
                self.bad(el, f"{path} must be value=\"true\" or value=\"false\"")
            return raw == "true"
        if head == "s":
            return (el.text or "").strip()
        if head == "r":
            ref = el.get("ref")
            if self.converted:
                ref = ref or el.text.strip()
            if ref is None:
                self.bad(el, f"{path} is a reference: <{el.tag} ref=\"NAME\" />")
            return "" if ref in (None, "NULL") else ref
        if head == "e":
            v = (el.text or "").strip()
            known = enum(kind[2:])
            if v and v not in known and not re.fullmatch(r"-?\d+|0x[0-9A-Fa-f]+|hash_\w+", v):
                self.bad(el, f"{path}: {v!r} is not one of the {len(known)} values the game knows")
            return v or known[0]
        if head == "B":
            words, known = (el.text or "").split(), set(enum(kind[2:]))
            for w in words:
                if w not in known and not leftover("flags", w) and not re.fullmatch(r"0x[0-9A-Fa-f]+|_0x\w+|hash_\w+", w):
                    self.bad(el, f"{path}: unknown flag {w!r}")
            return " ".join(words)
        if head == "v":
            try:
                rows = [el.get(a, "0") for a in AXES[:int(kind[1])]]
                return [float(re.match(r"\d+\.\d+", v)[0] if leftover("values", v) else v) for v in rows]
            except ValueError:
                self.bad(el, f"{path}: x, y and z must be numbers")
                return [0.0] * int(kind[1])
        if head == "S":
            return self.struct(el, kind[2:], path)
        if head == "P":
            ty = el.get("type")
            if ty in (None, "NULL"):
                if ty is None and (len(el) or el.tag == "Item"):
                    self.bad(el, f"{path} needs type=\"...\"")
                return None
            if ty not in schema()["structs"] or ty not in children(kind[2:]):
                self.bad(el, f"{path}: type {ty!r} does not exist here; possible: {', '.join(sorted(children(kind[2:])))}")
                return None
            return {"_type": ty, **self.struct(el, ty, path)}
        if head == "A":
            size, _, inner = kind[1:].partition(":")
            rows = [self.value(x, inner, f"{path}[{i}]") for i, x in enumerate(el) if self._item(x, path)]
            if size and len(rows) > int(size):
                self.bad(el, f"{path} holds {len(rows)} items; the game reads {size}")
            return [r for r in rows if r is not None]
        if head == "M":
            out = {}
            for x in el:
                if self._item(x, path):
                    key = x.get("key")
                    if not key:
                        self.bad(x, f"{path}: every Item needs key=\"...\"")
                        continue
                    out[key] = self.value(x, kind[2:], f"{path}.{key}")
            return out
        raise AssertionError(kind)

    def _item(self, el, path: str) -> bool:
        if el.tag != "Item":
            self.bad(el, f"{path} takes <Item> elements, not <{el.tag}>")
            return False
        return True

    def struct(self, el, name: str, path: str) -> dict:
        known, out = fields(name), {}
        for x in el:
            if x.tag not in known:
                if leftover("tags", x.tag):
                    continue
                near = next((k for k in known if k.lower() == x.tag.lower()), None)
                self.bad(x, f"{path}: {name} has no <{x.tag}>" + (f"; it is spelled <{near}>" if near else ""), "error" if near else "warning")
                continue
            if x.tag in out:
                self.bad(x, f"{path}: <{x.tag}> appears twice", "warning")
            v = self.value(x, known[x.tag][0], f"{path}.{x.tag}" if path else x.tag)
            if v is not None:
                out[x.tag] = v
        return out


def read(text: str, converted: bool = False) -> tuple[dict | None, list[tuple[int, str, str]]]:
    """(tree, problems). The tree is None when the text is not XML or not weapon metadata. `converted`: XML made from a .ymt."""
    try:
        root = parse(text)
    except expat.ExpatError as e:
        return None, [(e.lineno, "error", f"not well-formed XML: {e}")]
    if root.tag not in ROOTS:
        return None, [(root.line, "error", f"<{root.tag}> is not weapon metadata")]
    r = _Reader(converted)
    return {"_root": root.tag, **r.struct(root, root.tag, "")}, r.problems


# ---- tree -> XML ---------------------------------------------------------------------------------------------------------

def _num(v) -> str:
    return f"{float(v):.6f}"


def _emit(out: list[str], tag: str, kind: str, v, pad: str, full: bool, attrs: str = "") -> None:
    head, open_ = kind[0], f"{pad}<{tag}{attrs}"
    if head == "f":
        out.append(f'{open_} value="{_num(v)}" />')
    elif head in "ic":
        out.append(f'{open_} value="{v}" />')
    elif head == "b":
        out.append(f'{open_} value="{"true" if v else "false"}" />')
    elif head in "seB":
        out.append(f"{open_}>{escape(str(v))}</{tag}>" if v not in ("", None) else f"{open_} />")
    elif head == "r":
        out.append(f'{open_} ref="{escape(v) if v else "NULL"}" />')
    elif head == "v":
        out.append(open_ + "".join(f' {a}="{_num(x)}"' for a, x in zip(AXES, v)) + " />")
    elif head in "SP":
        name = kind[2:]
        if head == "P":
            if not v:
                out.append(f'{open_} type="NULL" />')
                return
            name = v["_type"]
            open_ += f' type="{name}"'
        body: list[str] = []
        _struct(body, name, v, pad + "  ", full)
        if body:
            out += [open_ + ">", *body, f"{pad}</{tag}>"]
        else:
            out.append(open_ + " />")
    elif head in "AM":
        inner = kind.partition(":")[2]
        if not v:
            out.append(open_ + " />")
            return
        out.append(open_ + ">")
        for x in v.items() if head == "M" else v:
            key, x = x if head == "M" else (None, x)
            _emit(out, "Item", inner, x, pad + "  ", full, f' key="{escape(key)}"' if key else "")
        out.append(f"{pad}</{tag}>")
    else:
        raise AssertionError(kind)


EMPTY = {"S": {}, "A": [], "M": {}, "P": None, "v": [0.0, 0.0, 0.0]}


def _struct(out: list[str], name: str, tree: dict, pad: str, full: bool) -> None:
    for field, (kind, _) in fields(name).items():
        if field in tree:
            _emit(out, field, kind, tree[field], pad, full)
        elif full:
            v = EMPTY[kind[0]] if kind[0] in EMPTY else default(name, field)
            _emit(out, field, kind, v[:int(kind[1])] if kind[0] == "v" else v, pad, full)


def write(tree: dict, full: bool = False) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>']
    _emit(out, tree["_root"], "S:" + tree["_root"], tree, "", full)
    return "\n".join(out) + "\n"


def trim(tree, struct: str):
    """The same structure without the fields that hold the engine's default: small, and equal in the game."""
    out = {k: v for k, v in tree.items() if k == "_type"}
    for field, (kind, _) in fields(tree.get("_type") or struct).items():
        if field not in tree:
            continue
        v = _trim(tree[field], kind)
        if v in ({}, [], None, "") or v == default(tree.get("_type") or struct, field) or kind[0] == "v" and not any(v):
            continue
        out[field] = v
    return out


def _trim(v, kind: str):
    head = kind[0]
    if v and head in "SP":
        return trim(v, kind[2:])
    if v and head == "A":
        return [_trim(x, kind.partition(":")[2]) for x in v]
    if v and head == "M":
        return {k: _trim(x, kind[2:]) for k, x in v.items()}
    if head == "f" and isinstance(v, float):
        return int(v) if v.is_integer() else round(v, 6)
    return v
