"""Shops, crafting, stashes and hooks of ox_inventory and qb-inventory: mistakes the inventory accepts without a word."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow import Code
from ..flow_scripts import names_called
from ..taint_calls import OPENS, PLAYER_OF
from ..taint_values import leaf_name
from . import checker, rule
from .network import GOOD
from .scripts import once
from .timing import traced

rule("SHOP-ANYWHERE", "warning", "A shop without a place sells to players anywhere on the map",
     "The inventory measures the distance only when the shop has coordinates. Any client can ask for a shop by its name.")
rule("SHOP-NO-PRICE", "error", "An item for sale has no price", "ox_inventory gives it away for 0. In qb-inventory the purchase stops with an error.")
rule("CRAFT-ZERO", "error", "An ingredient with the amount 0 can make a recipe free",
     "ox_inventory stops collecting ingredients at the first 0, in no fixed order: what comes after it is not taken.")
rule("HOOK-ERROR", "warning", "An inventory hook that fails lets the action through",
     "Hooks run in a pcall and only `false` refuses. A hook that throws has refused nothing.")
rule("HOOK-WAIT", "warning", "An inventory hook waits",
     "The inventory looked at the money before it asked the hook. While the hook waits the same money buys again, and only one of the two is paid.")
rule("STASH-OPEN", "error", "Any client can open an inventory through this event",
     "OpenInventory and forceOpenInventory check neither job nor distance: whoever sends the event gets what is inside.")

LIMITS = {"distance", "job", "perm", "check", "state"}
OWN = re.compile(r"citizenid|identifier|charid|license|stateid", re.IGNORECASE)


def _name(call: lp.Node) -> str:
    return re.split(r"[.:]", names_called(call))[-1]


def _exported(call: lp.Node, resource: str) -> bool:
    return names_called(call).startswith((f"exports.{resource}:", f"exports.{resource}."))


def _table(n: lp.Node | None) -> lp.Node | None:
    """The table written here, or the one a local that never changes was made with."""
    while n is not None and n.k in ("Paren", "Name"):
        if n.k == "Paren":
            n = n.e
        else:
            n = n.decl.value if n.decl and n.decl.kind == "local" and not n.decl.writes else None
    return n if n is not None and n.k == "Table" else None


def _fields(t: lp.Node | None) -> dict | None:
    """name -> value; None when it is no table or a key is only known at run time."""
    if t is None or any(key is not None and key.k not in ("Str", "Num") for key, _ in t.items):
        return None
    return {key.value: value for key, value in t.items if key is not None}


# ---- shops and recipes ----------------------------------------------------------------------------------------------------------------------

def _shops(file):
    """(line, fields, field with the goods, field with the place) of every shop written out in a file."""
    last = file.tree.body[-1] if file.tree and file.tree.body else None
    if file.rel.endswith("data/shops.lua") and last and last.k == "Return" and last.values and (listed := _table(last.values[0])):
        for _, value in listed.items:
            if (got := _fields(_table(value))) and "inventory" in got:
                yield value.line, got, "inventory", None
    for call in file.walk("Method"):
        if call.name == "RegisterShop" and _exported(call, "ox_inventory") and len(call.args) > 1:
            if got := _fields(_table(call.args[1])):
                yield call.line, got, "inventory", "locations"
        elif call.name == "CreateShop" and _exported(call, "qb-inventory") and call.args and (made := _table(call.args[0])):
            one = _fields(made)
            for shop in [one] if one and "name" in one else [_fields(_table(value)) for _, value in made.items]:  # one shop, or a list of them
                if shop and "name" in shop:
                    yield call.line, shop, "items", "coords"


@checker
def shops(ctx):
    for file in ctx.lua:
        for line, shop, goods, place in _shops(file):
            table = _table(shop.get(goods))
            for _, value in table.items if table else ():
                item = _fields(_table(value))
                if item and "name" in item and "price" not in item:
                    what = f"'{item['name'].value}'" if item["name"].k == "Str" else "this item"
                    ctx.report("SHOP-NO-PRICE", file.rel, value.line, f"{what} has no price: "
                               + ("buying it ends in an error" if goods == "items" else "it is free"),
                               "price = 25; price = 0 when it is meant to be free")
            if place and place not in shop and "targets" not in shop:
                ctx.report("SHOP-ANYWHERE", file.rel, line, f"this shop has no `{place}`: every client can buy from it anywhere",
                           "locations = { vec3(25.7, -1347.3, 29.49) }" if place == "locations" else "coords = vec3(25.7, -1347.3, 29.49)")


@checker
def recipes(ctx):
    for file in ctx.lua:
        if not file.rel.endswith("data/crafting.lua"):
            continue
        for table in file.walk("Table"):
            needs = _table((_fields(table) or {}).get("ingredients"))
            for name, count in needs.items if needs else ():
                if name is not None and count.k == "Num" and count.value == 0:
                    ctx.report("CRAFT-ZERO", file.rel, count.line, f"`{getattr(name, 'value', '?')} = 0`: ingredients after it are not taken",
                               "a tool with durability wears down by a fraction such as 0.01; ask for any other tool in a craftItem hook")


# ---- hooks ----------------------------------------------------------------------------------------------------------------------------------

def _hook(call: lp.Node) -> lp.Node | None:
    """The function of a hook on one of the two inventories."""
    name, args = names_called(call), call.args
    if len(args) < 2:
        return None
    if name in ("exports.ox_inventory:registerHook", "exports.qb-inventory:AddHook"):
        return args[1]
    return args[1] if name == "lib.registerHook" and args[0].k == "Str" and args[0].value.startswith("ox_inventory:") else None


def _source(n: lp.Node) -> lp.Node:
    """What a local that never changes stands for."""
    return n.decl.value if n.k == "Name" and n.decl and n.decl.kind == "local" and not n.decl.writes and n.decl.value is not None else n


def _is_slot(n: lp.Node, params: list) -> bool:
    n = _source(n)
    return n.k == "Index" and n.key.k == "Str" and n.key.value == "toSlot" and n.obj.k == "Name" and n.obj.decl in params


@checker
def hooks(ctx):
    report = once(ctx)
    side = Code.of(ctx.run).side(ctx.res, "server")
    for s in side.listed:
        for call in s.calls:
            ref = _hook(call)
            for fn, where in side.resolve(ref, s) if ref is not None else ():
                if side.yields(fn, where) == 2:
                    report("HOOK-WAIT", where, fn.line, "this hook waits (a query, a callback or Wait): "
                           "purchases made meanwhile are checked against money that is already spent",
                           "keep what the hook needs in a table, filled when the player joins")
                own = [n for n in where.nodes if n.owner is fn]  # what runs inside a pcall of its own belongs to another function
                typed = any(c.k == "Call" and names_called(c) in ("type", "math.type") and c.args and _is_slot(c.args[0], fn.params) for c in own)
                asked = {n.decl for n in own if n.k == "Name" and not (n.up.k in ("Index", "Method") and n.up.obj is n)}
                for n in own:
                    if n.k not in ("Index", "Method"):
                        continue
                    if n.k == "Index" and _is_slot(n.obj, fn.params) and not typed:
                        report("HOOK-ERROR", where, n.line, "`toSlot` is a number when the slot is empty: "
                               "reading a field of it fails, and the action goes through",
                               "local target = type(payload.toSlot) == 'table' and payload.toSlot.name", "error")
                    player = _source(n.obj)
                    if player.k in ("Call", "Method") and PLAYER_OF.match(_name(player)) and (n.obj is player or n.obj.decl not in asked):
                        report("HOOK-ERROR", where, n.line, f"{_name(player)} gives nil for a player who is not loaded: "
                               "the hook fails and the action goes through",
                               "if not player then return false end")


# ---- opening --------------------------------------------------------------------------------------------------------------------------------

def _own(n: lp.Node) -> bool:
    """The id is made from the character of the sender."""
    for x in lp.walk(n):
        if x.k == "Index" and x.key.k == "Str" and OWN.search(x.key.value) or x.k in ("Call", "Method") and OWN.search(_name(x)):
            return True
        value = _source(x)
        if value is not x and _own(value):
            return True
    return False


@checker
def stashes(ctx):
    report = once(ctx)
    code = Code.of(ctx.run)
    side = code.side(ctx.res, "server")
    for e in code.entries(ctx.res):
        if e.side != "server" or not e.fn or not e.open or e.kind not in ("event", "callback", "command"):
            continue
        for sink in traced(ctx, side, e).sinks:
            script = next((s for s in side.scripts if s.rel == sink.rel), None) if sink.kind == "open" else None
            call = next((c for c in script.calls if c.line == sink.line and _name(c) in OPENS), None) if script else None
            if call is None:
                continue
            way = f"{e.kind} '{e.name}'"
            leaves, facts, _ = sink.facts.get("id", ((), frozenset(), frozenset()))
            if leaves and not facts & GOOD and "perm" not in sink.flags:
                name = leaf_name(min(leaves, key=lambda x: (len(x), x)))
                report("STASH-OPEN", script, sink.line, f"`{name}` from the client ({way}) says what opens: "
                       "the police evidence and other people's stashes too",
                       f"local stash = Config.Stashes[{name}] if not stash then return end")
            elif not sink.flags.keys() & LIMITS and not _own(call.args[OPENS[_name(call)]]):
                report("STASH-OPEN", script, sink.line, f"any client can open this from anywhere ({way}): nothing asks for the job or the distance",
                       "if #(GetEntityCoords(GetPlayerPed(src)) - stash.coords) > 3.0 then return end", "warning")
