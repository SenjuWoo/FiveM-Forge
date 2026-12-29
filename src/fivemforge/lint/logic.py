"""Lua that runs and says something else than its author meant: format strings, `a and b or c`, work after a wait while the resource stops."""

from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow import Code
from ..flow_scripts import function_of, names_called
from . import checker, rule
from .scripts import once, scripts_of
from .stopping import STOP

rule(
    "FORMAT-ARGS",
    "error",
    "A format string gets another number of values than it has places",
    "With a value too few string.format raises `bad argument #2 to 'format' (no value)`; one too many never shows: a name or an amount is missing.",
)
rule(
    "AND-OR",
    "info",
    "`a and b or c` gives c when b is false",
    "It is no if-then-else: with a middle that can be false the last part wins, so a setting that is switched off comes back on.",
)
rule(
    "STOP-WAIT",
    "warning",
    "Work after a wait while the resource stops",
    "The handler of onResourceStop runs until its first wait. Then the resource is gone: of a loop with an .await only the first round is saved.",
)

rule(
    "SELF-RESTART",
    "error",
    "A resource stops or restarts itself",
    "The commands restart, stop and ensure tear the script down while it still runs, which can end the whole server (citizenfx/fivem 1421). StopResource refuses it: false, and nothing happens.",
)

LOG = re.compile(r"(?:^|\.)(?:print|log|logger|trace|warn|error)(?:\.|$)", re.I)
PLACE = re.compile(r"%([-+ #0]*\d*(?:\.\d*)?)(.?)", re.S)


def literal(n) -> str | None:
    """The text of a string that stands in the code, joined with `..` or not."""
    while n.k == "Paren":
        n = n.e
    if n.k == "Str":
        return n.value
    if n.k == "Bin" and n.op == "..":
        left, right = literal(n.l), literal(n.r)
        return left + right if left is not None and right is not None else None
    return None


@checker
def formats(ctx):
    report = once(ctx)
    for _, s in scripts_of(ctx):
        for c in s.calls:
            if c.k == "Method" and c.name == "format":
                text, values = literal(c.obj), c.args
            elif c.k == "Call" and lp.callee(c) == "string.format" and c.args:
                text, values = literal(c.args[0]), c.args[1:]
            else:
                continue
            if text is None or values and values[-1].k in ("Call", "Method", "Vararg"):
                continue
            places = [m[2] for m in PLACE.finditer(text) if m[2] != "%"]
            odd = [x for x in places if x not in tuple("aAcdeEfgGiopqsuxX")]
            if odd:
                report("FORMAT-ARGS", s, c.line, f"`%{odd[0]}` is no place for a value and raises `invalid conversion`", "%% for a percent sign")
            elif len(values) < len(places):
                report(
                    "FORMAT-ARGS",
                    s,
                    c.line,
                    f"the text has {len(places)} places for values and gets {len(values)}: this raises an error",
                    f"add the missing value{'s' if len(places) - len(values) > 1 else ''}, or write %% for a percent sign",
                )
            elif len(values) > len(places):
                extra = values[len(places)]
                name = lp.dotted(extra)
                report(
                    "FORMAT-ARGS",
                    s,
                    c.line,
                    f"the text has {len(places)} place{'' if len(places) == 1 else 's'} for values and gets {len(values)}"
                    + (f": {name} never shows" if name else ""),
                    "add %s where it belongs, or drop the value",
                    "warning",
                )


@checker
def and_or(ctx):
    report = once(ctx)
    for _, s in scripts_of(ctx):
        for n in s.nodes:
            if n.k != "Bin" or n.op != "or" or n.l.k != "Bin" or n.l.op != "and":
                continue
            test, middle, last = n.l.l, n.l.r, n.r
            while middle.k == "Paren":
                middle = middle.e
            if last.k in ("False", "Nil"):
                if middle.k in ("False", "Nil") and middle.k != last.k:  # the slip for a value that is false or missing
                    asked, word = " ".join(s.f.text[test.a:test.b].split()), "nil" if last.k == "Nil" else "false"
                    asked, other = asked if len(asked) < 60 else "...", "false" if word == "nil" else "nil"
                    report("AND-OR", s, n.line, f"this is always {word}", f"local value = {word}; if {asked} then value = {other} end", "warning")
                continue
            if middle.k in ("False", "Nil") and last.k != "Bin":
                word = "nil" if middle.k == "Nil" else "false"
                asked, rest = " ".join(s.f.text[test.a:test.b].split()), " ".join(s.f.text[last.a:last.b].split())
                asked = asked if test.k in ("Name", "Index", "Call", "Method", "Paren") else f"({asked})"
                turned = f"not {asked} and {rest}" + " or nil" * (word == "nil")
                report(
                    "AND-OR",
                    s,
                    n.line,
                    f"the middle is {word}, so this always gives the last part",
                    turned if len(turned) < 120 else "turn the test around: not (...) and the last part" + " or nil" * (word == "nil"),
                    "warning",
                )
            elif middle.k == "Bin" and middle.op in ("==", "~=", "<", ">", "<=", ">=") and last.k in ("True", "Str", "Num", "Table"):
                report(
                    "AND-OR",
                    s,
                    n.line,
                    "when the comparison in the middle is false, this gives the last part",
                    "write it as if ... then ... else ... end",
                )
            elif (
                test.k == "Bin"
                and test.op == "~="
                and test.r.k == "Nil"
                and last.k not in ("Str", "Num", "Table", "Func")
                and _same(s, test.l, middle)
            ):
                name = s.f.text[middle.a : middle.b]
                report(
                    "AND-OR",
                    s,
                    n.line,
                    f"when {name} is false, this gives the last part",
                    f"local value = {name}; if value == nil then value = {s.f.text[last.a : last.b][:40]} end",
                )


