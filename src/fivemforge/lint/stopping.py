"""What happens when a resource starts and stops."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow import Code
from ..flow_scripts import function_of, names_called
from ..repair import at_end, first, said
from . import checker, rule
from .scripts import once, scripts_of

rule("CRON", "error", "A lib.cron expression that never runs, or on other days than it says",
     "ox_lib counts the week from 1 = Sunday to 7 = Saturday. A step such as */2 works for minutes and hours only, and names cannot be listed with commas.")
rule("CLEANUP", "warning", "What the script creates stays behind when the resource stops",
     "Peds, objects, vehicles and frozen players survive a restart, and a second start adds another set. Blips, cameras and looped particles go with the resource.")
rule("CLEANUP-NAME", "warning", "A stop handler runs for every resource", "onResourceStop fires for each resource that stops; compare the name with GetCurrentResourceName().")
rule("SERVER-ENTITY-WAIT", "warning", "A server-created entity is used before it exists",
     "CreateVehicle and CreateObject on the server ask the nearest client to create the entity. Until then natives read 0 from it. A call about the "
     "new entity itself, such as its plate, follows to that client and needs no wait; a player to be seated may be on another client, which does not know it yet.")
CREATES = {
    "CreateObject": "DeleteEntity", "CreateObjectNoOffset": "DeleteEntity", "CreatePed": "DeleteEntity", "CreateVehicle": "DeleteEntity",
    "CreateVehicleServerSetter": "DeleteEntity", "CreateDui": "DestroyDui",
}  # blips, cameras and particles belong to the script thread of the game: they go with the resource


# ---- start and stop --------------------------------------------------------------------------------------------------------------------

STOP = ("onResourceStop", "onClientResourceStop")


@checker
def cron(ctx):
    report = once(ctx)
    for side, s in scripts_of(ctx):
        for c in s.calls:
            if lp.callee(c) != "lib.cron.new" or not c.args or c.args[0].k != "Str":
                continue
            fields = c.args[0].value.split()
            if len(fields) != 5:
                report("CRON", s, c.line, f"'{c.args[0].value}' has {len(fields)} fields, it takes 5: minute hour day month weekday", "'0 6 * * mon'")
                continue
            for at, field in ((2, "day"), (3, "month"), (4, "weekday")):
                if fields[at].startswith("*/"):
                    report("CRON", s, c.line, f"the step `{fields[at]}` for the {field} never matches", "write the values out: 1,11,21")
            if fields[2].lower() == "l":
                report("CRON", s, c.line, "`L` runs on the day before the last of the month", "28 for a fixed day, or 1 for the first of the next month")
            day = fields[4].lower()
            if day == "0":
                report("CRON", s, c.line, "weekday 0 is not Sunday here", "sun")
            elif day == "1-5":
                report("CRON", s, c.line, "weekday 1-5 is Sunday to Thursday here", "mon-fri", "warning")
            elif re.fullmatch(r"[a-z]{3}(,[a-z]{3})+", day):
                report("CRON", s, c.line, f"`{day}`: names cannot be listed, this raises an error", ",".join(str(" sunmontuewedthufrisat".find(d) // 3 + 1) for d in day.split(",")))


@checker
def cleanup(ctx):
    code = Code.of(ctx.run)
    for name in ("client", "server"):
        side = code.side(ctx.res, name)
        handled = code.names(ctx.res, name, "handler")
        stops = [(s, c) for t in STOP for s, c in handled.exact.get(t, []) if not isinstance(c, int)]
        text = "\n".join(s.f.text for s in side.scripts)
        for s, c in stops:
            hits = side.resolve(c.args[1], s) if len(c.args) > 1 else []
            for f, at in hits:
                body = [n for n in lp.walk(f)]
                first = min((x for x in body if x.k in ("Call", "Method") and x.owner is f), key=lambda x: x.a, default=None)
                if first is not None and side.call_yields(first, at) == 2:
                    continue  # it begins with a wait, after which its own resource is gone: it is there for the others
                if f.params and not any(n.k == "Name" and n.decl is f.params[0] for n in body) or not f.params and body[1:]:
                    ctx.report("CLEANUP-NAME", at.rel, f.line, "this runs whenever any resource stops", "if resource ~= GetCurrentResourceName() then return end",
                               edit=_only_own_stop(at, f), safe=True)
        if stops or "lib.onStop" in text or code.opaque(ctx.res, name):
            continue
        made: dict[str, tuple] = {}
        for s in side.listed:
            for c in s.calls:
                native = lp.callee(c)
                if native in CREATES and c.fn.k == "Name" and not c.fn.decl and CREATES[native] not in made and not _given_away(side, s, c):
                    made[CREATES[native]] = (s, c, native)
        for undo, (s, c, native) in made.items():
            if native in ("CreateVehicle", "CreateVehicleServerSetter") and name == "server":
                continue  # vehicles of players outlive a restart on purpose
            ctx.report("CLEANUP", s.rel, c.line, f"what {native} makes here stays when the resource stops",
                       f"keep what {native} gives in a variable of the file, and in AddEventHandler('onResourceStop', ...) call {undo} with it", edit=_taken_away(s, c, undo), safe=True)


def _only_own_stop(s, f) -> list | None:
    """The first line that lets other resources stop in peace."""
    if not f.body:
        return None
    if f.params:
        return first(s, f.body, f"if {f.params[0].name} ~= GetCurrentResourceName() then return end")
    head = re.match(r"function\s*\(\s*\)", said(s, f))
    return [{"file": s.rel, "a": f.a, "b": f.a + head.end(), "new": "function(resource)"},
            *first(s, f.body, "if resource ~= GetCurrentResourceName() then return end")] if head else None


def _taken_away(s, c, undo: str) -> list | None:
    """A handler that removes it, when the file keeps it in one variable that is still known at its end."""
    up, name = c.up, ""
    if up.k == "Local" and up.up.k == "Chunk" and up.values == [c]:
        name = up.decls[0].name
    elif up.k == "Assign" and len(up.targets) == 1 and up.targets[0].k == "Name" and not _in_loop(up):
        d = up.targets[0].decl
        name = up.targets[0].name if d is None or any(n.k == "Local" and n.up.k == "Chunk" and d in n.decls for n in s.nodes) else ""
    if not name:
        return None
    gone = f"if {name} then {undo}({name}) end" if undo == "DestroyDui" else f"if {name} and DoesEntityExist({name}) then {undo}({name}) end"
    return [at_end(s.rel, "AddEventHandler('onResourceStop', function(resource)", "    if resource ~= GetCurrentResourceName() then return end", f"    {gone}", "end)")]


def _in_loop(n) -> bool:
    while (n := n.up) is not None:
        if n.k in ("While", "Repeat", "NumFor", "GenFor"):
            return True
    return False


def _given_away(side, s, c) -> bool:
    """What this call makes is gone when its function ends, or belongs to somebody else: the player sits in it, or a function nobody here calls returns it to other resources."""
    d = next((d for d, v in zip(c.up.decls, c.up.values) if v is c), None) if c.up.k == "Local" else \
        next((t.decl for t, v in zip(c.up.targets, c.up.values) if v is c and t.k == "Name"), None) if c.up.k == "Assign" else None
    if not d:
        return False
    for n in s.nodes:
        if n.k == "Name" and n.decl is d and n.owner is c.owner:
            if n.up.k == "Call" and (names_called(n.up) in ("TaskWarpPedIntoVehicle", "SetPedIntoVehicle", "DeleteEntity", "DeleteObject", "DeletePed", "DeleteVehicle")
                                      or names_called(n.up).endswith("AsNoLongerNeeded")):
                return True
            if (
                n.up.k == "Return"
                and c.owner.k == "Func"
                and not any(f is c.owner for x in side.scripts for o in x.calls for f, _ in side.resolve(function_of(o), x))
            ):
                return True
    return False


@checker
def server_entities(ctx):
    side = Code.of(ctx.run).side(ctx.res, "server")
    for s in side.listed:
        if s.sides != {"server"}:
            continue
        for n in s.nodes:
            if n.k != "Local" or not n.values or lp.callee(n.values[0]) not in ("CreateVehicle", "CreateObject") or n.values[0].fn.decl:
                continue
            d = n.decls[0]
            body = [c for c in s.calls if c.owner is n.owner and c.line >= n.line and c is not n.values[0]]
            body.sort(key=lambda c: c.line)
            for c in body:
                name = names_called(c)
                uses = any(a.k == "Name" and a.decl is d for a in c.args)
                if name in ("DoesEntityExist",) or side.call_yields(c, s) >= 1 and name not in ("NetworkGetNetworkIdFromEntity",):
                    break
                if uses and name in ("NetworkGetNetworkIdFromEntity", "SetPedIntoVehicle", "TaskWarpPedIntoVehicle", "Entity"):
                    ctx.report("SERVER-ENTITY-WAIT", s.rel, c.line, f"{name} runs before the entity of line {n.line} exists",
                               f"while not DoesEntityExist({d.name}) do Wait(0) end  -- with a limit" + {"CreateVehicle": "; or CreateVehicleServerSetter", "CreateObject": "; or CreateObjectNoOffset"}[lp.callee(n.values[0])])
                    break
