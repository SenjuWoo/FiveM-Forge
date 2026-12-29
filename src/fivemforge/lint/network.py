"""Between client and server: events nobody hears, values a client chooses, secrets, state bags."""
from __future__ import annotations

import re
from difflib import get_close_matches

from .. import luaparse as lp
from ..flow import Code, key_of, names_called
from ..jsflow import in_js, pasted_sql
from ..repair import after, at_end, close, indent, said, step, swap, under, respelled
from ..stakes import at_stake
from ..taint import classify, leaf_name
from ..util import read_text
from . import LEVELS, RULES, Ctx, checker, choices, rule, server_checker
from .scripts import branch, minified, once, scripts_of, traced, wait_time

rule("EVENT-UNREGISTERED", "error", "An event is sent over the network but its handler is not open to the network",
     "The receiver drops it with `event x was not safe for net`. AddEventHandler alone only hears events from its own side.")
rule("EVENT-UNHANDLED", "warning", "An event nobody listens to", "The name matches no handler in the checked resources: a typo, a wrong side or a leftover.")
rule("EVENT-SIDE", "error", "TriggerEvent is used for a handler on the other side", "TriggerEvent stays on its own side. Use TriggerServerEvent or TriggerClientEvent.")
rule("EVENT-ARGS", "info", "An event is sent with more values than its handlers take",
     "The surplus is dropped in silence: a leftover, or the handler reads the values in another order than the sender means.")
rule("EVENT-INTERNAL", "warning", "An event only the server uses is open to clients", "Every client can send a registered net event. AddEventHandler without RegisterNetEvent keeps it internal.")
rule("CLIENT-AMOUNT", "error", "A client decides how much money or how many items it gets",
     "Net event and callback arguments are whatever the sender likes. Take the price and the amount from the server's own tables, or check both limits. "
     "What gives needs an upper and a lower limit (`math.type(n) == 'integer' and n >= 1 and n <= most`), what takes needs the lower one: a negative "
     "amount gives. A check in a function that is called on the way counts. `fivemforge surface <resource> --name <event>` shows the way and what is "
     "proven on it; a line you have judged yourself takes `-- forge: ignore CLIENT-AMOUNT`.")
rule("CLIENT-ITEM", "error", "A client decides which item or account it gets", "Look the name up in a table of what this place really offers.")
rule("CLIENT-TARGET", "error", "A client decides whom an action hits", "Player ids are easy to guess. Check distance, job or permission before touching another player.")
rule("CLIENT-MODEL", "error", "A client spawns whatever it names, wherever it likes", "Look the model up in a list and take the position from the server.")
rule("CLIENT-PLACE", "error", "A client says where a shop or a stash is", "The inventory measures the distance to that place: with the player's own position in it, the shop opens everywhere.")
rule("CLIENT-SQL", "error", "A client's text becomes part of an SQL statement", "That is SQL injection: the sender can read and change the whole database. Use ? placeholders.")
rule("CLIENT-EXEC", "error", "A client's value reaches a server command, code, a file path or a URL", "The sender gets the rights of the server. Choose from a fixed list instead.")
rule("CLIENT-TABLE", "error", "Registered functions get the client's own table",
     "Only one field of it was checked. Its slot, metadata and count are whatever the sender likes, and every function behind it believes them.")
rule("GUARD-INVERTED", "error", "A dangerous call runs for exactly those who fail the check",
     "The branch of the refused must only return: everyone without the right gets there.")
rule("CLIENT-EVENT", "error", "A client chooses which event the server sends", "The sender can fire any event on any player, with any arguments, and the receivers trust the server.")
rule("CLIENT-LOOP", "error", "A client decides how often a server loop runs", "A huge number stops the whole server.")
rule("REWARD-OPEN", "error", "Every player can trigger a payout as often as they like",
     "Nothing on the way checks position, time, payment or state. Cheat menus send such events in a loop.")
