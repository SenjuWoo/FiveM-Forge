"""Values from a client that pass the usual checks and still break something: NaN, huge and broken numbers, repeated lines, chosen keys and rows.

`judge` looks at one way in, `check` puts equal findings of all ways together, `surface` shows them per way. Where many ways lead to
one function that takes the money, the finding stands at that function, even in another resource.
"""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow import Code, Entry, function_of, key_of, names_called
from ..repair import first
from ..server import cfg, is_server
from ..taint import CLOCK, COUNT, LIMIT, LOOSE, Trace, V, classify, last_of, leaf_name, meaning
from . import RULES, Ctx, checker, rule, server_checker
from .economy import OWN
from .logic import _apart as apart
from .network import GOOD, HEAD, gather, named, spoken, staff
from .network import judge as trusted

rule("CLIENT-NAN", "error", "A number that is no number passes every check on the way to money or stock",
     "A client can send 0/0. Every <, >, <= and >= with it is false, so `if n <= 0 or n > max then return end` lets it through, and a balance "
     "of NaN passes every later check. math.type(n) == 'integer' or n == n stops it, and so does a check that lets through: n >= 1 and n <= max.")
rule("CLIENT-WRAP", "warning", "A client's count is multiplied without an upper limit",
     "Whole numbers have 64 bits and wrap around: a price of 4 times 2^62 is 0. Refuse a count above a sensible maximum before the multiplication.")
rule("CLIENT-PRICE", "error", "A client says what it pays",
     "Whatever the handler does with it, the sender picks the number, and 0 or 1 is a number. Look the price up on the server.")
rule("CLIENT-ROW", "warning", "A client picks a row of the database and nobody asks whose it is",
     "Ids are counted up, so all of them can be tried. That a row was found or changed does not say that it belongs to the sender.")
rule("CLIENT-RIGHT", "error", "A client changes who may do what",
     "A role, a rank or an entry in the list of admins is written with a value of the sender, and nothing before it asks for the sender's own "
     "right. That the role exists is no permission: ask your own check, or IsPlayerAceAllowed(source, ...), first.")
rule("CLIENT-FRACTION", "warning", "A client's number is used as slot, rank or index without being whole",
     "7.5 passes `n >= 1 and n <= 40`. It is a key of its own that no loop over whole numbers visits, and `list[7.5] or list[#list]` is the last.")
rule("CLIENT-CART", "warning", "The same line twice in a client's list passes a check that looks at one line at a time",
     "Two lines with the last piece each are fine on their own. Add the counts up per item before the comparison, or refuse repeats.")
rule("CLIENT-KEY", "warning", "What may happen only once is remembered under something the client chooses",
     "Another spelling, or a position one metre away, is a new key, so the cooldown or the empty box is new as well.")
rule("CLIENT-SPOT", "warning", "A payout believes the place the client names",
     "Everybody stands next to the point he names himself. The place has to come from a list of the server, or from the entity itself.")
rule("CLIENT-SAVED", "warning", "A client's whole table is stored as it came",
     "Every field in it comes back later as if the server had written it, paid parts included, and its size has no limit. Copy the fields you know.")
rule("CLIENT-PLATE", "warning", "Storage is named after the plate or a state of a vehicle",
     "Whoever drives it can change the plate, and its states as well unless sv_stateBagStrictMode is on. Then it opens another vehicle's storage.")
rule("WAIT-TWICE", "warning", "It is checked, then the script waits, then it is marked",
     "While the first request waits, the second passes the same check. Set the mark before the first wait, or let one UPDATE both check and mark.")
rule("STASH-OWNER", "warning", "A personal stash that opens for everybody",
     "A name that contains the player's key is no lock: the inventory asks for the owner only when it was told one.")

GAIN = ("money+", "item+")
NUMBER = {"cast", "floored"}   # tags of a value that went through tonumber or math.floor
BOOKED = ("money+", "money-", "item+", "item-", "stock")
KEY = re.compile(r"(?:^|_)(?:id|uuid|identifier|owner|citizenid|plate|phone|number|serial)$", re.I)      # columns that say whose row it is
RANK = re.compile(r"^(?:\w*_)?(?:rank|grade|level|tier)$", re.I)
PLACE = re.compile(r"(?:slot|rank|grade|level|tier|index|idx|stage|page|row|column)$", re.I)      # numbers that count something the server has
COUNTER = re.compile(r"\bset\s+`?(\w+)`?\s*=\s*(?:greatest\(\s*)?`?\1`?\s*[+-][^,]*(?:,\s*0\s*\))?\s*where\b", re.I)   # likes = likes + 1
PAYS = re.compile(r"(?:remove|take|charge|pay|withdraw|deduct|debit)\w*(?:money|cash|bank|balance|account|funds)|^(?:pay|charge)$", re.I)
ESX_RAISES = re.compile(r"[.:](?:(?:add|remove|set)(?:Account)?Money|removeInventoryItem)$")   # they call error() for NaN
GIVES = re.compile(r"(?:add|give|deposit|refund|pay)\w*(?:money|cash|item|balance|funds)|^(?:pay|refund)$", re.I)
STORAGE = re.compile(r"trunk|glove|boot|stash|storage|inventory|locker|cargo", re.I)
HELD = re.compile(r"(?:^|\.)(?:\w*locks?|busy\w*|active\w*|loading|saving|pending|spawning\w*|processing|opening)$", re.I)  # let go after the request
FREELY = re.compile(r"skin|appearance|outfit|cloth|setting|keybind|layout|position|theme|note|draft", re.I)  # a player may choose all of it
THINGS = re.compile(r"list|items|objects|props|furniture|decor|data|placed|coords|pos$", re.I)
SENDER = re.compile(r"^_?(?:src|source|player)$", re.I)
LOCKS = re.compile(r"lock(?!er)|exclusive|mutex|atomic|synchroni[sz]ed?|^once$|^queued?$", re.I)     # they let one in at a time
ACCESS = re.compile(r"owner|group|job|gang|can|access|allow|check|citizen|identifier|license|player|public|shared|filter|perm|lock|pin|code", re.I)


