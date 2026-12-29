"""Numbers from a client: NaN, fractions, no upper limit, a price it names itself."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow import Code, Entry
from ..flow_scripts import function_of, names_called
from ..repair import first
from ..taint import Trace
from ..taint_calls import classify
from ..taint_values import last_of, leaf_name
from . import rule
from .client_way import PAYS, Way, _spot, cleared, exact_of, first_of, line_of, names_of, place
from .network import GOOD, spoken, staff

rule("CLIENT-NAN", "error", "A number that is no number passes every check on the way to money or stock",
     "A client can send 0/0. Every <, >, <= and >= with it is false, so `if n <= 0 or n > max then return end` lets it through, and a balance "
     "of NaN passes every later check. math.type(n) == 'integer' or n == n stops it, and so does a check that lets through: n >= 1 and n <= max.")
rule("CLIENT-WRAP", "warning", "A client's count is multiplied without an upper limit",
     "Whole numbers have 64 bits and wrap around: a price of 4 times 2^62 is 0. Refuse a count above a sensible maximum before the multiplication.")
rule("CLIENT-PRICE", "error", "A client says what it pays",
     "Whatever the handler does with it, the sender picks the number, and 0 or 1 is a number. Look the price up on the server.")
rule("CLIENT-FRACTION", "warning", "A client's number is used as slot, rank or index without being whole",
     "7.5 passes `n >= 1 and n <= 40`. It is a key of its own that no loop over whole numbers visits, and `list[7.5] or list[#list]` is the last.")
BOOKED = ("money+", "money-", "item+", "item-", "stock")
RANK = re.compile(r"^(?:\w*_)?(?:rank|grade|level|tier)$", re.I)
PLACE = re.compile(r"(?:slot|rank|grade|level|tier|index|idx|stage|page|row|column)$", re.I)      # numbers that count something the server has
ESX_RAISES = re.compile(r"[.:](?:(?:add|remove|set)(?:Account)?Money|removeInventoryItem)$")   # they call error() for NaN


# ---- numbers ---------------------------------------------------------------------------------------------------------------------------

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
        if "times" not in tags or facts & GOOD or staff(u) or leaves & w.priced or w.limitless & {leaf_name(x) for x in leaves}:
            continue
        hit = next((s for s in paid if s.facts["amount"][0] & leaves), None)
        if hit:
            name = first_of(leaves)
            w.add("CLIENT-WRAP", place(u), f"{names_of(leaves)} ({w.by(leaves)}) has no upper limit here: the product wraps around at 2^63, "
                  f"so {hit.what} can take 0 or less for a huge number",
                  f"if {spoken(name)} > 100 then return end, before the multiplication", cause=f"{w.name} {name}")


CASH = {"money", "cash", "black_money"}    # money that is an item


def _texts(call: lp.Node) -> set:
    return {a.value for a in call.args if a.k == "Str"}


def _per_piece(w: Way, paid) -> tuple:
    """(leaves, facts) of the price in `price * count`, when both come from the client and only the count decides how much is handed out."""
    products: dict[int, list] = {}
    for u in w.uses("times", "factor"):
        if "factor" in u.raw and u.facts["factor"][0] <= paid:
            products.setdefault(id(u.node), []).append(u.facts["factor"])
    count = frozenset().union(*(s.facts.get("amount", ((),))[0] for s in w.sinks("item+", "vehicle")))
    for factors in products.values():
        price = [(leaves, facts) for leaves, facts, _ in factors if not leaves & count]
        if len(price) == 1 and any(leaves & count for leaves, *_ in factors):
            return price[0]
    return frozenset(), frozenset()


def _own_price(w: Way, leaves) -> str:
    known = w.sent(leaves)
    return "take the price from the server's own table and drop what the client says" + \
        (f". The client reads it from `{known}`: read the same table on the server" if known else "")


def price(w: Way) -> None:
    seen = set()
    for u in w.uses("free", "price"):
        leaves, facts, _ = u.facts["price"]
        fn = u.node.owner
        if facts & {"positive", *GOOD} or "price" not in u.raw or not any(PAYS.search(names_called(c)) for c in u.script.calls if c.owner is fn):
            continue
        at = u.path[0][:3]
        seen |= leaves
        w.priced |= leaves
        w.add("CLIENT-PRICE", at, f"{names_of(leaves)} is a price from the client ({w.name}), and `{u.what}` in {_spot(u, at)} counts 0 as paid",
              _own_price(w, leaves))
    for i, s in enumerate(w.t.sinks):
        leaves, facts, tags = s.facts.get("amount", ((), GOOD, ()))
        if not (s.kind == "money-" or s.kind == "item-" and CASH & _texts(s.node)) or not leaves or leaves & seen or s.facts.get("target", ((),))[0] or s.flags.keys() & {"perm", "job"}:
            continue
        if "amount" not in s.raw and "times" in tags:
            leaves, facts = _per_piece(w, leaves)
        elif "amount" not in s.raw:
            continue
        if not leaves or facts & GOOD:
            continue
        goods = next((x for x in w.sinks("item+", "vehicle") if i in (x.done or ()) and not x.facts.get("amount", ((),))[0] & leaves), None)
        if goods and not any(x.facts.get("amount", ((),))[0] & leaves for x in w.sinks("money+")):
            w.priced |= leaves
            w.add("CLIENT-PRICE", place(s), f"{names_of(leaves)} is a price from the client ({w.name}): it pays what it likes for {goods.what} in "
                  f"line {goods.line}", _own_price(w, leaves))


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
