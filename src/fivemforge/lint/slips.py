"""Slips of the language: lists walked and shortened at the same time, functions called instead of handed over, results nobody gives."""
from __future__ import annotations

import re

from .. import luaparse as lp
from .. import natives
from ..flow_scripts import function_of, names_called
from ..kinds import Kinds
from ..repair import said, swap
from . import checker, rule
from .mistakes import bare, shown, value_of
from .scripts import once, scripts_of

rule("KEY-TWICE", "warning", "The same name stands twice in one table", "The last one wins and the first one is lost without a word.")
rule("CALLED-NOT-GIVEN", "error", "A function is called where it should be handed over",
     "`CreateThread(watch())` runs watch first and hands over what it returns. With a loop in it the file never goes on.")
rule("NAMED-LIST", "error", "`#` or ipairs on a table with names",
     "`#` and ipairs see only the places 1, 2, 3 ... Of a table like { grove = ..., vinewood = ... } they see nothing: use pairs.")
rule("INDEX-ZERO", "error", "A list is asked for place 0", "Lists begin with 1 in Lua, so `list[math.random(0, #list)]` is nil now and then.")
rule("NO-RESULT", "error", "A function gives nothing back and its result is used", "Without `return` a call is nil: a sum with it raises an error, a condition with it never holds.")
rule("REMOVE-UP", "warning", "A list is shortened while it is walked from the front",
     "table.remove moves the rest up: the next entry is skipped, and at the end the loop reads places that are gone. Walk from the end to 1.")
rule("PCALL-EARLY", "warning", "The pcall does not protect against a missing export",
     "The name is looked up before the pcall begins. While the other resource is stopped, or still loading in the game of somebody who joins, the error ends this file.")
rule("TEXT-FUNCTION", "error", "A function that texts or tables do not have in Lua", "split, trim and contains come from other languages or libraries. The call raises an error.")
rule("SOURCE-TOP", "error", "`source` is read outside a handler", "While the file loads there is no player: `source` is nil or empty, and it stays that for every later call.")
rule("FIRST-RESULT", "error", "The answer yes or no is taken for the value",
     "A native that fills in a value gives first whether it worked and then the value: local found, z = GetGroundZFor_3dCoord(...).")
rule("PLAYERS-32", "warning", "A loop over players that counts to an old limit",
     "With OneSync a client numbers players up to 255 and knows only those near it. GetActivePlayers() gives exactly them.")
rule("NAME-RIGHT", "error", "A right hangs on the name of a player", "Everybody chooses their own name in FiveM. Ask for an ACE or a licence.")

STDLIB = {  # as FiveM's own Lua lists them, both sides
    "string": set("blob blob_pack blob_unpack byte char dump find format gmatch gsub isblob len lower match pack packsize rep reverse strconcat strjoin strsplit "
                  "strtrim sub tostringall unpack upper".split()),
    "table": set("clear clone concat create insert move new pack remove sort type unpack wipe".split()),
    "math": set("abs acos acosh asin asinh atan atan2 atanh cbrt ceil clamp copysign cos cosh deg eps erf erfc exp exp2 expm1 fdim feps floor fmod frexp gamma huge "
                "hypot isfinite isinf isnan isnormal ldexp lgamma log log10 log1p logb max maxinteger min mininteger modf nearbyint nextafter pi pow rad random "
                "randomseed remainder round scalbn sin sinh sqrt tan tanh tointeger trunc type ult".split()),
}
INSTEAD = {
    "split": "for part in text:gmatch('[^,]+') do ... end", "trim": "text:strtrim()", "contains": "a loop over the list, or list[name] with names as keys",
    "startswith": "text:sub(1, #start) == start", "startsWith": "text:sub(1, #start) == start", "endswith": "text:sub(-#ending) == ending",
    "endsWith": "text:sub(-#ending) == ending", "includes": "text:find(part, 1, true) ~= nil", "replace": "text:gsub(old, new)", "toUpperCase": "text:upper()",
    "toLowerCase": "text:lower()", "length": "#text", "indexOf": "text:find(part, 1, true)",
    "push": "list[#list + 1] = value", "size": "a loop with pairs that counts", "count": "a loop with pairs that counts", "copy": "table.clone(t)",
}
SAME = {"trim": "strtrim", "toUpperCase": "upper", "toLowerCase": "lower", "length": "len"}
LISTS = {"GetPlayerIdentifiers", "GetPlayerTokens", "GetPlayers", "GetActivePlayers", "GetGamePool", "GetAllVehicles", "GetAllPeds", "GetAllObjects"}
TAKES_FUNCTION = {"CreateThread": 0, "Citizen.CreateThread": 0, "CreateThreadNow": 0, "Citizen.CreateThreadNow": 0, "SetTimeout": 1, "Citizen.SetTimeout": 1,
                  "AddEventHandler": 1, "RegisterNetEvent": 1, "RegisterServerEvent": 1, "RegisterCommand": 1, "RegisterNUICallback": 1,
                  "RegisterNuiCallback": 1, "exports": 1}