class Way:
    """One way in and what was found on it."""

    def __init__(self, code: Code, e: Entry, t: Trace):
        self.code, self.e, self.name = code, e, named(e)
        self.left = memory(code, e.home.res) if t.asks else {}
        self.first, self.t = t, t
        if t.asks & self.left.keys():
            self.t = Trace(e.runs or e.home, e, {spot: v for spot, (v, *_) in self.left.items()}).run()
        self.found: list[dict] = []
        said = [p for p in trusted(code, e, t) if p["rule"] == "CLIENT-AMOUNT"]
        self.limitless = {x for p in said for x in re.findall(r"`([^`]+)`", p["message"].split(" from the client")[0])}  # already told to check

    def add(self, id: str, place: tuple, message: str, fix: str, level: str | None = None, cause: str = "", edit: list | None = None) -> None:
        """cause: findings of a rule in one resource with the same cause become one, see `believed`."""
        res, file, line = place[:3]
        self.found.append({"rule": id, "level": level or RULES[id].level, "resource": res, "file": file, "line": line, "message": message, "fix": fix,
                           "cause": cause, "edit": edit if self.e.home.res.name == res else None})

    def by(self, leaves) -> str:
        """The way in, and the earlier one that left a value: event 'finish', kept by event 'start'."""
        before = [named(e) for e, _ in self.origin(leaves)]
        return self.name + (f", kept by {before[0]}" if before and before[0] != self.name else "")

    def origin(self, leaves) -> list:
        """[(way in, the client values there)] of what an earlier request left."""
        return [(e, theirs) for v, e, theirs in self.left.values() if v.leaves & leaves] if self.t is not self.first else []

    def uses(self, kind: str, role: str) -> list:
        return [u for u in self.t.uses if u.kind == kind and role in u.facts]

    def sinks(self, *kinds: str) -> list:
        return [s for s in self.t.sinks if s.kind in kinds]


def judge(code: Code, e: Entry, t) -> list[dict]:
    """What is wrong with the values of one way, as network.judge gives it, with the resource of the place."""
    if not isinstance(t, Trace) or e.side != "server" or not e.open or e.kind not in HEAD:
        return []
    known = t.__dict__.get("believed")
    if known is None:
        w = Way(code, e, t)
        for look in (rights, nan, wrap, price, rows, fractions, carts, spots, keys, saved, plates):
            look(w)
        known = t.believed = list({(p["rule"], p["resource"], p["file"], p["line"]): p for p in reversed(w.found)}.values())[::-1]
    return known


def memory(code: Code, res) -> dict:
    """(table, path) -> (value, way in, client values there): what clients leave under their own key in the tables of a resource, for the
    next request to find."""
    known = code.__dict__.setdefault("_memory", {})
    if res.path not in known:
        out, names = {}, {}
        for e in code.entries(res):
            if e.side == "server" and e.fn and e.open and e.kind in HEAD:
                for spot, v in code.trace(e).kept.items():
                    if spot not in out:
                        name = v.text if names.setdefault(v.text, spot[0]) == spot[0] else f"{v.text} ({e.rel})"  # two files, one name
                        out[spot] = V(frozenset([(name,)]), v.facts, v.tags, direct=v.direct), e, v.leaves
        known[res.path] = out
    return known[res.path]


def called(e: Entry, resource: str) -> int:
    """The line of a way in where it calls an export of this resource, else the line where it begins."""
    for n in lp.walk(e.fn):
        at = n.obj if n.k == "Method" else n.fn.obj if n.k == "Call" and n.fn.k == "Index" else None
        if at is not None and at.k == "Index" and at.key.k == "Str" and at.key.value == resource and at.obj.k == "Name" and at.obj.name == "exports":
            return n.line
    return e.line


@server_checker
def believed(rep):
    code = Code.of(rep)
    by_name = {r.name: r for r in rep.resources}
    pairs = [(e, p if p["resource"] in by_name else {**p, "resource": r.name, "file": e.rel, "line": called(e, p["resource"]), "cause": None,
                                                     "message": f"{p['message']}, in {p['resource']}/{p['file']}:{p['line']}"})
             for r in rep.resources for e in code.entries(r) if e.side == "server" and e.fn for p in judge(code, e, code.trace(e))]
    groups: dict[tuple, list] = {}
    for p in gather(pairs):
        groups.setdefault((p["rule"], p["resource"], p["cause"] or (p["file"], p["line"])), []).append(p)
    rep.same_cause = {}  # place -> the place where it was reported
    for lead, *rest in groups.values():
        spots = [f"line {p['line']}" if p["file"] == lead["file"] else f"{p['file']}:{p['line']}" for p in rest]
        lead["message"] += f"; the same in {', '.join(spots[:3])}{f' and {len(spots) - 3} more' if len(spots) > 3 else ''}" if spots else ""
        rep.same_cause.update({(p["resource"], p["rule"], p["file"], p["line"]): (lead["resource"], lead["rule"], lead["file"], lead["line"])
                               for p in rest})
        Ctx(rep, by_name[lead["resource"]]).report(lead["rule"], lead["file"], lead["line"], lead["message"], lead["fix"], lead["level"],
                                                     edit=lead.get("edit"), safe=True)


def names_of(leaves) -> str:
    """The client values in a finding, the shortest name first."""
    return ", ".join(f"`{leaf_name(x)}`" for x in sorted(leaves, key=lambda x: (len(x), x))[:3])


def first_of(leaves) -> str:
    return leaf_name(min(leaves, key=lambda x: (len(x), x)))


def place(s) -> tuple:
    return s.path[-1][:3]


def line_of(n: lp.Node, s) -> tuple:
    return s.path[-1][0], s.path[-1][1], n.line


# ---- numbers ---------------------------------------------------------------------------------------------------------------------------------

def nan(w: Way) -> None:
    if w.e.kind in ("command", "http"):
        return  # text and JSON cannot carry NaN, and tonumber('nan') is nil
    checked = {r.name for r in w.code.report.resources}
    raised: set = set()
    for s in (s for s in [*w.t.sinks, *w.t.uses] if s.kind in BOOKED and not staff(s)):
        leaves, facts, tags = s.facts.get("amount", ((), GOOD, ()))
        if not leaves or facts & {*GOOD, "finite", "string"} or "clientdist" in tags or w.limitless & {leaf_name(x) for x in leaves}:
            continue
        if leaves & raised:
            continue
        if ESX_RAISES.search(s.what):
            raised |= leaves  # nothing after it runs
        for at, what, param in booked(w.code, s):
            if at and at[0] not in checked:
                at, what = place(s), f"{what} in {at[0]}/{at[1]}:{at[2]}"
            if at:
                name = param or exact_of(leaves)
                w.add("CLIENT-NAN", at,
                      f"NaN gets into {what}: {names_of(leaves)} ({w.by(leaves)}) is only held by comparisons that are false for it",
                      _no_nan(name, "return false"), cause=what, edit=_turned_away(w, leaves))
            else:
                w.add("CLIENT-NAN", place(s), f"{names_of(leaves)} ({w.by(leaves)}) may be NaN, which passes < and > checks, {what}",
                      _no_nan(exact_of(leaves), "return"), "warning" if param else "info", edit=_turned_away(w, leaves))


def exact_of(leaves) -> str:
    """`data.count` rather than the `data` it lies in."""
    return leaf_name(min((x for x in leaves if not any(y != x and y[:len(x)] == x for y in leaves)), key=lambda x: (len(x), x)))


