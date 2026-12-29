"""Adding jobs, gangs, items, shops, stashes and shop vehicles to the framework files of a server.

Frameworks that keep them in Lua get one new entry at the end of the right table: nothing else in the file changes, and
the result is parsed again and compared. Frameworks that keep them in the database get an SQL file that can run twice.
"""
from __future__ import annotations

import re
import shutil
import struct
from pathlib import Path

from . import luaparse as lp
from .luatokens import KEYWORDS
from .resources import Resource
from .util import ForgeError, read_text, write_text

FRAMEWORK_RESOURCES = {"qbx_core": "qbox", "qb-core": "qbcore", "es_extended": "esx", "ox_core": "ox", "ND_Core": "nd"}


class Raw(str):
    """Lua source that is written as it is: `adder`, vec3(1, 2, 3)."""


def lua(value, depth: int = 0, tab: str = "    ", key: str = "") -> str:
    """Lua source of a value. Short tables stay on one line, as people write them."""
    if isinstance(value, Raw):
        return str(value)
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return "'" + value.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n").replace("\r", "") + "'"
    pad, items = tab * (depth + 1), []
    if isinstance(value, dict):
        items = [f"{lua_key(k)} = {lua(v, depth + 1, tab)}" for k, v in value.items() if v is not None]
    else:
        items = [lua(v, depth + 1, tab) for v in value]
    if not items:
        return "{}"
    line = "{ " + ", ".join(items) + " }"
    if len(line) + len(pad) <= 100 and "\n" not in line and (depth or key):
        return line
    return "{\n" + "".join(f"{pad}{i},\n" for i in items) + tab * depth + "}"


def lua_key(k) -> str:
    if isinstance(k, int):
        return f"[{k}]"
    return k if re.fullmatch(r"[A-Za-z_]\w*", k) and k not in KEYWORDS else f"['{k}']"


# ---- one table in a Lua file --------------------------------------------------------------------------------------------

def find_table(tree: lp.Node, name: str | tuple | None) -> lp.Node | None:
    """The table a data file is about: `return { }` (name None), `X.Y = { }` or `local X = { }`; a tuple goes on into inner tables."""
    if isinstance(name, tuple):
        t = find_table(tree, name[0])
        for key in name[1:]:
            t = next((v for k, v in t.items if k is not None and _constant(k) == key and v.k == "Table"), None) if t else None
        return t
    for s in tree.body:
        if name is None and s.k == "Return" and s.values and s.values[0].k == "Table":
            return s.values[0]
        if name and s.k == "Assign" and s.values and s.values[0].k == "Table" and (lp.dotted(s.targets[0]) or "").split(".")[-1] == name:
            return s.values[0]
        if name and s.k == "Local" and s.values and s.values[0].k == "Table" and s.decls[0].name == name:
            return s.values[0]
    return None


def _constant(node):
    try:
        return lp.constant(node)
    except ValueError:
        return None


def keys(table: lp.Node, field: str | None = None) -> dict[str, int]:
    """{key: line} of a table; for a list of tables the value of `field` in each."""
    return {k: first for k, (first, _) in spans(table, field).items()}


def spans(table: lp.Node, field: str | None = None) -> dict[str, tuple[int, int]]:
    """The same with the first and the last line of each entry."""
    out = {}
    for k, v in table.items:
        name = _constant(k) if k is not None else next((_constant(x) for q, x in v.items if q is not None and _constant(q) == field), None) \
            if v.k == "Table" and field else None
        if name is not None:
            out[str(name)] = v.line, v.end if v.k == "Table" else v.line
    return out


def table_keys(path: Path, name: str | tuple | None, field: str | None = None) -> dict[str, int]:
    if not path.is_file():
        return {}
    t = find_table(lp.parse(read_text(path)), name)
    return keys(t, field) if t else {}


def insert(path: Path, table: str | tuple | None, key: str, entry: str, field: str | None = None, dry: bool = False) -> dict:
    """Put `entry` (source without the trailing comma) at the end of the table. Refuses a key that exists."""
    text = read_text(path)
    try:
        tree = lp.parse(text)
    except lp.LuaSyntaxError as e:
        raise ForgeError(f"{path.name}:{e.line} does not parse: {e.message}", "fix the file first; nothing was changed") from e
    t = find_table(tree, table)
    if t is None:
        raise ForgeError(f"{path} has no table {table or 'after return'}", "the file was restructured; add the entry by hand", entry=entry)
    before = keys(t, field)
    if key in before:
        raise ForgeError(f"{key!r} is already in {path.name}, line {before[key]}", "change that entry instead", file=str(path), line=before[key])
    lines = text.split("\n")
    close = t.end - 1
    if not t.items and t.line == t.end and len(re.findall(r"\{\s*\}", lines[close])) == 1:  # `X = {}` on one line
        head, tail = re.split(r"\{\s*\}", lines[close])
        lines[close:close + 1] = [head + "{", re.match(r"\s*", head)[0] + "}" + tail]
        text = "\n".join(lines)
        t = find_table(lp.parse(text), table)
        close = t.end - 1
    if not lines[close].lstrip().startswith("}"):
        raise ForgeError(f"{path.name}:{t.end} closes the table on the line of its last entry", "put the closing brace on its own line")
    toks, comments = lp.tokenize(text)
    last = [k for k in toks if k.line < t.end][-1]
    if last.t not in (",", ";", "{"):
        row = lines[last.line - 1]
        note = next((c for n, c in comments if n == last.line), None)
        cut = next((m.start() for m in re.finditer("--", row) if note is not None and row[m.start() + 2:].strip() == note), len(row))
        lines[last.line - 1] = row[:cut].rstrip() + "," + (" " + row[cut:] if cut < len(row) else "")
    while close > 0 and not lines[close - 1].strip():
        close -= 1
    lines[close:close] = [x for x in (entry + ",").split("\n")]
    new = "\n".join(lines)
    after = keys(find_table(lp.parse(new), table), field)
    if [*before, key] != list(after):
        raise ForgeError(f"the edit of {path.name} would change other entries", "nothing was written; add the entry by hand", entry=entry)
    if not dry:
        backup = path.with_name(path.name + ".bak")
        if not backup.exists():  # the oldest copy is the one from before any edit
            shutil.copy2(path, backup)
        if "\r\n" in path.read_bytes()[:4000].decode("latin-1"):
            new = new.replace("\n", "\r\n")
        write_text(path, new)
    return {"file": str(path), "line": after[key], "entries_before": len(before), **({"dry_run": True} if dry else {"backup": path.name + ".bak"})}