rule("REWARD-UNLIMITED", "warning", "A payout has no limit on how often", "The place is checked but nothing stops the same request from being sent again and again.")
rule("PAY-UNCHECKED", "error", "Goods are handed out even when taking the payment failed", "Test the result of the removal, or the balance, before giving anything.")
rule("RACE", "error", "The balance is checked, the script waits, then the money is taken", "Several requests pass the check before the first one pays. Take first and give back on failure, or lock per player.")
rule("SQL-CONCAT", "warning", "SQL built from pieces", "Values belong in ? placeholders: they cannot break the statement, and the statement is prepared once.")
rule("SECRET", "error", "A secret is readable by every player", "Client scripts, shared scripts and files are downloaded to each player's disk. Keep webhooks and keys in server scripts or set convars.")
rule("SECRET-CONVAR", "error", "A secret in a replicated or public convar", "setr sends the value to every client and sets shows it in the server list. Use set.")
rule("BROADCAST", "warning", "A broadcast to every player on a timer or with a whole table", "It is packed once and sent to all: size times players. Send changes only, or to the players nearby.")
rule("STATE-LOCAL", "error", "The server reads a state the client only sets for itself",
     "Assigning to .state on a client is not replicated. state:set(key, value, true) is, unless sv_stateBagStrictMode is on.")
rule("STATE-NESTED", "error", "Writing into a table inside a state bag", "Reading a state gives a copy. Read, change, then assign the whole table back.")
rule("STATE-HANDLER-READ", "warning", "A state bag handler reads the key it is called for", "The handler runs before the value is stored: the read gives the old one. Use the value argument.")
rule("STATE-FILTER", "error", "A state bag filter with a wildcard", "Filters are exact text or empty. With a pattern the handler never fires.")
rule("STATE-TRUST", "warning", "The server decides by a state clients can write", "Without `setr sv_stateBagStrictMode true` a client can write to its own player bag and to entities it owns.")
rule("PLAYER-TABLE", "warning", "Data per player that is never removed", "It grows with every player who joins, and on Enhanced the next player with the same id inherits it.")

BUILTIN = re.compile(r"^(__cfx|onResource|onServerResource|onClientResource|onClientMap|onClientGame|onMap|onGame|player(Connecting|Joining|Dropped|EnteredScope|LeftScope)|entity|game"
                     r"|weaponDamage|explosion|fire|clearPed|give|remove|startProjectile|vehicleComponent|ptFx|populationPed|mumble|net|chat:|chatMessage|_chat|rconCommand|txAdmin"
                     r"|baseevents:|hostingSession|hostedSession|respawnPlayerPed|requestPlayerState|CEvent|rlUpdate|sessionInitialized|__)")
PAPER = re.compile(r"card|licen[cs]e|passport|document|paper|receipt|\bid$|_id$", re.I)
LIMITS = {"cooldown", "lock", "state", "funds", "paid", "check", "perm"}


# ---- events -----------------------------------------------------------------------------------------------------------------------------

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

        def report(id, where, message, fix="", level=None, **more):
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


def _renamed(place, name: str | None) -> list | None:
    s, c = place
    return [respelled(s, c.args[0], name)] if name and not isinstance(c, int) and c.args and c.args[0].k == "Str" else None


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


# ---- what a client can reach ----------------------------------------------------------------------------------------------------------------

GOOD = {"known", "checked", "owner"}
HEAD = {"event": "event", "callback": "callback", "command": "command", "http": "HTTP request", "item": "item", "action": "action"}
HARM = {"entity", "kick", "teleport", "job", "exec", "file", "vehicle", "money+", "money-", "item+", "item-"}
STAFF = re.compile(r"admin|staff|mod(?![a-z])|moderator|owner|god|\bace|aceallowed|perm|group|rank|right|whitelist|console", re.I)
LENT = re.compile(r"(?i:temp(?:orary)?)(?![a-z])|(?i:lent|loan|borrow|leftover|previous)")  # taken back, not taken as payment
RESTARTS = re.compile(r"[\"'](?:ensure|start|stop|restart|refresh|quit)\b")


@checker
def trust(ctx):
    code = Code.of(ctx.run)
    side = code.side(ctx.res, "server")
    ways = [(e, traced(ctx, side, e)) for e in code.entries(ctx.res) if e.side == "server"]
    for p in gather([(e, p) for e, t in [*ways, *((h, h) for h in code.js_handlers(ctx.res))] for p in judge(code, e, t)]):
        ctx.report(p["rule"], p["file"], p["line"], p["message"], p["fix"], p["level"], edit=p.get("edit"), choose=p.get("choose"))