def _turned_away(w: Way, leaves) -> list | None:
    """The refusal of NaN as the first line of the handler that gets the number."""
    name, fn, s = exact_of(leaves), w.e.fn, w.e.script
    m = re.fullmatch(r"(\w+)(?:\.(\w+))?", name)
    if not m or s is None or w.t is not w.first or m[1] not in {p.name for p in fn.params}:
        return None
    test = f"type({m[1]}) == 'table' and {name} ~= {name}" if m[2] else f"{name} ~= {name}"
    return first(s, fn.body, f"if {test} then return end")


def _no_nan(name: str, leave: str) -> str:
    name = spoken(name)
    return f"if {name} ~= {name} then {leave} end  -- only NaN is not equal to itself"


def booked(code: Code, s) -> list[tuple]:
    """[(place, what becomes NaN, name of the number there)] for a sink whose amount can be NaN. The place is None when the function that
    books it is out of view; then the name is empty too, unless that function is known to take NaN."""
    if s.node.k not in ("Call", "Method"):
        fn = s.node.owner
        shared = fn is not None and fn.k == "Func" and s.path[:-1] and s.path[-2][3] is not None and _called(fn)
        return [(line_of(fn, s) if shared else place(s), f"`{s.what}`", _booked_name(s))]
    if s.what.startswith("UPDATE "):
        return []  # MySQL refuses it
    side = code.side(s.script.res, "server")
    hits = side.reach(function_of(s.node), s.script) or methods(code, s.what)
    if hits:
        out = []
        owner = side.place(s.node.obj, s.script) if s.node.k == "Method" else None
        for fn, script, there in hits[:3]:
            at = classify(s.node, names_called(s.node))[1].get("amount", 0)
            if s.node.k == "Method" and not (owner and owner[1][0] == "exports") and not (fn.up.k == "Function" and fn.up.method):
                at += 1  # the object comes first
            out += _inside(code, fn, script, there, at)
        return out
    takes = takes_nan(code, s)
    if takes is False:
        return []
    return [(None, f"and {s.what} takes it" if takes else f"and what {s.what} does with it cannot be seen here", "known" if takes else "")]


def methods(code: Code, what: str) -> list[tuple]:
    """`function self.AddMoney(...)`: what a resource of this server puts under that name into the player object it builds."""
    if ".Functions." in what or "." not in what:
        return []  # a known framework
    if "_methods" not in code.__dict__:
        code._methods = {}
        for r in code.report.resources if code.report else ():
            for s in code.side(r, "server").listed if r.manifest_path else ():
                for n in s.nodes:
                    if n.k == "Function" and n.owner is not None and n.owner.k == "Func" and n.target.k == "Index" and n.target.obj.k == "Name" \
                            and n.fn.body and n.target.key.k == "Str":
                        code._methods.setdefault(n.target.key.value, []).append((n.fn, s, code.side(r, "server")))
    return code._methods.get(last_of(what), [])


def _called(fn: lp.Node) -> bool:
    """A function with a name of its own, not the handler written into the registration."""
    return fn.up.k in ("Function", "LocalFunction", "Local", "Assign", "Return", "Table") or fn.up.k == "Call" and names_called(fn.up) == "exports"


def _booked_name(s) -> str:
    """The variable that stands in `balances[src] = balances[src] - amount`."""
    n = s.node
    while n.up is not None and n.up.k not in ("Assign", "Compound"):
        n = n.up
    values = n.up.values if n.up is not None and n.up.k == "Assign" else [n.up.value] if n.up is not None else []
    return next((x.name for v in values for x in reversed(list(lp.walk(v))) if x.k == "Name" and x.decl and x.decl.kind == "param"), "")


def _inside(code: Code, fn: lp.Node, script, side, at: int) -> list[tuple]:
    """Where a function books its parameter `at` without having looked for NaN."""
    known = code.__dict__.setdefault("_books_nan", {})
    if (id(fn), at) not in known:
        known[id(fn), at] = []
        if at < len(fn.params):
            name = fn.params[at].name
            t = Trace(side, Entry("event", name, "server", script.rel, fn.line, fn=fn, script=script, home=side)).run()
            for s in [*t.sinks, *t.uses]:
                leaves, facts, _ = s.facts.get("amount", ((), (), ()))
                if s.kind in BOOKED and (name,) in leaves and not facts & {"finite"}:
                    known[id(fn), at] += [(line_of(s.node.owner, s) if x and s.node.owner.k == "Func" else x, what, param)
                                          for x, what, param in booked(code, s) if x]
    return list(dict.fromkeys(known[id(fn), at]))


def takes_nan(code: Code, s) -> bool | None:
    """What the function of a well-known framework does with NaN, read in the versions the forge pins; None for all others."""
    what, last = names_called(s.node), last_of(s.what)
    lib = re.match(r"exports\.([\w-]+)", what)
    if lib:
        if lib[1] == "ox_inventory":
            return last == "AddItem" or len(s.node.args) > 4
        return {"qb-inventory": True, "qbx_core": False, "es_extended": False}.get(lib[1])
    if ".Functions." in f".{what}":
        from ..surface import framework
        return {"qbcore": True, "qbox": last in ("AddItem", "RemoveItem")}.get(framework(code, s.script.res))
    if last in ("addInventoryItem", "removeInventoryItem"):
        return last == "addInventoryItem"
    return False if re.match(r"(?:add|remove|set)(?:Account)?Money$", last) else None  # ESX looks


def wrap(w: Way) -> None:
    paid = [s for s in w.sinks("money-", "item-") if "times" in s.facts.get("amount", ((), (), ()))[2]]
    for u in w.uses("times", "factor"):
        leaves, facts, tags = u.facts["factor"]
        if "times" not in tags or facts & GOOD or staff(u) or w.limitless & {leaf_name(x) for x in leaves}:
            continue
        hit = next((s for s in paid if s.facts["amount"][0] & leaves), None)
        if hit:
            name = first_of(leaves)
            w.add("CLIENT-WRAP", place(u), f"{names_of(leaves)} ({w.by(leaves)}) has no upper limit here: the product wraps around at 2^63, "
                  f"so {hit.what} can take 0 or less for a huge number",
                  f"if {spoken(name)} > 100 then return end, before the multiplication", cause=f"{w.name} {name}")


