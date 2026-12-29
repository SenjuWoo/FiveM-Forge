"""`live place apply`: what was placed in the game, into the file that uses it.

    .lua    the lines between `-- forge:begin <name>` and `-- forge:end`, and nothing else in the file
    .json   the spec of a map: the props go into a list of their own beside it, which the spec imports; hidden props of the map into "remove"

Nothing is written that does not read back as what it should be.
"""
from __future__ import annotations

import difflib
import json
import math
import re
from pathlib import Path

from .. import luaparse
from ..util import ForgeError, short
from . import quote

MARK = "forge:begin"
NAME = re.compile(r"[A-Za-z][\w-]{0,40}")
GUIDE = "fivemforge guide placing"


def _number(v: float) -> str:
    text = f"{v:.4f}".rstrip("0")
    return "0.0" if text in ("-0.", "0.") else text + "0" if text.endswith(".") else text


def lua_row(row: dict, kind_too: bool = False) -> str:
    """The same line `/forge list` shows in the game: names of ox_lib, vector4 for what stands and looks somewhere."""
    kind, at, yaw = row["kind"], ", ".join(map(_number, row["at"])), _number(row["rot"][2] % 360)
    parts = [f"{k} = '{row[k]}'" for k in (*(["kind"] if kind_too else []), "name", "model") if row.get(k)]
    if kind in ("ped", "vehicle", "spot"):
        parts.append(f"coords = vector4({at}, {yaw})")
    else:
        parts.append(f"coords = vector3({at})")
    if kind == "zone":
        parts += [f"size = vector3({', '.join(map(_number, row['size']))})", f"rotation = {yaw}"]
    elif kind == "sphere":
        parts.append(f"radius = {_number(row['size'][0])}")
    elif kind == "prop":
        parts.append(f"rotation = vector3({', '.join(map(_number, row['rot']))})")
    return "{ " + ", ".join(parts) + " }"


def apply(rows: list[dict], to: Path, name: str, dry: bool, kind: str = "") -> dict:
    if kind:
        rows = [r for r in rows if r["kind"] == kind]
        if not rows:
            raise ForgeError(f"no {kind} among them", "leave --kind away, or place one first", next="fivemforge live place list")
    if not rows:
        raise ForgeError("nothing is placed yet", "place something in the game with /forge <model>, or name the file of `live place list --out`", next="fivemforge live place prop_roadcone02a")
    if to.suffix == ".lua":
        new, out = _lua(rows, to, name)
        return _write({to: new}, dry, out)
    if to.suffix == ".json":
        return _map(rows, to, name, dry)
    raise ForgeError(f"{to.name} is neither .lua nor .json", "a script or config of a resource (.lua), or the map.json `fivemforge new map` made", next=GUIDE)


# ---- Lua -----------------------------------------------------------------------------------------------------------------------


def _lua(rows: list[dict], to: Path, name: str) -> tuple[str, dict]:
    mixed = len({r["kind"] for r in rows}) > 1     # a script that creates every row must not create a hidden prop
    lines = [lua_row(r, mixed) + "," for r in rows]
    if not to.exists():
        name = _named(name or "placed")
        field = f"Placed.{name}" if re.fullmatch(r"[A-Za-z_]\w*", name) else f"Placed['{name}']"
        body = "".join(f"    {x}\n" for x in lines)
        text = (f"-- Written by `fivemforge live place apply`, which replaces only what stands between the two marks.\nPlaced = Placed or {{}}\n\n{field} = {{\n"
                f"    -- {MARK} {name}\n{body}    -- forge:end\n}}\n")
        return text, {"block": name, "rows": len(rows), "new_file": f"a script reads it as {field}; add '{to.name}' to shared_scripts in fxmanifest.lua, above the script that uses it"}
    old = _text(to)
    marks = [m for m in re.finditer(r"^([ \t]*)--[ \t]*forge:begin[ \t]+([\w-]+)[ \t]*\r?\n", old, re.M)]
    names = [m[2] for m in marks]
    name = name or (names[0] if len(names) == 1 else "")
    if name not in names:
        raise ForgeError(
            f"{to.name} has no place for them" + (f": there is {', '.join(names)}" if names else ""),
            f"put these two lines into the table they belong to, then the same command again:   -- {MARK} {name or 'props'}   and   -- forge:end", next=GUIDE)
    if names.count(name) > 1:
        raise ForgeError(f"{to.name} has {names.count(name)} blocks named {name}", "give each a name of its own")
    begin = marks[names.index(name)]
    after = marks[names.index(name) + 1].start() if names.index(name) + 1 < len(marks) else len(old)
    end = re.compile(r"^[ \t]*--[ \t]*forge:end\b", re.M).search(old, begin.end(), after)
    if not end:
        raise ForgeError(f"the block {name} in {to.name} has no end", "write -- forge:end below it", next=GUIDE)
    line_end = "\r\n" if begin[0].endswith("\r\n") else "\n"
    new = old[:begin.end()] + "".join(f"{begin[1]}{x}{line_end}" for x in lines) + old[end.start():]
    if _reads(old) and not _reads(new):
        raise ForgeError(f"with these lines {to.name} would not be valid Lua any more, so nothing was written", "the marks have to stand inside a table: { ... }", next=GUIDE)
    return new, {"block": name, "rows": len(rows)}


