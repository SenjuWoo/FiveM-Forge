"""One way of a client into the server, with everything it sends that somebody believes."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow import Code, Entry
from ..flow_scripts import names_called
from ..repair import said
from ..taint import Trace
from ..taint_values import V, leaf_name
from . import RULES
from .network import HEAD, named
from .network import judge as trusted

GAIN = ("money+", "item+")
PAYS = re.compile(r"(?:remove|take|charge|pay|withdraw|deduct|debit)\w*(?:money|cash|bank|balance|account|funds)|^(?:pay|charge)$", re.I)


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
        self.priced: frozenset = frozenset()    # client values that are prices: no limit makes them right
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

    def sent(self, leaves) -> str:
        """Where the resource's own client takes this argument from, when that is a table: `Config.Prices.water`, or nothing."""
        params = [p.name for p in getattr(self.e.fn, "params", [])]
        leaf = min(leaves, key=len)
        if self.e.kind != "event" or len(leaf) != 1 or leaf[0] not in params:
            return ""
        at = params.index(leaf[0]) - self.e.first + 1
        for s in self.code.side(self.e.home.res, "client").scripts:
            for c in s.calls:
                if names_called(c) == "TriggerServerEvent" and len(c.args) > at and c.args[0].k == "Str" and c.args[0].value == self.e.name:
                    if c.args[at].k == "Index" and lp.dotted(c.args[at].obj):
                        return said(s, c.args[at])
        return ""

    def uses(self, kind: str, role: str) -> list:
        return [u for u in self.t.uses if u.kind == kind and role in u.facts]

    def sinks(self, *kinds: str) -> list:
        return [s for s in self.t.sinks if s.kind in kinds]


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


def names_of(leaves) -> str:
    """The client values in a finding, the shortest name first."""
    return ", ".join(f"`{leaf_name(x)}`" for x in sorted(leaves, key=lambda x: (len(x), x))[:3])


def first_of(leaves) -> str:
    return leaf_name(min(leaves, key=lambda x: (len(x), x)))


def place(s) -> tuple:
    return s.path[-1][:3]


def line_of(n: lp.Node, s) -> tuple:
    return s.path[-1][0], s.path[-1][1], n.line


# ---- numbers ---------------------------------------------------------------------------------------------------------------------------

def exact_of(leaves) -> str:
    """`data.count` rather than the `data` it lies in."""
    return leaf_name(min((x for x in leaves if not any(y != x and y[:len(x)] == x for y in leaves)), key=lambda x: (len(x), x)))


def _spot(s, at: tuple) -> str:
    """The place of a use, as short as it can be read next to the finding."""
    res, rel, line = place(s)
    return f"line {line}" if (res, rel) == at[:2] else f"{rel}:{line}" if res == at[0] else f"{res}/{rel}:{line}"


# ---- rows of the database --------------------------------------------------------------------------------------------------------------

def table_of(sql: str) -> str:
    m = re.search(r"\b(?:update|from|into)\s+`?(\w+)", sql, re.I)
    return m[1] if m else "the table"


# ---- lists -----------------------------------------------------------------------------------------------------------------------------

def _mentions(n: lp.Node, decls: set) -> bool:
    return any(x.k == "Name" and x.decl in decls for x in lp.walk(n))


# ---- keys and places -------------------------------------------------------------------------------------------------------------------

def assigned(t: lp.Node) -> lp.Node | None:
    """The value of `t[k] = value`."""
    a = t.up
    i = next((i for i, x in enumerate(a.targets) if x is t), 9) if a.k == "Assign" else 9
    return a.values[i] if i < 9 and i < len(a.values) else None


def cleared(t: lp.Node) -> bool:
    v = assigned(t)
    return v is not None and v.k in ("Nil", "False")