def price(w: Way) -> None:
    seen = set()
    for u in w.uses("free", "price"):
        leaves, facts, _ = u.facts["price"]
        fn = u.node.owner
        if facts & {"positive", *GOOD} or "price" not in u.raw or not any(PAYS.search(names_called(c)) for c in u.script.calls if c.owner is fn):
            continue
        at = u.path[0][:3]
        seen |= leaves
        w.add("CLIENT-PRICE", at, f"{names_of(leaves)} is a price from the client ({w.name}), and `{u.what}` in {_spot(u, at)} counts 0 as paid",
              "take the price from the server's own table and drop what the client says")
    for i, s in enumerate(w.t.sinks):
        leaves, facts, _ = s.facts.get("amount", ((), GOOD, ()))
        if s.kind != "money-" or not leaves or leaves & seen or "amount" not in s.raw or facts & GOOD or s.facts.get("target", ((),))[0] \
                or s.flags.keys() & {"perm", "job"}:
            continue
        goods = next((x for x in w.sinks("item+", "vehicle") if i in (x.done or ()) and not x.facts.get("amount", ((),))[0] & leaves), None)
        if goods and not any(x.facts.get("amount", ((),))[0] & leaves for x in w.sinks("money+")):
            w.add("CLIENT-PRICE", place(s), f"{names_of(leaves)} is a price from the client ({w.name}): it pays what it likes for {goods.what} in "
                  f"line {goods.line}", "take the price from the server's own table and drop what the client says")


def _spot(s, at: tuple) -> str:
    """The place of a use, as short as it can be read next to the finding."""
    res, rel, line = place(s)
    return f"line {line}" if (res, rel) == at[:2] else f"{rel}:{line}" if res == at[0] else f"{res}/{rel}:{line}"


def fractions(w: Way) -> None:
    for u in w.uses("keep", "key"):
        leaves, facts, tags = u.facts["key"]
        limited = {"min", "max"} <= facts
        if (limited or PLACE.search(first_of(leaves))) and _number(facts, tags) and not facts & {"int", *GOOD} and "text" not in tags \
                and not cleared(u.node):
            passes = ", which passes the range check" * limited
            _whole(w, u, leaves, f"may be 7.5{passes}: a place in `{u.what}` that no loop over whole numbers finds")
    for u in w.uses("keep", "value"):
        leaves, facts, tags = u.facts["value"]
        key = u.node.key.value if u.node.key.k == "Str" else ""
        if key and RANK.search(str(key)) and _number(facts, tags) and not facts & {"int", *GOOD} and "text" not in tags:
            _whole(w, u, leaves, f"may be 0.5 and is kept as `{key}`: every list looked up with it later misses")
    for u in w.uses("fallback", "key"):
        leaves, facts, _ = u.facts["key"]
        # someone with the right to it, whose choice was limited on purpose, gets around the limit all the same
        if not facts & {"known", "owner"} and not {"int", "min", "max"} <= facts and ("perm" not in u.flags or "max" in facts):
            w.add("CLIENT-FRACTION", place(u),
                  f"{names_of(leaves)} ({w.by(leaves)}) with no entry in `{u.what}`, 0.5 for example, gets the highest one",
                  f"fall back to the lowest: or {u.what}[1]")


def _number(facts, tags) -> bool:
    return bool(facts & {"number", "min", "max"} or "cast" in tags)


def _whole(w: Way, u, leaves, message: str) -> None:
    if "perm" not in u.flags:
        name = spoken(first_of(leaves))
        w.add("CLIENT-FRACTION", place(u), f"{names_of(leaves)} ({w.by(leaves)}) {message}", f"if {name} and {name} % 1 ~= 0 then return end")


# ---- rows of the database ------------------------------------------------------------------------------------------------------------------------

def rows(w: Way) -> None:
    asked: set = set()  # compared with something of the sender so far; a search in the cache after the statement is too late
    for u in w.t.uses:
        if u.kind == "whose":
            asked |= u.facts["value"][0]
        if u.kind != "param":
            continue
        verb = re.match(r"(update|delete)\b", u.what, re.I)
        ((role, (leaves, facts, _)),) = u.facts.items()
        if not verb or not KEY.search(role) or facts & {"owner", "checked"} or "known" in facts and "row" not in facts \
                or u.flags.keys() & {"perm", "job", "check"} or leaves & asked or COUNTER.search(u.what):
            continue
        where = re.split(r"\bwhere\b", u.what, flags=re.I)
        if len(where) < 2 or not re.search(rf"\b{re.escape(role)}`?\s*(?:=|in\b)", where[-1], re.I):
            continue
        w.add("CLIENT-ROW", place(u), f"{names_of(leaves)} from the client ({w.name}) picks the row in `{table_of(u.what)}` that this "
              f"{verb[1].upper()} changes, and nothing asks whose it is", f"WHERE {role} = ? AND owner = ?, with the sender's own identifier")


RIGHTS = re.compile(r"(?:^|[._])(?:is_?)?(?:player|user|staff)?_?(?:roles?|ranks?|admins?|staff|moderators?|perm(?:ission)?s?|aces?)$", re.I)
SURELY = re.compile(r"admin|staff|moderator|perm|(?:^|[._])aces?$", re.I)     # a part in a robbery can be called a role as well
WRITES = re.compile(r"\s*(?:insert|replace|update)\b", re.I)
MAY = {"perm", "job", "check", "owns"}


def rights(w: Way) -> None:
    """The first place where a role is kept or stored. Stored it is an error: then it means more than one round of a game.
    An entry of the sender in a table of the script is no right, most cores have one for everybody who joined; it can be one, so a warning."""
    found = []
    for u in w.t.uses:
        if u.kind not in ("keep", "param") or u.flags.keys() & MAY:
            continue
        role, (leaves, facts, _) = next(((k, x) for k, x in u.facts.items() if k != "key"), ("", ((), (), ())))
        if not leaves or "checked" in facts:  # `owner` says whose row it is; a role for oneself is still a role
            continue
        if u.kind == "keep":
            where = u.what
            if getattr(u.node, "k", "") == "Index" and u.node.key.k == "Str":  # Players[target].admin = admin
                where = spelled(u.node)
            hit, sure = RIGHTS.search(where), SURELY.search(where)
        else:
            into = re.search(r"\(([^()]*)\)\s*values", u.what, re.I)
            columns = [c for c in (re.findall(r"\w+", into[1]) if into else [role]) if RIGHTS.search(c) or c.lower() == "group"]
            sure, where = True, table_of(u.what)
            named_so = {str(leaf[-1]).lower() for leaf in leaves} & {c.lower() for c in columns}
            hit = WRITES.match(u.what) and columns and (not into or RIGHTS.search(where) or named_so)
        if hit and (sure or "state" not in u.flags):
            found.append((u, leaves, where, sure))
    for s in w.sinks("right"):  # SetMetaData('admin', on)
        leaves = frozenset().union(*[x[0] for x in s.facts.values() if "checked" not in x[1]])
        if leaves and not s.flags.keys() & MAY:
            key = next(x.value for x in s.node.args[:2] if x.k == "Str")
            found.append((s, leaves, f"{'state:' * (s.what == 'set')}{s.what}('{key}')", True))
    if found:
        u, leaves, where, _ = next((x for x in found if "state" not in x[0].flags), found[0])
        known = u.flags.get("state")
        w.add(
            "CLIENT-RIGHT",
            place(u),
            f"{names_of(leaves)} from the client ({w.name}) go{'es' * (len(leaves) == 1)} into `{where}`, and "
            + (f"line {int(known)} only asks whether the script knows them, not whether the sender may do that" if known
               else "nobody asks whether the sender may do that"),
            "if not IsPlayerAceAllowed(source, 'command.setrole') then return end, or your own check, as the first line",
            None if any(sure for *_, sure in found) and not known else "warning",
        )


