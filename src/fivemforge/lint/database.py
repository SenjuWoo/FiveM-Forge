"""What a script asks the database: values that do not fit the question marks, names the tables do not have, answers read in the wrong shape or too early.

How the values are matched is the code of oxmysql 2.13 (src/utils/parseArguments.ts, lib/MySQL.lua): too many raise an error, too few become NULL.
"""
from __future__ import annotations

import difflib
import re

from .. import luaparse as lp
from .. import sqltables
from ..flow import Code
from ..flow_scripts import names_called
from ..kinds import Kinds
from ..repair import close, on_line, said, swap
from ..util import read_text
from . import checker, rule
from .mistakes import bare, shown, value_of
from .scripts import once

rule("SQL-PARAMS", "error", "The values do not fit the question marks of the statement",
     "oxmysql puts NULL where a value is missing and raises an error when there is one too many. The statement then finds nothing or stores half a row.")
rule("SQL-NAME", "error", "A table or a column that does not exist", "The database answers with an error, and the script gets nothing. The names come from the CREATE TABLE statements of this resource.")
rule("SQL-ROWS", "error", "The answer of a query has another shape",
     "MySQL.query gives a list of rows, also for a single one: rows[1].money. MySQL.single gives the row itself, MySQL.scalar the bare value.")
rule("SQL-ALL", "warning", "A statement without WHERE changes every row", "It is meant for one player or one thing, and it does it to all of them.")
rule("LATE-ANSWER", "error", "An answer is read before it is there", "The function in the call runs later, when the answer arrives. The lines below it run at once and still see the old value.")
rule("QUERY-LOOP", "warning", "One question to the database for every row of another one", "A hundred rows are a hundred trips, one after the other. A JOIN or `WHERE id IN (?)` asks once.")
rule("PLATE-BLANKS", "info", "A number plate is compared with the blanks around it",
     "The game pads a plate to eight characters. A database or a table that knows it without the blanks does not find it.")

METHOD = re.compile(r"^(?:MySQL(?:\.(?:Async|Sync))?|exports\.oxmysql)[.:](\w+?)(?:_async|Sync)?(?:\.await)?$")
SHAPE = {"query": "rows", "fetchAll": "rows", "rawExecute": "rows", "executeSync": "rows", "single": "row", "fetchSingle": "row", "scalar": "value", "fetchScalar": "value"}
MARK = re.compile(r"\?(?!\?)")
NAMED = re.compile(r"(?<![\"'\w:@])[:@]([A-Za-z]\w*)")
ANSWERS_LATER = re.compile(r"^MySQL\.(?:Async\.)?\w+$|^exports\.oxmysql:\w+$|^PerformHttpRequest$|TriggerServerCallback$|TriggerCallback$|TriggerClientCallback$|^lib\.callback$")
TRIMMED = re.compile(r"(?i)trim|gsub|match|getplate|plate$")
ANY_ROW = re.compile(r"\b(?:where|limit|join)\b", re.I)


def method_of(c) -> str:
    m = METHOD.match(names_called(c))
    return m[1] if m and m[1] not in ("ready", "store", "startTransaction", "transaction") else ""


class Schema:
    """The tables this resource creates itself, with their columns: only these can be judged."""

    def __init__(self, ctx, code):
        self.columns: dict[str, set[str]] = {}
        self.ctx = ctx
        altered: set[str] = set()
        texts = [read_text(ctx.res.path / rel) for rel in ctx.res.files if rel.endswith(".sql") and (ctx.res.path / rel).stat().st_size < 5_000_000]
        side = code.side(ctx.res, "server")
        texts += [t for s in side.scripts for n in s.nodes if n.k == "Str" and re.search(r"(?i)\b(?:create|alter)\s+table\b", n.value) for t in [n.value]]
        for text in texts:
            for name, columns in sqltables.read(text).created.items():
                if "\0" not in name and columns:
                    self.columns.setdefault(name.lower(), set()).update(c.split(" ")[0] for c in columns)
            altered |= {m.lower() for m in re.findall(r"(?i)\balter\s+table\s+(?:if\s+exists\s+)?`?(\w+)", text)}
        self.altered = altered
        self._foreign: set[str] | None = None

    def foreign(self) -> set[str]:
        """Tables other resources of the project create."""
        if self._foreign is None:
            run = self.ctx.run
            if not hasattr(run, "_created"):  # read once, not once for each resource
                run._created = {r.path: _created(r) for r in run.resources}
            self._foreign = set().union(*(names for path, names in run._created.items() if path != self.ctx.res.path))
        return self._foreign


