"""Between server, client, page and other resources: who gets a message, which side has an export, whether an answer always comes."""
from __future__ import annotations

import json
import re
from functools import cache

from .. import luaparse as lp
from ..flow import Code
from ..flow_scripts import names_called
from ..kinds import Kinds
from ..repair import after, before, respelled, said, swap
from ..util import KNOWLEDGE, read_text
from . import checker, rule
from .mistakes import bare, shown, value_of
from .scripts import once, scripts_of

rule("EVENT-TARGET", "error", "A message to a client without the player", "The second value of TriggerClientEvent is the player who gets it, or -1 for all. A text there is read as a number and reaches nobody; nil raises an error.")
rule("EVENT-NEVER", "error", "An event that this side never gets", "The platform sends each of its events on one side only, so this handler never runs.")
rule("OX-DELAY", "error", "The first value of a callback stands where the delay belongs",
     "lib.callback.await(name, delay, ...) and lib.callback(name, delay, cb, ...) take the pause between two calls second, false for none. What stands there never reaches the server.")
rule("EXPORT-SIDE", "error", "An export that exists on the other side only", "Client and server have exports of their own. A call for one of the other side raises `No such export`.")
rule("CALLBACK-SILENT", "warning", "A way through a callback that gives no answer", "The client waits for cb(...): without it a page stays open and a script stands still. Every way out has to answer.")
rule("DEFER-OPEN", "error", "Players who connect can be left waiting for ever",
     "After deferrals.defer() a player gets in only when deferrals.done() is called. A way through the handler without it leaves them on the connecting screen.")
rule("CANCEL-LATE", "error", "An event is cancelled after a wait", "CancelEvent counts while the handler runs without a pause. After Wait or an await the thing has already happened.")
rule("HANDLE-SENT", "error", "An entity handle is sent to another machine",
     "A handle is a number of this machine only. Send NetworkGetNetworkIdFromEntity(entity) and turn it back with NetworkGetEntityFromNetworkId(id).")
rule("PLAYER-NUMBER", "error", "A server id and a client's own number of a player are mixed up",
     "Clients count players in their own way. GetPlayerFromServerId(id) and GetPlayerServerId(player) turn one into the other; without it somebody else is meant, or nobody.")
rule("IDENTIFIERS-SENT", "error", "Licences or addresses of players are sent to clients",
     "A client shows everything it gets to whoever looks. With a licence somebody can be impersonated on other servers, an address gives away where they live.")
rule("KEY-COMMAND", "error", "A key for a command that does not exist", "RegisterKeyMapping presses a command. Without RegisterCommand of that name the key does nothing; capitals do not matter.")

HANDLES = {"Entity", "Ped", "Vehicle", "Object"}
CHAT = re.compile(r"^(?:chat:(?:addMessage|addSuggestion|addSuggestions|removeSuggestion|addTemplate|clear)|chatMessage)$")
NET_ID = re.compile(r"NetworkGetNetworkIdFromEntity|ToNet$|To_?net$")
GONE = re.compile(r"(?i)cancel|drop|left|gone|abort|disconnect")
SECRETS = re.compile(r"^GetPlayer(?:Identifier|IdentifierByType|Identifiers|Tokens?|Endpoint|EP)$")
RIGHT = re.compile(r"(?i)ace|admin|perm|allowed|staff|group|hasright|isboss|authori")
SENDS = {"TriggerServerEvent": 1, "TriggerLatentServerEvent": 2, "TriggerClientEvent": 2, "TriggerLatentClientEvent": 3, "lib.callback.await": 2}
ANSWERS = {"ESX.RegisterServerCallback", "QBCore.Functions.CreateCallback", "QBCore.Functions.CreateClientCallback", "ESX.RegisterClientCallback"}
TAKES_PLAYER = {"GetPlayerPed", "GetPlayerName", "NetworkIsPlayerActive", "GetPlayerServerId", "NetworkIsPlayerTalking", "IsPlayerDead", "MumbleClearVoiceTargetPlayer"}


@cache
def platform_events() -> dict[str, str]:
    """{event of the platform: 'server' or 'client'}, only those with one side."""
    rows = json.loads(read_text(KNOWLEDGE / "data/events.json"))["rows"]
    return {name: side for name, side, *_ in rows if side in ("server", "client")}