def spelled(n) -> str:
    """`Players[...].admin` for the place a value is written to."""
    if n.k == "Index":
        return spelled(n.obj) + (f".{n.key.value}" if n.key.k == "Str" else "[...]")
    return n.name if n.k == "Name" else "..."


def table_of(sql: str) -> str:
    m = re.search(r"\b(?:update|from|into)\s+`?(\w+)", sql, re.I)
    return m[1] if m else "the table"


def saved(w: Way) -> None:
    filtered = {x for u in w.uses("filter", "table") for x in u.facts["table"][0]}
    for u in (u for u in w.t.uses if u.kind == "param"):
        ((role, (leaves, facts, tags)),) = u.facts.items()
        if "whole" in tags and not facts & (GOOD - {"owner"} if "owner" in facts else GOOD) and not leaves & filtered and "perm" not in u.flags:
            table = table_of(u.what)
            w.add("CLIENT-SAVED", place(u),
                  f"{names_of(leaves)} is the client's own table ({w.by(leaves)}) and goes into `{table}`.{role} with every field it has",
                  f"a new table with the fields you know, each one checked: {{ name = tostring({spoken(exact_of(leaves))}.name) }}; what costs money stays as the server has it",
                  "info" if FREELY.search(f"{table} {role}") else None, cause=table)
    shown = {x for s in w.sinks("broadcast") if not s.flags.keys() & {"perm", "distance", "clientdistance"}
             for x in s.facts.get("payload", ((),))[0]}
    for u in w.uses("keep", "value"):
        leaves, facts, _ = u.facts["value"]
        if "value" in u.raw and leaves & shown and not leaves & filtered and not facts & {*GOOD, "typed", "string", "number"} \
                and THINGS.search(first_of(leaves)):
            w.add("CLIENT-SAVED", place(u),
                  f"{names_of(leaves)} ({w.name}) is kept and sent to every player as it came: things can stand anywhere on the map",
                  "compare each position with the place it belongs to before you keep it", "info")


# ---- lists -----------------------------------------------------------------------------------------------------------------------------------------

def carts(w: Way) -> None:
    loops = w.uses("each", "list")
    for i, u in enumerate(loops):
        if staff(u) or (hit := _line_by_line(u.node)) is None:
            continue
        roots = {x[0] for x in u.facts["list"][0]}
        later = next((v for v in loops[i + 1:] if v.node is not u.node and roots & {x[0] for x in v.facts["list"][0]} and _hands_out(v.node)), None)
        if later:
            w.add("CLIENT-CART", line_of(hit, u), f"the same thing twice in {names_of(u.facts['list'][0])} ({w.name}) passes this check twice, and "
                  f"{_spot(later, place(u))} hands it out twice",
                  "add the counts up per item first, or if seen[slot] then return end seen[slot] = true")


def _line_by_line(loop: lp.Node) -> lp.Node | None:
    """The comparison of one line's count with the stock, when nothing in the loop remembers the lines before."""
    known = loop.__dict__.get("by_line", 0)
    if known != 0:
        return known
    loop.by_line, mine = None, _made_of(loop)
    hit = None
    for n in lp.walk(loop):
        if n.k in ("Assign", "Compound"):
            for t in n.targets if n.k == "Assign" else [n.target]:
                if t.k == "Index" and (COUNT.search(str(t.key.value)) if t.key.k == "Str" else _mentions(t.key, mine)):
                    return None  # it counts, or it takes at once
        elif n.k == "Bin" and n.op in ("<", ">", "<=", ">=") and hit is None:
            for a, b in ((n.l, n.r), (n.r, n.l)):
                if a.k == "Index" and a.key.k == "Str" and COUNT.search(str(a.key.value)) and not (a.obj.k == "Name" and a.obj.decl in loop.decls) \
                        and _mentions(b, mine):
                    hit = n
        elif n.k in ("Call", "Method") and hit is None and "funds" in meaning(last_of(names_called(n))) and n.up.k != "CallStat" \
                and len([a for a in n.args if _mentions(a, mine)]) > 1:
            hit = n
    loop.by_line = hit
    return hit


def _made_of(loop: lp.Node) -> set:
    """The variables of a loop and the locals computed from them."""
    mine = set(loop.decls)
    for n in lp.walk(loop):
        if n.k == "Local" and any(_mentions(v, mine) for v in n.values):
            mine |= set(n.decls)
    return mine


def _mentions(n: lp.Node, decls: set) -> bool:
    return any(x.k == "Name" and x.decl in decls for x in lp.walk(n))


def _hands_out(loop: lp.Node) -> bool:
    for n in lp.walk(loop):
        if n.k in ("Assign", "Compound"):
            if any(t.k == "Index" and t.key.k == "Str" and COUNT.search(str(t.key.value)) for t in (n.targets if n.k == "Assign" else [n.target])):
                return True
        elif n.k == "CallStat" and (classify(n.call, names_called(n.call)) or ("",))[0] in ("item+", "item-"):
            return True
    return False


# ---- keys and places -----------------------------------------------------------------------------------------------------------------------------

def spots(w: Way) -> None:
    ranges = w.uses("range", "place")
    for s in w.sinks(*GAIN):
        leaves, facts, tags = s.facts.get("amount", ((), (), ()))
        if leaves and "clientdist" in tags and "perm" not in s.flags:
            loose = "" if "finite" in facts else ", and NaN passes a check that only refuses what is too far"
            w.add("CLIENT-SPOT", place(s), f"{s.what} pays for the way to a place the client names: {names_of(leaves)} ({w.by(leaves)}){loose}",
                  "let the server draw the places, or measure with GetEntityCoords(GetPlayerPed(src)) at the start and at the end")
        elif "clientdistance" in s.flags and ranges and not s.flags.keys() & {"distance", "perm", "job", "check", "paid", "funds"}:
            near = frozenset().union(*[u.facts["place"][0] for u in ranges])
            if "state" in s.flags and not any(v.leaves & near for v, *_ in w.left.values()):
                continue  # something of the server decides as well
            chosen = s.picked.get("item", frozenset()) - near
            kept = next((u.what for u in w.uses("keep", "key") if {x[0] for x in u.facts["key"][0]} & {x[0] for x in near}), "")
            loose = getattr(s.flags["clientdistance"], "said", "") == LOOSE
            more = [f"{names_of(chosen)} picks what comes out"] * bool(chosen) \
                + [f"`{kept}` is kept under it, so a metre further is a new one"] * bool(kept) + ["NaN passes it from anywhere"] * loose
            w.add("CLIENT-SPOT", place(s), f"the only place checked before {s.what} is {names_of(near)}, which the client names itself ({w.by(near)})"
                  + "".join(f"; {x}" for x in more),
                  "let the client send the name of the place and look its position and its loot up in your own list",
                  cause=f"{w.name} {sorted(near)}")


