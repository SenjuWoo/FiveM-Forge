"""Trades on the server that end halfway."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow import Code
from ..flow_scripts import names_called
from ..taint_calls import HAS, classify
from . import checker, rule

rule("TAKE-HALF", "warning", "Several things are taken one by one, and the first are lost when a later one is missing",
     "The loop leaves at the first thing the player does not have. What it took before is gone, and nothing was made of it.")

GIVES_BACK = re.compile(r"back|refund|restore|undo|rollback|return", re.I)
LOOKS = re.compile(r"^(?i:has|can|check|missing)(?![a-z])|(?i:enough|itemcount)|(?:Has|Can|Count)(?![a-z])|^count$")


def _calls(n: lp.Node) -> list[lp.Node]:
    return [x for x in lp.walk(n) if x.k in ("Call", "Method")]


def _taken(n: lp.Node) -> bool:
    row = classify(n, names_called(n))
    return bool(row) and row[0] in ("item-", "money-")


def _fails(loop: lp.Node) -> list[tuple[lp.Node, list]]:
    """[(the call that takes, what runs when it fails)] for the tests in this loop."""
    out, results = [], {}
    for n in lp.walk(loop):
        if n.k == "Local" and n.values and n.values[0].k in ("Call", "Method") and _taken(n.values[0]):
            results[n.decls[0]] = n.values[0]
        if n.k != "If":
            continue
        for cond, body in n.clauses:
            if cond.k != "Un" or cond.op != "not":
                continue
            asked = cond.e.e if cond.e.k == "Paren" else cond.e
            call = results.get(asked.decl) if asked.k == "Name" else asked if asked.k in ("Call", "Method") and _taken(asked) else None
            if call:
                out.append((call, body))
    return out


@checker
def half_taken(ctx):
    for s in Code.of(ctx.run).side(ctx.res, "server").listed:
        for loop in s.nodes:
            if loop.k != "GenFor":
                continue
            fn = loop.owner
            for call, body in _fails(loop):
                if call.owner is not fn:  # `for name in ... do CreateUseableItem(name, function() ... end) end`: one thing at a time
                    continue
                own = [n for a in call.args for n in lp.walk(a) if n.k == "Name" and n.decl in loop.decls]
                if not own or not any(n.k == "Return" for b in body for n in lp.walk(b)):
                    continue
                inside = {n for b in body for n in lp.walk(b)}
                if any(n.k == "Break" and n not in inside for n in lp.walk(loop)):  # stops at the first one it took: nothing before it to lose
                    continue
                names = [(c, names_called(c)) for c in s.calls if c.owner is fn]
                gives = any((classify(c, name) or ("",))[0] in ("item+", "money+") or GIVES_BACK.search(name) for b in body for c in _calls(b) for name in (names_called(c),))
                looks = any(c.line < loop.line and (HAS.search(name) or LOOKS.search(re.split(r"[.:]", name)[-1])) for c, name in names)
                if not gives and not looks:
                    said = s.f.text[call.a:call.args[0].a].rstrip("( ") if call.args else names_called(call)
                    ctx.report("TAKE-HALF", s.rel, call.line, f"when this fails for the second thing, the first one {said} took is lost",
                               "look first whether everything is there, in a loop of its own, or give back what was taken before you return")