@checker
def talk(ctx):
    report, code = once(ctx), Code.of(ctx.run)
    for side, s in scripts_of(ctx):
        kinds = Kinds.of(side)
        for c in s.calls:
            if not side.live(c, s):
                continue
            name = lp.callee(c) or ""
            if name in ("TriggerClientEvent", "TriggerLatentClientEvent") and side.name == "server":
                _target(s, c, report)
            if name in SENDS:
                _handles(kinds, s, c, name, report)
            elif name in ("AddEventHandler", "RegisterNetEvent") and c.args:
                _never(ctx, code, side, s, c, report)
            elif name == "TriggerEvent" and side.name == "server" and c.args and c.args[0].k == "Str" and CHAT.match(c.args[0].value):
                if c.args[0].value not in code.names(ctx.res, "server", "handler").exact and not any(lp.callee(x) == "WasEventCanceled" and x.owner is c.owner for x in s.calls):
                    report("EVENT-SIDE", s, c.line, f"'{c.args[0].value}' is an event of the chat on the client: from here nobody sees the message",
                           f"TriggerClientEvent('{c.args[0].value}', source, ...)  -- -1 for everybody", edit=[swap(s, c.fn, "TriggerClientEvent"), after(s, c.args[0], ", -1")])
            if name in ("lib.callback.await", "lib.callback") and side.name == "client" and len(c.args) > 1:
                _delay(kinds, s, c, name, report)
            if c.k == "Method" and names_called(c).startswith("exports."):
                _export(ctx, code, side, s, c, report)
        _late_cancel(side, s, report)
    _answers(ctx, code, report)
    _connecting(ctx, code, report)
    _server_ids(ctx, code, report)
    _identifiers(ctx, code, report)
    _keys(ctx, code, report)


# ---- one call ------------------------------------------------------------------------------------------------------------------------------------

def _target(s, c, report) -> None:
    at = c.args[1] if len(c.args) > 1 else None
    if at is None:
        if c.args and c.args[0].k not in ("Vararg", "Call", "Method"):
            report("EVENT-TARGET", s, c.line, "no player is named: this raises an error", f"TriggerClientEvent({shown(s, c.args[0])}, source, ...)",
                   edit=[after(s, c.args[0], ", source")] if c.owner.k == "Func" else None)
        return
    to = value_of(at)
    if to.k == "Str" and not re.fullmatch(r"-?\d+", to.value) or to.k in ("Table", "True", "False", "Nil", "Func"):
        what = "raises an error" if to.k == "Nil" else "reaches nobody"
        report("EVENT-TARGET", s, c.line, f"{shown(s, at, 40)} stands where the player belongs: this {what}",
               f"TriggerClientEvent({shown(s, c.args[0])}, source, {shown(s, at, 40)})" if to.k != "Nil" else "the player's id, or -1 for everybody",
               edit=_right_order(s, c, at) if to.k != "Nil" and c.owner.k == "Func" else None)


def _right_order(s, c, at) -> list:
    """The player in front of the values: the one that stands further back, else whoever sent the event."""
    late = next((a for a in c.args[2:] if said(s, a) in ("source", "src", "_source", "playerId")), None)
    return [swap(s, at, said(s, late)), swap(s, late, said(s, at))] if late else [before(s, at, "source, ")]


def _handles(kinds, s, c, name: str, report) -> None:
    server = kinds.side.name == "server"
    if any(x.k == "Call" and NET_ID.search(lp.callee(x) or "") for a in c.args[1:] for x in lp.walk(value_of(a))):
        return  # the right number goes along
    for a in c.args[SENDS[name]:]:
        v = value_of(a)
        row = kinds.native(v) if v.k == "Call" else None
        if row and row["r"] in HANDLES:
            report("HANDLE-SENT", s, c.line, f"`{shown(s, a)}` is a handle of this {'server' if server else 'player'}, on the other side it is nothing or something else",
                   f"NetworkGetNetworkIdFromEntity({shown(s, a)})")
        elif not server and row and lp.callee(v) == "PlayerId":
            report("PLAYER-NUMBER", s, c.line, f"`{shown(s, a)}` is this client's own number, the server knows another one", "leave it out: the server has the sender in `source`")