def keys(w: Way) -> None:
    told = {x["line"] for x in w.found if x["rule"] == "CLIENT-SPOT" and "is kept under it" in x["message"]}
    gains = [s for s in w.sinks(*GAIN, "vehicle") if s.flags.keys() & {"lock", "cooldown"}]
    asked, marks = w.uses("key", "key"), w.uses("keep", "key")
    freed = {u.what for u in marks if cleared(u.node)}
    for u in marks:
        leaves, facts, tags = u.facts["key"]
        value = assigned(u.node)
        near = [k for k in asked if k.facts["key"][0] & leaves] + [k for e, theirs in w.origin(leaves) for k in w.code.trace(e).uses
                                                                   if k.kind == "key" and "key" in k.facts and k.facts["key"][0] & theirs]
        if "perm" in u.flags or told or HELD.search(u.what) or not (gains or LIMIT.search(u.what)) or not _done_now(u.node) \
                or u.what in freed and value.k in ("True", "Table") or not any(k.what == u.what for k in near):  # freed: a lock for one request
            continue
        name, table = first_of(leaves), u.what if u.what != "table" else " ".join(u.script.f.text[u.node.obj.a:u.node.obj.b].split())[:40]
        if not facts & {*GOOD, "exists"} and not any(_listed(w, k) and bool(NUMBER & k.facts["key"][2]) == bool(NUMBER & tags) for k in near):
            w.add("CLIENT-KEY", place(u), f"`{table}` remembers what is done under {names_of(leaves)}, which the client chooses ({w.by(leaves)}): "
                  "a slightly different value counts as not done yet",
                  f"{table}[src], or the name of an entry in your own list of places", cause=f"{u.rel} {table}")
        elif "typed" not in facts and (how := _both_ways(u, tags, near)):
            w.add("CLIENT-KEY", place(u), f"{names_of(leaves)} ({w.by(leaves)}) is {how}: '1', '01' and '0x1' are one entry with three keys in "
                  f"`{table}`", f"{name} = math.tointeger(tonumber({name})) as the first line, and only that value from there on",
                  cause=f"{u.rel} {table}")


def _listed(w: Way, k) -> bool:
    """The value was looked up in a list the server has from the start."""
    return k.node.k == "Index" and key_of(k.node.obj) not in w.code.side(k.script.res, "server").state and k.what != "table"


def _both_ways(u, tags, near: list) -> str:
    """Whether one value is used as a number in one place and as it came in the other."""
    number = NUMBER
    as_number = [k for k in near if number & k.facts["key"][2] or k.node.k == "Call"]  # natives take '01' for 1
    as_it_came = [k for k in near if k not in as_number and "typed" not in k.facts["key"][1]]
    if any(k.what != u.what for k in as_it_came):
        return ""  # '01' is not in that list
    if not tags & number:
        return "looked up as a number and remembered as it came" if as_number else ""
    return "remembered as a number and looked up as it came" if as_it_came else ""


def assigned(t: lp.Node) -> lp.Node | None:
    """The value of `t[k] = value`."""
    a = t.up
    i = next((i for i, x in enumerate(a.targets) if x is t), 9) if a.k == "Assign" else 9
    return a.values[i] if i < 9 and i < len(a.values) else None


def cleared(t: lp.Node) -> bool:
    v = assigned(t)
    return v is not None and v.k in ("Nil", "False")


def _done_now(t: lp.Node) -> bool:
    """`t[k] = true` or a time: it happened, and when."""
    v = assigned(t)
    names = [v] if v is not None else []
    if v is not None:
        names += [x.decl.value for x in lp.walk(v) if x.k == "Name" and x.decl and x.decl.kind == "local" and x.decl.value is not None]
    return v is not None and (v.k == "True" or any(x.k in ("Call", "Method") and names_called(x) in CLOCK for n in names for x in lp.walk(n)))


def plates(w: Way) -> None:
    for u in (u for u in w.t.uses if u.kind == "text"):
        tags = u.facts["id"][2]
        if not STORAGE.search(u.what) or "perm" in u.flags or "bag" in tags and strict(w.code.report) and "plate" not in tags:
            continue
        states = list(dict.fromkeys(_states(u.node, w.code.side(u.script.res, "server"), u.script)))
        open_bag = "bag" in tags and not strict(w.code.report)
        what = (f"the state {names_of([(x,) for x in states])}" if states else "a state") if open_bag else "the plate"
        text = u.what.replace("\0", "...")
        w.add("CLIENT-PLATE", place(u), f"'{text}' is named after {what} of a vehicle ({w.name}): the client that drives it can change that and "
              "opens another one's storage" + (", unless sv_stateBagStrictMode is on" if open_bag else ""),
              "remember the plate on the server when the vehicle is made: plates[entity] = plate", None if open_bag else "info", cause=what)


def _states(n: lp.Node, side, script, depth: int = 0) -> list[str]:
    """The states of an entity that a text is made from, also through locals and functions."""
    out = []
    for x in lp.walk(n):
        if x.k == "Index" and x.key.k == "Str" and x.obj.k == "Index" and x.obj.key.k == "Str" and x.obj.key.value == "state":
            out.append(x.key.value)
        elif x.k == "Name" and x.decl and x.decl.kind == "local" and x.decl.value is not None and depth < 3:
            out += _states(x.decl.value, side, script, depth + 1)
        elif x.k in ("Call", "Method") and depth < 3:
            out += [name for fn, there, home in side.reach(function_of(x), script) for name in _states(fn, home, there, depth + 1)]
    return out


def strict(rep) -> bool:
    """sv_stateBagStrictMode is on in the server.cfg above these resources."""
    if "_strict" not in rep.__dict__:
        server = next((p for p in (rep.root, *rep.root.parents[:3]) if is_server(p)), None) if rep.root else None
        rep._strict = server is not None and cfg.parse(server).value("sv_stateBagStrictMode").strip().lower() in ("true", "1")
    return rep._strict