def gather(pairs) -> list[dict]:
    """One finding per rule and line out of [(entry, finding)], the gravest one, with the other ways that lead there."""
    found: dict[tuple, dict] = {}
    for e, p in pairs:
        first = found.setdefault((p["rule"], p.get("resource"), p["file"], p["line"]), {**p, "ways": []})
        if LEVELS.index(p["level"]) < LEVELS.index(first["level"]):
            first.update(p)
        if named(e) not in first["ways"]:
            first["ways"].append(named(e))
    for p in found.values():
        more = [w for w in p.pop("ways") if w not in p["message"]]
        p["message"] += f" (also through {', '.join(more[:3])}{f' and {len(more) - 3} more' if len(more) > 3 else ''})" if more else ""
    return list(found.values())


def named(e) -> str:
    return f"{HEAD.get(e.kind, e.kind)} '{e.name}'"


def staff(s) -> bool:
    """Only those get here whom the server trusts anyway. `allowed(src)` alone may ask for an item in the pocket."""
    return "perm" in s.flags and STAFF.search(getattr(s.flags["perm"], "said", "") or "admin") is not None


def judge(code, e, t) -> list[dict]:
    """What is wrong with one way in, as {rule, level, file, line, message, fix}: one per rule and client value, the gravest, else the first.
    `check` puts these together per line, `surface` shows them per way."""
    if not e.open or e.kind not in HEAD:
        return []
    found: dict[tuple, dict] = {}

    def report(id, s, message, fix="", level=None, **more):
        value = re.match(r"`[^`]+`", message)
        about = (id, value[0] if value else "")
        level = level or RULES[id].level
        if about not in found or LEVELS.index(level) < LEVELS.index(found[about]["level"]):
            found[about] = {"rule": id, "level": level, "file": s.rel, "line": s.line, "message": message, "fix": fix if s.rel.endswith(".lua")
                            else in_js(fix), **{k: v for k, v in more.items() if v}}

    way, unpaid = named(e), []
    for i, s in enumerate(t.sinks):
        if s.what == "error" or strangers(report, s, way):
            continue
        values(report, e, s, way)
        if s.kind in ("money-", "item-"):
            sure = s.flags.keys() & {"funds", "check", "paid"} or staff(s) or "money" in s.facts.get("amount", (0, 0, ()))[2] \
                or e.kind == "item" and s.kind == "item-" and s.constant.get("item") == e.name  # being used, it is there
            if not s.used and not sure and not getattr(s, "weighed", False) and not any(LENT.search(x[3]) for x in s.path[:-1] if x[3]) \
                    and not lent(code, e, s):
                unpaid.append((i, s))
        elif s.kind in ("money+", "item+", "vehicle"):
            for _, paid in [x for x in unpaid if (s.done is None or x[0] in s.done) and _bought(x[1], s)][:1]:
                spot = f"line {s.line}" if s.rel == paid.rel else f"{s.rel}:{s.line}"
                took, gave = _written(paid), _written(s)
                report("PAY-UNCHECKED", paid, f"{took} may fail, {gave} in {spot} runs anyway ({way})", _pay_first(took, gave))
            reward(report, e, s, way, any(x.kind in ("money-", "item-") for x in t.sinks))
        if s.race:
            report("RACE", s, f"checked in line {s.race[0]}, then the script waits, then {s.what}: two quick requests both pass ({way})",
                   "take the money first, or lock the player until it is done")
    for rel, line, leaf in t.tainted_loops:
        name = leaf_name(leaf)
        found.setdefault(("CLIENT-LOOP", name), {"rule": "CLIENT-LOOP", "level": RULES["CLIENT-LOOP"].level, "file": rel, "line": line,
                                                 "message": f"`{name}` comes from the client ({way}) and sets how often this loop runs",
                                                 "fix": f"if {spoken(name)} > 100 then return end, before the loop"})
    for d in getattr(t, "dispatches", ()):
        if d.whole and ("funds" in d.flags or any(x.kind == "item" for x in code.registry.cases(e) if x.picked == (d.rel, d.line))):
            p = handed_whole(code, e, d, way)
            if found.setdefault(("CLIENT-TABLE", d.whole), p)["level"] != "error":
                found[("CLIENT-TABLE", d.whole)] = p
    return list(found.values())


