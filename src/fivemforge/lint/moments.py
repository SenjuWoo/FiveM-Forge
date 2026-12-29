"""Things done at the wrong moment: once instead of every frame, too seldom, again and again, or before what they need is there."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow import Code
from ..flow_scripts import function_of, names_called
from ..repair import before, indent, said, swap, under
from . import checker, rule
from .mistakes import bare, shown, value_of
from .scripts import once, scripts_of
from .timing import WAITS, wait_time

rule("TIME-UNIT", "warning", "Seconds and milliseconds are mixed up", "GetGameTimer() counts milliseconds, os.time() seconds: 30 is a blink in one, half a minute in the other.")
rule("ONE-FRAME", "error", "What lasts one frame is asked for once",
     "Markers, texts and disabled controls hold for a single frame, a sixtieth of a second. They belong into a loop with Wait(0) that runs as long as they should show.")
rule("SLOW-FRAME", "error", "A loop that waits too long for what it does", "Drawing has to be repeated every frame or it flickers; a key press is only true in the frame it happens.")
rule("THREAD-PILE", "warning", "Every call starts another endless thread", "The old thread goes on beside the new one: after ten calls the loop runs ten times.")
rule("HANDLER-PILE", "warning", "Every call registers another handler", "A handler stays until the resource stops. Registered inside another handler it is there twice after the second call.")
rule("LOAD-OTHER", "error", "It waits for something nobody has asked for", "Has...Loaded becomes true only after the Request... of the same name: the loop never ends.")
rule("LOAD-SKIPPED", "error", "It is used before it is loaded", "A Request... only starts the loading. Until Has...Loaded is true the game makes nothing: CreateVehicle gives 0, an animation does not play.")

ONE_FRAME = re.compile(r"ThisFrame|^Draw(?:Marker|Rect|Sprite|Line|Poly|Box|Light|Spot|Scaleform|Interactive|Text)|^Disable(?:All)?ControlAction|^EndTextCommandDisplayText$"
                       r"|^EndTextCommandDisplayHelp$|^DisablePlayerFiring$")
ONCE_ENOUGH = re.compile(r"^EndTextCommandDisplayHelp$")  # a help text stays for its own time
PRESSED = re.compile(r"^Is(?:Disabled)?ControlJust(?:Pressed|Released)$|^IsDisabledControlJust")
HANDLERS = {"RegisterNetEvent", "RegisterServerEvent", "AddEventHandler", "RegisterCommand", "RegisterNUICallback", "RegisterNuiCallback",
            "AddStateBagChangeHandler", "RegisterKeyMapping"}
STARTED = re.compile(r"onClientResourceStart|onResourceStart|onServerResourceStart|onClientMapStart|onClientGameTypeStart")
LOGIN = re.compile(r"(?i)loaded$|spawned$|login|:ready$|:init")
THREADS = {"CreateThread", "Citizen.CreateThread", "CreateThreadNow", "Citizen.CreateThreadNow"}
CLOCKS = {"GetGameTimer": "milliseconds", "os.time": "seconds"}
LOADED = {  # what is asked -> (what has to be asked for first, what uses it)
    "HasModelLoaded": ("RequestModel", {"CreateVehicle": 0, "CreatePed": 1, "CreateObject": 0, "CreateObjectNoOffset": 0, "CreatePedInsideVehicle": 2, "SetPlayerModel": 1}),
    "HasAnimDictLoaded": ("RequestAnimDict", {"TaskPlayAnim": 1, "TaskPlayAnimAdvanced": 1, "PlayEntityAnim": 2}),
    "HasNamedPtfxAssetLoaded": ("RequestNamedPtfxAsset", {}),
    "HasStreamedTextureDictLoaded": ("RequestStreamedTextureDict", {}),
    "HasWeaponAssetLoaded": ("RequestWeaponAsset", {}),
    "HasClipSetLoaded": ("RequestClipSet", {}),
    "HasAnimSetLoaded": ("RequestAnimSet", {}),
}
LOADERS = re.compile(r"(?i)request|load|stream|ensure")


def nearest_loop(n, fn):
    while (n := n.up) is not None and n is not fn:
        if n.k in ("While", "Repeat"):
            return n
        if n.k == "Func":
            return None
    return None


@checker
def moments(ctx):
    report, code = once(ctx), Code.of(ctx.run)
    handlers = {id(e.fn): e for e in code.entries(ctx.res) if e.fn is not None}
    for side, s in scripts_of(ctx):
        for n in s.nodes:
            if n.k == "Bin" and n.op in ("<", ">", "<=", ">="):
                _units(s, n, handlers, report)
            elif n.k in ("While", "Repeat"):
                if side.name == "client":
                    _seldom(s, n, report)
                if bare(n.cond).k == ("True" if n.k == "While" else "False"):
                    _dry_round(side, s, n, report)
        for c in s.calls:
            name = lp.callee(c) or ""
            if side.name == "client" and ONE_FRAME.search(name) and not ONCE_ENOUGH.match(name) and id(c.owner) in handlers and c.fn.k == "Name" and not c.fn.decl:
                e = handlers[id(c.owner)]
                if e.kind in ("command", "nui") or e.kind == "event" and names_called(e.call) != "AddEventHandler":
                    if not _in_any_loop(c, c.owner) and not _asked(c, c.owner):
                        report("ONE-FRAME", s, c.line, f"{name} holds for one frame, and {e.kind} '{e.name}' calls it once: nobody sees it",
                               "a loop that runs as long as it should hold: while active do ... Wait(0) end", "warning" if e.kind == "event" else None)
            if name in THREADS or name in HANDLERS:
                _pile(side, s, c, name, handlers, report)
        if side.name == "client":
            _loading(side, s, report)
        else:
            for e in handlers.values():
                if e.script is s and e.open and e.kind in ("event", "callback", "command", "item"):
                    _late_latch(side, s, e, report)


def _asked(c, fn) -> bool:
    """`if thisFrame then`: the caller says that it calls again every frame."""
    n = c
    while (n := n.up) is not None and n is not fn:
        if n.k == "If" and any(x.k == "Name" and x.decl is not None and x.decl.kind == "param" for cond, _ in n.clauses for x in lp.walk(cond)):
            return True
    return False


# ---- seconds and milliseconds ------------------------------------------------------------------------------------------------------------------

def _units(s, n, handlers, report) -> None:
    """`GetGameTimer() - last < 30`, `os.time() - last[src] < 60000`"""
    for sum_, limit in ((n.l, n.r), (n.r, n.l)):
        sum_, limit = bare(sum_), value_of(limit)
        if sum_.k != "Bin" or sum_.op not in ("-", "+") or limit.k != "Num" and sum_.op == "-":
            continue
        clock = next((lp.callee(x) for x in (value_of(sum_.l), value_of(sum_.r)) if x.k == "Call" and lp.callee(x) in CLOCKS), None)
        if clock is None and limit.k == "Call" and lp.callee(limit) in CLOCKS and sum_.op == "+":  # last + 60 > GetGameTimer()
            clock, limit = lp.callee(limit), next((x for x in (value_of(sum_.l), value_of(sum_.r)) if x.k == "Num"), limit)
        if clock is None or limit.k != "Num":
            continue
        v = limit.value
        if clock == "GetGameTimer" and 1 <= v <= 60 and id(n.owner) in handlers and not _in_any_loop(n, n.owner):
            report("TIME-UNIT", s, n.line, f"GetGameTimer() counts milliseconds, so {v} is over at once", f"{int(v * 1000)}  -- {v} seconds", edit=[swap(s, limit, f"{int(v * 1000)}")])
        elif clock == "os.time" and v >= 5000 and v % 1000 == 0 and v % 3600:
            report("TIME-UNIT", s, n.line, f"os.time() counts seconds, so {v} is {_long(v)}", f"{int(v // 1000)}  -- {int(v // 1000)} seconds", edit=[swap(s, limit, f"{int(v // 1000)}")])


def _long(seconds: float) -> str:
    return f"{seconds / 86400:.1f} days" if seconds >= 2 * 86400 else f"{seconds / 3600:.1f} hours"


def _in_any_loop(n, fn) -> bool:
    while (n := n.up) is not None and n is not fn:
        if n.k in ("While", "Repeat", "NumFor", "GenFor"):
            return True
    return False


# ---- too seldom ----------------------------------------------------------------------------------------------------------------------------------

def _seldom(s, loop, report) -> None:
    calls = [c for c in lp.walk(loop) if c.k == "Call" and c.owner is loop.owner and nearest_loop(c, loop.owner) is loop]
    waits = [c for c in calls if lp.callee(c) in WAITS]
    times = [wait_time(c) for c in waits]
    if not times or None in times or min(times) < 20:
        return
    for c in calls:
        name = lp.callee(c) or ""
        drawn = ONE_FRAME.search(name) and not ONCE_ENOUGH.match(name)
        if c.fn.k == "Name" and not c.fn.decl and (drawn or PRESSED.search(name)):
            ms = min(times)
            what = f"{name} lasts one frame and is called every {ms:g} ms: it flickers" if drawn else \
                f"{name} is true for one frame, and this looks every {ms:g} ms: most presses are missed"
            report("SLOW-FRAME", s, c.line, what, "local sleep = 1000; if near then sleep = 0 ... end; Wait(sleep)" if drawn else
                   "RegisterKeyMapping with a command, or a loop that waits 0 while the player is near", None if ms >= 100 else "warning")
            return


def _dry_round(side, s, loop, report) -> None:
    """A way through one round of an endless loop on which nothing waits, although another way does."""
    found: list = []
    ends: list = []  # `goto continue` before anything has waited

    def rests(n) -> bool:
        return any(x.k in ("Call", "Method") and x.owner is loop.owner and side.call_yields(x, s) for x in lp.walk(n))

    def block(body, rested: bool, gate) -> bool | None:
        """Whether every way to the end of the block has waited; None when no way gets there. `gate`: the last `if` that let the wait out."""
        for st in body:
            if st.k == "If":
                ways, asked = [], rested
                for cond, inner in st.clauses:
                    asked = asked or rests(cond)
                    ways.append(block(inner, asked, st))
                ways.append(block(st.orelse, asked, st) if st.orelse else asked)
                ways = [w for w in ways if w is not None]
                if not ways:
                    return None
                if not all(ways) and any(ways) and not rested:
                    found.append(st)
                rested = all(ways)
            elif st.k == "Do":
                got = block(st.body, rested, gate)
                if got is None:
                    return None
                rested = got
            elif st.k in ("Return", "Break"):
                return None
            elif st.k == "Goto":
                if not rested:
                    ends.append(gate or st)
                return None
            else:
                if st.k == "CallStat" and lp.callee(st.call) == "error":
                    return None
                rested = rested or rests(st)
        return rested
    dry = block(loop.body, False, None) is False
    if (dry and found or ends) and any(lp.callee(x) in WAITS for x in lp.walk(loop) if x.k == "Call" and x.owner is loop.owner):  # else it tries until it has something
        gate = (ends or found)[-1]
        if ends:
            report("LOOP-NO-WAIT", s, gate.line, f"this way jumps over every wait of the loop in line {loop.line}, and the {side.name} freezes", "Wait(500)  -- before the goto", safe=True,
                   edit=[before(s, jump, "Wait(500) ")] if (jump := next((x for x in lp.walk(gate) if x.k == "Goto"), None)) else None)
        elif len(getattr(gate, "clauses", ())) > 1 or gate.k != "If":
            report("LOOP-NO-WAIT", s, gate.line, f"a round of the loop in line {loop.line} can pass here without waiting, and then the {side.name} freezes",
                   "a Wait at the end of the loop, outside of every if", "warning", edit=_waits_last(s, loop), safe=True)
        else:
            report("LOOP-NO-WAIT", s, gate.line, f"the loop in line {loop.line} waits only on one side of this `if`; on the other one the {side.name} freezes",
                   "a Wait at the end of the loop, outside of every if", edit=_waits_last(s, loop), safe=True)


# ---- again and again ------------------------------------------------------------------------------------------------------------------------------

def _pile(side, s, c, name: str, handlers, report) -> None:
    loop = nearest_loop(c, c.owner)
    if name in THREADS and loop is not None and loop.k == "While" and bare(loop.cond).k == "True":
        return _thread_per_round(s, c, loop, report)
    e = handlers.get(id(c.owner))
    if e is None or STARTED.search(e.name) or c.up.k in ("Local", "Assign", "Return") or _in_any_loop(c, c.owner):
        return
    if _guarded(c, c.owner):
        return
    soft = "info" if LOGIN.search(e.name) else None  # once per login: twice only for who changes the character
    if name in THREADS:
        given = bare(c.args[0]) if c.args else None
        hits = side.resolve(given, s) if given is not None and given.k in ("Func", "Name", "Index") else []
        for fn, there in hits[:1]:
            ends = [x for x in lp.walk(fn) if x.owner is fn and (x.k in ("Break", "Return", "Goto") or x.k == "Call" and lp.callee(x) == "error")]
            endless = next((x for x in fn.body if x.k == "While" and bare(x.cond).k == "True"), None)
            if endless is not None and not ends:
                report("THREAD-PILE", s, c.line, f"each {e.kind} '{e.name}' starts one more thread that never ends",
                       "local running = false at the top of the file; here: if running then return end running = true; and a loop with an end", soft)
    elif name != "RegisterCommand" or len(c.args) > 1:
        if len(c.args) > 1 or name == "RegisterKeyMapping":
            title = shown(s, c.args[0], 40)
            report("HANDLER-PILE", s, c.line, f"each {e.kind} '{e.name}' registers {title} once more", "register it once, at the top of the file", soft)


def _waits_last(s, loop) -> list | None:
    end = loop.body[-1]
    return [under(s, end, "Wait(0)")] if end.k not in ("Return", "Break", "Goto") else None


def _guarded(c, fn) -> bool:
    """Something in the function decides whether it gets here: an early return, or an `if` around it with a name that this function sets."""
    n = c
    while n.up is not None and n is not fn:
        up = n.up
        if up.k == "If":
            return True
        body = up.body if isinstance(getattr(up, "body", None), list) else []
        for x in body:
            if x is n:
                break
            if x.k == "If" and any(b and b[-1].k == "Return" for _, b in x.clauses):
                return True
        n = up
    return False


def _thread_per_round(s, c, loop, report) -> None:
    waits = [x for x in lp.walk(loop) if x.k == "Call" and x.owner is loop.owner and lp.callee(x) in WAITS]
    times = [wait_time(x) for x in waits]
    if not times or None in times or max(times) > 250:
        return
    if not any(x.k == "Call" and lp.callee(x) in WAITS for given in c.args for x in lp.walk(given)):
        return  # it is over before the next round
    kept = {x.name for x in lp.walk(loop) if x.k == "Name" and x.write}
    n = c.up
    while n is not loop:
        if n.k == "If" and any(x.k == "Name" and (x.name in kept or x.up.k == "Un" and x.up.op == "not") or x.k == "Call" and PRESSED.search(lp.callee(x) or "")
                               for cond, _ in n.clauses for x in lp.walk(cond)):
            return  # `if near and not shown then shown = true CreateThread(...)`
        n = n.up
    report("THREAD-PILE", s, c.line, f"this loop starts a thread every {max(times):g} ms, and the older ones still run", "do the work in the loop, or remember that a thread runs")


# ---- loading ------------------------------------------------------------------------------------------------------------------------------------

def _same_thing(s, a, b) -> bool:
    a, b = value_of(a), value_of(b)
    for x, y in ((a, b), (b, a)):
        if x.k == "Call" and lp.callee(x) in ("GetHashKey", "joaat") and x.args and shown(s, value_of(x.args[0]), 200).strip("`'\"") == shown(s, y, 200).strip("`'\""):
            return True
    return shown(s, a, 200).strip("`'\"") == shown(s, b, 200).strip("`'\"")


def _loading(side, s, report) -> None:
    by_fn: dict = {}
    for c in s.calls:
        by_fn.setdefault(id(c.owner), []).append(c)
    for calls in by_fn.values():
        helped = [c for c in calls if LOADERS.search(names_called(c)) and side.resolve(function_of(c), s)] or \
            [c for c in calls if names_called(c).startswith(("lib.request", "ESX.Streaming", "lib.streaming")) or re.search(r"\.LoadModel$|\.LoadAnimDict$", names_called(c))]
        for has, (request, uses) in LOADED.items():
            asked = [c for c in calls if lp.callee(c) == request and c.args]
            tests = [c for c in calls if lp.callee(c) == has and c.args]
            waited = [c for c in tests if (loop := nearest_loop(c, c.owner)) is not None and (loop.cond is c or any(x is c for x in lp.walk(loop.cond)))]
            for t in waited:
                if helped or any(_same_thing(s, t.args[0], a.args[0]) for a in asked) or _given(t.args[0]):
                    continue
                edit = None
                if asked and value_of(t.args[0]).k in ("Str", "Hash") and all(value_of(a.args[0]).k in ("Str", "Hash") for a in asked):
                    what = f"it asks for {shown(s, asked[0].args[0])} and waits for {shown(s, t.args[0])}"
                elif not asked:
                    what = f"nothing asks for {shown(s, t.args[0])}, so this waits for ever"
                    loop = nearest_loop(t, t.owner)
                    edit = [before(s, loop, f"{request}({said(s, t.args[0])})\n{indent(s, loop)}")]
                else:
                    continue
                report("LOAD-OTHER", s, t.line, what, f"{request}({shown(s, t.args[0])})  -- before the loop", edit=edit, safe=True)
            fn = calls[0].owner
            if not asked or helped or any(lp.callee(x) == has and (fn.k == "Chunk" or fn.a < x.a < fn.b) for x in s.calls):  # also inside a function handed to a helper that waits
                continue
            for c in calls:
                at = uses.get(lp.callee(c) or "")
                if at is not None and at < len(c.args) and (ask := next((a for a in asked if a.a < c.a and _same_thing(s, a.args[0], c.args[at])), None)):
                    report("LOAD-SKIPPED", s, c.line, f"{lp.callee(c)} runs right after {request}, before {shown(s, c.args[at])} is loaded",
                           f"while not {has}({shown(s, ask.args[0])}) do Wait(0) end  -- after {request}", safe=True,
                           edit=[under(s, ask.up, f"while not {has}({said(s, ask.args[0])}) do Wait(0) end")] if ask.up.k == "CallStat" else None)
                    break


def _given(n) -> bool:
    """A parameter: the caller may have asked for it."""
    n = value_of(n)
    return any(x.k == "Name" and x.decl is not None and x.decl.kind in ("param", "loop") for x in lp.walk(n))


# ---- a flag that comes too late -----------------------------------------------------------------------------------------------------------------

def _late_latch(side, s, e, report) -> None:
    """`if robbed then return end Wait(5000) robbed = true`: whoever asks again during the wait gets in as well."""
    body, inside = e.fn.body, {id(x) for x in lp.walk(e.fn)}
    for i, st in enumerate(body):
        if st.k != "If" or not st.clauses[0][1] or st.clauses[0][1][-1].k != "Return":
            continue
        flag = bare(st.clauses[0][0])
        if flag.k != "Name" or flag.decl is not None and (flag.decl.kind != "local" or id(flag.decl.value) in inside):  # tables: WAIT-TWICE in values.py
            continue
        name, waited, maybe = shown(s, flag, 200), None, False
        for later in body[i + 1:]:
            sets = later.k == "Assign" and any(shown(s, t, 200) == name for t in later.targets) and later.values and later.values[0].k not in ("Nil", "False")
            if sets and waited:
                report("WAIT-TWICE", s, later.line, f"`{name}` is asked in line {st.line} and set only here, after the wait in line {waited}: requests in between get through too",
                       f"{name} = true  -- right below line {st.line}; and false again on every way out", "warning" if maybe else "error")
            if sets:
                break
            if not waited:
                waited = next((x.line for x in lp.walk(later) if x.k in ("Call", "Method") and x.owner is e.fn and side.call_yields(x, s) == 2), None)
                maybe = later.k == "If"
