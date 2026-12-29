"""SQL text with values in it, secrets, and what goes to everybody."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow import Code
from ..flow_scripts import key_of, names_called
from ..jsflow import pasted_sql
from ..util import read_text
from . import Ctx, checker, rule, server_checker
from .scripts import minified, once, scripts_of
from .timing import branch, wait_time

rule("SQL-CONCAT", "warning", "SQL built from pieces", "Values belong in ? placeholders: they cannot break the statement, and the statement is prepared once.")
rule("SECRET-CONVAR", "error", "A secret in a replicated or public convar", "setr sends the value to every client and sets shows it in the server list. Use set.")
rule("BROADCAST", "warning", "A broadcast to every player on a timer or with a whole table", "It is packed once and sent to all: size times players. Send changes only, or to the players nearby.")


# ---- SQL, secrets, broadcasts ----------------------------------------------------------------------------------------------------------

VALUE_SPOT = re.compile(r"(?:=|<|>|\blike|\bvalues\s*\([^)]*|\bin\s*\([^)]*)\s*[\"']?%?\Z", re.I)
FRAGMENT = re.compile(r"placeholder|column|field|where|clause|query|sql|table|limit|order|quer(y|ies)|marks", re.I)


def pasted(side, s, n, before="") -> list[tuple[str, lp.Node]]:
    """[(SQL text so far, node)] for every part of a statement that is no constant."""
    if n.k == "Bin" and n.op == "..":
        left = pasted(side, s, n.l, before)
        return left + pasted(side, s, n.r, before + (side.text(n.l, s) or ""))
    if n.k == "Paren":
        return pasted(side, s, n.e, before)
    if n.k == "Name" and n.decl and n.decl.kind == "local" and not n.decl.writes and n.decl.value is not None and n.decl.value.k in ("Bin", "Method"):
        return pasted(side, s, n.decl.value, before)
    if n.k == "Method" and n.name == "format":
        text = side.text(n.obj, s) or ""
        spots = [m.start() for m in re.finditer(r"%[-+ #0]*\d*(?:\.\d+)?[a-zA-Z]", text)]
        return [(before + text[:at], a) for at, a in zip(spots, n.args) if text[at:at + 2] not in ("%d", "%i", "%f")]
    return [(before, n)] if "\0" in (side.text(n, s) or "") else []


def outside(side, s, n, depth: int = 0) -> str:
    """The part of a piece of SQL that can come from outside, in the author's words; empty when it is made of literals and placeholders."""
    while n.k == "Paren":
        n = n.e
    text = side.text(n, s)
    if n.k in ("Str", "Num") or text and "\0" not in text or n.k == "Un" and n.op == "#" or depth > 4:
        return ""
    if n.k == "Bin" and n.op in ("..", "or", "and"):
        return outside(side, s, n.l, depth + 1) or outside(side, s, n.r, depth + 1)
    if n.k == "Method" and n.name in ("rep", "sub", "gsub", "format"):  # ('?, '):rep(#ids):sub(1, -3)
        return outside(side, s, n.obj, depth + 1) or next((hit for a in n.args if n.name == "format" and (hit := outside(side, s, a, depth + 1))), "")
    name = names_called(n) if n.k in ("Call", "Method") else lp.dotted(n) or ""
    if name in ("string.rep", "string.sub", "string.format") and n.args:
        return next((hit for a in (n.args if name == "string.format" else n.args[:1]) if (hit := outside(side, s, a, depth + 1))), "")
    if name == "table.concat" and n.args:
        listed = _entries(side, s, n.args[0])
        if not listed:  # filled somewhere else
            name = lp.dotted(n.args[0]) or "the list"
            return "" if FRAGMENT.search(name) else name
        return next((hit for x in listed if (hit := outside(side, s, x, depth + 1))), "")
    if n.k == "Name" and n.decl and n.decl.kind == "local" and not n.decl.writes and n.decl.value is not None and n.decl.value.k in ("Bin", "Method",
            "Call"):
        return outside(side, s, n.decl.value, depth + 1)
    if name in ("tonumber", "math.floor", "os.time", "GetConvarInt", "MySQL.escape") or FRAGMENT.search(name):
        return ""
    if n.k == "Index" and n.key.k == "Str" and n.key.value == "id" and n.obj.k == "Name" and n.obj.decl:  # row.id, also after row = rows[i]
        row = n.obj.decl.value if n.obj.decl.kind == "local" else None
        if n.obj.decl.kind == "loop" or row is not None and row.k == "Index" and row.key.k == "Name" and row.key.decl and row.key.decl.kind == "loop":
            return ""
    if n.k == "Name" and n.decl and n.decl.kind == "loop" and _own_key(side, n):
        return ""
    return name or "a value"


def _own_key(side, n: lp.Node) -> bool:
    """`id` of `for id, door in pairs(doors)`, where doors is a table of the server: an id it gave out itself."""
    loop = n
    while loop is not None and not (loop.k == "GenFor" and n.decl in loop.decls):
        loop = loop.up
    if loop is None or n.decl is not loop.decls[0] or len(loop.values) != 1:
        return False
    listed = loop.values[0]
    return listed.k == "Call" and names_called(listed) == "pairs" and bool(listed.args) and key_of(listed.args[0]) in side.state