def lent(code, e, s) -> bool:
    """`racing[src]` is set where the bat was handed out and asked for where it is taken away: taken back, not taken as payment."""
    item = s.constant.get("item")
    if s.kind != "item-" or not isinstance(item, str) or "state" not in s.flags or not getattr(e, "fn", None):
        return False
    side = code.side(e.home.res, "server")

    def tables(x, stored: bool) -> set:
        nodes = [t for n in lp.walk(x.fn) if n.k == "Assign" for t in n.targets] if stored else lp.walk(x.fn)
        return {side.place(n.obj, x.script) for n in nodes if n.k == "Index" and n.key.k not in ("Str", "Num")} - {None}
    asked = tables(e, False)
    return any(asked & tables(x, True) for x in code.entries(e.home.res) if x.side == "server" and x.fn and x.script.res is e.home.res
               and any(g.kind == "item+" and g.constant.get("item") == item and "paid" not in g.flags for g in code.trace(x).sinks))


def handed_whole(code, e, d, way: str) -> dict:
    """`usable[item.name](source, item)`: only the name was looked at, the functions behind it believe the rest."""
    table, field = leaf_name(min(d.whole)), leaf_name(min(d.names)).rpartition(".")[2]
    read: dict[str, str] = {}
    cases = [x for x in code.registry.cases(e) if x.picked == (d.rel, d.line)]
    for x in cases:
        for leaf in sorted(code.trace(x).read) if x.fn else ():
            if len(leaf) > 1 and leaf[1] not in (field, "#", "*"):
                read.setdefault(leaf[1], f"{'' if x.home.res is e.home.res else x.home.res.name + '/'}{x.rel}:{x.line}")
    message = f"`{table}` is the client's own table ({way}): only its {field} is looked up, then the registered functions get all of it"
    if read:
        message += " and believe " + ", ".join(f"{table}.{k} ({where})" for k, where in list(read.items())[:3])
        message += f" and {len(read) - 3} more fields" if len(read) > 3 else ""
    return {"rule": "CLIENT-TABLE", "level": "error" if read else "warning", "file": d.rel, "line": d.line, "message": message,
            "fix": "take only the slot from the client, read the item in that slot from the inventory and hand that on"}


def _bought(paid, got) -> bool:
    """What was given belongs to what was taken: goods, or the same amount for somebody else. A wage after a fine does not."""
    if got.kind == "vehicle":
        return "Vehicle" in got.what
    if got.kind == "money+" and paid.kind == "money-" and got.node is not None:
        a, b = (x.facts.get("amount", (frozenset(),))[0] for x in (paid, got))
        return bool(a & b) or _amount(paid) == _amount(got) != ""
    return True


def _amount(s) -> str:
    at = (classify(s.node, names_called(s.node)) or ("", {}))[1].get("amount") if s.node.k in ("Call", "Method") else None
    return s.script.f.text[s.node.args[at].a:s.node.args[at].b] if at is not None and at < len(s.node.args) else ""


def spoken(name: str) -> str:
    """A client value as the script has it at hand: `count` for `data.items[].count`, which is no Lua."""
    return name.rpartition("[].")[2] if "[]." in name else "value" if "[]" in name else name


def _whole(name: str, way: str, most: str = "") -> str:
    """The line that lets only a whole number from 1 on through."""
    name, first = spoken(name), ""
    if way.startswith("command"):  # typed after a command: always text
        name, first = "n", f"local n = tonumber({name}) "
    return f"{first}if math.type({name}) ~= 'integer' or {name} < 1{most and f' or {name} > {most}'} then return end"


def _written(s) -> str:
    """The call that stands in the line of a finding; `s.what` may lie deeper, in a function of another resource."""
    return next((call for _, rel, line, call in s.path if (rel, line) == (s.rel, s.line) and call and call not in ("pcall", "xpcall")), s.what)


def _pay_first(what: str, got: str) -> str:
    if re.search(r"\bremove(Account)?Money$", what):  # ESX before 1.15 returns nothing, and with ox_inventory a bank balance may go below zero
        return f"if xPlayer.getAccount('money').money < price or {what}(...) == false then return end"
    return f"if {what}(...) then {got}(...) end"


def _loose(s, role, *needs) -> tuple[str, frozenset] | None:
    """(name, facts) of a client value in this role that lacks every one of `needs`."""
    leaves, facts, _ = s.facts.get(role, ((), frozenset(), frozenset()))
    if not leaves or facts & GOOD or needs and facts & set(needs):
        return None
    return leaf_name(sorted(leaves, key=lambda x: (len(x), x))[0]), facts