def _never(ctx, code, side, s, c, report) -> None:
    name = c.args[0].value if c.args[0].k == "Str" else ""
    home = platform_events().get(name)
    if home is None or home == side.name or len(s.sides) > 1:
        return
    if any(name in code.names(r, side.name, what).exact for r in ctx.run.resources for what in ("trigger", "send")) or name in _sent_across(ctx, code, side.name):
        return
    near = {"playerDropped": "nothing tells a client who leaves: let the server send it, or look at GetActivePlayers()", "playerConnecting": "a server script",
            "playerJoining": "a server script"}.get(name, f"a {home} script, which sends an event across when the {side.name} has to know")
    report("EVENT-NEVER", s, c.line, f"'{name}' comes on the {home} only, this handler on the {side.name} never runs", near)


def _sent_across(ctx, code, side: str) -> set:
    other = "client" if side == "server" else "server"
    return {n for r in ctx.run.resources for n in code.names(r, other, "send").exact}


def _delay(kinds, s, c, name: str, report) -> None:
    second = bare(c.args[1])
    wrong = value_of(second).k in ("Str", "Table", "True", "Hash") or second.k == "Index" and kinds.words(second.obj, s) \
        or name.endswith("await") and kinds.kind(second, s) in ("text", "table") or name == "lib.callback" and second.k == "Func"
    if wrong:
        rest = ", ".join(shown(s, a, 30) for a in c.args[1:])
        report("OX-DELAY", s, c.line, f"`{shown(s, second, 40)}` is taken for the delay and does not reach the server", f"{name}({shown(s, c.args[0])}, false, {rest})", edit=[before(s, c.args[1], "false, ")], safe=True)


def _export(ctx, code, side, s, c, report) -> None:
    base = names_called(c)[8:].rpartition(":")[0]
    other = ctx.others.get(base)
    if other is None or not other.manifest_path:
        return
    far = "client" if side.name == "server" else "server"
    here, there = code.exports(other, side.name), code.exports(other, far)
    if c.name in here or c.name not in there.exact or code.opaque(other, side.name) or here.patterns:
        return
    report("EXPORT-SIDE", s, c.line, f"{base} has {c.name} on the {far}, and this file runs on the {side.name}",
           "ask the client with lib.callback, or keep what you need on the server" if far == "client" else "ask your own server with an event or a callback, and call it there")


def _late_cancel(side, s, report) -> None:
    for c in s.calls:
        if lp.callee(c) != "CancelEvent" or c.owner.k != "Func":
            continue
        first = next((w for w in s.calls if w.owner is c.owner and w.a < c.a and side.call_yields(w, s) == 2), None)
        if first is not None and not _apart(first, c):
            report("CANCEL-LATE", s, c.line, f"line {first.line} waits, and then it is too late to cancel", "decide before the first wait; ask the database earlier and keep the answer in a table")


def _apart(a, b) -> bool:
    """In different branches of one `if`, or in a branch that ends with return."""
    above = []
    n = a
    while n is not None:
        above.append(n)
        n = n.up
    n, inner = b, None
    while n not in above:
        n, inner = n.up, n
    if n.k == "If":
        mine = next((i for i, (_, body) in enumerate(n.clauses) if any(x in above for x in body)), None)
        return mine is not None and not any(x is inner for x in n.clauses[mine][1])
    for x in above[:above.index(n)]:
        if x.k == "If" and any(body and body[-1].k == "Return" and any(y in above for y in body) for _, body in x.clauses):
            return True
    return False


# ---- every way answers ----------------------------------------------------------------------------------------------------------------------------

