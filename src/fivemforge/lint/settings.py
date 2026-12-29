"""Tables one file writes and others read: the config and its settings, texts of a language, files the resource keeps for itself."""
from __future__ import annotations

import json
import re
from difflib import get_close_matches

from .. import luaparse as lp
from ..flow import Code
from ..repair import after, close, swap, respelled
from ..util import read_text
from . import checker, rule
from .mistakes import bare, shown, value_of
from .scripts import once, scripts_of

rule("CONFIG-NAME", "error", "A setting that the config does not have", "Lua gives nil for a name that is not there, without a word. The error comes later, where the value is used.")
rule("CONFIG-SIDE", "error", "A setting that only the other side has", "A file under server_scripts never reaches the players, one under client_scripts never the server. The other side reads nil.")
rule("LOAD-ORDER", "error", "A file reads something that a later file makes", "Scripts run in the order of the manifest, shared_scripts first. While this file loads, the later one has not run.")
rule("CONFIG-WRITTEN", "warning", "What one player does is written into the table all share", "`local task = Config.Tasks[name]` is the same table, not a copy. The next player overwrites what the first one needs.")
rule("TEXT-MISSING", "warning", "A text that no language file has", "The player sees the name of the text instead of the text.")
rule("FILE-FIRST", "error", "A file is read that is not there on the first start",
     "LoadResourceFile gives nil when the file is missing, and json.decode(nil) gives nil too: the first pairs() or the first field of it raises an error.")

SETTINGS = re.compile(r"(?i)^(config|cfg|settings?|shared|sharedconfig|configs?_?\w*)$")
TOLD = {"locale": "ox", "_U": "esx", "_": "esx", "TranslateCap": "esx", "Translate": "esx"}


# ---- the config ---------------------------------------------------------------------------------------------------------------------------------

class Table:
    """A global table and what every file writes into its first level."""

    def __init__(self):
        self.fields: dict[str, list] = {}   # name -> [(script, node)]
        self.open = False                   # keys that only a run knows
        self.made: list = []                # where the table itself is made


def tables(side) -> dict[str, Table]:
    """{name: Table} for the global tables of the resource whose name says that they hold settings."""
    out: dict[str, Table] = {}
    for s in [*side.scripts, *side.imports]:
        for n in s.nodes:
            if n.k not in ("Assign", "Function"):
                continue
            targets = n.targets if n.k == "Assign" else [n.target]
            for i, t in enumerate(targets):
                chain, root = [], t
                while root.k == "Index":
                    chain.insert(0, root.key)
                    root = root.obj
                if root.k != "Name" or root.decl or not SETTINGS.match(root.name):
                    continue
                table = out.setdefault(root.name, Table())
                value = bare(n.values[i]) if n.k == "Assign" and i < len(n.values) else None
                if not chain:
                    table.made.append((s, n))
                    made = value.r if value is not None and value.k == "Bin" and value.op == "or" else value
                    if made is None or bare(made).k != "Table":
                        table.open = True
                        continue
                    for key, _ in bare(made).items:
                        if key is not None and key.k == "Str":
                            table.fields.setdefault(key.value, []).append((s, n))
                        elif key is not None:
                            table.open = True
                elif chain[0].k == "Str":
                    if len(chain) == 1:
                        table.fields.setdefault(chain[0].value, []).append((s, n))
                elif chain[0].k != "Num":
                    table.open = True
        for c in s.calls:
            if lp.callee(c) in ("setmetatable", "rawset", "table.merge", "lib.table.merge") and c.args and bare(c.args[0]).k == "Name" and not bare(c.args[0]).decl:
                out.setdefault(bare(c.args[0]).name, Table()).open = True
    return out


def _tested(n) -> bool:
    """The script knows that it may be missing: `if Config.Debug then`, `Config.Range or 3.0`."""
    up = n.up
    while up.k == "Paren" or up.k == "Un" and up.op == "not":
        n, up = up, up.up
    return up.k in ("If", "While", "Repeat") or up.k == "Bin" and up.op in ("or", "and", "==", "~=")