def strangers(report, s, way) -> bool:
    """`if not IsWorker(src) then return DeleteEntity(obj) end`: whoever fails the check gets exactly there."""
    if s.kind not in HARM or not getattr(s, "failed", None):
        return False
    hit = next((x for role in s.facts if (x := _loose(s, role))), None)
    if hit is None:
        return False
    _, asked, line = s.failed
    check = f"`{asked}`" if asked else "the check"
    report("GUARD-INVERTED", s, f"`{hit[0]}` from the client ({way}) reaches {s.what} for everyone who fails {check} in line {int(line)}",
           "only return there" + (f", or check the model, the distance and the owner of {hit[0]} first" if s.kind == "entity" else ""))
    return True


def values(report, e, s, way):
    free = "perm" not in s.flags
    amount = _loose(s, "amount")
    if amount and "clientdist" in s.facts["amount"][2]:
        amount = None  # CLIENT-SPOT: the place is wrong, not the number
    if amount and s.kind in ("money+", "item+") and "max" not in amount[1] and free:
        names = [leaf_name(x) for x in sorted(s.facts["amount"][0], key=lambda x: (len(x), x))][:3]
        report("CLIENT-AMOUNT", s, f"{', '.join(f'`{x}`' for x in names)} from the client ({way}) without an upper limit before {s.what}",
               "use the server's own price or amount" if s.kind == "money+" else _whole(amount[0], way, "10"),
               choose=choices.at_most(e, s, amount[0]))
    elif amount and "min" not in amount[1] and s.kind in ("money+", "money-", "item+", "item-") and free:
        own = "." not in s.what or s.what.startswith("UPDATE")
        report("CLIENT-AMOUNT", s, f"`{amount[0]}` ({way}) may be negative when it reaches {s.what}", _whole(amount[0], way),
               "error" if own else "warning", edit=choices.limit(e, s, amount[0], None))
    item = _loose(s, "item") or _loose(s, "job")
    if item and s.kind in ("item+", "job") and free:
        report("CLIENT-ITEM", s, f"`{item[0]}` comes from the client ({way}) and goes into {s.what} unchecked",
               f"a list of what may be had, at the top: local ALLOWED = {{ water = true }}   and here: if not ALLOWED[{spoken(item[0])}] then return end")
    target = _loose(s, "target")
    if target and s.kind in ("money-", "item-", "job", "kick", "teleport") and not s.flags.keys() & {"perm", "job", "distance", "state", "check"}:
        report("CLIENT-TARGET", s, f"`{target[0]}` comes from the client ({way}) and picks who gets {s.what}",
               "for the player who sent it: local src = source; for somebody else check the distance, the job or IsPlayerAceAllowed first")
    entity = _loose(s, "entity")
    if entity and s.kind == "entity" and not s.flags.keys() - {"funds"}:
        report("CLIENT-TARGET", s, f"`{entity[0]}` comes from the client ({way}) and picks what {s.what} removes: any vehicle or prop on the server",
               "check the model, the distance and who made it: NetworkGetFirstEntityOwner(entity) == src")
    model = _loose(s, "model")
    if model and s.kind == "vehicle" and not s.flags.keys() & {"perm", "job", "paid", "funds", "check"}:
        report("CLIENT-MODEL", s, f"any client can spawn any model through {way}: `{model[0]}` reaches {s.what}", f"a list of what may be spawned, at the top: local MODELS = {{ sultan = true }}   and here: if not MODELS[{spoken(model[0])}] then return end")
    place = _loose(s, "coords")
    if place and s.kind == "place" and free:
        report("CLIENT-PLACE", s, f"`{place[0]}` from the client ({way}) is the place {s.what} opens at", "let the client send the name of the place and look its coordinates up in your own table")
    query = _loose(s, "query", "number", "int", "plain")
    if query and s.kind == "sql":
        report("CLIENT-SQL", s, f"`{query[0]}` from the client ({way}) is part of the SQL text", "... WHERE name = ?', { value })")
    for role, what, *enough in (("command", "command or code", "plain", "number"), ("path", "file path", "plain", "flat", "number"), ("url", "URL")):
        hit = _loose(s, role, *enough)
        if hit and s.kind in ("exec", "file", "http") and free:
            report("CLIENT-EXEC", s, f"`{hit[0]}` from the client ({way}) becomes the {what} of {s.what}", "choose from a fixed list by a short key")
    which = _loose(s, "command")
    if which and which[1] & {"plain", "number"} and not s.flags.keys() & {"perm", "job"} and _restarts(s):
        report("CLIENT-EXEC", s, f"`{which[0]}` from the client ({way}) picks what {s.what} stops or starts, and nobody asks who sends it",
               "check IsPlayerAceAllowed(src, ...) first")
    event = _loose(s, "event")
    if event and (s.kind == "broadcast" or s.kind == "send" and s.facts["target"][0]):  # back to the sender alone it is harmless
        who = "every player" if s.kind == "broadcast" else "a player"
        fixed = _fixed_part(s)
        report("CLIENT-EVENT", s, f"`{event[0]}` from the client ({way}) names the event sent to {who}"
               + (f": any that begins with '{fixed}', with any values" if fixed else ""),
               "send a fixed event name, or look it up in a table of allowed ones", "warning" if fixed else None)