def _created(res) -> set[str]:
    """The tables a resource creates, in its scripts and in its SQL files."""
    out = set()
    for rel in res.files:
        if rel.endswith((".sql", ".lua")) and (res.path / rel).stat().st_size < 2_000_000:
            text = read_text(res.path / rel)
            if "create" in text or "CREATE" in text or "Create" in text:
                out |= {m.lower() for m in re.findall(r"(?i)\bcreate\s+table\s+(?:if\s+not\s+exists\s+)?`?(\w+)", text)}
    return out


@checker
def database(ctx):
    report, code = once(ctx), Code.of(ctx.run)
    side = code.side(ctx.res, "server")
    for sd in (side, code.side(ctx.res, "client")):
        for s in sd.listed:
            for c in s.calls:
                if ANSWERS_LATER.search(names_called(c)) and c.args:
                    _too_early(sd, s, c, report)
                elif lp.callee(c) == "GetVehicleNumberPlateText":
                    _plate(s, c, report)
    if not any(METHOD.match(names_called(c)) for s in side.listed for c in s.calls):
        return
    schema, kinds = Schema(ctx, code), Kinds.of(side)
    entries = {id(e.fn): e for e in code.entries(ctx.res) if e.fn is not None and e.side == "server"}
    for s in side.listed:
        for c in s.calls:
            method = method_of(c)
            if not method or not c.args or not side.live(c, s):
                continue
            sql = side.text(c.args[0], s)
            if sql:
                _values(kinds, s, c, sql, report)
                _names(s, c, sql, schema, report)
                _all_rows(side, s, c, sql, entries, report)
                if SHAPE.get(method) and re.match(r"\s*select\b", sql, re.I):
                    _shape(side, s, c, SHAPE[method], report)
            if names_called(c).endswith((".await", "Sync")) or ".Sync." in names_called(c):
                _per_row(side, s, c, entries, report)
    for e in entries.values():
        if e.kind in ("event", "callback", "command", "item") and e.open:
            _old_balance(side, e, report)


# ---- the values ------------------------------------------------------------------------------------------------------------------------------------

def _values(kinds, s, c, sql: str, report) -> None:
    if "\0" in sql:
        return
    marks, named = len(MARK.findall(sql)), list(dict.fromkeys(NAMED.findall(re.sub(r"'[^']*'|\"[^\"]*\"", "''", sql))))
    given = value_of(c.args[1]) if len(c.args) > 1 else None
    if given is None or given.k == "Func":
        if marks and len(c.args) < 3:
            report("SQL-PARAMS", s, c.line, f"{_marks(marks)} and no values: NULL is asked for", f"{shown(s, c.args[0], 60)}, {{ ... }}")
        return
    if given.k == "Table" and given is not bare(c.args[1]) and sum(n.k == "Name" and n.decl is bare(c.args[1]).decl for n in s.nodes) > 1:
        return  # `values[#values + 1] = id` may come in between
    if given.k != "Table":
        if marks and kinds.kind(given, s) in ("number", "text", "boolean"):
            report("SQL-PARAMS", s, c.line, f"the values have to be a table, and {shown(s, c.args[1])} is none: this raises an error", f"{{ {shown(s, c.args[1])} }}", edit=[swap(s, c.args[1], f"{{ {said(s, c.args[1])} }}")], safe=True)
        return
    keys = [k for k, _ in given.items]
    if marks and not named and all(k is None for k in keys):
        last = bare(given.items[-1][1]) if given.items else None
        if last is not None and last.k in ("Call", "Method", "Vararg") and given.items[-1][1].k != "Paren" and (last.k == "Vararg" or len(keys) < marks):
            return  # it can give several values
        if len(keys) < marks:
            missing = _spots(sql)[len(keys):]
            name = next((x for x in missing if x), "")
            report("SQL-PARAMS", s, c.line, f"{_marks(marks)}, but {len(keys)} value{'s' * (len(keys) != 1)}: " + (f"`{name}` becomes NULL" if name else "the rest becomes NULL"),
                   "one value for every question mark, in the same order")
        elif len(keys) > marks:
            report("SQL-PARAMS", s, c.line, f"{_marks(marks)}, but {len(keys)} values: oxmysql refuses the statement", "one value for every question mark, in the same order")
    elif named and not marks and keys and all(k is not None and k.k == "Str" for k in keys):
        have = {k.value.lstrip("@:") for k in keys}
        for name in named:
            if name not in have:
                near = difflib.get_close_matches(name, have - set(named), 1, 0.5) or sorted(have - set(named))[:1]
                report("SQL-PARAMS", s, c.line, f"nobody gives a value for @{name}: it is NULL" + (f", and '{near[0]}' is given but not used" if near else ""),
                       f"['@{name}'] = ...")
                break