# ---- two at the same time ------------------------------------------------------------------------------------------------------------------------

@checker
def waits(ctx):
    side = Code.of(ctx.run).side(ctx.res, "server")
    for s in side.listed:
        by_fn: dict = {}
        for c in s.calls:
            if c.owner is not None:
                by_fn.setdefault(c.owner, []).append(c)
        for fn, calls in by_fn.items():
            pauses = [c for c in calls if side.call_yields(c, s) == 2]
            if pauses:
                _marked_late(ctx, side, s, fn, pauses)
        _paid_early(ctx, side, s)


def _marked_late(ctx, side, s, fn: lp.Node, pauses: list) -> None:
    """`if cache[id] then return cache[id] end`, a wait, `cache[id] = row`."""
    text = s.f.text
    own = [n for n in s.nodes if n.owner is fn and n.k == "Index" and n.key.k not in ("Str", "Num") and key_of(n.obj) in side.state]
    marks = [n for n in own if n.up.k == "Assign" and any(t is n for t in n.up.targets) and not cleared(n)]
    reads = [n for n in own if n not in marks and n.up.k != "Assign" or n.up.k == "Assign" and not any(t is n for t in n.up.targets)]
    for m in marks:
        words = text[m.a:m.b]
        same = [r for r in reads if text[r.a:r.b] == words]
        if m.key.k == "Name" and m.key.decl and m.key.decl.kind == "loop":  # a list worked off at the start, or `runs[member] = run` for a crew
            same = [r for r in reads if r.a < m.a and key_of(r.obj) == key_of(m.obj) and r.key.k == "Name" and SENDER.search(r.key.name)]
            words = text[same[0].a:same[0].b] if same else words
        asked = next((r for r in same if r.a < m.a and (_stops(r, m) or _named_first(r, m))), None)
        between = [c for c in pauses if asked is not None and asked.b < c.a < m.up.b and not apart(c, m) and not _left(c, m) and not _there_at_once(s, c)]
        if not between:
            continue
        if any(LOCKS.search(last_of(names_called(c))) for c in [*between, *_around(m)]):
            continue
        first, last = between[0], between[-1]
        key = text[asked.key.a:asked.key.b]
        if any(last.b < r.a < m.up.b for r in same) or any(asked.b < x.a < first.a and x is not m and text[x.key.a:x.key.b] == key for x in marks):
            continue
        lock = bool(LIMIT.search(words)) or asked.key.k == "Name" and SENDER.search(asked.key.name)
        if not lock and not _changed(side, key_of(m.obj), fn):
            continue  # both make the same, and nobody writes into it
        harm = "a second request passes the same check" if lock else "two at the same time make it twice, and the second one replaces the first"
        value = m.up.values[0] if len(m.up.values) == 1 else m
        if lock and value.k in ("True", "Num", "Str", "Call", "Method"):
            fix = f"set {words} = true before line {first.line}, and nil again where it fails after that"
        elif lock:  # others read fields of the entry, `true` would break them
            fix = (f"before line {first.line}: if starting[{key}] then return end starting[{key}] = true, with a table `starting` of its own; "
                   f"starting[{key}] = nil on every way out")
        else:
            fix = f"look at {words} again after the wait, or keep a promise in it before"
        ctx.report("WAIT-TWICE", s.rel, m.line, f"`{words}` was asked for in line {asked.line}, then line {first.line} waits: {harm}", fix,
                   None if lock else "info")


def _there_at_once(s, wait: lp.Node) -> bool:
    """`while not DoesEntityExist(car) do Wait(0) end` after CreateVehicleServerSetter, which gives a car that is there."""
    loop = wait
    while loop is not None and loop.k != "While":
        loop = loop.up
    asked = {x.args[0].decl for x in lp.walk(loop.cond) if x.k == "Call" and lp.callee(x) == "DoesEntityExist" and x.args and x.args[0].k == "Name"} if loop else set()
    return any(d and d.value is not None and d.value.k == "Call" and lp.callee(d.value) == "CreateVehicleServerSetter" for d in asked)


def _around(n: lp.Node) -> list[lp.Node]:
    """The calls that `n` is an argument of, from the inside out: `Locked(key, function() ... end)`."""
    out = []
    while n.up is not None:
        n = n.up
        out += [n] if n.k in ("Call", "Method") else []
    return out


def _changed(side, table: tuple, fn: lp.Node) -> bool:
    """Somebody writes into an entry of this table, also after `local row = rows[id]` or `local row = load(id)`."""
    def entry(n: lp.Node, s) -> bool:
        while n.k == "Paren" or n.k == "Bin" and n.op in ("or", "and"):
            n = n.e if n.k == "Paren" else n.l
        if n.k == "Name" and n.decl and n.decl.kind == "local" and n.decl.value is not None:
            n = n.decl.value
        if n.k in ("Call", "Method"):
            return any(f is fn for f, _, _ in side.reach(function_of(n), s))
        return n.k == "Index" and key_of(n.obj) == table and n.key.k not in ("Str", "Num")

    for s in side.listed:
        for n in s.nodes:
            if n.k in ("Assign", "Compound"):
                if any(t.k == "Index" and entry(t.obj, s) for t in (n.targets if n.k == "Assign" else [n.target])):
                    return True
            elif n.k == "Call" and n.args and names_called(n) in ("table.insert", "table.remove") and entry(n.args[0], s):
                return True
    return False


def _left(c: lp.Node, m: lp.Node) -> bool:
    """After the wait the function returns, so the mark is never reached from there."""
    n = c
    while n.up is not None and n.up is not m.owner:
        n = n.up
        for body in [b for _, b in n.clauses] + ([n.orelse] if n.orelse else []) if n.k == "If" else []:
            if body and body[0].a <= c.a < body[-1].b and body[-1].k == "Return" and not body[0].a <= m.a < body[-1].b:
                return True
    return False


def _named_first(r: lp.Node, mark: lp.Node) -> bool:
    """`local row = rows[id] if row then return row end`"""
    if r.up.k != "Local" or r.up.values[0] is not r:
        return False
    row = r.up.decls[0]
    return any(n.k == "Name" and n.decl is row and r.b < n.a < mark.a and _stops(n, mark) for n in lp.walk(mark.owner))


def _same_entry(x: lp.Node, r: lp.Node) -> bool:
    return (x is not r and x.k == r.k == "Index" and x.key.k == r.key.k == "Name" and (x.key.name, x.key.decl) == (r.key.name, r.key.decl)
            and key_of(x.obj) == key_of(r.obj))