@checker
def slips(ctx):
    report = once(ctx)
    for side, s in scripts_of(ctx):
        kinds = Kinds.of(side)
        for n in s.nodes:
            if n.k == "Table":
                _twice(s, n, report)
            elif n.k == "Call":
                _handed(side, s, n, report)
                _removed(s, n, report)
            elif n.k == "Un" and n.op == "#":
                _named(kinds, s, n, n.e, "#", report)
            elif n.k == "Index":
                _zero(kinds, s, n, report)
            elif n.k == "NumFor":
                _old_limit(side, s, n, report)
            elif n.k == "Name" and n.name == "source" and not n.decl and not n.write and n.owner.k == "Chunk" and side.name == "server" \
                    and side.live(n, s) and "source" not in s.globals:
                report("SOURCE-TOP", s, n.line, "`source` is read while the file loads, when no player has sent anything", "local src = source  -- as the first line inside the handler")
            if n.k == "Call" and lp.callee(n) == "ipairs" and n.args and not n.fn.decl:
                _named(kinds, s, n, n.args[0], "ipairs", report)
            if n.k in ("Call", "Method"):
                _missing_function(side, kinds, s, n, report)
                _early(s, n, report)
                _no_result(side, s, n, report)
        _first_results(kinds, s, report)
        if side.name == "server":
            _names_as_rights(s, report)


def _twice(s, n, report) -> None:
    seen: dict = {}
    for k, v in n.items:
        if k is None or k.k not in ("Str", "Num"):
            continue
        if k.value in seen and shown(s, seen[k.value], 500) != shown(s, v, 500):
            report("KEY-TWICE", s, k.line, f"`{k.value}` stands in this table a second time: {shown(s, v, 40)} replaces {shown(s, seen[k.value], 40)}",
                   "remove one of the two, or give it its own name")
        seen[k.value] = v


def _handed(side, s, c, report) -> None:
    at = TAKES_FUNCTION.get(lp.callee(c) or "")
    if at is None or at >= len(c.args) or c.fn.k == "Name" and c.fn.decl:
        return
    given = bare(c.args[at])
    if given.k != "Call":
        return
    hits = side.resolve(function_of(given), s)
    if len(hits) == 1 and not hits[0][1].returns.get(id(hits[0][0])):
        name = names_called(given)
        what = f"`{shown(s, given)}` runs {name} at once and hands over nothing"
        if any(x.k in ("While", "Repeat") and x.owner is hits[0][0] for x in hits[0][1].nodes):
            what += "; its loop keeps the rest of the file from loading"
        report("CALLED-NOT-GIVEN", s, given.line, what, name if not given.args else f"function() {shown(s, given)} end", safe=True,
               edit=[swap(s, given, said(s, given.fn) if given.k == "Call" and not given.args else f"function() {said(s, given)} end")])


def _named(kinds, s, n, listed, how: str, report) -> None:
    listed = value_of(listed)
    if listed.k == "Table":
        tables = [(listed, s)]
    elif listed.k in ("Name", "Index"):
        tables = kinds.values(listed, s)
    else:
        return
    if tables and all(t.k == "Table" and t.items and all(k is not None and k.k == "Str" for k, _ in t.items) for t, _ in tables) and not any(_filled(kinds.side, x, there) for x, there in [(listed, s), *tables]):
        first = tables[0][0].items[0][0].value
        report("NAMED-LIST", s, n.line, f"`{shown(s, bare(n.e if how == '#' else n.args[0]))}` has names like `{first}`, so {'its length is 0' if how == '#' else 'ipairs finds nothing in it'}",
               f"for key, value in pairs({shown(s, bare(n.e if how == '#' else n.args[0]))}) do", edit=[swap(s, n.fn, "pairs")] if how == "ipairs" else None, safe=True)


def _filled(side, listed, s) -> bool:
    """Something puts entries into the table later: `list[#list + 1] = x`, table.insert(list, x)."""
    place = side.place(listed, s) if listed.k != "Table" else (side, ("t", id(listed)))
    if place and place[1] in side.state:
        return True
    if listed.k == "Table":  # and the table itself, where it was made: it may arrive here as an argument
        d = next((d for d, v in zip(listed.up.decls, listed.up.values) if v is listed), None) if listed.up.k == "Local" else None
        return d is not None and any(n.k == "Name" and n.decl is d and (n.up.k == "Index" and n.up.key.k != "Str" and n.up.up.k == "Assign" and n.up in n.up.up.targets
                                                                       or n.up.k == "Call" and lp.callee(n.up) == "table.insert") for n in s.nodes)
    return False