def _marks(n: int) -> str:
    return f"{n} question mark{'s' * (n != 1)}"


def _spots(sql: str) -> list[str]:
    """The column every question mark belongs to, "" where that is not plain."""
    into = re.search(r"(?is)\binto\s+`?\w+`?\s*\(([^()]*)\)\s*values?\s*\((\s*(?:[^()]|\([^()]*\))*)\)", sql)
    if into:
        columns = [x.strip(" `\n\t\r") for x in into[1].split(",")]
        values = re.split(r",(?![^()]*\))", into[2])
        if len(values) == len(columns):
            head = [col for col, v in zip(columns, values) for _ in MARK.findall(v)]
            return head + [""] * (len(MARK.findall(sql)) - len(head))
    out = []
    for m in MARK.finditer(sql):
        before = re.search(r"`?(\w+)`?\s*(?:=|<=?|>=?|<>|!=|like)\s*(?:`?\w+`?\s*[+-]\s*)?\Z", sql[:m.start()], re.I)
        out.append(before[1] if before else "")
    return out


# ---- the names -------------------------------------------------------------------------------------------------------------------------------------

def _names(s, c, sql: str, schema: Schema, report) -> None:
    if not schema.columns:
        return
    found = sqltables.read(sql)
    if found.created:
        return
    names = {n for n in found.names() if "\0" not in n}
    for name in names:
        if name.lower() in schema.columns or name.lower() in schema.altered:
            continue
        near = difflib.get_close_matches(name.lower(), schema.columns, 1, 0.85)
        if near and name.lower() not in schema.foreign():
            report("SQL-NAME", s, c.line, f"no table is called `{name}`, did you mean `{near[0]}`?", f"`{near[0]}`", edit=[on_line(s.rel, c.line, name, near[0])], safe=close(name, near[0]))
            return
    if len(names) != 1 or "\0" in sql or re.search(r"(?i)\b(?:join|union|with)\b|\(\s*select\b", sql):
        return
    table = names.pop().lower()
    have = schema.columns.get(table)
    if not have or table in schema.altered or table in schema.foreign():
        return
    for column in _columns(sql):
        if column.lower() not in have:
            near = difflib.get_close_matches(column.lower(), have, 1, 0.6)
            report("SQL-NAME", s, c.line, f"`{table}` has no column `{column}`" + (f", did you mean `{near[0]}`?" if near else f"; it has {', '.join(sorted(have)[:8])}"),
                   f"`{near[0]}`" if near else "the name of the CREATE TABLE statement, or add the column there",
                   edit=[on_line(s.rel, c.line, column, near[0])] if near else None, safe=bool(near) and close(column, near[0]))
            return


def _columns(sql: str) -> list[str]:
    """Names that can only be columns: before `=` in SET and WHERE, in the list of an INSERT, in a plain SELECT list."""
    plain = re.sub(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"", "''", sql)
    out = []
    into = re.search(r"(?is)\binto\s+`?\w+`?\s*\(([^()]*)\)\s*(?:values?|select)\b", plain)
    if into:
        out += [x.strip(" `\n\t\r") for x in into[1].split(",")]
    listed = re.match(r"(?is)\s*select\s+(?:distinct\s+)?((?:`?\w+`?\s*,\s*)*`?\w+`?)\s+from\b", plain)
    if listed:
        out += [x.strip(" `\n\t\r") for x in listed[1].split(",")]
    aliases = {m.lower() for m in re.findall(r"(?i)\bas\s+`?(\w+)", plain)}
    for m in re.finditer(r"(?i)(?:\bset|\bwhere|\band|\bor|,)\s+`?(\w+)`?\s*(?:=|<=?|>=?|<>|!=|\bin\s*\(|\blike\b|\bis\b)", plain):
        out.append(m[1])
    return [x for x in out if re.fullmatch(r"[A-Za-z_]\w*", x) and x.lower() not in aliases and x.upper() not in ("NULL", "TRUE", "FALSE", "NOT")]


# ---- the answer ------------------------------------------------------------------------------------------------------------------------------------

