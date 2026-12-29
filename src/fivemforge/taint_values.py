"""What is known about a value on its way through a script: where it comes from, what was proven, what holds it."""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache

from . import luaparse as lp

NONE: frozenset = frozenset()


class V:
    """An abstract value. leaves: parts of the client's arguments in it. t / f: what holds when it is truthy / falsy.
    of: client values it was looked up with. among: (call, {first result: this value}) when a function in view gives another value with each of
    its first results, `return 'pay', whole(p.amount)` and `return 'pin', code(p.pin)`: after `action == 'pay'` it is the one of that line. store: (table, path, names, raw) when it came out of a table under a key only known at run time,
    see Dispatch."""
    __slots__ = ("leaves", "facts", "tags", "t", "f", "fn", "const", "direct", "node", "text", "fields", "of", "store", "among")

    def __init__(self, leaves=NONE, facts=NONE, tags=NONE, t=NONE, f=NONE, fn=None, const=None, direct=False, node=None, text=None, fields=None,
                 of=NONE, store=None, among=None):
        self.leaves, self.facts, self.tags, self.t, self.f = leaves, facts, tags, t, f
        self.fn, self.const, self.direct, self.node = fn, const, direct, node
        self.text, self.fields, self.of, self.store, self.among = text, fields, of, store, among

    def but(self, **changes) -> "V":
        out = V(self.leaves, self.facts, self.tags, self.t, self.f, self.fn, self.const, self.direct, self.node, self.text, self.fields, self.of,
                self.store, self.among)
        for k, v in changes.items():
            setattr(out, k, v)
        return out


UNKNOWN = V()
NIL = V(const=(None,))
_MISSING = object()


def holds(v: V) -> bool | None:
    """Whether a value is true, when that is certain."""
    if v.const:
        return v.const[0] is not None and v.const[0] is not False
    return True if (v.fields is not None or v.fn and v.fn[0] != "g") and "maybe" not in v.tags else None


@cache
def last_of(name: str) -> str:
    return re.split(r"[.:]", name)[-1]


class Mark(tuple):
    """("fact", leaf, word), ("flag", guard) or ("failed", guard): what a condition proves. label: the check in the author's words."""
    label = ""

    def __new__(cls, items, label=""):
        out = super().__new__(cls, items)
        out.label = label
        return out


CONSOLE = "the console"


def passed(guard: str, label: str = "") -> frozenset:
    return frozenset([Mark(("flag", guard), label)])


def refused(guard: str, label: str = "") -> frozenset:
    """The sender was asked and lacks it: a branch for strangers."""
    return frozenset([Mark(("failed", guard), label)])


def common(sets: list[frozenset]) -> frozenset:
    """What holds in every case, with the best words for it."""
    if not sets:
        return NONE
    out = frozenset.intersection(*sets)
    if len(sets) == 1 or not out:
        return out
    said = {x: x for s in sets for x in s if isinstance(x, Mark) and x.label and x.label != CONSOLE}
    return frozenset(said.get(x, x) for x in out)


def join(a: V, b: V) -> V:
    if a is b:
        return a
    tags = a.tags | b.tags
    if holds(a) is not holds(b):  # a table or nil
        tags |= {"maybe"}
    return V(a.leaves | b.leaves, a.facts & b.facts if a.leaves and b.leaves else (a.facts if a.leaves else b.facts), tags,
             a.t & b.t, a.f & b.f, a.fn or b.fn, a.const if a.const == b.const else None, a.direct and b.direct or (a.direct and not b.leaves)
             or (b.direct and not a.leaves),
             fields=_shared(a, b) if a.direct and a.leaves or b.direct and b.leaves else _both(a.fields, b.fields), of=a.of | b.of,
             store=a.store or b.store)


def _both(a: dict | None, b: dict | None) -> dict | None:
    if not a or not b or a is b:
        return a or b
    return {k: join(a[k], b[k]) if k in a and k in b else a.get(k) or b[k] for k in {**a, **b}}


def _shared(a: V, b: V) -> dict | None:
    """Fields the code wrote into the client's table on both ways."""
    return {k: join(a.fields[k], b.fields[k]) for k in a.fields.keys() & b.fields.keys()} if a.fields and b.fields else None


