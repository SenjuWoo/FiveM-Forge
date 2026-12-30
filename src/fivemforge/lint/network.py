"""Between client and server: events nobody hears, values a client chooses, secrets, state bags."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow import Code
from ..flow_scripts import names_called
from ..jsflow import in_js
from ..taint_calls import classify
from ..taint_values import leaf_name
from . import LEVELS, RULES, checker, choices, rule
from .timing import traced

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
rule("SECRET", "error", "A secret is readable by every player", "Client scripts, shared scripts and files are downloaded to each player's disk. Keep webhooks and keys in server scripts or set convars.")
PAPER = re.compile(r"card|licen[cs]e|passport|document|paper|receipt|\bid$|_id$", re.I)
LIMITS = {"cooldown", "lock", "state", "funds", "paid", "check", "perm"}


# ---- what a client can reach -----------------------------------------------------------------------------------------------------------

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
        report("CLIENT-SQL", s, f"`{query[0]}` from the client ({way}) is part of the SQL text",
               "'INSERT INTO table (a, b) VALUES (?, ?)', { a, b })" if "insert" in s.what.lower() else "a ? for every value: '... WHERE name = ?', { value })")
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
