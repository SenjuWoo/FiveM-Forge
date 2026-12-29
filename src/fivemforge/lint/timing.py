"""Loops, waits and what is late after one."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow import Code
from ..flow_scripts import function_of, names_called
from ..flow_sides import natives_named
from ..repair import first, said, swap
from ..taint import trace
from . import checker, rule
from .scripts import js_late_source, minified, once, scripts_of

rule("SOURCE-LATE", "error", "`source` is read after the handler has waited",
     "`source` is a global the scheduler sets for the time the handler runs. After Wait, an await or in a later callback it is nil or another player.")
rule("CLIENT-IDLE-LOOP", "warning", "A client loop runs every frame without need",
     "Only drawing, control checks and ...ThisFrame natives need each frame. Everything else can look a few times per second.")
rule("NET-EVENT-IN-LOOP", "error", "A client sends an event every frame",
     "The server accepts 50 events per second from one player with a burst of 200. More are dropped, and a flood gets the player kicked.")
rule("LOAD-TIMEOUT", "info", "A loading loop without a way out", "When the model or dictionary does not exist the loop never ends and the thread is lost.")
rule("CONTROL-TIMEOUT", "warning", "A loop waits for network control without a limit", "Another player may never give the entity up. Try for a second, then go on or give up.")

WAITS = {"Wait", "Citizen.Wait"}
FRAME = re.compile(r"ThisFrame|^Draw|^(Is|Get|Set|Enable|Disable)(Disabled|All)?\w*Control|^HideHud|^HudWeapon|^BeginTextCommand|^EndTextCommand|^SetText|^AddTextComponent"
                   r"|^RenderSprite|^SetScriptGfx|^PushScaleform|^BeginScaleform|^SetMouseCursor|^BlockWeapon|^SetPedCapsule|^SetGameplayCam|^SetCam|^SetFollow"
                   r"|^SetUseraudio|^DisablePlayerFiring|^SetEntityCoords|^SetEntityRotation|^SetEntityHeading|^SetEntityLocallyInv|^SetPedMoveRate|^SetRunSprint"
                   r"|^SetVehicle|^SetPlayer|^SetPed|^ApplyForce|^SetDuiMouse|^SendDuiMouse|^GetFrameTime|^Hide|^Show|^Mumble|^Network(Is|Get)Player(Talking|Loud)|^StartShapeTest|^GetShapeTest|^StartExpensive")
ASSETS = re.compile(r"^Has\w+Loaded$|^HasStreamed|^RequestScriptAudioBank$|^HasCollision")
CONTROL = re.compile(r"^NetworkHasControlOf")


# ---- time ------------------------------------------------------------------------------------------------------------------------------

def branch(n, loop) -> bool:
    """Something between the node and its loop decides whether it runs."""
    n = n.up
    while n is not loop:
        if n.k in ("If", "Func", "While", "NumFor", "GenFor", "Repeat") or n.k == "Bin" and n.op in ("and", "or"):
            return True
        n = n.up
    return False


def wait_time(c) -> float | None:
    if not c.args:
        return 0
    return c.args[0].value if c.args[0].k == "Num" else None


@checker
def loops(ctx):
    report = once(ctx)
    for side, s in scripts_of(ctx):
        found = [n for n in s.nodes if n.k in ("While", "Repeat")]
        for loop in found:
            endless = loop.k == "While" and loop.cond.k == "True" or loop.k == "Repeat" and loop.cond.k == "False"
            fn = loop.owner
            within = [n for n in lp.walk(loop) if n.owner is fn]
            calls = [n for n in within if n.k in ("Call", "Method") and n is not loop.cond]
            yields = max([side.call_yields(c, s) for c in calls] or [0])
            exits = any(n.k in ("Break", "Return", "Goto") for n in within)
            waits = [c for c in calls if lp.callee(c) in WAITS]
            polled = loop.cond.e if loop.cond.k == "Un" and loop.cond.op == "not" else loop.cond
            asks = lp.callee(polled) if polled.k == "Call" else None
            state = bool(asks and natives_named(asks) and polled.fn.k == "Name" and not polled.fn.decl)
            if yields == 0 and not exits and (endless or state) and not _advances(loop, within):
                what = f"waits for {asks} without yielding" if state else "never yields"
                report("LOOP-NO-WAIT", s, loop.line, f"this loop {what} and freezes the {side.name}", "Wait(0) inside the loop" if state else "Wait(500) inside the loop", edit=_with_wait(s, loop, "Wait(0)" if state else "Wait(500)"), safe=True)
                continue
            bounded = exits or len(waits) == 0
            if not endless and state and not bounded:
                if CONTROL.match(asks):
                    report("CONTROL-TIMEOUT", s, loop.line, f"waits for {asks} for ever", "local stop = GetGameTimer() + 1000; while not ... and GetGameTimer() < stop do")
                elif ASSETS.match(asks) and not _literal(polled) and not _valid_first(s, loop):
                    first = (
                        "check IsModelInCdimage first, or " if "Model" in asks else "check DoesAnimDictExist first, or " if "AnimDict" in asks else ""
                    )
                    report(
                        "LOAD-TIMEOUT",
                        s,
                        loop.line,
                        f"{asks} never becomes true for a name that does not exist",
                        first + "give up after a few seconds",
                    )
            if endless and waits and not exits and not (len(s.sides) == 2 and "IsDuplicityVersion" in s.f.text):
                times = [wait_time(c) for c in waits]
                if None in times or max(times) > (40 if side.name == "server" else 5):
                    continue
                if any(branch(c, loop) for c in waits) and len(waits) == 1:
                    continue
                pace(side, s, loop, calls, min(times), report)


def _with_wait(s, loop, wait: str) -> list | None:
    if loop.body:
        return first(s, loop.body, wait)
    empty = re.search(r"\bdo(\s*)end$", said(s, loop))
    return [{"file": s.rel, "a": loop.a + empty.start(1), "b": loop.a + empty.end(1), "new": f" {wait} "}] if empty else None


STEP = re.compile(r"(?i)next|find|remove|pop|shift|read|match")


def _advances(loop, within) -> bool:
    """The body sets a variable of the condition to something new each round: the next handle, a counter, the next item."""
    asked = {(id(n.decl) if n.decl else n.name) for n in lp.walk(loop.cond) if n.k == "Name"}
    for n in within:
        if n.k == "Compound" and n.target.k == "Name" and (id(n.target.decl) if n.target.decl else n.target.name) in asked:
            return True
        if n.k != "Assign":
            continue
        for i, t in enumerate(n.targets):
            if t.k == "Name" and (id(t.decl) if t.decl else t.name) in asked and n.values:
                value = n.values[min(i, len(n.values) - 1)]
                if value.k == "Index" and value.key.k not in ("Str", "Num"):
                    return True
                if any(
                    x.k == "Name" and x.name == t.name and x.decl is t.decl or x.k in ("Call", "Method") and STEP.search(names_called(x))
                    for x in lp.walk(value)
                ):
                    return True
    return False


def _literal(call) -> bool:
    """The name is written in the code, so it was right once and stays right."""
    a = call.args[0] if call.args else None
    if a is not None and a.k == "Name" and a.decl and a.decl.kind == "local" and a.decl.value is not None:
        a = a.decl.value
    if a is not None and a.k == "Call" and lp.callee(a) in ("joaat", "GetHashKey") and a.args:
        a = a.args[0]
    return a is None or a.k in ("Str", "Hash", "Num")


def _valid_first(s, loop) -> bool:
    checks = ("IsModelInCdimage", "IsModelValid", "IsModelAVehicle", "IsModelAPed", "DoesAnimDictExist", "IsWeaponValid")
    return any(lp.callee(c) in checks and c.owner is loop.owner for c in s.calls)


def pace(side, s, loop, calls, ms, report):
    if side.name == "server":
        report("SERVER-FRAME-LOOP", s, loop.line, f"runs every server tick (Wait({ms:g}))", "react to an event, or Wait(500) and more")
        return
    names_in = [names_called(c) for c in calls]
    sends = [c for c, name in zip(calls, names_in) if name in ("TriggerServerEvent", "TriggerLatentServerEvent") and not branch(c, loop)]
    if sends:
        report("NET-EVENT-IN-LOOP", s, sends[0].line, "sends an event every frame; the server allows 50 per second per player and drops the rest", "send on change, or once per second")
    if any(not natives_named(name) and name not in SAFE and name.split(".")[0] not in ("math", "string", "table") for name in names_in):
        return  # what the loop calls may need every frame
    drawing = [c for c, name in zip(calls, names_in) if FRAME.search(name)]
    if not drawing and len(calls) > 1 and not _kept_for_handler(side, s, loop):
        report("CLIENT-IDLE-LOOP", s, loop.line, "runs every frame, though nothing in it draws, reads controls or has to be repeated each frame", "Wait(250) or more")
    elif drawing and all(branch(c, loop) and _by_distance(c, loop) for c in drawing):
        report("CLIENT-IDLE-LOOP", s, loop.line, "runs every frame even when the player is far away", "local sleep = 1000; if near then sleep = 0 ... end; Wait(sleep)")


def _kept_for_handler(side, s, loop) -> bool:
    """The loop stores what was true one frame ago, health before a hit for example, and an event handler compares with it."""
    def key(n):
        return id(n.decl) if n.decl else n.name
    kept = {key(t) for n in lp.walk(loop) if n.k == "Assign" for t in n.targets if t.k == "Name" and (not t.decl or t.decl.line < loop.line)}
    if not kept:
        return False
    handlers = [
        (f, at)
        for x in side.scripts
        for c in x.calls
        if lp.callee(c) in ("AddEventHandler", "RegisterNetEvent") and len(c.args) > 1
        for f, at in side.resolve(c.args[1], x)
    ]
    called = [hit for f, at in handlers for c in at.calls if c.owner is f for hit in side.resolve(function_of(c), at)]
    return any(n.k == "Name" and not n.write and key(n) in kept for f, _ in handlers + called for n in lp.walk(f))


SAFE = {"Wait", "Citizen.Wait", "vector3", "vec3", "vec2", "vector2", "tonumber", "tostring", "pairs", "ipairs", "type", "print", "TriggerServerEvent", "TriggerEvent"}


def _by_distance(n, loop) -> bool:
    n = n.up
    while n is not loop:
        if n.k == "If":
            text = [x for cond, _ in n.clauses for x in lp.walk(cond)]
            if any(x.k == "Bin" and x.op in ("<", "<=") for x in text) and any(x.k == "Un" and x.op == "#" or x.k == "Name" and re.search("dist", x.name, re.I) for x in text):
                return True
        n = n.up
    return False


@checker
def late_source(ctx):
    code = Code.of(ctx.run)
    side = code.side(ctx.res, "server")
    seen = set()
    for e in code.entries(ctx.res):
        if e.side != "server" or e.kind not in ("event", "callback") or not e.fn:
            continue
        late = [x for x in dict.fromkeys(traced(ctx, side, e).stale) if x[:2] not in seen]
        if late:  # one line at the top of the handler repairs all of them
            seen |= {x[:2] for x in late}
            rel, line, since = late[0]
            ctx.report("SOURCE-LATE", rel, line, f"`source` is read after the handler of '{e.name}' has waited (line {since})",
                       "local src = source  -- first line of the handler", also=list(dict.fromkeys(f"{r}:{n}" for r, n, _ in late[1:])),
                       edit=_remembered(e, late), safe=True)
    for rel, sides, text in code.foreign(ctx.res):
        if "server" in sides and rel.endswith((".js", ".ts")) and not minified(text):
            for line, since in js_late_source(text):
                ctx.report("SOURCE-LATE", rel, line, f"`source` is read after an await (line {since})", "const src = source;  // first line of the handler")


def _remembered(e, late: list) -> list | None:
    """`local src = source` as the first line of the handler, and src wherever it read source."""
    s, fn = e.script, e.fn
    if s is None or not fn.body or fn.up is None or any(rel != s.rel or not fn.line <= line <= fn.end for rel, line, _ in late):
        return None
    reads = [n for n in lp.walk(fn) if n.k == "Name" and n.name == "source" and not n.decl and not n.write]
    used = {n.name for n in lp.walk(fn) if n.k == "Name"} | {d.name for n in lp.walk(fn) for d in getattr(n, "decls", None) or ()}
    own = next((x for x in fn.body if x.k == "Local" and len(x.values) == 1 and x.values[0] in reads and len(x.decls) == 1 and not x.decls[0].writes), None)
    if own is not None and not any(n.k == "Name" and n.name == own.decls[0].name and n.decl is not own.decls[0] for n in lp.walk(fn)):
        name, taken = own.decls[0].name, own  # it is remembered, only too late: move the line to the top
        text = s.f.text
        a, b = text.rfind("\n", 0, taken.a) + 1, text.find("\n", taken.b) + 1
        if text[a:taken.a].strip() or not b or text[taken.b:b].strip():
            return None
        moved = [{"file": s.rel, "a": a, "b": b, "new": ""}] if taken is not fn.body[0] else []
        return [*(first(s, fn.body, f"local {name} = source") if moved else []), *moved, *(swap(s, n, name) for n in reads if n is not taken.values[0])]
    name = next((x for x in ("src", "playerId", "sender") if x not in used), None)
    return [*first(s, fn.body, f"local {name} = source"), *(swap(s, n, name) for n in reads)] if name else None


def traced(ctx, side, entry):
    """The trace of an entry, made once per run and shared by the rules."""
    store = ctx.run.__dict__.setdefault("_traces", {})
    key = id(entry)
    if key not in store:
        store[key] = trace(side, entry)
    return store[key]
