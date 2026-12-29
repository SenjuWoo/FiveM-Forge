"""State bags: filters, handlers and what a client can write."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow import Code
from ..flow_scripts import key_of
from ..repair import after, at_end, indent, said, step, swap, under
from ..stakes import at_stake
from . import checker, rule
from .scripts import once

rule("STATE-LOCAL", "error", "The server reads a state the client only sets for itself",
     "Assigning to .state on a client is not replicated. state:set(key, value, true) is, unless sv_stateBagStrictMode is on.")
rule("STATE-NESTED", "error", "Writing into a table inside a state bag", "Reading a state gives a copy. Read, change, then assign the whole table back.")
rule("STATE-HANDLER-READ", "warning", "A state bag handler reads the key it is called for", "The handler runs before the value is stored: the read gives the old one. Use the value argument.")
rule("STATE-FILTER", "error", "A state bag filter with a wildcard", "Filters are exact text or empty. With a pattern the handler never fires.")
rule("STATE-TRUST", "warning", "The server decides by a state clients can write", "Without `setr sv_stateBagStrictMode true` a client can write to its own player bag and to entities it owns.")
rule("PLAYER-TABLE", "warning", "Data per player that is never removed", "It grows with every player who joins, and on Enhanced the next player with the same id inherits it.")


# ---- state bags ------------------------------------------------------------------------------------------------------------------------

@checker
def state_bags(ctx):
    report = once(ctx)
    code = Code.of(ctx.run)
    client, server = code.side(ctx.res, "client"), code.side(ctx.res, "server")
    plain, replicated, server_set, read = {}, {}, set(), {}
    for side in (client, server):
        for s in side.scripts:
            for n in s.nodes:
                if n.k in ("Assign", "Method", "Index") and not side.live(n, s):
                    continue  # a shared file with `if IsDuplicityVersion() then ... return end`
                if n.k == "Assign":
                    for t in n.targets:
                        if t.k == "Index" and (held := _kept(s, t.obj)) is not None:
                            where = held.key.value if held.key.k == "Str" else "key"
                            report("STATE-NESTED", s, n.line, f"this changes a copy of `{where}`; the state keeps the old table", f"local v = state.{where}; v.x = ...; state.{where} = v",
                                   edit=_put_back(s, n, t.obj, held, t), safe=side is server)
                        elif t.k == "Index" and _bag(t.obj) and t.key.k == "Str":
                            if side is server:
                                server_set.add(t.key.value)
                            elif _own(t.obj):
                                plain.setdefault(t.key.value, (s, n))
                elif n.k == "Call" and lp.callee(n) in ("table.insert", "table.remove", "table.sort") and n.args and side.live(n, s) and (held := _kept(s, n.args[0])) is not None:
                    where = held.key.value if held.key.k == "Str" else "key"
                    report("STATE-NESTED", s, n.line, f"{lp.callee(n)} changes a copy of `{where}`; the state keeps the old list",
                           f"local list = {s.f.text[held.a:held.b]}; {lp.callee(n)}(list, ...); {s.f.text[held.a:held.b]} = list",
                           edit=_put_back(s, n.up, n.args[0], held, n.args[0]) if n.up.k == "CallStat" else None, safe=side is server)
                elif n.k == "Method" and n.name == "set" and _bag(n.obj) and n.args and n.args[0].k == "Str":
                    if side is server:
                        server_set.add(n.args[0].value)
                    elif len(n.args) > 2 and n.args[2].k == "True":
                        replicated.setdefault(n.args[0].value, (s, n.line))
                    elif _own(n.obj):
                        plain.setdefault(n.args[0].value, (s, n))
                elif n.k == "Index" and n.key.k == "Str" and _bag(n.obj) and side is server and not (n.up.k == "Assign" and any(t is n for t in n.up.targets)) \
                        and lp.dotted(n.obj) != "GlobalState":
                    read.setdefault(n.key.value, []).append((s, n))
    for key, places in read.items():
        s, n = places[0]
        if key in plain and key not in replicated and key not in server_set:
            w, at = plain[key]
            report("STATE-LOCAL", w, at.line, f"`{key}` stays on this client, but {s.rel}:{n.line} reads it on the server", f"LocalPlayer.state:set('{key}', value, true)",
                   edit=_sent_on(w, at, key), safe=True)
        elif key in replicated and key not in server_set:
            written = f"{replicated[key][0].rel}:{replicated[key][1]}"
            asked = [(s, n, at_stake(server, s, n)) for s, n in places if _decides(n)]
            for s, n, gain in sorted(asked, key=lambda x: not x[2])[:1]:
                report("STATE-TRUST", s, n.line, f"`{key}` is written by the client ({written}) and decides here" + (f" about {gain}" if gain else ""),
                       "keep it in a server table, or let the server write the state", None if gain else "info")
    for side in (client, server):
        for s in side.scripts:
            for c in s.calls:
                if lp.callee(c) != "AddStateBagChangeHandler" or len(c.args) < 3:
                    continue
                for a in c.args[:2]:
                    if a.k == "Str" and re.search(r"[*%]", a.value):
                        report("STATE-FILTER", s, c.line, f"'{a.value}' is compared as plain text, so this handler never fires", "AddStateBagChangeHandler(key, '', fn) and test bagName inside")
                bag = side.text(c.args[1], s)
                if bag and not re.search(r"[*%]", bag) and not BAG.fullmatch(bag):
                    report("STATE-FILTER", s, c.line, f"no bag is called '{bag}', so this handler never fires", "AddStateBagChangeHandler(key, nil, fn)  -- and look at bagName inside; whole names are player:1, entity:1, global")
                if c.args[0].k == "Str" and c.args[0].value:
                    for f, at in side.resolve(c.args[2], s):
                        waited = [x.line for x in at.calls if x.owner is f and side.call_yields(x, at) == 2]
                        for n in at.nodes:
                            if n.k == "Index" and n.owner is f and n.key.k == "Str" and n.key.value == c.args[0].value and _bag(n.obj) and n.up.k != "Assign" and not any(w <= n.line for w in waited):
                                report("STATE-HANDLER-READ", at, n.line, f"`{n.key.value}` still has its old value here", "use the third argument of the handler")


def _sent_on(s, n, key: str) -> list | None:
    """The write of a state so that the server gets it too."""
    if n.k == "Method":
        return [after(s, n.args[1], ", true")] if len(n.args) == 2 else [swap(s, n.args[2], "true")] if len(n.args) == 3 else None
    if len(n.targets) == 1 and len(n.values) == 1:
        return [swap(s, n, f"{said(s, n.targets[0].obj)}:set('{key}', {said(s, n.values[0])}, true)")]
    return None


def _put_back(s, statement, base, held, target) -> list | None:
    """The change of a state's table with the assignment that sends it: behind the statement for a local, else through a copy."""
    if base.k == "Name":
        return [under(s, statement, f"{said(s, held)} = {base.name}")]
    if statement.k == "Assign" and len(statement.targets) != 1 or not target.b:
        return None
    blanks, deeper = indent(s, statement), step(s.f.text)
    changed = s.f.text[statement.a:target.a] + "changed" + s.f.text[held.b:statement.b]
    if s.f.text[s.f.text.rfind("\n", 0, statement.a) + 1:statement.a].strip():  # something stands in front of it: all on the one line
        return [swap(s, statement, f"do local changed = {said(s, held)} {changed} {said(s, held)} = changed end")]
    return [swap(s, statement, f"\n{blanks}".join(["do", f"{deeper}local changed = {said(s, held)}", deeper + changed, f"{deeper}{said(s, held)} = changed", "end"]))]