def _named(name: str) -> str:
    if not NAME.fullmatch(name):
        raise ForgeError(f"{name!r} is no name for a block", "letters, digits, _ and -, for example props")
    return name


def _reads(text: str) -> bool:
    try:
        luaparse.parse(text)
    except luaparse.LuaSyntaxError:
        return False
    return True


# ---- map -----------------------------------------------------------------------------------------------------------------------


def _map(rows: list[dict], to: Path, name: str, dry: bool) -> dict:
    if not to.is_file():
        raise ForgeError(f"no file {to}", "`fivemforge new map <name>` makes a map with its map.json", next="fivemforge new map my_map")
    try:
        spec = json.loads(_text(to))
    except ValueError as e:
        raise ForgeError(f"{to.name} is not readable: {e}", "repair it first") from e
    if not isinstance(spec, dict) or not ({"objects", "import", "remove", "models"} & set(spec)):
        raise ForgeError(f"{to.name} is no description of a map", "the map.json `fivemforge new map` made has a name and objects", next="fivemforge guide maps")
    props, hidden = ([r for r in rows if r["kind"] == k] for k in ("prop", "hide"))
    if not props and not hidden:
        raise ForgeError("none of them can stand in a map", "a map holds props. Peds, vehicles, zones and spots belong into a script: --to <file.lua>", next=GUIDE)
    beside = to.with_name(f"{_named(name or 'placed')}.place.json")
    if beside.exists() and '"made_by": "forge"' not in _text(beside):
        raise ForgeError(f"{beside.name} was not written by the forge", "choose another --name")
    text = _text(to)
    files, out = {}, {"rows": len(props), "list": beside.name}
    listed = [{"model": r["model"], "at": r["at"], "rot": r["rot"]} for r in props]
    if props or beside.exists():
        files[beside] = json.dumps({"made_by": "forge", "objects": listed}, indent=2) + "\n"
    if props and beside.name not in (spec.get("import") or []):
        text = _into(text, spec, "import", [beside.name])
    if not props and beside.name in (spec.get("import") or []):     # an empty list is no source for `map build`
        spec["import"] = [x for x in spec["import"] if x != beside.name]
        text = json.dumps(spec, indent=2, ensure_ascii=False) + "\n"
    new = []
    for r in hidden:
        there = [x for x in spec.get("remove") or [] if isinstance(x, dict) and str(x.get("model", "")).lower() == r["model"].lower()
                 and isinstance(x.get("at"), list) and len(x["at"]) == 3 and math.dist(x["at"], r["at"]) < 0.5]
        if not there:
            new.append({"model": r["model"], "at": r["at"], "radius": 0.5})
    if new:
        text = _into(text, spec, "remove", new)
    if hidden:
        out["removed_from_the_map"] = len(hidden)
    files[to] = text
    if left := sorted({r["kind"] for r in rows} - {"prop", "hide"}):
        out["left_out"] = f"{', '.join(left)}: a map holds none of them, take a .lua file"
    where = to.parent
    return {**_write(files, dry, out), "next": f"fivemforge map build {quote(to)} --out {quote(where)}"}


def _into(text: str, spec: dict, key: str, items: list) -> str:
    """The spec with items in front of one of its lists. Whoever wrote it keeps his line breaks, as long as the result reads back right."""
    rows = ", ".join(json.dumps(x, ensure_ascii=False) for x in items)
    had = spec.get(key) or []
    spec[key] = [*items, *had]
    if had:
        new = re.sub(rf'("{key}"\s*:\s*\[)', lambda m: f"{m[1]}{rows}, ", text, count=1)
    else:
        new = re.sub(r"\{([ \t]*\r?\n)?([ \t]*)", lambda m: f'{{{m[1] or ""}{m[2]}"{key}": [{rows}],{m[1] or " "}{m[2]}', text, count=1)
    try:
        good = json.loads(new) == spec
    except ValueError:
        good = False
    return new if good else json.dumps(spec, indent=2, ensure_ascii=False) + "\n"


# ---- writing --------------------------------------------------------------------------------------------------------------------


def _text(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig" if p.suffix == ".json" else "utf-8", "surrogateescape")


def _write(files: dict[Path, str], dry: bool, out: dict) -> dict:
    changed = {}
    for p, new in files.items():
        old = _text(p) if p.exists() else ""
        if new == old:
            continue
        diff = [x for x in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=0) if not x.startswith(("---", "+++", "@@"))]
        changed[str(p)] = [short(x, 160) for x in diff[:12]] + ([f"... {len(diff) - 12} lines more"] if len(diff) > 12 else [])
        if not dry:
            part = p.with_name(p.name + ".part")
            part.write_bytes(new.encode("utf-8", "surrogateescape"))
            part.replace(p)
    return {**({"dry_run": True} if dry else {}), **out, "changed": changed or "nothing: it stands there already"}