class Env:
    """Names in view. up: the caller's names, alt: those a function took along from where it was made."""
    __slots__ = ("own", "up", "alt")

    def __init__(self, own: dict, up: "Env | None" = None, alt: "Env | None" = None):
        self.own, self.up, self.alt = own, up, alt

    def get(self, key):
        e = self
        while e is not None:
            v = e.own.get(key)
            if v is not None:
                return v
            e = e.up
        e = self
        while e is not None:
            if e.alt is not None and (v := e.alt.get(key)) is not None:
                return v
            e = e.up
        return None

    def forget(self, prefix: tuple) -> None:
        """Fields of a table that gets a new value."""
        n, e = len(prefix), self
        while e is not None:
            for k in [k for k in e.own if len(k) > n and k[:n] == prefix]:
                if e is self:
                    del e.own[k]
                else:
                    self.own[k] = UNKNOWN
            e = e.up


class At(int):
    """The line of a guard, with its file and what it asks: `HasRight(src, 'bans')`."""
    rel = said = ""


def at(line: int, rel: str, said: str = "") -> At:
    out = At(line)
    out.rel, out.said = rel, said
    return out


class State:
    __slots__ = ("env", "facts", "flags", "yielded", "yields", "funds", "failed", "done", "given", "dead")

    def __init__(self):
        self.env = Env({})
        self.facts: dict[tuple, frozenset] = {}
        self.flags: dict[str, int] = {}
        self.yielded = 0       # line of the first yield, 0 before it
        self.yields = 0
        self.funds = None      # (line, yields at that point) of the last balance check
        self.done = NONE       # numbers of the sinks that ran on the way here
        self.failed = None     # (guard, what was asked, line, guards passed before) inside the branch of those who fail it
        self.given: dict[str, frozenset] = {}  # text of a condition -> what else holds when it does
        self.dead = False

    def copy(self) -> "State":
        s = State.__new__(State)
        e = self.env
        s.env, s.facts, s.flags = Env(dict(e.own), e.up, e.alt), dict(self.facts), dict(self.flags)
        s.yielded, s.yields, s.funds, s.failed = self.yielded, self.yields, self.funds, self.failed
        s.done, s.given, s.dead = self.done, self.given, self.dead
        return s

    def below(self, alt: Env | None = None) -> "State":
        """The state a called function starts with."""
        s = self.copy()
        s.env = Env({}, self.env, alt)
        return s

    def assume(self, items: frozenset, line: int, rel: str = "") -> None:
        for it in items:
            if it[0] == "fact":
                self.facts[it[1]] = self.facts.get(it[1], NONE) | {it[2]}
            elif it[0] == "flag":
                if it[1] not in self.flags:
                    self.flags[it[1]] = at(line, rel, it.label)
                if it[1] == "funds":
                    self.funds = (line, self.yields)
            elif self.failed is None:
                self.failed = (it[1], it.label, line, frozenset(self.flags))

    def items(self) -> frozenset:
        out: list = [("fact", leaf, x) for leaf, xs in self.facts.items() for x in xs]
        out += [Mark(("flag", k), getattr(v, "said", "")) for k, v in self.flags.items()]
        return frozenset(out + ([Mark(("failed", self.failed[0]), self.failed[1])] if self.failed else []))


def proven(v: V, st: State) -> frozenset:
    """What holds for every client part of a value."""
    sets = []
    for leaf in v.leaves:
        have = st.facts.get(leaf, NONE)
        for i in range(1, len(leaf)):
            have |= st.facts.get(leaf[:i], NONE) & SURE
        sets.append(have)
    common = frozenset.intersection(*sets) if sets else NONE
    out = v.facts | (common if v.direct else common - {"string", "exists"})
    return out - {"min", "positive"} | {"max"} if "below" in out else out


def decided(v: V, st: State):
    """The one value this can have here: a constant, or what `p.action == 'pay'` proved. _MISSING when it can be several."""
    if v.const:
        return v.const[0]
    sure = [st.facts.get(("case", leaf), NONE) for leaf in v.leaves] if v.direct else []
    return next(iter(sure[0]))[1] if len(sure) == 1 and len(sure[0]) == 1 else _MISSING