@checker
def config(ctx):
    report, code = once(ctx), Code.of(ctx.run)
    sides = {name: code.side(ctx.res, name) for name in ("client", "server")}
    have = {name: tables(side) for name, side in sides.items()}
    order = {name: {rel: i for i, rel in enumerate(r["rel"] for r in ctx.res.script_files(name, ctx.others) if r["owner"] == ctx.name)} for name in sides}
    for side, s in scripts_of(ctx):
        if side.dynamic:
            continue
        other = "server" if side.name == "client" else "client"
        for n in s.nodes:
            if n.k != "Index" or n.key.k != "Str" or n.obj.k != "Name" or n.obj.decl or n.obj.name not in have[side.name]:
                continue
            table, name = have[side.name][n.obj.name], n.key.value
            if n.up.k == "Assign" and any(t is n for t in n.up.targets) or not side.live(n, s):
                continue
            if name not in table.fields:
                if table.open or not table.made or n.up.k == "Function":
                    continue
                far = have[other].get(n.obj.name)
                if far and name in far.fields and name not in table.fields:
                    where, _ = far.fields[name][0]
                    if not (_tested(n) and _only_tested(s, n)):
                        report("CONFIG-SIDE", s, n.line, f"{n.obj.name}.{name} is written in {where.rel}, which only the {other} loads: here it is nil",
                               f"move it to a file under shared_scripts{', when players may see it' if other == 'server' else ''}, or send the value with an event")
                    continue
                near = get_close_matches(name, table.fields, 1, 0.8)
                if near:
                    report("CONFIG-NAME", s, n.line, f"{n.obj.name}.{name} is written nowhere, did you mean {n.obj.name}.{near[0]}?", f"{n.obj.name}.{near[0]}",
                           edit=[swap(s, n, f"{n.obj.name}.{near[0]}")], safe=close(name, near[0]))
                elif not _tested(n) and (n.up.k == "Index" and n.up.obj is n or n.up.k == "Bin" and n.up.op not in ("==", "~=")):
                    report("CONFIG-NAME", s, n.line, f"{n.obj.name}.{name} is written nowhere, and this line needs it", f"{n.obj.name}.{name} = ...  -- in {table.made[0][0].rel}")
            elif n.owner.k != "Func" and s.res is ctx.res:
                mine = order[side.name].get(s.rel)
                places = [(order[side.name].get(there.rel), there, x) for there, x in [*table.fields[name], *table.made] if there.res is ctx.res]
                if mine is not None and places and all(at is not None and at > mine for at, _, _ in places) and not _tested(n):
                    first = min(places, key=lambda p: p[0])[1]
                    report("LOAD-ORDER", s, n.line, f"{n.obj.name} is made in {first.rel}, and the manifest loads that file after this one", f"list '{first.rel}' above '{s.rel}' in fxmanifest.lua")
        if side.name == "server":
            _written(side, s, report)


def _only_tested(s, n) -> bool:
    return all(_tested(x) for x in s.nodes if x.k == "Index" and x.key.k == "Str" and x.key.value == n.key.value and lp.dotted(x) == lp.dotted(n))


def _written(side, s, report) -> None:
    """`local task = Config.Tasks[name]  task.started = os.time()`"""
    for n in s.nodes:
        if n.k != "Assign" or n.owner.k != "Func":
            continue
        for t in n.targets:
            if t.k != "Index" or t.obj.k != "Name" or t.obj.decl is None or t.obj.decl.writes or t.obj.decl.value is None or t.key.k != "Str":
                continue
            made = bare(t.obj.decl.value)
            if made.k != "Index" or made.key.k in ("Str", "Num"):
                continue
            root = lp.dotted(made.obj) or ""
            if not SETTINGS.match(root.split(".")[0]) or "." not in root:
                continue
            fn = n.owner
            if not any(x.k == "Name" and x.name in ("source", "src", "xPlayer", "Player", "citizenid") for x in lp.walk(fn)):
                continue
            keeps = any(x.k == "Assign" and any(v.k == "Name" and v.decl is t.obj.decl for v in x.values) for x in lp.walk(fn))
            if keeps:
                report("CONFIG-WRITTEN", s, n.line, f"`{t.obj.name}` is {root}[...] itself, so {t.obj.name}.{t.key.value} changes it for everybody", "a table of its own: { pay = ..., started = ... }, or lib.table.deepclone(...)")
                return