def ways_without(fn, hit) -> list:
    """Where a function ends without having met `hit`: its bare returns, or the function itself for its last line. Loops count as met when hit is in them."""
    ends = []

    def met(node) -> bool:
        return any(hit(x) for x in lp.walk(node))

    def block(body, done: bool) -> bool | None:
        """Whether it was met at the end of the block; None when nobody gets there."""
        for st in body:
            if st.k == "If":
                after, sure = [], done
                for cond, inner in st.clauses:
                    sure = sure or met(cond)
                    after.append(block(inner, sure))
                after.append(block(st.orelse, sure) if st.orelse else sure)
                open_ = [x for x in after if x is not None]
                if not open_:
                    return None
                done = all(open_)
            elif st.k == "Do":
                got = block(st.body, done)
                if got is None:
                    return None
                done = got
            elif st.k == "Return":
                if not done and not met(st):
                    ends.append(st)
                return None
            elif st.k in ("Break", "Goto"):
                return None
            else:
                if st.k == "CallStat" and any(x.k == "Call" and lp.callee(x) in ("error", "assert") for x in lp.walk(st)) and lp.callee(_call_of(st)) == "error":
                    return None
                done = done or met(st)
        return done
    if block(fn.body, False) is False:
        ends.append(fn)
    return ends


def _call_of(st):
    return next((x for x in lp.walk(st) if x.k in ("Call", "Method")), st)


def _answers(ctx, code, report) -> None:
    for e in code.direct(ctx.res):
        if e.call is None or lp.callee(e.call) not in ANSWERS or e.fn is None:
            continue
        cb = next((p for p in e.fn.params[:2] if re.fullmatch(r"(?i)_?(cb|callback|reply|respond|done)", p.name)), None) or (e.fn.params[1] if len(e.fn.params) > 1 else None)
        if cb is None or not cb.reads:
            continue
        ends = ways_without(e.fn, lambda x, cb=cb: x.k == "Name" and x.decl is cb)
        if ends:
            at = ends[0]
            where = f"line {at.line} leaves" if at is not e.fn else "one way comes to its end"
            report("CALLBACK-SILENT", e.script, at.line if at is not e.fn else e.fn.line, f"{where} without {cb.name}(...): whoever asked '{e.name}' waits for ever", f"return {cb.name}(false)", safe=True,
                   edit=[swap(e.script, at, f"return {cb.name}(false)")] if at.k == "Return" and not at.values else None)


def _connecting(ctx, code, report) -> None:
    side = code.side(ctx.res, "server")
    for s, c in [x for x in code.names(ctx.res, "server", "handler").exact.get("playerConnecting", []) if x and not isinstance(x[1], int)]:
        for fn, there in side.resolve(c.args[1], s)[:1] if len(c.args) > 1 else ():
            held = fn.params[2] if len(fn.params) > 2 else None
            if held is None or not any(x.k == "Index" and x.obj.k == "Name" and x.obj.decl is held and x.key.k == "Str" and x.key.value == "defer" for x in lp.walk(fn)):
                continue

            def lets_go(x, held=held) -> bool:
                if x.k != "Name" or x.decl is not held:
                    return False
                return not (x.up.k == "Index" and x.up.obj is x and x.up.key.k == "Str" and x.up.key.value in ("defer", "update", "presentCard"))
            ends = [x for x in ways_without(fn, lets_go) if not (x.up is not None and x.up.k == "If" and any(
                GONE.search(shown(there, cond, 200)) for cond, body in x.up.clauses if any(y is x for y in body)))]  # who has left waits for nothing
            if ends:
                at = ends[0]
                report("DEFER-OPEN", there, at.line if at is not fn else fn.end, "a player who gets here is never let in: deferrals.done() is missing on this way", "deferrals.done()")


# ---- both sides together ---------------------------------------------------------------------------------------------------------------------------

def _server_ids(ctx, code, report) -> None:
    client, server = code.side(ctx.res, "client"), code.side(ctx.res, "server")
    sent = code.names(ctx.res, "server", "send").exact
    for name, places in code.names(ctx.res, "client", "net").exact.items():
        for s, c in [p for p in places if p and not isinstance(p[1], int) and len(p[1].args) > 1]:
            for fn, there in client.resolve(c.args[1], s)[:1]:
                for i, d in enumerate(fn.params):
                    if d.writes or not (ids := [x for x in sent.get(name, []) if x and not isinstance(x[1], int) and _is_source(server, x[0], x[1], i + 2)]):
                        continue
                    for call in there.calls:
                        if call.k == "Call" and call.fn.k == "Name" and call.fn.name in TAKES_PLAYER and call.args and bare(call.args[0]).k == "Name" and bare(call.args[0]).decl is d:
                            report("PLAYER-NUMBER", there, call.line, f"`{d.name}` is a server id ({ids[0][0].rel}:{ids[0][1].line}), and {call.fn.name} on a client takes the client's own number",
                                   f"{call.fn.name}(GetPlayerFromServerId({d.name}))", edit=[swap(there, call.args[0], f"GetPlayerFromServerId({d.name})")], safe=True)
                            break