def settled(a: V, s: State, b: V, r: State) -> V:
    """One value for two ways that meet. A yes or no set on the way keeps what held there: `ok = true` behind a check is that check."""
    out = join(a.but(facts=a.facts | proven(a, s)) if a.leaves else a, b.but(facts=b.facts | proven(b, r)) if b.leaves else b)
    if "unset" in a.tags ^ b.tags:
        out = out.but(tags=out.tags - {"unset"})
    if not (a.const or b.const or a.t or b.t or a.f or b.f):
        return out
    ways = [(v, x.items(), False if "unset" in v.tags else holds(v)) for v, x in ((a, s), (b, r))]
    return out.but(t=common([v.t | items for v, items, sure in ways if sure is not False]),
                   f=common([v.f | items for v, items, sure in ways if sure is not True]))


def merge(states: list[State]) -> State:
    live = [s for s in states if not s.dead]
    if not live:
        return states[0]
    if len(live) == 1:
        return live[0]
    out = live[0].copy()
    own = out.env.own
    for s in live[1:]:
        for k in {*own, *s.env.own}:
            a, b = own.get(k) or out.env.get(k), s.env.own.get(k) or s.env.get(k)
            if a is None or b is None:
                own.pop(k, None)
            elif a is not b:
                own[k] = settled(a, out, b, s)
        right = {}  # `if not IsAdmin(src) then if target ~= src then return end end`: their own, or they may
        for one, other in ((out, s), (s, out)):
            if other.flags.keys() & {"perm", "job"}:
                right.update({k: {"checked"} for k, v in one.facts.items() if v & {"owner", "known", "checked"}})
        out.facts = {k: out.facts.get(k, NONE) & s.facts.get(k, NONE) | right.get(k, NONE)
                     for k in {*(out.facts.keys() & s.facts.keys()), *right}}
        out.flags = {k: v for k, v in out.flags.items() if k in s.flags}
        out.yielded = out.yielded or s.yielded
        out.yields = max(out.yields, s.yields)
        out.funds = min(out.funds, s.funds) if out.funds and s.funds else None
        out.failed = out.failed if out.failed == s.failed else None
        out.done |= s.done
        if out.given is not s.given:
            out.given = {k: v for k, v in out.given.items() if s.given.get(k) == v}
    return out


# ---- what a call does ------------------------------------------------------------------------------------------------------------------

SURE = frozenset(["known", "checked"])


# ---- the interpreter -------------------------------------------------------------------------------------------------------------------

class Args(list):
    """Values of a call. tail: what every further argument is when the last one can be several; from place `open` on nobody knows how many."""
    tail: V | None = None
    open: int = 1 << 30

    def after(self, n: int) -> "Args":
        out = Args(self[n:])
        out.tail, out.open = self.tail, max(0, self.open - n)
        return out

    def before(self, v: V) -> "Args":
        out = Args([v, *self])
        out.tail, out.open = self.tail, self.open + 1
        return out


@dataclass
class Dispatch:
    """A function out of a table is called: `handlers[name](source, ...)`."""
    table: tuple             # (side, key) of the table, `*` for the part only known at run time
    path: tuple              # fields below it: ("handler",) for handlers[name].handler(...)
    names: frozenset         # client values that picked it
    raw: bool                # the name is that value as it came, not something looked up or put together with it
    rel: str
    line: int
    whole: frozenset = NONE  # client tables handed on whole, though the server read the name out of them
    flags: frozenset = NONE  # guards passed before


FINITE = frozenset(["finite"])
NUMERIC = frozenset(["number"])


# ---- small questions -------------------------------------------------------------------------------------------------------------------

def _key(n: lp.Node) -> str:
    """`leader` of gangs[id].leader"""
    return n.key.value if n.k == "Index" and n.key.k == "Str" else ""


def leaf_name(leaf: tuple) -> str:
    return re.sub(r"\.(\d+)(?![\w])", r"[\1]", ".".join(leaf).replace(".#", "[]").replace(".*", "[]"))
