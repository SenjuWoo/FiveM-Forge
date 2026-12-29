"""Two requests at the same time: what was asked before a wait and used after it."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow import Code
from ..flow_scripts import function_of, key_of, names_called
from ..taint_calls import LIMIT, classify
from ..taint_values import last_of
from . import checker, rule
from .client_way import GAIN, PAYS, _mentions, cleared, table_of
from .logic import _apart as apart

rule("WAIT-TWICE", "warning", "It is checked, then the script waits, then it is marked",
     "While the first request waits, the second passes the same check. Set the mark before the first wait, or let one UPDATE both check and mark.")
GIVES = re.compile(r"(?:add|give|deposit|refund|pay)\w*(?:money|cash|item|balance|funds)|^(?:pay|refund)$", re.I)
SENDER = re.compile(r"^_?(?:src|source|player)$", re.I)
LOCKS = re.compile(r"lock(?!er)|exclusive|mutex|atomic|synchroni[sz]ed?|^once$|^queued?$", re.I)     # they let one in at a time


# ---- two at the same time --------------------------------------------------------------------------------------------------------------

@checker
def waits(ctx):
    side = Code.of(ctx.run).side(ctx.res, "server")
    for s in side.listed:
        by_fn: dict = {}
        for c in s.calls:
            if c.owner is not None:
                by_fn.setdefault(c.owner, []).append(c)
        for fn, calls in by_fn.items():
            pauses = [c for c in calls if side.call_yields(c, s) == 2]
            if pauses:
                _marked_late(ctx, side, s, fn, pauses)
        _paid_early(ctx, side, s)


def _marked_late(ctx, side, s, fn: lp.Node, pauses: list) -> None:
    """`if cache[id] then return cache[id] end`, a wait, `cache[id] = row`."""
    text = s.f.text
    own = [n for n in s.nodes if n.owner is fn and n.k == "Index" and n.key.k not in ("Str", "Num") and key_of(n.obj) in side.state]
    marks = [n for n in own if n.up.k == "Assign" and any(t is n for t in n.up.targets) and not cleared(n)]
    reads = [n for n in own if n not in marks and n.up.k != "Assign" or n.up.k == "Assign" and not any(t is n for t in n.up.targets)]
    for m in marks:
        words = text[m.a:m.b]
        same = [r for r in reads if text[r.a:r.b] == words]
        if m.key.k == "Name" and m.key.decl and m.key.decl.kind == "loop":  # a list worked off at the start, or `runs[member] = run` for a crew
            same = [r for r in reads if r.a < m.a and key_of(r.obj) == key_of(m.obj) and r.key.k == "Name" and SENDER.search(r.key.name)]
            words = text[same[0].a:same[0].b] if same else words
        asked = next((r for r in same if r.a < m.a and (_stops(r, m) or _named_first(r, m))), None)
        between = [c for c in pauses if asked is not None and asked.b < c.a < m.up.b and not apart(c, m) and not _left(c, m) and not _there_at_once(s, c)]
        if not between:
            continue
        if any(LOCKS.search(last_of(names_called(c))) for c in [*between, *_around(m)]):
            continue
        first, last = between[0], between[-1]
        key = text[asked.key.a:asked.key.b]
        if any(last.b < r.a < m.up.b for r in same) or any(asked.b < x.a < first.a and x is not m and text[x.key.a:x.key.b] == key for x in marks):
            continue
        lock = bool(LIMIT.search(words)) or asked.key.k == "Name" and SENDER.search(asked.key.name)
        if not lock and not _changed(side, key_of(m.obj), fn):
            continue  # both make the same, and nobody writes into it
        harm = "a second request passes the same check" if lock else "two at the same time make it twice, and the second one replaces the first"
        value = m.up.values[0] if len(m.up.values) == 1 else m
        if lock and value.k in ("True", "Num", "Str", "Call", "Method"):
            fix = f"set {words} = true before line {first.line}, and nil again where it fails after that"
        elif lock:  # others read fields of the entry, `true` would break them
            fix = (f"before line {first.line}: if starting[{key}] then return end starting[{key}] = true, with a table `starting` of its own; "
                   f"starting[{key}] = nil on every way out")
        else:
            fix = f"look at {words} again after the wait, or keep a promise in it before"
        ctx.report("WAIT-TWICE", s.rel, m.line, f"`{words}` was asked for in line {asked.line}, then line {first.line} waits: {harm}", fix,
                   None if lock else "info")


def _there_at_once(s, wait: lp.Node) -> bool:
    """`while not DoesEntityExist(car) do Wait(0) end` after CreateVehicleServerSetter, which gives a car that is there."""
    loop = wait
    while loop is not None and loop.k != "While":
        loop = loop.up
    asked = {x.args[0].decl for x in lp.walk(loop.cond) if x.k == "Call" and lp.callee(x) == "DoesEntityExist" and x.args and x.args[0].k == "Name"} if loop else set()
    return any(d and d.value is not None and d.value.k == "Call" and lp.callee(d.value) == "CreateVehicleServerSetter" for d in asked)


def _around(n: lp.Node) -> list[lp.Node]:
    """The calls that `n` is an argument of, from the inside out: `Locked(key, function() ... end)`."""
    out = []
    while n.up is not None:
        n = n.up
        out += [n] if n.k in ("Call", "Method") else []
    return out


def _changed(side, table: tuple, fn: lp.Node) -> bool:
    """Somebody writes into an entry of this table, also after `local row = rows[id]` or `local row = load(id)`."""
    def entry(n: lp.Node, s) -> bool:
        while n.k == "Paren" or n.k == "Bin" and n.op in ("or", "and"):
            n = n.e if n.k == "Paren" else n.l
        if n.k == "Name" and n.decl and n.decl.kind == "local" and n.decl.value is not None:
            n = n.decl.value
        if n.k in ("Call", "Method"):
            return any(f is fn for f, _, _ in side.reach(function_of(n), s))
        return n.k == "Index" and key_of(n.obj) == table and n.key.k not in ("Str", "Num")

    for s in side.listed:
        for n in s.nodes:
            if n.k in ("Assign", "Compound"):
                if any(t.k == "Index" and entry(t.obj, s) for t in (n.targets if n.k == "Assign" else [n.target])):
                    return True
            elif n.k == "Call" and n.args and names_called(n) in ("table.insert", "table.remove") and entry(n.args[0], s):
                return True
    return False


def _left(c: lp.Node, m: lp.Node) -> bool:
    """After the wait the function returns, so the mark is never reached from there."""
    n = c
    while n.up is not None and n.up is not m.owner:
        n = n.up
        for body in [b for _, b in n.clauses] + ([n.orelse] if n.orelse else []) if n.k == "If" else []:
            if body and body[0].a <= c.a < body[-1].b and body[-1].k == "Return" and not body[0].a <= m.a < body[-1].b:
                return True
    return False


def _named_first(r: lp.Node, mark: lp.Node) -> bool:
    """`local row = rows[id] if row then return row end`"""
    if r.up.k != "Local" or r.up.values[0] is not r:
        return False
    row = r.up.decls[0]
    return any(n.k == "Name" and n.decl is row and r.b < n.a < mark.a and _stops(n, mark) for n in lp.walk(mark.owner))


def _same_entry(x: lp.Node, r: lp.Node) -> bool:
    return (x is not r and x.k == r.k == "Index" and x.key.k == r.key.k == "Name" and (x.key.name, x.key.decl) == (r.key.name, r.key.decl)
            and key_of(x.obj) == key_of(r.obj))


def _stops(r: lp.Node, mark: lp.Node) -> bool:
    """The read decides about the mark alone: `if t[k] then return end` or `if not t[k] then ... t[k] = v end`."""
    n, missing = r, False
    while n.up is not None and n.up.k in ("Bin", "Un", "Paren"):
        n = n.up
        if n.k == "Un" and n.op == "not" or n.k == "Bin" and n.op == "==" and "Nil" in (n.l.k, n.r.k):
            missing = not missing
        elif n.k == "Bin" and n.op == "and" and not missing and n.r.k == "Call" and any(_same_entry(x, r) for x in lp.walk(n.r)):
            pass  # `t[k] and DoesEntityExist(t[k].car)` asks about the same entry
        elif n.k == "Un" or n.k == "Bin" and n.op != ("and" if missing else "or"):
            return False  # something else decides as well
    if n.up is None or n.up.k != "If":
        return False
    body = next((b for c, b in n.up.clauses if c is n), None)
    return body is not None and (any(x.a <= mark.a < x.b for x in body) if missing else any(x.k == "Return" for x in body))


def _paid_early(ctx, side, s) -> None:
    """A row is read, its status is compared, money goes out, and only an UPDATE without that status notes it."""
    for note in s.calls:
        sql = _statement(note)
        m = re.match(r"\s*(?:update\s+`?(\w+)`?\s+set\b(.*?)\bwhere\b(.*)|delete\s+from\s+`?(\w+)`?\s+where\b(.*))", sql, re.I | re.S)
        if not m or note.owner is None:
            continue
        fn = note.owner
        while fn.owner is not None and fn.owner.k == "Func":
            fn = fn.owner  # out of pcall(function() ... end)
        table, sets, where = m[1] or m[4], m[2] or "", m[3] or m[5] or ""
        for test, row, col, value in sorted(_tests(s, fn), key=lambda x: not x[2]):
            word = rf"\b{re.escape(col)}\b"
            if test.a > note.a or not col and m[1] or col and (not re.search(word, sets) and not m[4] or re.search(word, where)):
                continue
            read = _read_from(side, s, row, table)
            if read is None or row.kind == "param" and not any(_mentions(x, {row}) for x in note.args[1:]):
                continue
            calls = [c for c in s.calls if fn.a <= c.a < fn.b]
            gain = next((c for c in calls if c.a > test.b and _gives(c)), None)
            if gain is None or note.a < gain.a and note.up.k != "CallStat" or any(LOCKS.search(last_of(names_called(c))) for c in _around(gain)):
                continue  # nothing is handed out, or the statement says whether this request was the first
            if any(c.a < gain.a and c.up.k != "CallStat" and PAYS.search(last_of(names_called(c))) for c in calls):
                continue  # somebody pays for it each time
            if any(x.k == "Assign" and fn.a <= x.a < gain.a and any(t.k == "Index" and t.obj.k == "Name" and t.obj.decl is row for t in x.targets)
                   for x in s.nodes):
                continue  # the row lives in memory and is marked there
            said = f"`{col}` in `{table}`" if col else f"the row of `{table}`"
            how = f"UPDATE {table} SET {col} = ... WHERE id = ? AND {col} = '{value}'" if col and m[1] else f"DELETE FROM {table} WHERE id = ?"
            ctx.report("WAIT-TWICE", s.rel, gain.line, f"{said} was read {f'in line {read}' if read else 'by the caller'}, and reading waits: "
                       f"two requests at the same time both see it and both get {names_called(gain)}",
                       f"first {how}, and go on only when it changed 1 row")
            break


def _tests(s, fn: lp.Node):
    """(comparison, variable of the row, column, value) for `row.status ~= 'paid'`, and (test, variable, "", "") for `not row`."""
    for n in s.nodes:
        if not fn.a <= n.a < fn.b:
            continue
        if n.k == "Bin" and n.op in ("==", "~=") and n.l.k == "Index" and n.l.obj.k == "Name" and n.l.obj.decl and n.l.key.k == "Str" \
                and n.r.k in ("Str", "Num", "True", "False"):
            yield n, n.l.obj.decl, str(n.l.key.value), s.f.text[n.r.a:n.r.b].strip("\"'")
        elif n.k == "Un" and n.op == "not" and n.e.k == "Name" and n.e.decl:
            yield n, n.e.decl, "", ""


def _read_from(side, s, row: lp.Decl, table: str) -> int | None:
    """The line that reads the row from the table, 0 for a row that was handed in, None when it does not come from the database."""
    if row.kind == "param":
        return 0
    c = row.value
    if c is None or c.k not in ("Call", "Method") or side.call_yields(c, s) != 2:
        return None
    said = [_statement(c)] if _statement(c) else \
        [_statement(x) for fn, there, _ in side.reach(function_of(c), s) for x in there.calls if fn.a <= x.a < fn.b]
    return c.line if any(re.match(r"\s*select\b", x, re.I) and table_of(x).lower() == table.lower() for x in said) else None


def _gives(c: lp.Node) -> bool:
    return (classify(c, names_called(c)) or ("",))[0] in GAIN or bool(GIVES.search(last_of(names_called(c))))


def _statement(c: lp.Node) -> str:
    return c.args[0].value if c.args and c.args[0].k == "Str" and isinstance(c.args[0].value, str) else ""