def _zero(kinds, s, n, report) -> None:
    key, listed = value_of(n.key), value_of(n.obj)
    if key.k == "Num" and key.value == 0 and (listed.k == "Call" and lp.callee(listed) in LISTS or kinds.words(n.obj, s)):
        return report("INDEX-ZERO", s, n.line, f"`{shown(s, n)}` is nil: the first entry of a list is number 1", f"{shown(s, n.obj)}[1]",
                      edit=[swap(s, n.key, "1")] if n.key.k == "Num" else None, safe=True)
    if key.k == "Call" and lp.callee(key) == "math.random" and len(key.args) == 2 and key.args[0].k == "Num" and key.args[0].value == 0 \
            and key.args[1].k == "Un" and key.args[1].op == "#" and shown(s, key.args[1].e) == shown(s, n.obj):
        report("INDEX-ZERO", s, key.line, f"`{shown(s, key)}` can be 0, and `{shown(s, n.obj)}[0]` is nil", f"math.random(#{shown(s, n.obj)})",
               edit=[swap(s, key, f"math.random({said(s, key.args[1])})")], safe=True)


def _walk_of(n, listed: str, s):
    """The loop around a node that walks this list from the front."""
    while n is not None and n.k != "Func":
        if n.k == "NumFor" and n.step is None and n.stop.k == "Un" and n.stop.op == "#" and shown(s, n.stop.e) == listed:
            return n
        if n.k == "GenFor" and n.values and n.values[0].k == "Call" and lp.callee(n.values[0]) == "ipairs" and n.values[0].args and shown(s, n.values[0].args[0]) == listed:
            return n
        n = n.up
    return None


def _removed(s, c, report) -> None:
    if lp.callee(c) != "table.remove" or len(c.args) < 2:
        return
    listed, at = shown(s, c.args[0]), bare(c.args[1])
    loop = _walk_of(c.up, listed, s)
    if loop is None or at.k != "Name" or at.decl is None or at.decl is not (loop.decl if loop.k == "NumFor" else loop.decls[0]):
        return
    if _ends_after(c, loop):
        return
    i = at.name
    report("REMOVE-UP", s, c.line, f"`{listed}` is walked from the front and loses entries on the way: the one after each removed entry is skipped",
           f"for {i} = #{listed}, 1, -1 do", safe=True,
           edit=[swap(s, loop.start, said(s, loop.stop)), swap(s, loop.stop, "1, -1")] if loop.k == "NumFor" and loop.start.k == "Num" and loop.start.value == 1 else None)


def _ends_after(n, loop) -> bool:
    """`table.remove(list, i) break`: the loop is left with the first one."""
    while n is not loop:
        up = n.up
        for body in _bodies(up):
            for i, x in enumerate(body):
                if x is n and any(y.k in ("Break", "Return", "Goto") for y in body[i:]):
                    return True
        n = up
    return False


def _bodies(n) -> list[list]:
    if n.k == "If":
        return [b for _, b in n.clauses] + ([n.orelse] if n.orelse else [])
    return [n.body] if isinstance(getattr(n, "body", None), list) else []


def _early(s, c, report) -> None:
    """pcall(exports.shop.Open, ...)"""
    what = c.args[0] if c.args and lp.callee(c) in ("pcall", "xpcall") else None
    if what is not None and what.k == "Index" and what.obj.k == "Index" and what.obj.obj.k == "Name" and what.obj.obj.name == "exports":
        report("PCALL-EARLY", s, c.line, f"`{shown(s, what, 50)}` is looked up before the pcall begins",
               "put the call into a function: pcall(function() return exports.name:Export(...) end)")


def _missing_function(side, kinds, s, c, report) -> None:
    if c.k == "Method":
        if c.name in STDLIB["string"] or kinds.kind(c.obj, s) != "text":
            return
        lib, name, called = "string", c.name, shown(s, c.obj, 30) + ":" + c.name
    else:
        lib, _, name = (lp.callee(c) or "").partition(".")
        if lib not in STDLIB or not name or "." in name or name in STDLIB[lib] or c.fn.obj.decl:
            return
        called = f"{lib}.{name}"
    if any(("g", lib, name) in x.functions or ("g", lib, name) in x.values for x in [*side.scripts, *side.imports, *side.ox_modules]) or side.unknown_imports:
        return
    if name in _tested_names(s, lib):
        return
    report("TEXT-FUNCTION", s, c.line, f"`{called}` does not exist in Lua" + (f": {lib}.{name} is nothing FiveM brings" if c.k == "Method" else ""),
           INSTEAD.get(name, f"write it: function {lib}.{name}(...) ... end"), safe=True,
           edit=[{"file": s.rel, "a": at, "b": at + len(name), "new": SAME[name]}] if c.k == "Method" and name in SAME and (at := s.f.text.find(name, c.obj.b)) > 0 else None)


