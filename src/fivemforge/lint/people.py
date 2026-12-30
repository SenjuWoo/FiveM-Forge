"""Players: the ped that is not the same for ever, the one who is not online, the nearest one when nobody is near, a payment for nothing."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow import Code
from ..flow_scripts import names_called
from ..repair import said, swap, under
from ..taint_calls import classify
from . import checker, rule
from .mistakes import bare, shown, value_of
from .scripts import once, scripts_of

rule("OLD-PED", "warning", "The ped of the player is asked for once and then kept", "A new model, an outfit script or a respawn gives the player another ped. The old number then belongs to nobody, and the script talks to it.")
rule("PLAYER-NIL", "warning", "A player is used without asking whether he is there", "The function gives nil for somebody who is not online or an id that was typed wrong, and the next line raises an error.")
rule("CLOSEST-NOBODY", "error", "Nobody near looks like somebody very near", "GetClosestPlayer answers -1, -1 when there is no other player, and -1 is smaller than every distance.")
rule("PAID-NOTHING", "warning", "The money is taken although the thing may not fit", "AddItem answers false when the pockets are full. Look with CanCarryItem before the money goes, or give the money back.")
rule("PED-BARE", "warning", "A new person nobody can see", "SetPlayerModel makes a person with no clothes chosen. Many models of the game stay invisible, or half there, until SetPedDefaultComponentVariation.")

PED = {"PlayerPedId": 0, "GetPlayerPed": 1}
FINDS = re.compile(r"(?:^|\.)(?:GetPlayer|GetPlayerByCitizenId|GetPlayerByPhone|GetPlayerFromId|GetPlayerFromIdentifier|GetPlayerByLicense)$"
                   r"|^exports\.(?:qbx_core|qb-core|es_extended)[:.](?:GetPlayer\w*)$")
CORE = re.compile(r"QBCore|ESX|^QB\b|qbx_core|qb-core|es_extended|Core\b")
NEAREST = re.compile(r"(?:QBCore\.Functions|ESX\.Game|ESX|QBCore|Core\.Functions)\.GetClosestPlayer$")
ROOM = re.compile(r"(?i)can(?:carry|hold|add|fit)|hasspace|freeslot|checkweight|totalweight|getmaxweight")


@checker
def people(ctx):
    report, code = once(ctx), Code.of(ctx.run)
    for side, s in scripts_of(ctx):
        for n in s.nodes:
            if n.k != "Local" or not n.values:
                continue
            made = bare(n.values[0])
            if made.k not in ("Call", "Method"):
                continue
            name = names_called(made)
            if side.name == "client" and name in PED and len(n.values) == 1 and (not PED[name] or made.args and shown(s, made.args[0]) in ("-1", "PlayerId()")):
                _old_ped(s, n, name, report)
            elif side.name == "server" and FINDS.search(name) and CORE.search(name) and made.args:
                _nobody(s, n, made, report)
            elif side.name == "client" and NEAREST.search(name) and len(n.decls) > 1:
                _nearest(s, n, report)
    side = code.side(ctx.res, "server")
    for e in code.entries(ctx.res):
        if e.side == "server" and e.fn is not None and e.open and e.kind in ("event", "callback", "command") and e.script is not None and e.script.res is ctx.res:
            _for_nothing(side, e, report)


def _old_ped(s, n, name: str, report) -> None:
    d = n.decls[0]
    if d.writes or n.owner.k == "Func" and not _in_front_of_a_loop(s, n):
        return
    late = next((x for x in s.nodes if x.k == "Name" and x.decl is d and (x.owner is not n.owner if n.owner.k != "Func" else _loop_of(x, n) is not None)), None)
    if late is not None:
        top = n.owner.k != "Func"
        report("OLD-PED", s, n.line, f"`{d.name}` stays the ped of the moment the {'script' if top else 'thread'} started, and line {late.line} still uses it",
               f"local {d.name} = {name}({'-1' if PED[name] else ''})  -- {'in the function' if top else 'in the loop'} that needs it", None if top else "info")


def _in_front_of_a_loop(s, n) -> bool:
    """`CreateThread(function() local ped = PlayerPedId() while true do ... end end)`"""
    return any(x.k == "While" and x.owner is n.owner and x.a > n.a and bare(x.cond).k == "True" for x in s.nodes)


def _loop_of(x, n):
    up = x
    while (up := up.up) is not None and up is not n.owner:
        if up.k == "While" and bare(up.cond).k == "True" and up.a > n.a:
            return up
    return None


def _nobody(s, n, made, report) -> None:
    """`local target = QBCore.Functions.GetPlayer(tonumber(args[1]))  target.Functions.SetJob(...)`"""
    d, asked = n.decls[0], value_of(made.args[0])
    if d.writes or asked.k == "Name" and asked.name in ("source", "src", "_source", "playerSource", "playerId") or shown(s, made.args[0]) in ("source", "src"):
        return
    typed = [x for x in lp.walk(asked) if x.k == "Name" and x.decl is not None and x.decl.kind == "param"]
    if not typed:
        return
    for x in s.nodes:
        if x.k != "Name" or x.decl is not d:
            continue
        up = x.up
        while up.k == "Paren":
            up = up.up
        if up.k in ("If", "Bin", "Un", "While", "Return", "Assign", "Local", "Table") or up.k in ("Call", "Method") and x in up.args:
            return
        if up.k in ("Index", "Method"):
            report("PLAYER-NIL", s, x.line, f"`{d.name}` is nil when {shown(s, made.args[0])} is not online (line {n.line}), and this raises an error", f"if not {d.name} then return end  -- below line {n.line}",
                   edit=[under(s, n, f"if not {d.name} then return end")] if n.owner.k == "Func" else None, safe=True)
            return


def _nearest(s, n, report) -> None:
    who, far = n.decls[0], n.decls[1]
    hit = None
    for x in s.nodes:
        if x.k != "Bin" or x.op not in ("<", "<=", ">", ">=", "==", "~="):
            continue
        for a, b, op in ((x.l, x.r, x.op), (x.r, x.l, {"<": ">", "<=": ">=", ">": "<", ">=": "<="}.get(x.op, x.op))):
            a = bare(a)
            if a.k != "Name" or a.decl not in (who, far):
                continue
            if op in ("==", "~=", ">", ">=") and a.decl is who or a.decl is far and (op in ("==", "~=") or op in (">", ">=") and bare(b).k in ("Num", "Un") and not _positive(b)):
                return
            if a.decl is far and op in ("<", "<=") and hit is None:
                hit = x
    if hit is not None:
        report("CLOSEST-NOBODY", s, hit.line, f"with nobody near, `{far.name}` is -1 and this is true", f"{who.name} ~= -1 and {shown(s, hit, 60)}",
               edit=[swap(s, hit, f"{who.name} ~= -1 and {said(s, hit)}" if hit.up.k == "If" else f"({who.name} ~= -1 and {said(s, hit)})")], safe=True)


def _positive(n) -> bool:
    n = bare(n)
    return n.k == "Num" and n.value > 0


# ---- paid for nothing ----------------------------------------------------------------------------------------------------------------------------

def _for_nothing(side, e, report) -> None:
    calls = [c for c in e.script.calls if c.owner is e.fn]
    if any(ROOM.search(names_called(c)) for c in calls):
        return
    paid = None
    for c in calls:
        kind = (classify(c, names_called(c)) or ("",))[0]
        if kind == "money-" or kind == "item-" and len(c.args) > 1 and re.fullmatch(r"['\"](?:money|cash|black_money)['\"]", shown(e.script, value_of(c.args[1]))):
            paid = paid or c
        elif kind == "item+" and paid is not None and re.search(r"(?i)[.:]additem$", names_called(c)):
            if c.up.k != "CallStat":
                return
            report("PAID-NOTHING", e.script, c.line, f"line {paid.line} takes the money, and nobody looks whether {names_called(c).split(':')[-1].split('.')[-1]} worked",
                   f"if not exports.ox_inventory:CanCarryItem({', '.join(shown(e.script, a, 30) for a in c.args[:3])}) then return end  -- before line {paid.line}"
                   if "ox_inventory" in names_called(c) else "if not ... then give the money back end")
            return


# ---- a person nobody can see --------------------------------------------------------------------------------------------------------------------

DRESSES = re.compile(r"(?i)ComponentVariation|HeadBlend|skin|appearance|cloth|outfit|component|look|dress|variation|wear")
ONLY_ONLINE = re.compile(r"(?i)freemode|mp_[mf]_")


@checker
def bare_person(ctx):
    report = once(ctx)
    for side, s in scripts_of(ctx):
        for c in s.calls if side.name == "client" else ():
            if lp.callee(c) != "SetPlayerModel" or c.fn.k != "Name" or c.fn.decl:
                continue
            fn = c.owner
            dresses = [x for x in lp.walk(fn) if x is not c and DRESSES.search(_words(x))]
            if not dresses and fn.k == "Func" and any(x.k == "Return" and x.values and x.owner is fn for x in lp.walk(fn)):
                continue  # gives the new person back: who asked for it dresses it
            if not dresses:
                report("PED-BARE", s, c.line, "SetPlayerModel, and nothing here puts clothes on: many models stay invisible",
                       "SetPedDefaultComponentVariation(PlayerPedId())  -- below it, then the saved look")
            elif all(_only_online(s, x, fn) for x in dresses):
                report("PED-BARE", s, c.line, "SetPlayerModel, but only the two people of GTA Online get clothes: other models stay invisible",
                       "SetPedDefaultComponentVariation(PlayerPedId())  -- for every model, outside of the `if`")


def _words(x) -> str:
    """What it calls, the event it asks with, or a function handed on: pcall(SetPedDefaultComponentVariation, ped)"""
    if x.k == "Name":
        return x.name if x.decl is None else ""
    if x.k not in ("Call", "Method"):
        return ""
    first = bare(x.args[0]) if x.args else None
    return f"{names_called(x)} {first.value if first is not None and first.k == 'Str' else ''}"


def _only_online(s, x, fn) -> bool:
    n = x
    while (n := n.up) is not None and n is not fn:
        if n.k == "If" and ONLY_ONLINE.search(shown(s, n.clauses[0][0], 200)):
            return True
    return False
