"""What stops working when a resource moves to FiveM for GTAV Enhanced: Lua 5.5, .NET 10, no builders, player ids that are reused."""
from __future__ import annotations

from .. import luaparse as lp
from ..flow import Code
from ..flow_scripts import names_called
from . import checker, rule
from .state_bags import _is_source

rule("ENH-LOOP-VAR", "error", "A for loop assigns to its control variable",
     "Lua 5.5 made the first variable of a for loop constant: the file does not compile on Enhanced (`attempt to assign to const variable`). The others may change.")
rule("ENH-MONO", "warning", "A C# script built for Mono",
     "Enhanced runs .NET 10. Its server loads old assemblies in a compatibility mode without the newest natives; for the client nothing of the kind is documented.")
rule("ENH-BUILDER", "error", "The resource relies on the yarn or webpack builder", "Enhanced ships neither. Build the bundle before you ship and list the result.")
rule("ENH-ID-REUSE", "warning", "A value kept under a player id after a wait", "Enhanced gives the id of a player who left to the next one who joins. After a wait the id can mean somebody else.")


@checker
def enhanced(ctx):
    if not ctx.enhanced:
        return
    where = ctx.res.manifest_path.name
    for f in ctx.lua:
        control = {id(n.decl if n.k == "NumFor" else n.decls[0]) for n in f.nodes if n.k in ("NumFor", "GenFor")}
        for n in f.nodes:
            if n.k == "Name" and n.write and id(n.decl) in control:
                ctx.report("ENH-LOOP-VAR", f.rel, n.line, f"`{n.name}` is the variable of the loop in line {n.decl.line}", f"local value = {n.name}  -- and change that")
    for key in ("client_script", "server_script", "shared_script"):
        for e in ctx.manifest.meta.get(key, []):
            if e.value.endswith(".net.dll"):
                ctx.report("ENH-MONO", where, e.line, f"{e.value} runs on Mono, Enhanced has .NET 10", "build a second assembly for Enhanced",
                           "info" if key == "server_script" else None)
    for e in ctx.manifest.meta.get("webpack_config", []):
        ctx.report("ENH-BUILDER", where, e.line, "webpack_config needs the webpack builder", "run the build yourself and list the bundle")
    for v in ctx.manifest.meta.get("dependency", []) + ctx.manifest.meta.get("dependencie", []):
        if v.value in ("yarn", "webpack"):
            ctx.report("ENH-BUILDER", where, v.line, f"`{v.value}` does not exist on Enhanced", "run the build before you ship")
    reused_ids(ctx)


def reused_ids(ctx):
    """balances[src] = ... after a wait, without asking whether src is still the same player."""
    side = Code.of(ctx.run).side(ctx.res, "server")
    for s in side.listed:
        if s.sides != {"server"}:
            continue
        for n in s.nodes:
            if n.k != "Assign" or n.owner.k != "Func":
                continue
            for t, v in zip(n.targets, n.values):
                if t.k != "Index" or not _is_source(t.key) or v.k in ("Nil", "False") or t.obj.k == "Index" and lp.dotted(t.obj) == "GlobalState":
                    continue
                before = [c for c in s.calls if c.owner is n.owner and c.line < n.line]
                waits = [c for c in before if side.call_yields(c, s) == 2]
                if waits and not any(names_called(c) in ("DoesPlayerExist", "GetPlayerName", "GetPlayerIdentifierByType") and c.line > waits[-1].line for c in before):
                    ctx.report("ENH-ID-REUSE", s.rel, n.line, f"`{lp.dotted(t.obj) or 'the table'}[{lp.dotted(t.key)}]` is written after a wait (line {waits[-1].line}); the player may be gone and the id taken",
                               f"if not DoesPlayerExist({lp.dotted(t.key)}) then return end")