def _tested_names(s, lib: str) -> set[str]:
    """`if not table.contains then`, `string.split = string.split or ...`"""
    return {n.key.value for n in s.nodes if n.k == "Index" and n.key.k == "Str" and n.obj.k == "Name" and n.obj.name == lib
            and (n.up.k in ("If", "Un") or n.up.k == "Bin" and n.up.op in ("and", "or", "==", "~="))}


def _no_result(side, s, c, report) -> None:
    up = c.up
    while up.k == "Paren":
        up = up.up
    raises = up.k == "Bin" and up.op not in ("and", "or", "==", "~=") or up.k == "Un" and up.op in ("#", "-") or up.k == "Index" and bare(up.obj) is c
    asked = up.k == "If" and any(bare(x) is c for x, _ in up.clauses) or up.k == "Un" and up.op == "not"
    if not raises and not asked:
        return
    hits = side.resolve(function_of(c), s)
    if len(hits) != 1:
        return
    fn, there = hits[0]
    if there.returns.get(id(fn)) or not fn.body or any(x.k == "Call" and lp.callee(x) == "error" for x in lp.walk(fn)):
        return
    name = names_called(c)
    report("NO-RESULT", s, c.line, f"{name} ({there.rel}:{fn.line}) returns nothing, and here its result is {'used' if raises else 'asked'}: "
           + ("this raises an error" if raises else "the answer is always no"), "return the value at the end of the function", None if raises else "warning")


def _old_limit(side, s, loop, report) -> None:
    if loop.start.k != "Num" or loop.start.value not in (0, 1) or loop.stop.k != "Num" or loop.stop.value not in (31, 32, 63, 64, 127, 128, 255, 256) or side.name != "client":
        return
    if any(c.k == "Call" and lp.callee(c) in ("NetworkIsPlayerActive", "GetPlayerPed", "NetworkIsPlayerConnected") and c.args and bare(c.args[0]).k == "Name"
           and bare(c.args[0]).decl is loop.decl for c in lp.walk(loop)):
        i = loop.decl.name
        report("PLAYERS-32", s, loop.line, f"this counts to {loop.stop.value}: " + ("players above that number are left out" if loop.stop.value < 255 else "most of these numbers are nobody"),
               f"for _, {i} in ipairs(GetActivePlayers()) do", safe=True,
               edit=[{"file": s.rel, "a": loop.a, "b": s.f.text.index("do", loop.stop.b), "new": f"for _, {i} in ipairs(GetActivePlayers()) "}])


def _first_results(kinds, s, report) -> None:
    """`local z = GetGroundZFor_3dCoord(...)`, and then a sum with z."""
    held = {}
    for n in s.nodes:
        if n.k == "Local" and len(n.decls) == 1 and len(n.values) == 1 and (row := kinds.native(n.values[0])) and row["r"] == "BOOL" and natives.split(row)[1]:
            if not n.decls[0].writes:
                held[id(n.decls[0])] = (n, natives.split(row)[1][0])
    for n in s.nodes if held else ():
        if n.k != "Name" or not n.decl or id(n.decl) not in held:
            continue
        up = n.up
        if up.k == "Bin" and up.op in ("+", "-", "*", "/", "<", ">", "<=", ">=", "..") or up.k == "Index" and up.obj is n:
            local, out = held.pop(id(n.decl))
            call = shown(s, local.values[0].fn)
            report("FIRST-RESULT", s, local.line, f"`{n.name}` is only whether {call} worked; the value ({out[0]}) comes second", f"local found, {n.name} = {call}(...)", safe=True,
                   edit=[{"file": s.rel, "a": at, "b": at, "new": "_, "}] if (at := s.f.text.find(n.name, local.a + 5)) > 0 else None)


def _names_as_rights(s, report) -> None:
    """`if GetPlayerName(source) ~= 'Admin' then return end`"""
    for n in s.nodes:
        if n.k == "Bin" and n.op in ("==", "~=") and "Str" in (n.l.k, n.r.k):
            who, text = (n.l, n.r) if n.r.k == "Str" else (n.r, n.l)
            asked = value_of(who)
            if asked.k == "Call" and lp.callee(asked) == "GetPlayerName" and text.value and not re.match(r"\*\*|invalid", text.value, re.I) and _decides(n):
                report("NAME-RIGHT", s, n.line, f"whoever calls himself '{text.value}' passes this", "IsPlayerAceAllowed(src, 'shop.admin')  -- and in server.cfg: add_ace group.admin shop.admin allow")


def _decides(n) -> bool:
    up = n.up
    while up.k in ("Bin", "Paren", "Un"):
        n, up = up, up.up
    return up.k in ("If", "Return")