def _holder(side, s, c):
    """The variable that gets the answer: `local x = MySQL.query.await(...)`, or the first parameter of the function given to it."""
    if names_called(c).endswith((".await", "Sync")) or ".Sync." in names_called(c):
        up = c.up
        if up.k == "Local" and len(up.values) >= 1 and up.values[0] is c and not up.decls[0].writes:
            return up.decls[0], s
        return None, s
    for a in c.args[1:3]:
        for fn, there in side.resolve(a, s)[:1] if bare(a).k in ("Func", "Name") else ():
            if fn.params and not fn.params[0].writes:
                return fn.params[0], there
    return None, s


OF_RESULT = {"affectedRows", "insertId", "changedRows", "warningStatus", "info", "n"}


def _one_row(s, c) -> list | None:
    """The same question for one row instead of a list."""
    what = said(s, c.fn) if c.k == "Call" else ""
    return [swap(s, c.fn, what.replace("query", "single", 1))] if re.fullmatch(r"MySQL\.query(\.await)?", what) else None


def _shape(side, s, c, shape: str, report) -> None:
    decl, there = _holder(side, s, c)
    if decl is None:
        up = c.up
        while up.k == "Paren":
            up = up.up
        if up.k == "Index" and up.key.k == "Str" and shape == "rows" and up.key.value not in OF_RESULT:
            report("SQL-ROWS", s, c.line, f"MySQL.query gives a list, so .{up.key.value} is nil", f"MySQL.single.await(...).{up.key.value}", edit=_one_row(s, c), safe=True)
        return
    for n in there.nodes:
        if n.k != "Index" or n.obj.k != "Name" or n.obj.decl is not decl or n.up.k in ("Assign",) and n in n.up.targets:
            continue
        name = decl.name
        if shape == "rows" and n.key.k == "Str" and n.key.value not in OF_RESULT:
            report("SQL-ROWS", there, n.line, f"`{name}` is a list of rows, so {name}.{n.key.value} is nil", f"MySQL.single instead of MySQL.query, or {name}[1].{n.key.value}", safe=True,
                   edit=_one_row(s, c) if all(x.up.k == "Index" and x.up.key.k == "Str" or x.up.k in ("If", "Un", "Bin") and getattr(x.up, "op", "") != "#"
                                              for x in there.nodes if x.k == "Name" and x.decl is decl) else None)
            return
        if shape == "row" and n.key.k == "Num":
            report("SQL-ROWS", there, n.line, f"`{name}` is the row itself, so {name}[{n.key.value:g}] is nil", name, safe=True,
                   edit=[swap(there, x, name) for x in there.nodes if x.k == "Index" and x.obj.k == "Name" and x.obj.decl is decl and x.key.k == "Num"])
            return
        if shape == "value" and n.key.k in ("Str", "Num") and not (n.up.k in ("Call", "Method") and n.up.args and n not in n.up.args):
            report("SQL-ROWS", there, n.line, f"`{name}` is one bare value, so {shown(there, n)} is nil or an error", name)
            return


def _old_balance(side, e, report) -> None:
    """`balance = SELECT ... if balance >= 500 then UPDATE ... balance - 500`: between the two another request has read the same balance."""
    read: list[tuple] = []
    for c in e.script.calls:
        sql = side.text(c.args[0], e.script) if method_of(c) and c.owner is e.fn and c.args else None
        if not sql or "\0" in sql:
            continue
        tables = {t.lower() for t in sqltables.read(sql).names()}
        if re.match(r"\s*select\b", sql, re.I) and side.call_yields(c, e.script) == 2:
            read.append((c, tables, sql))
        less = re.search(r"(?is)\bset\b.*?`?(\w+)`?\s*=\s*`?\1`?\s*-", sql)
        if not less or not re.match(r"\s*update\b", sql, re.I):
            continue
        where = re.split(r"(?i)\bwhere\b", sql, maxsplit=1)
        first = next((r for r in read if r[1] & tables and re.search(rf"(?i)\b{less[1]}\b|\*", r[2])), None)
        if first and not (len(where) > 1 and re.search(rf"(?i)\b{less[1]}`?\s*>", where[1])):
            report("RACE", e.script, c.line, f"`{less[1]}` was read in line {first[0].line}; two quick requests read the same value, and both take from it",
                   f"... WHERE ... AND {less[1]} >= ?  -- and go on only when the answer is 1 changed row", "error")
            return