def _kept(s, n):
    """The `state.key` behind `state.key.x = 1`: written there, or read into a local that never goes back into a state."""
    if n.k == "Index":
        return n if _bag(n.obj) else None
    d = n.decl if n.k == "Name" else None
    if d is None or d.kind != "local" or d.writes or d.value is None or d.value.k != "Index" or not _bag(d.value.obj):
        return None
    for x in s.nodes:  # handed on in any way, it may well be stored again
        if x.k == "Name" and x.decl is d and x is not n and x.up.k not in ("Index", "Un", "If", "Bin") and not (x.up.k == "Call" and lp.callee(x.up) in ("pairs", "ipairs", "table.insert", "table.remove", "table.sort")):
            return None
    return d.value


BAG = re.compile(r"global|(?:player|entity|localEntity):(?:-?\d+|\0.*)|\0.*")


def _bag(n) -> bool:
    return n.k == "Index" and n.key.k == "Str" and n.key.value == "state" or n.k == "Name" and n.name == "GlobalState" and not n.decl or \
        n.k == "Name" and n.decl is not None and n.decl.value is not None and not n.decl.writes and n.decl.value.k == "Index" and _bag(n.decl.value)


def _own(n) -> bool:
    return (lp.dotted(n) or "").startswith("LocalPlayer.") or n.k == "Name" and n.decl is not None and n.decl.value is not None and (lp.dotted(n.decl.value) or "").startswith("LocalPlayer.")


def _decides(n) -> bool:
    while n.up is not None and n.up.k in ("Bin", "Un", "Paren", "Index"):
        n = n.up
    return n.up is not None and n.up.k in ("If", "While") and any(c is n for c, _ in getattr(n.up, "clauses", ()))


@checker
def player_tables(ctx):
    """sessions[source] = ... without a playerDropped handler."""
    code = Code.of(ctx.run)
    side = code.side(ctx.res, "server")
    handlers = code.names(ctx.res, "server", "handler").exact
    if any(re.search(r"dropped|unload|logout|playerleft", h, re.I) for h in handlers) or code.opaque(ctx.res, "server"):
        return
    for s in side.listed:
        for n in s.nodes:
            if n.k != "Assign" or n.owner.k != "Func":
                continue
            for t, v in zip(n.targets, n.values):
                if t.k != "Index" or not _is_source(t.key) or key_of(t.obj) not in side.state or v.k in ("Nil", "False") or _bag(t.obj):
                    continue
                key = key_of(t.obj)
                if any(x.k == "Assign" and any(y.k == "Nil" and u.k == "Index" and key_of(u.obj) == key for u, y in zip(x.targets, x.values)) for x in s.nodes):
                    continue
                ctx.report("PLAYER-TABLE", s.rel, n.line, f"`{lp.dotted(t.obj)}[source]` is never removed when the player leaves",
                           f"AddEventHandler('playerDropped', function() {lp.dotted(t.obj)}[source] = nil end)", "error" if ctx.enhanced else None,
                           edit=[at_end(s.rel, "AddEventHandler('playerDropped', function()", f"    {said(s, t.obj)}[source] = nil", "end)")], safe=True)
                return


def _is_source(n) -> bool:
    return n.k == "Name" and (n.name == "source" or n.decl is not None and n.decl.value is not None and n.decl.value.k == "Name" and n.decl.value.name == "source")