def _fixed_part(s) -> str:
    """'zone:' of `'zone:' .. name`: the client reaches only the events that begin like that."""
    at = (classify(s.node, names_called(s.node)) or ("", {}))[1].get("event") if s.node is not None and s.node.k in ("Call", "Method") else None
    n = s.node.args[at] if at is not None and at < len(s.node.args) else None
    while n is not None and n.k in ("Bin", "Paren"):
        n = n.e if n.k == "Paren" else n.l if n.op == ".." else None
    if n is not None and n.k == "Name" and n.decl and n.decl.kind == "local" and not n.decl.writes:
        n = n.decl.value
    return n.value if n is not None and n.k == "Str" else ""


def _restarts(s) -> bool:
    """It stops or starts a resource: a harmless name does not make that everyone's business."""
    n = getattr(s, "node", None)
    return s.what in ("StartResource", "StopResource") or n is not None and bool(RESTARTS.search(s.script.f.text[n.a:n.b]))


def reward(report, e, s, way, trade):
    if s.kind == "vehicle" or s.flags.keys() & LIMITS or trade:
        return
    if way.startswith("item "):
        report("REWARD-UNLIMITED", s, f"whoever holds {way} gets {s.what} each time it is used: nothing is taken for it",
               "take the item first: if not RemoveItem(...) then return end")
    elif not s.flags:
        verb = "use" if way.startswith("command ") else "send"
        if s.kind == "item+" and PAPER.search(str(s.constant.get("item") or "")):
            return  # a free card or document is a wish, not a hole
        report("REWARD-OPEN", s, f"any player can {verb} {way} at any time, from anywhere, and gets {s.what}",
               "check distance and a cooldown on the server, and what the player did to earn it", choose=choices.how_often(e, s))
    else:
        checks = " and ".join(sorted(s.flags)).replace("clientdistance", "the distance to a place the client names")
        report("REWARD-UNLIMITED", s, f"{way} checks {checks} but not how often before {s.what}", "at the top of the file: local last = {}   and here, before anything else: if os.time() - (last[source] or 0) < 10 then return end last[source] = os.time()", choose=choices.how_often(e, s))


# ---- SQL, secrets, broadcasts ---------------------------------------------------------------------------------------------------------------------

VALUE_SPOT = re.compile(r"(?:=|<|>|\blike|\bvalues\s*\([^)]*|\bin\s*\([^)]*)\s*[\"']?%?\Z", re.I)
FRAGMENT = re.compile(r"placeholder|column|field|where|clause|query|sql|table|limit|order|quer(y|ies)|marks", re.I)


def pasted(side, s, n, before="") -> list[tuple[str, lp.Node]]:
    """[(SQL text so far, node)] for every part of a statement that is no constant."""
    if n.k == "Bin" and n.op == "..":
        left = pasted(side, s, n.l, before)
        return left + pasted(side, s, n.r, before + (side.text(n.l, s) or ""))
    if n.k == "Paren":
        return pasted(side, s, n.e, before)
    if n.k == "Name" and n.decl and n.decl.kind == "local" and not n.decl.writes and n.decl.value is not None and n.decl.value.k in ("Bin", "Method"):
        return pasted(side, s, n.decl.value, before)
    if n.k == "Method" and n.name == "format":
        text = side.text(n.obj, s) or ""
        spots = [m.start() for m in re.finditer(r"%[-+ #0]*\d*(?:\.\d+)?[a-zA-Z]", text)]
        return [(before + text[:at], a) for at, a in zip(spots, n.args) if text[at:at + 2] not in ("%d", "%i", "%f")]
    return [(before, n)] if "\0" in (side.text(n, s) or "") else []