def _same(s, a, b) -> bool:
    return a.k in ("Name", "Index") and s.f.text[a.a : a.b] == s.f.text[b.a : b.b]


@checker
def self_restart(ctx):
    report = once(ctx)

    def meant(n):
        """What stands behind brackets and a local that is set once."""
        while n.k == "Paren" or n.k == "Name" and n.decl and n.decl.kind == "local" and not n.decl.writes and n.decl.value is not None:
            n = n.e if n.k == "Paren" else n.decl.value
        return n

    def this(n) -> bool:
        n = meant(n)
        return n.k == "Call" and lp.callee(n) == "GetCurrentResourceName" or n.k == "Str" and n.value == ctx.res.name

    def command(n) -> bool:
        """'restart ' .. GetCurrentResourceName(), ('ensure %s'):format(GetCurrentResourceName())"""
        n = meant(n)
        if n.k == "Bin" and n.op == "..":
            return bool(re.fullmatch(r"\s*(?:restart|stop|ensure)\s+", literal(n.l) or "")) and this(n.r)
        if n.k == "Method" and n.name == "format" or n.k == "Call" and lp.callee(n) == "string.format":
            text, *values = [n.obj, *n.args] if n.k == "Method" else n.args or [n]
            return bool(re.fullmatch(r"\s*(?:restart|stop|ensure)\s+%s\s*", literal(text) or "")) and len(values) == 1 and this(values[0])
        return bool((m := re.fullmatch(r"\s*(?:restart|stop|ensure)\s+(\S+)\s*", literal(n) or "")) and m[1] == ctx.res.name)

    for side, s in scripts_of(ctx):
        if side is not Code.of(ctx.run).side(ctx.res, "server"):
            continue
        for c in s.calls:
            if c.k != "Call" or not c.args or not side.live(c, s):
                continue
            if lp.callee(c) == "ExecuteCommand" and command(c.args[0]):
                report("SELF-RESTART", s, c.line, "the resource is torn down while this script still runs: the server can crash",
                       "let another resource do it: TriggerEvent('<helper>:restart', GetCurrentResourceName()), and there after a Wait(0) StopResource and StartResource")
            elif lp.callee(c) == "StopResource" and this(c.args[0]):
                report("SELF-RESTART", s, c.line, "a resource cannot stop itself: this returns false and the script runs on",
                       "return before the work begins, or let another resource stop this one", "warning")


@checker
def stop_waits(ctx):
    code = Code.of(ctx.run)
    for name in ("server", "client"):
        side, seen = code.side(ctx.res, name), set()
        handled = code.names(ctx.res, name, "handler")
        for s, c in [x for t in STOP for x in handled.exact.get(t, []) if not isinstance(x[1], int)]:
            for f, at in side.resolve(c.args[1], s) if len(c.args) > 1 else []:
                if not f.params or not any(x.k == "Name" and x.decl is f.params[0] for x in lp.walk(f)):
                    continue  # it never asks who stops: a note about the others, or CLEANUP-NAME says so
                hit = _work_after_wait(side, at, f)
                if hit and (at.rel, hit[0].line) not in seen:
                    seen.add((at.rel, hit[0].line))
                    call, wait, loop = hit
                    what = names_called(call)
                    inside = f" ({names_called(wait)} in it)" if wait is not call else ""
                    message = f"{what} waits{inside} while the resource stops, " + (
                        "so only the first round of the loop runs" if loop else "so what comes after it never runs"
                    )
                    fix = (
                        "send the queries without waiting, MySQL.update(sql, values), or one query for all rows"
                        if "MySQL" in names_called(wait) or "oxmysql" in names_called(wait)
                        else "do it without waiting, or save earlier: on a change and every few minutes"
                    )
                    ctx.report("STOP-WAIT", at.rel, call.line, message, fix)