def _all_rows(side, s, c, sql: str, entries, report) -> None:
    if not re.match(r"\s*(?:update|delete)\b", sql, re.I) or ANY_ROW.search(sql) or "\0" in sql:
        return
    e = entries.get(id(c.owner))
    if e is None or e.kind == "event" and not e.open:
        return
    asked = [d for d in e.fn.params if d.reads and d.name not in ("rawCommand", "raw", "_")]
    if not asked or not (e.kind == "command" and len(e.fn.params) > 1 and e.fn.params[1].reads or e.kind != "command"):
        return
    table = (re.search(r"(?i)\b(?:update|from)\s+`?(\w+)", sql) or [None, "the table"])[1]
    does = "empties" if re.match(r"(?i)\s*delete", sql) else "changes"
    report("SQL-ALL", s, c.line, f"this {does} every row of `{table}`, whoever is meant with {asked[-1].name}", "... WHERE <column> = ?', { value })")


def _too_early(side, s, c, report) -> None:
    """`MySQL.scalar(sql, values, function(value) money = value end) if money then`"""
    for a in c.args[1:]:
        fn = bare(a)
        if fn.k != "Func":
            continue
        for x in lp.walk(fn):
            d = x.decl if x.k == "Name" and x.write else None
            if d is None or d.kind != "local" or x.owner is not fn or d.value is not None and bare(d.value).k not in ("Nil", "Table", "False", "Num"):
                continue
            uses = [n for n in s.nodes if n.k == "Name" and n.decl is d and n is not x]
            if any(n.write and not _inside(n, fn) for n in uses):
                continue
            later = [n for n in uses if n.a > c.b and n.owner is c.owner and not n.write]
            if not later or not _made_in(d, c.owner, s):
                continue
            first = later[0]
            if any(w.owner is c.owner and c.b < w.a < first.a and (side.call_yields(w, s) or 0) >= 1 for w in s.calls) or _loops(first, c.owner) or _loops(c, c.owner):
                continue
            fix = f"local {d.name} = " + names_called(c) + ".await(...)" if names_called(c).startswith("MySQL.") else "put the lines that need it into that function"
            report("LATE-ANSWER", s, first.line, f"`{d.name}` is set in line {x.line} when the answer arrives, and here it is not there yet", fix)
            return


def _made_in(d, fn, s) -> bool:
    return any(n.k == "Local" and d in n.decls and n.owner is fn for n in s.nodes)


def _inside(n, fn) -> bool:
    while n is not None:
        if n is fn:
            return True
        n = n.up
    return False


def _loops(n, fn) -> bool:
    while (n := n.up) is not None and n is not fn:
        if n.k in ("While", "Repeat"):
            return True
    return False


def _per_row(side, s, c, entries, report) -> None:
    n = c
    while (below := n) is not None and (n := n.up) is not None and n is not c.owner:
        if n.k != "GenFor" or not n.values or any(below is v for v in n.values):     # the list of a loop is asked for once
            continue
        it = bare(n.values[0])
        over = value_of(it.args[0]) if it.k == "Call" and lp.callee(it) in ("pairs", "ipairs") and it.args else None
        if over is None or over.k not in ("Call", "Method") or SHAPE.get(method_of(over)) != "rows":
            continue
        level = None if id(c.owner) in entries else "info"
        report("QUERY-LOOP", s, c.line, f"{shown(s, c.fn if c.k == 'Call' else c.obj, 40)} runs once for every row of line {over.line}, one after the other",
               "ask for both with one JOIN, or for all of them with WHERE ... IN (?)", level)
        return


def _plate(s, c, report) -> None:
    up = c.up
    if up.k == "Local" and up.values and up.values[0] is c:
        d = up.decls[0]
        if d.writes:
            return
        for n in s.nodes:
            if n.k == "Name" and n.decl is d and (how := _compared(s, n)):
                report("PLATE-BLANKS", s, n.line, f"{how} with `{d.name}` as the game gives it, blanks and all (line {c.line})", f"local {d.name} = {shown(s, c)}:gsub('^%s+', ''):gsub('%s+$', '')")
                return
    elif how := _compared(s, c):
        report("PLATE-BLANKS", s, c.line, f"{how} with the plate as the game gives it, blanks and all", "string.strtrim(GetVehicleNumberPlateText(vehicle))")


def _compared(s, n) -> str:
    up = n.up
    if up.k == "Table" and up.up.k in ("Call", "Method") and method_of(up.up):
        return "the database is asked"
    return ""