def outside(side, s, n, depth: int = 0) -> str:
    """The part of a piece of SQL that can come from outside, in the author's words; empty when it is made of literals and placeholders."""
    while n.k == "Paren":
        n = n.e
    text = side.text(n, s)
    if n.k in ("Str", "Num") or text and "\0" not in text or n.k == "Un" and n.op == "#" or depth > 4:
        return ""
    if n.k == "Bin" and n.op in ("..", "or", "and"):
        return outside(side, s, n.l, depth + 1) or outside(side, s, n.r, depth + 1)
    if n.k == "Method" and n.name in ("rep", "sub", "gsub", "format"):  # ('?, '):rep(#ids):sub(1, -3)
        return outside(side, s, n.obj, depth + 1) or next((hit for a in n.args if n.name == "format" and (hit := outside(side, s, a, depth + 1))), "")
    name = names_called(n) if n.k in ("Call", "Method") else lp.dotted(n) or ""
    if name in ("string.rep", "string.sub", "string.format") and n.args:
        return next((hit for a in (n.args if name == "string.format" else n.args[:1]) if (hit := outside(side, s, a, depth + 1))), "")
    if name == "table.concat" and n.args:
        listed = _entries(side, s, n.args[0])
        if not listed:  # filled somewhere else
            name = lp.dotted(n.args[0]) or "the list"
            return "" if FRAGMENT.search(name) else name
        return next((hit for x in listed if (hit := outside(side, s, x, depth + 1))), "")
    if n.k == "Name" and n.decl and n.decl.kind == "local" and not n.decl.writes and n.decl.value is not None and n.decl.value.k in ("Bin", "Method",
            "Call"):
        return outside(side, s, n.decl.value, depth + 1)
    if name in ("tonumber", "math.floor", "os.time", "GetConvarInt", "MySQL.escape") or FRAGMENT.search(name):
        return ""
    if n.k == "Index" and n.key.k == "Str" and n.key.value == "id" and n.obj.k == "Name" and n.obj.decl:  # row.id, also after row = rows[i]
        row = n.obj.decl.value if n.obj.decl.kind == "local" else None
        if n.obj.decl.kind == "loop" or row is not None and row.k == "Index" and row.key.k == "Name" and row.key.decl and row.key.decl.kind == "loop":
            return ""
    if n.k == "Name" and n.decl and n.decl.kind == "loop" and _own_key(side, n):
        return ""
    return name or "a value"


def _own_key(side, n: lp.Node) -> bool:
    """`id` of `for id, door in pairs(doors)`, where doors is a table of the server: an id it gave out itself."""
    loop = n
    while loop is not None and not (loop.k == "GenFor" and n.decl in loop.decls):
        loop = loop.up
    if loop is None or n.decl is not loop.decls[0] or len(loop.values) != 1:
        return False
    listed = loop.values[0]
    return listed.k == "Call" and names_called(listed) == "pairs" and bool(listed.args) and key_of(listed.args[0]) in side.state


def _entries(side, s, table) -> list[lp.Node]:
    """What a script puts into a list."""
    key = key_of(table)
    if table.k == "Table":
        return [x for _, x in table.items]
    if not key:
        return []
    out = [x for v in s.values.get(key, ()) if v.k == "Table" for _, x in v.items]
    for n in s.nodes:
        if n.k == "Assign":
            out += [v for t, v in zip(n.targets, n.values) if t.k == "Index" and key_of(t.obj) == key]
        elif n.k == "Call" and lp.callee(n) == "table.insert" and len(n.args) > 1 and key_of(n.args[0]) == key:
            out.append(n.args[-1])
    return out


def _statements(side, s, n) -> list[lp.Node]:
    """The query expressions: the argument itself, or each entry's `query` in a transaction list."""
    if n.k == "Name" and n.decl and n.decl.kind == "local" and not n.decl.writes and n.decl.value is not None and n.decl.value.k == "Table":
        n = n.decl.value
    if n.k != "Table":
        return [n]
    out = []
    for key, x in n.items:
        if key is not None:
            continue
        if x.k == "Table":
            field = next((v for k, v in x.items if k is not None and k.k == "Str" and k.value == "query"), None)
            out.append(field if field is not None else x)
        elif x.k == "Name" and x.decl and x.decl.kind == "local" and not x.decl.writes and x.decl.value is not None and x.decl.value.k == "Table":
            out += _statements(side, s, x.decl.value)
        else:
            out.append(x)
    return out or [n]