def _work_after_wait(side, s, fn, depth: int = 0, given: dict | None = None) -> tuple | None:
    """(call in this function, the call that waits, in a loop?) for the first wait with work behind it. `given`: parameters with a fixed value."""
    given = given or {}
    calls = [c for c in s.calls if c.owner is fn and _reached(c, fn, given)]
    for c in calls:
        if side.call_yields(c, s) != 2 or _for_another(c, fn):
            continue
        hits = side.resolve(function_of(c), s)
        inner = (
            [_work_after_wait(side, at, f, depth + 1, _passed(f, c, given)) for f, at in hits]
            if depth < 4
            else []
        )
        if hits and depth < 4 and not any(_waits(side, at, f, _passed(f, c, given)) for f, at in hits):
            continue
        deeper = next((x for x in inner if x), None)
        wait = deeper[1] if deeper else c
        loop = _in_loop(c, fn)
        if loop or deeper and deeper[2]:
            return c, wait, True
        if deeper or any(d.a >= c.b and not LOG.search(names_called(d)) and not _apart(c, d) for d in calls):
            return c, wait, False
    return None


def _waits(side, s, fn, given: dict, depth: int = 0) -> bool:
    """The function waits when it is called with these values."""
    for c in s.calls:
        if c.owner is fn and side.call_yields(c, s) == 2 and _reached(c, fn, given):
            hits = side.resolve(function_of(c), s)
            if (
                not hits
                or depth > 3
                or any(_waits(side, at, f, _passed(f, c, given), depth + 1) for f, at in hits)
            ):
                return True
    return False


def _passed(f, c, given: dict) -> dict:
    """What the parameters of f hold in this call: a missing argument is nil, unless a call or `...` at the end may bring it."""
    params = f.params[1:] if c.k == "Method" and f.params and f.params[0].name == "self" else f.params
    out = {id(p): _truth(a, given) for p, a in zip(params, c.args)}
    if not c.args or c.args[-1].k not in ("Call", "Method", "Vararg"):
        out |= {id(p): False for p in params[len(c.args):]}
    return out


def _truth(n, given: dict) -> bool | None:
    """Whether an expression holds, as far as constants and given parameters decide it."""
    if n.k in ("True", "False", "Nil"):
        return n.k == "True"
    if n.k == "Paren":
        return _truth(n.e, given)
    if n.k == "Name":
        return given.get(id(n.decl)) if n.decl and not n.decl.writes else None
    if n.k == "Un" and n.op == "not":
        inner = _truth(n.e, given)
        return None if inner is None else not inner
    if n.k == "Bin" and n.op in ("and", "or"):
        sides = (_truth(n.l, given), _truth(n.r, given))
        decides = n.op == "or"
        return decides if decides in sides else None if None in sides else not decides
    return None


def _reached(c, fn, given: dict) -> bool:
    """No branch around the call is closed, and no `if x then ... return end` above it ends the function first."""
    if not any(v is not None for v in given.values()):
        return True
    n = c
    while n.up is not None and n is not fn:
        up = n.up
        if up.k == "If":
            for cond, body in up.clauses:
                holds = _truth(cond, given)
                if any(x is n for x in body):
                    if holds is False:
                        return False
                    break
                if holds:
                    return cond is n
        elif isinstance(getattr(up, "body", None), list):
            for x in up.body:
                if x is n:
                    break
                if x.k == "If" and x.clauses[0][1] and x.clauses[0][1][-1].k == "Return" and _truth(x.clauses[0][0], given):
                    return False
        n = up
    return True


def _in_loop(n, fn) -> bool:
    """In a loop over things; `while not loaded do Wait(0) end` only waits."""
    while (n := n.up) is not None and n is not fn:
        if n.k in ("NumFor", "GenFor"):
            return True
    return False


def _for_another(c, fn) -> bool:
    """Behind a test that names a resource: that one stops, this one goes on."""
    n = c
    while (n := n.up) is not None and n is not fn:
        if n.k == "If" and any(x.k == "Bin" and x.op == "==" and "Str" in (x.l.k, x.r.k) for cond, _ in n.clauses for x in lp.walk(cond)):
            return True
    return False


def _apart(c, d) -> bool:
    """Two branches of one `if`: when the first runs, the second does not."""
    n, above = c, []
    while n is not None:
        above.append(n)
        n = n.up
    n = d
    while n is not None and n not in above:
        n = n.up
    if n is None or n.k != "If":
        return False
    bodies = [b for _, b in n.clauses] + ([n.orelse] if n.orelse else [])
    at = [next((i for i, b in enumerate(bodies) for x in b if x.a <= y.a < x.b), None) for y in (c, d)]
    return None not in at and at[0] != at[1]
