"""Values from a client that pass the usual checks and still break something: NaN, huge and broken numbers, repeated lines, chosen keys and rows.

`judge` looks at one way in, `check` puts equal findings of all ways together, `surface` shows them per way. Where many ways lead to
one function that takes the money, the finding stands at that function, even in another resource.
"""
from __future__ import annotations

from .. import luaparse as lp
from ..flow import Code, Entry
from ..taint import Trace
from . import Ctx, server_checker
from .client_rows import carts, keys, plates, rights, rows, saved, spots
from .client_way import Way
from .counting import fractions, nan, price, wrap
from .network import HEAD, gather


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