def _is_source(side, s, call, at: int) -> bool:
    if lp.callee(call) != "TriggerClientEvent" or at >= len(call.args):
        return False
    v = value_of(call.args[at])
    if v.k != "Name":
        return False
    if v.decl is None:
        return v.name == "source"
    fn, i = s.params.get(id(v.decl), (None, 0))
    return v.decl.kind == "param" and i == 0 and v.name in ("source", "src") and fn is not None


def _identifiers(ctx, code, report) -> None:
    """`list[#list + 1] = { license = GetPlayerIdentifierByType(id, 'license') }`, and the list goes to a client."""
    side = code.side(ctx.res, "server")
    for s in side.scripts:
        for c in s.calls:
            name = lp.callee(c) or ""
            if not SECRETS.match(name) or c.owner.k != "Func" or not c.args or _allowed(side, s, c.owner):
                continue
            holder = c
            while holder.up is not None and holder.up.k in ("Table", "Paren", "Bin"):
                holder = holder.up
            if holder is c or holder.k != "Table" or holder.up is None or holder.up.k not in ("Assign", "Local", "Call"):
                continue
            up, sent = holder.up, None
            if up.k == "Call":
                sent = up if lp.callee(up) in ("TriggerClientEvent", "TriggerLatentClientEvent") else None
                listed = up.args[0] if lp.callee(up) == "table.insert" and up.args else None
            else:
                listed = up.targets[0] if up.k == "Assign" else None
                while listed is not None and listed.k == "Index":
                    listed = listed.obj
            decl = up.decls[0] if up.k == "Local" else listed.decl if listed is not None and listed.k == "Name" else None
            if sent is None and decl is not None:
                sent = next((x for x in s.calls if x.owner is c.owner and lp.callee(x) in ("TriggerClientEvent", "TriggerLatentClientEvent")
                             and any(bare(a).k == "Name" and bare(a).decl is decl for a in x.args[2:])), None)
            if sent is None or len(sent.args) > 1 and shown(s, value_of(sent.args[1])) == shown(s, value_of(c.args[0])):
                continue  # their own
            what = "the address" if name in ("GetPlayerEndpoint", "GetPlayerEP") else "the licence"
            report("IDENTIFIERS-SENT", s, c.line, f"{what} of a player goes to a client with {shown(s, sent.args[0])}", "send the id and the name of the character, and keep the rest on the server")


def _allowed(side, s, fn) -> bool:
    return any(c.owner is fn and RIGHT.search(names_called(c)) for c in s.calls)


def _commands(side) -> set:
    return {side.text(c.args[0], s) for s in side.scripts for c in s.calls if c.args and re.split(r"[.:]", names_called(c))[-1] in ("RegisterCommand", "addCommand")}


def _keys(ctx, code, report) -> None:
    client = code.side(ctx.res, "client")
    if not any("RegisterKeyMapping" in s.f.text for s in client.listed):
        return
    if not hasattr(ctx.run, "_commands"):  # one walk for all resources
        ctx.run._commands = {r.path: _commands(code.side(r, "client")) for r in ctx.run.resources}
    if any(text is None or "\0" in text for text in ctx.run._commands[ctx.res.path]) or code.opaque(ctx.res, "client"):
        return
    known = {k.lower() for k in set().union(*ctx.run._commands.values()) if k}  # the console compares names without looking at capitals
    for s in client.listed:
        for c in s.calls:
            if lp.callee(c) == "RegisterKeyMapping" and c.args and (text := client.text(c.args[0], s)) and "\0" not in text and text.lower() not in known and " " not in text:
                near = next((k for k in sorted(known) if text.lower().lstrip("+") in k or k in text.lower()), "")
                report("KEY-COMMAND", s, c.line, f"no command is called '{text}', so the key does nothing", f"'{near}'" if near else f"RegisterCommand('{text}', function() ... end, false)",
                       edit=[respelled(s, c.args[0], near)] if near and c.args[0].k == "Str" else None)
