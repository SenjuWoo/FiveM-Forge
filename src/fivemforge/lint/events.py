"""Events between the sides: names, values and who may send them."""
from __future__ import annotations

import re
from difflib import get_close_matches

from .. import luaparse as lp
from ..flow import Code
from ..flow_scripts import names_called
from ..repair import close, respelled, swap
from . import Ctx, rule, server_checker
from .timing import traced

rule("EVENT-UNREGISTERED", "error", "An event is sent over the network but its handler is not open to the network",
     "The receiver drops it with `event x was not safe for net`. AddEventHandler alone only hears events from its own side.")
rule("EVENT-UNHANDLED", "warning", "An event nobody listens to", "The name matches no handler in the checked resources: a typo, a wrong side or a leftover.")
rule("EVENT-SIDE", "error", "TriggerEvent is used for a handler on the other side", "TriggerEvent stays on its own side. Use TriggerServerEvent or TriggerClientEvent.")
rule("EVENT-ARGS", "info", "An event is sent with more values than its handlers take",
     "The surplus is dropped in silence: a leftover, or the handler reads the values in another order than the sender means.")
rule("EVENT-INTERNAL", "warning", "An event only the server uses is open to clients", "Every client can send a registered net event. AddEventHandler without RegisterNetEvent keeps it internal.")

BUILTIN = re.compile(r"^(__cfx|onResource|onServerResource|onClientResource|onClientMap|onClientGame|onMap|onGame|player(Connecting|Joining|Dropped|EnteredScope|LeftScope)|entity|game"
                     r"|weaponDamage|explosion|fire|clearPed|give|remove|startProjectile|vehicleComponent|ptFx|populationPed|mumble|net|chat:|chatMessage|_chat|rconCommand|txAdmin"
                     r"|baseevents:|hostingSession|hostedSession|respawnPlayerPed|requestPlayerState|CEvent|rlUpdate|sessionInitialized|__)")


# ---- events ----------------------------------------------------------------------------------------------------------------------------

@server_checker
def events(rep):
    code = Code.of(rep)
    known = {id(r): r for r in rep.others.values() if r.manifest_path}.values()
    names = {r.name for r in known}
    other = {"client": "server", "server": "client"}
    net = {s: _all(code, known, s, "net") for s in other}
    handler = {s: _all(code, known, s, "handler") for s in other}
    sent = {s: _all(code, known, s, "send") for s in other}
    callbacks = {s: _all(code, known, s, "callback") for s in other}
    for res in rep.resources:
        if not res.manifest_path:
            continue
        ctx, reported = Ctx(rep, res), set()

        def report(id, where, message, fix="", level=None, *, ctx=ctx, reported=reported, **more):
            if not isinstance(where[1], int) and not where[0].sides:
                return  # a module whose side is unknown
            f, line = (where[0].rel, where[1].line) if not isinstance(where[1], int) else where
            if (id, f, line) not in reported:
                reported.add((id, f, line))
                ctx.report(id, f, line, message, fix, level, **more)
        for side, far in other.items():
            here = code.names(res, side, "send")
            trigger = {"client": "TriggerServerEvent", "server": "TriggerClientEvent"}[side]
            for name, places in here.exact.items():
                if not places[0] or BUILTIN.match(name):
                    continue
                deaf = code.names(res, far, "handler")  # a net event reaches only the resources that registered it themselves
                if _in(name, net[far], res) and not (name in deaf.exact and name not in code.names(res, far, "net")):
                    continue
                if _in(name, handler[far], res):
                    report("EVENT-UNREGISTERED", places[0], f"'{name}' has a handler on the {far}, but no RegisterNetEvent", f"RegisterNetEvent('{name}', function(...) ... end)", safe=True,
                           edit=[swap(s, c.fn, "RegisterNetEvent") for s, c in filter(None, deaf.exact.get(name, [])) if not isinstance(c, int) and names_called(c) == "AddEventHandler"][:1])
                elif _owner(name, res, names, code, far, rep.others):
                    hit = _near(name, net[far])
                    report("EVENT-UNHANDLED", places[0], f"nothing on the {far} handles '{name}'" + (f", did you mean '{hit}'?" if hit else ""),
                           f"{trigger}('{hit}', ...)" if hit else f"RegisterNetEvent('{name}', ...) on the {far}, or remove this line",
                           "error" if hit else "info" if side == "server" else None, edit=_renamed(places[0], hit), safe=bool(hit) and close(name, hit))  # servers also announce things to other resources
            for name, places in code.names(res, side, "trigger").exact.items():
                if places[0] and not _in(name, handler[side], res) and name in code.names(res, far, "net").exact \
                        and name not in here.exact and not BUILTIN.match(name):  # sent across as well: then this one is for listeners here
                    report("EVENT-SIDE", places[0], f"'{name}' is handled on the {far}, TriggerEvent does not reach it", f"{trigger}('{name}', ...)",
                           edit=[swap(places[0][0], places[0][1].fn, trigger)] if side == "client" and not isinstance(places[0][1], int) else None)
            for name, places in code.names(res, side, "ask").exact.items():
                if places[0] and not _in(name, callbacks[far], res) and _owner(name, res, names, code, far, rep.others) and name.split(":")[0] != "ox_lib":
                    hit = _near(name, callbacks[far])
                    report("EVENT-UNHANDLED", places[0], f"no lib.callback.register('{name}') on the {far}" + (f", did you mean '{hit}'?" if hit else "; the await times out"),
                           f"'{hit}'" if hit else f"lib.callback.register('{name}', function(source, ...) ... end)", "error",
                           edit=_renamed(places[0], hit), safe=bool(hit) and close(name, hit))
            surplus(code, known, here, far, 1 if side == "client" else 2, report)
        internal(ctx, code, sent["client"], report)
        own_questions(code, known, res, report)