def _entries(side, s, table) -> list[lp.Node]:
    """What a script puts into a list."""
    key = key_of(table)
    if table.k == "Table":
        return [x for _, x in table.items]
    if not key:
        return []
    out = [x for v in s.values.get(key, ()) if v.k == "Table" for _, x in v.items]
    for n in s.nodes:
        if n.k == "Assign":
            out += [v for t, v in zip(n.targets, n.values) if t.k == "Index" and key_of(t.obj) == key]
        elif n.k == "Call" and lp.callee(n) == "table.insert" and len(n.args) > 1 and key_of(n.args[0]) == key:
            out.append(n.args[-1])
    return out


def _statements(side, s, n) -> list[lp.Node]:
    """The query expressions: the argument itself, or each entry's `query` in a transaction list."""
    if n.k == "Name" and n.decl and n.decl.kind == "local" and not n.decl.writes and n.decl.value is not None and n.decl.value.k == "Table":
        n = n.decl.value
    if n.k != "Table":
        return [n]
    out = []
    for key, x in n.items:
        if key is not None:
            continue
        if x.k == "Table":
            field = next((v for k, v in x.items if k is not None and k.k == "Str" and k.value == "query"), None)
            out.append(field if field is not None else x)
        elif x.k == "Name" and x.decl and x.decl.kind == "local" and not x.decl.writes and x.decl.value is not None and x.decl.value.k == "Table":
            out += _statements(side, s, x.decl.value)
        else:
            out.append(x)
    return out or [n]


@checker
def sql_text(ctx):
    report = once(ctx)
    from ..taint_calls import is_sql
    for side, s in scripts_of(ctx):
        for c in s.calls:
            if side.name != "server" or not c.args or not is_sql(names_called(c)):
                continue
            for q in _statements(side, s, c.args[0]):
                for before, n in pasted(side, s, q):
                    if re.match(r"\s*(select|insert|update|delete|replace)\b", before, re.I) and VALUE_SPOT.search(before) and (part := outside(side, s,
                            n)):
                        report("SQL-CONCAT", s, c.line, f"`{part}` is pasted into the SQL text", "'... WHERE id = ?', { id }")
    for rel, sides, text in Code.of(ctx.run).foreign(ctx.res):
        if "server" in sides and not minified(text):
            for at, before, value in pasted_sql(text):
                if VALUE_SPOT.search(before) and not FRAGMENT.search(value) and re.fullmatch(r"[\w$.\[\]]+", value):
                    ctx.report("SQL-CONCAT", rel, text.count("\n", 0, at) + 1, f"`{value}` is pasted into the SQL text", "'... WHERE id = ?', [id]")


@checker
def secrets(ctx):  # keys in files: exposed.py
    for s in Code.of(ctx.run).side(ctx.res, "server").scripts:
        for c in s.calls:
            if lp.callee(c) == "SetConvarReplicated" and c.args and c.args[0].k == "Str" and re.search(r"token|secret|webhook|passw|api_?key", c.args[0].value, re.I):
                ctx.report("SECRET-CONVAR", s.rel, c.line, f"'{c.args[0].value}' is replicated to every client", "SetConvar, or keep it in a local")


@server_checker
def config_secrets(rep):
    root = rep.root
    for base in [root, *(root.parents if root else ())][:4] if root else []:
        cfgs = [p for p in base.glob("*.cfg") if p.is_file()]
        for p in cfgs:
            for i, line in enumerate(read_text(p).splitlines(), 1):
                m = re.match(r"\s*(setr|sets)\s+[\"']?(\S*(?:token|secret|webhook|passw|api_?key|connection_string)\S*?)[\"']?\s+[\"']?(\S+)", line, re.I)
                if m and len(m[3].strip("\"'")) > 5 and rep.resources:
                    Ctx(rep, rep.resources[0]).report("SECRET-CONVAR", f"{p.name}", i, f"`{m[1]} {m[2]}` sends the value to {'every client' if m[1].lower() == 'setr' else 'the public server list'}", f"set {m[2]} ...")
        if cfgs:
            return


@checker
def broadcasts(ctx):
    side = Code.of(ctx.run).side(ctx.res, "server")
    for s in side.listed:
        for c in s.calls:
            if lp.callee(c) not in ("TriggerClientEvent", "TriggerLatentClientEvent") or len(c.args) < 2:
                continue
            to = c.args[1]
            if not (to.k == "Un" and to.op == "-" and to.e.k == "Num" and to.e.value == 1):
                continue
            loop = c.up
            while loop is not None and loop.k not in ("While", "Repeat", "Func"):
                loop = loop.up
            if loop is not None and loop.k != "Func" and not branch(c, loop):
                waits = [wait_time(w) for w in s.calls if w.owner is c.owner and lp.callee(w) in ("Wait", "Citizen.Wait") and loop.line <= w.line <= loop.end]
                if waits and None not in waits and max(waits) < 1000:
                    ctx.report("BROADCAST", s.rel, c.line, f"sent to every player every {max(waits):g} ms", "send on change, or use a state bag")
                    continue
            whole = [a for a in c.args[2:] if key_of(a) in side.state and not _temporary(s, a)]
            if whole and loop is not None and loop.k != "Func":
                ctx.report("BROADCAST", s.rel, c.line, f"the whole table `{lp.dotted(whole[0])}` goes to every player on a timer", "send the entry that changed")


def _temporary(s, a) -> bool:
    """A local of a function: a batch, not the table the resource keeps."""
    return a.k == "Name" and a.decl is not None and any(n.k == "Local" and n.owner.k == "Func" and a.decl in n.decls for n in s.nodes)