def indent_of(path: Path, table: str | tuple | None) -> tuple[str, str]:
    """(indentation of the table's entries, one step of it), as the file has them."""
    text = read_text(path)
    t, rows = find_table(lp.parse(text), table), text.split("\n")
    outer = re.match(r"\s*", rows[t.end - 1])[0] if t else ""
    if t and t.items and t.line != t.end:
        lead = re.match(r"\s*", rows[(t.items[0][0] or t.items[0][1]).line - 1])[0]
        if lead.startswith(outer) and lead != outer:
            return lead, lead[len(outer):]
    step = "\t" if outer.startswith("\t") else "    "
    return outer + step, step


# ---- SQL ----------------------------------------------------------------------------------------------------------------

def sql(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, (int, float)):
        return str(int(value) if isinstance(value, bool) else value)
    return "'" + str(value).replace("\\", "\\\\").replace("'", "''") + "'"


def upsert(table: str, row: dict, key: list[str]) -> str:
    cols, vals = ", ".join(f"`{c}`" for c in row), ", ".join(sql(v) for v in row.values())
    sets = ", ".join(f"`{c}` = VALUES(`{c}`)" for c in row if c not in key)
    return f"INSERT INTO `{table}` ({cols}) VALUES ({vals})\n  ON DUPLICATE KEY UPDATE {sets};"


# ---- what is where --------------------------------------------------------------------------------------------------------

def server_of(resources: list[Resource], wanted: str | None) -> tuple[str, dict[str, Resource]]:
    by = {r.name: r for r in resources}
    found = [fw for name, fw in FRAMEWORK_RESOURCES.items() if name in by]
    fw = wanted or (found[0] if found else None)
    if not fw:
        raise ForgeError("no framework in this folder", "give the server's resources folder; it must hold qbx_core, qb-core, es_extended, ox_core or ND_Core")
    if fw not in found:
        raise ForgeError(f"{fw} is not in this folder", f"found: {', '.join(found) or 'no framework'}")
    return fw, by


def grades(text: str) -> list[dict]:
    """`Recruit:50, Officer:75, Chief:150:boss` -> rows, grade 0 first."""
    rows = []
    for i, part in enumerate(x.strip() for x in text.split(",") if x.strip()):
        bits = [b.strip() for b in part.split(":")]
        boss = "boss" in [b.lower() for b in bits[1:]]
        pay = [b for b in bits[1:] if b and b.lower() != "boss"]
        if not bits[0] or len(pay) > 1 or (pay and not pay[0].isdigit()):
            raise ForgeError(f"cannot read the grade {part!r}", 'write "Name:pay" or "Name:pay:boss", lowest grade first, separated by commas')
        rows.append({"grade": i, "name": bits[0], "payment": int(pay[0]) if pay else 0, "boss": boss})
    if not rows:
        raise ForgeError("a job needs at least one grade", 'for example --grades "Trainee:50,Chief:150:boss"')
    return rows


def picture(path: Path) -> tuple[int, int]:
    d = path.read_bytes()[:24]
    if d[:8] != b"\x89PNG\r\n\x1a\n":
        raise ForgeError(f"{path.name} is not a PNG file", "item pictures are PNG, 100 to 256 pixels, transparent background")
    return struct.unpack(">II", d[16:24])


def coords(text: str) -> tuple[float, ...]:
    """Accepts what people paste: `25.7, -1347.3, 29.5`, `vec3(...)`, `vector4(...)`, `{x = 1, y = 2, z = 3}`."""
    nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", re.sub(r"\b(?:vec(?:tor)?[34]|[xyzwh])\b", " ", text))]
    if len(nums) not in (3, 4):
        raise ForgeError(f"cannot read coordinates from {text!r}", 'write "x, y, z" or paste a vec3(...)')
    return tuple(nums)


def vec(c, name: str = "") -> Raw:
    return Raw(f"{name or f'vec{len(c)}'}(" + ", ".join(f"{v:g}" if v != int(v) else f"{v:.1f}" for v in c) + ")")