def _renamed(place, name: str | None) -> list | None:
    s, c = place
    return [respelled(s, c.args[0], name)] if name and not isinstance(c, int) and c.args and c.args[0].k == "Str" else None


def own_questions(code, known, res, report):
    """The project's own ask and answer functions ("questions" in .fivemforge.json). A name counts with or without the name of its resource."""
    for ask, answers in code.questions.items():
        for side, far in (("client", "server"), ("server", "client")):
            for name, places in code.names(res, side, ask).exact.items():
                head, _, rest = name.partition(":")
                there = {r.name: [code.names(r, far, a) for a in answers] for r in known}
                if any(name in n for ns in there.values() for n in ns) or any(rest in n for n in there.get(head, ())):
                    continue
                if code.opaque(res, far) or head in there and code.opaque(next(r for r in known if r.name == head), far):
                    continue
                hit = next(filter(None, (_near(name, {str(i): n}) for i, n in enumerate(there.get(res.name, ())))), "")
                for place in filter(None, places):
                    report("EVENT-UNHANDLED", place, f"nothing on the {far} answers '{name}'" + (f", did you mean '{hit}'?" if hit else ": the player waits, then nothing happens"),
                           f"{ask}('{hit}', ...)" if hit else f"{sorted(answers)[0]}('{name}', ...) on the {far}, or remove this line", "error")


def surplus(code, known, here, far, skip, report):
    """Values nobody receives: only when every handler of the event is in view and has a fixed parameter list."""
    for name, places in here.exact.items():
        fns = _handlers(code, known, far, name)
        if not fns or any(f.vararg for f in fns):
            continue
        room = max(len(f.params) for f in fns)
        for s, c in filter(None, places):
            if isinstance(c, int) or len(c.args) - skip <= room or lp.callee(c) not in ("TriggerServerEvent", "TriggerClientEvent"):
                continue
            extra = c.args[skip + room]
            report("EVENT-ARGS", (s, c), f"'{name}' is sent with {len(c.args) - skip} value{'s' * (len(c.args) - skip > 1)}, its handler takes {room or 'none'}: `{lp.dotted(extra) or 'the last one'}` is lost",
                   "add the parameter to the handler, or do not send it")


def _handlers(code, known, far, name) -> list:
    """The functions that handle an event, or nothing when one of them cannot be read."""
    fns = []
    for r in known:
        side = code.side(r, far)
        for place in code.names(r, far, "handler").exact.get(name, []):
            hits = side.resolve(place[1].args[1], place[0]) if place and not isinstance(place[1], int) and len(place[1].args) > 1 else []
            if not hits:
                return []
            fns += [f for f, _ in hits]
    return fns


def internal(ctx, code, sent, report):
    """Server events only the server triggers, with something to gain behind them."""
    side = code.side(ctx.res, "server")
    mine = code.names(ctx.res, "server", "trigger")
    for e in code.entries(ctx.res):
        if e.side == "server" and e.kind == "event" and e.fn and e.name in mine.exact and not _in(e.name, sent, ctx.res) and "*" not in e.name:
            sinks = [s for s in traced(ctx, side, e).sinks if s.kind in ("money+", "money-", "item+", "job", "sql", "exec") and not s.flags]
            if sinks:
                report("EVENT-INTERNAL", (e.rel, e.line), f"'{e.name}' is only triggered by the server, yet clients can send it and reach {sinks[0].what}",
                       f"AddEventHandler('{e.name}', ...) without RegisterNetEvent")


def _all(code, resources, side, what) -> dict:
    return {r.name: code.names(r, side, what) for r in resources}


def _in(name, groups, res) -> bool:
    """A handler for any name whatsoever, as every library has one, says nothing about the names of other resources."""
    own = {res.name, re.split(r"[:.]", name)[0]}
    return any(name in g.exact or any(p.match(name) for p, text in g.patterns if text != "\0" or r in own) for r, g in groups.items())


def _near(name, groups) -> str:
    pool = [n for g in groups.values() for n in g.exact if n.split(":")[0] == name.split(":")[0]]
    hit = get_close_matches(name, pool, 1, 0.93)
    return hit[0] if hit else ""


def _owner(name, res, names, code, far, others) -> bool:
    """The resource that should handle the event is in view and readable, so a missing handler is a fact."""
    owner = re.split(r"[:.]", name)[0]
    if owner != res.name and owner not in names:
        return False
    return not code.opaque(others[owner], far) and not any(p == "\0" for _, p in code.names(others[owner], far, "net").patterns)