def _stops(r: lp.Node, mark: lp.Node) -> bool:
    """The read decides about the mark alone: `if t[k] then return end` or `if not t[k] then ... t[k] = v end`."""
    n, missing = r, False
    while n.up is not None and n.up.k in ("Bin", "Un", "Paren"):
        n = n.up
        if n.k == "Un" and n.op == "not" or n.k == "Bin" and n.op == "==" and "Nil" in (n.l.k, n.r.k):
            missing = not missing
        elif n.k == "Bin" and n.op == "and" and not missing and n.r.k == "Call" and any(_same_entry(x, r) for x in lp.walk(n.r)):
            pass  # `t[k] and DoesEntityExist(t[k].car)` asks about the same entry
        elif n.k == "Un" or n.k == "Bin" and n.op != ("and" if missing else "or"):
            return False  # something else decides as well
    if n.up is None or n.up.k != "If":
        return False
    body = next((b for c, b in n.up.clauses if c is n), None)
    return body is not None and (any(x.a <= mark.a < x.b for x in body) if missing else any(x.k == "Return" for x in body))


def _paid_early(ctx, side, s) -> None:
    """A row is read, its status is compared, money goes out, and only an UPDATE without that status notes it."""
    for note in s.calls:
        sql = _statement(note)
        m = re.match(r"\s*(?:update\s+`?(\w+)`?\s+set\b(.*?)\bwhere\b(.*)|delete\s+from\s+`?(\w+)`?\s+where\b(.*))", sql, re.I | re.S)
        if not m or note.owner is None:
            continue
        fn = note.owner
        while fn.owner is not None and fn.owner.k == "Func":
            fn = fn.owner  # out of pcall(function() ... end)
        table, sets, where = m[1] or m[4], m[2] or "", m[3] or m[5] or ""
        for test, row, col, value in sorted(_tests(s, fn), key=lambda x: not x[2]):
            word = rf"\b{re.escape(col)}\b"
            if test.a > note.a or not col and m[1] or col and (not re.search(word, sets) and not m[4] or re.search(word, where)):
                continue
            read = _read_from(side, s, row, table)
            if read is None or row.kind == "param" and not any(_mentions(x, {row}) for x in note.args[1:]):
                continue
            calls = [c for c in s.calls if fn.a <= c.a < fn.b]
            gain = next((c for c in calls if c.a > test.b and _gives(c)), None)
            if gain is None or note.a < gain.a and note.up.k != "CallStat" or any(LOCKS.search(last_of(names_called(c))) for c in _around(gain)):
                continue  # nothing is handed out, or the statement says whether this request was the first
            if any(c.a < gain.a and c.up.k != "CallStat" and PAYS.search(last_of(names_called(c))) for c in calls):
                continue  # somebody pays for it each time
            if any(x.k == "Assign" and fn.a <= x.a < gain.a and any(t.k == "Index" and t.obj.k == "Name" and t.obj.decl is row for t in x.targets)
                   for x in s.nodes):
                continue  # the row lives in memory and is marked there
            said = f"`{col}` in `{table}`" if col else f"the row of `{table}`"
            how = f"UPDATE {table} SET {col} = ... WHERE id = ? AND {col} = '{value}'" if col and m[1] else f"DELETE FROM {table} WHERE id = ?"
            ctx.report("WAIT-TWICE", s.rel, gain.line, f"{said} was read {f'in line {read}' if read else 'by the caller'}, and reading waits: "
                       f"two requests at the same time both see it and both get {names_called(gain)}",
                       f"first {how}, and go on only when it changed 1 row")
            break


def _tests(s, fn: lp.Node):
    """(comparison, variable of the row, column, value) for `row.status ~= 'paid'`, and (test, variable, "", "") for `not row`."""
    for n in s.nodes:
        if not fn.a <= n.a < fn.b:
            continue
        if n.k == "Bin" and n.op in ("==", "~=") and n.l.k == "Index" and n.l.obj.k == "Name" and n.l.obj.decl and n.l.key.k == "Str" \
                and n.r.k in ("Str", "Num", "True", "False"):
            yield n, n.l.obj.decl, str(n.l.key.value), s.f.text[n.r.a:n.r.b].strip("\"'")
        elif n.k == "Un" and n.op == "not" and n.e.k == "Name" and n.e.decl:
            yield n, n.e.decl, "", ""


def _read_from(side, s, row: lp.Decl, table: str) -> int | None:
    """The line that reads the row from the table, 0 for a row that was handed in, None when it does not come from the database."""
    if row.kind == "param":
        return 0
    c = row.value
    if c is None or c.k not in ("Call", "Method") or side.call_yields(c, s) != 2:
        return None
    said = [_statement(c)] if _statement(c) else \
        [_statement(x) for fn, there, _ in side.reach(function_of(c), s) for x in there.calls if fn.a <= x.a < fn.b]
    return c.line if any(re.match(r"\s*select\b", x, re.I) and table_of(x).lower() == table.lower() for x in said) else None


def _gives(c: lp.Node) -> bool:
    return (classify(c, names_called(c)) or ("",))[0] in GAIN or bool(GIVES.search(last_of(names_called(c))))


def _statement(c: lp.Node) -> str:
    return c.args[0].value if c.args and c.args[0].k == "Str" and isinstance(c.args[0].value, str) else ""


# ---- stashes ---------------------------------------------------------------------------------------------------------------------------------------

@checker
def lockers(ctx):
    side = Code.of(ctx.run).side(ctx.res, "server")
    for s in side.listed:
        for c in s.calls:
            name = names_called(c)
            if last_of(name) != "RegisterStash" or not c.args or not _of_a_player(c.args[0]):
                continue
            how = c.args[1] if len(c.args) > 1 else None
            if how is not None and how.k == "Table":
                if any(k is None or ACCESS.search(str(getattr(k, "value", "owner"))) for k, _ in how.items):
                    continue
            elif not name.startswith("exports.ox_inventory") or any(a.k not in ("Nil", "False") for a in c.args[4:6]):
                continue
            label = (side.text(c.args[0], s) or "").replace("\0", "...")
            ctx.report("STASH-OWNER", s.rel, c.line,
                       f"'{label}' is meant for one player, but no owner is given: whoever knows or guesses the name opens it",
                       "give the owner: RegisterStash(id, label, slots, weight, identifier)" if name.startswith("exports.ox_inventory")
                       else "give the owner, or a function that decides who may open it")


def _of_a_player(n: lp.Node, depth: int = 0) -> bool:
    """`'locker_' .. citizenid`, also when the key was put into a local first."""
    for x in lp.walk(n):
        if x.k == "Name" and (OWN.search(x.name) or x.decl and x.decl.kind == "local" and x.decl.value is not None and depth < 3
                              and _of_a_player(x.decl.value, depth + 1)):
            return True
        if x.k == "Index" and x.key.k == "Str" and OWN.search(str(x.key.value)) or x.k in ("Call", "Method") and OWN.search(last_of(names_called(x))):
            return True
    return False