@checker
def sql_text(ctx):
    report = once(ctx)
    from ..taint import is_sql
    for side, s in scripts_of(ctx):
        for c in s.calls:
            if side.name != "server" or not c.args or not is_sql(names_called(c)):
                continue
            for q in _statements(side, s, c.args[0]):
                for before, n in pasted(side, s, q):
                    if re.match(r"\s*(select|insert|update|delete|replace)\b", before, re.I) and VALUE_SPOT.search(before) and (part := outside(side, s,
                            n)):
                        report("SQL-CONCAT", s, c.line, f"`{part}` is pasted into the SQL text", "'... WHERE id = ?', { id }")
    for rel, sides, text in Code.of(ctx.run).foreign(ctx.res):
        if "server" in sides and not minified(text):
            for at, before, value in pasted_sql(text):
                if VALUE_SPOT.search(before) and not FRAGMENT.search(value) and re.fullmatch(r"[\w$.\[\]]+", value):
                    ctx.report("SQL-CONCAT", rel, text.count("\n", 0, at) + 1, f"`{value}` is pasted into the SQL text", "'... WHERE id = ?', [id]")


@checker
def secrets(ctx):  # keys in files: exposed.py
    for s in Code.of(ctx.run).side(ctx.res, "server").scripts:
        for c in s.calls:
            if lp.callee(c) == "SetConvarReplicated" and c.args and c.args[0].k == "Str" and re.search(r"token|secret|webhook|passw|api_?key", c.args[0].value, re.I):
                ctx.report("SECRET-CONVAR", s.rel, c.line, f"'{c.args[0].value}' is replicated to every client", "SetConvar, or keep it in a local")


@server_checker
def config_secrets(rep):
    root = rep.root
    for base in [root, *(root.parents if root else ())][:4] if root else []:
        cfgs = [p for p in base.glob("*.cfg") if p.is_file()]
        for p in cfgs:
            for i, line in enumerate(read_text(p).splitlines(), 1):
                m = re.match(r"\s*(setr|sets)\s+[\"']?(\S*(?:token|secret|webhook|passw|api_?key|connection_string)\S*?)[\"']?\s+[\"']?(\S+)", line, re.I)
                if m and len(m[3].strip("\"'")) > 5 and rep.resources:
                    Ctx(rep, rep.resources[0]).report("SECRET-CONVAR", f"{p.name}", i, f"`{m[1]} {m[2]}` sends the value to {'every client' if m[1].lower() == 'setr' else 'the public server list'}", f"set {m[2]} ...")
        if cfgs:
            return


@checker
def broadcasts(ctx):
    side = Code.of(ctx.run).side(ctx.res, "server")
    for s in side.listed:
        for c in s.calls:
            if lp.callee(c) not in ("TriggerClientEvent", "TriggerLatentClientEvent") or len(c.args) < 2:
                continue
            to = c.args[1]
            if not (to.k == "Un" and to.op == "-" and to.e.k == "Num" and to.e.value == 1):
                continue
            loop = c.up
            while loop is not None and loop.k not in ("While", "Repeat", "Func"):
                loop = loop.up
            if loop is not None and loop.k != "Func" and not branch(c, loop):
                waits = [wait_time(w) for w in s.calls if w.owner is c.owner and lp.callee(w) in ("Wait", "Citizen.Wait") and loop.line <= w.line <= loop.end]
                if waits and None not in waits and max(waits) < 1000:
                    ctx.report("BROADCAST", s.rel, c.line, f"sent to every player every {max(waits):g} ms", "send on change, or use a state bag")
                    continue
            whole = [a for a in c.args[2:] if key_of(a) in side.state and not _temporary(s, a)]
            if whole and loop is not None and loop.k != "Func":
                ctx.report("BROADCAST", s.rel, c.line, f"the whole table `{lp.dotted(whole[0])}` goes to every player on a timer", "send the entry that changed")


def _temporary(s, a) -> bool:
    """A local of a function: a batch, not the table the resource keeps."""
    return a.k == "Name" and a.decl is not None and any(n.k == "Local" and n.owner.k == "Func" and a.decl in n.decls for n in s.nodes)


# ---- state bags --------------------------------------------------------------------------------------------------------------------------------------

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