# ---- texts --------------------------------------------------------------------------------------------------------------------------------------

def _flat(value, before: str = "") -> set[str]:
    if isinstance(value, dict):
        return {x for k, v in value.items() for x in _flat(v, f"{before}{k}.")} | {f"{before}{k}" for k in value}
    return set()


@checker
def texts(ctx):
    report, code = once(ctx), Code.of(ctx.run)
    have: dict[str, set[str]] = {"ox": set(), "esx": set()}
    first = {}
    for rel in ctx.res.files:
        if re.search(r"(^|/)locales?/[\w-]+\.json$", rel) and (ctx.res.path / rel).stat().st_size < 2_000_000:
            try:
                have["ox"] |= _flat(json.loads(read_text(ctx.res.path / rel)))
                first.setdefault("ox", rel)
            except (ValueError, RecursionError):
                return
    for f in ctx.lua:
        for n in f.walk("Assign") if f.tree and "Locales" in f.text else ():
            for t, v in zip(n.targets, n.values):
                if t.k == "Index" and lp.dotted(t.obj) == "Locales" and bare(v).k == "Table":
                    have["esx"] |= {k.value for k, _ in bare(v).items if k is not None and k.k == "Str"}
                    first.setdefault("esx", f.rel)
    for side in (code.side(ctx.res, "client"), code.side(ctx.res, "server")):
        for s in side.listed:
            for c in s.calls:
                kind = TOLD.get(lp.callee(c) or "")
                if not kind or not have[kind] or not c.args or c.args[0].k != "Str" or kind == "ox" and any("locale" in x.globals for x in side.scripts):
                    continue
                name = c.args[0].value
                if name in have[kind]:
                    continue
                near = get_close_matches(name, have[kind], 1, 0.75)
                report("TEXT-MISSING", s, c.line, f"no language file has '{name}'" + (f", did you mean '{near[0]}'?" if near else ""), f"'{near[0]}'" if near else f"add \"{name}\" to {first[kind]}",
                       edit=[respelled(s, c.args[0], near[0])] if near else None, safe=bool(near) and close(name, near[0]))


# ---- files of its own -----------------------------------------------------------------------------------------------------------------------------

@checker
def first_start(ctx):
    report, code = once(ctx), Code.of(ctx.run)
    for name in ("server", "client"):
        side = code.side(ctx.res, name)
        for s in side.listed:
            for c in s.calls:
                if lp.callee(c) != "json.decode" or not c.args:
                    continue
                read = value_of(c.args[0])
                if read.k != "Call" or lp.callee(read) != "LoadResourceFile" or len(read.args) < 2:
                    continue
                here = lp.callee(value_of(read.args[0])) == "GetCurrentResourceName" or side.text(read.args[0], s) == ctx.name
                rel = side.text(read.args[1], s)
                if not here or not rel or "\0" in rel or rel.removeprefix("./") in ctx.res.files:
                    continue
                if bare(c.args[0]).k == "Name" and any(x.k == "Name" and x.decl is bare(c.args[0]).decl and x is not bare(c.args[0]) and x.up.k in ("If", "Bin", "Un") for x in s.nodes):
                    continue
                up = c.up
                while up.k == "Paren":
                    up = up.up
                if up.k == "Local" and _asked(s, up.decls[up.values.index(c)] if c in up.values and up.values.index(c) < len(up.decls) else None) or up.k in ("Bin", "If", "Un", "Return", "Assign"):
                    continue
                report("FILE-FIRST", s, c.line, f"'{rel}' is not in the resource, so this is nil until the script has written it once", f"json.decode({shown(s, c.args[0], 80)} or '{{}}')",
                       edit=[after(s, c.args[0], " or '{}'")], safe=True)


def _asked(s, d) -> bool:
    """The script looks whether something was read before it uses it."""
    if d is None or d.writes:
        return True
    return any(n.k == "Name" and n.decl is d and n.up.k in ("If", "Bin", "Un") and not (n.up.k == "Un" and n.up.op == "#") for n in s.nodes)
