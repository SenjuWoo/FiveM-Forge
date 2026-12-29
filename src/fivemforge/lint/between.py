"""Exports, files and dependencies between resources."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow import Code
from ..flow_scripts import function_of, names_called
from ..repair import said, swap
from . import checker, rule
from .names import _tested
from .scripts import once, scripts_of

rule("EXPORT-DOT", "error", "exports.x.y(...) loses its first argument", "In Lua an export is a method: the value before the colon is dropped by the proxy.")
rule("EXPORT-NIL", "error", "An export or callback returns nil before another value",
     "Several results arrive whole, only what stands behind a nil is lost: `return nil, 'reason'` arrives as nothing, `true, nil, 'x'` as true. Return false, 'reason' or a table.")
rule("LATE-GLOBAL", "warning", "A file reads a global that an earlier file sets only after waiting",
     "Wait and .await work at the top level of a file, but while it waits the next file of the manifest already starts.")
rule("CALLBACK-TYPE", "warning", "A callback from another resource is rejected by its type",
     "A function that crosses a resource border arrives as a callable table, so type(cb) == 'function' is false.")
rule("THREAD-ARGS", "warning", "A function that takes arguments is handed to SetTimeout or CreateThread as it is",
     "The scheduler calls it with one argument, a number of its own: SetTimeout(500, close) runs close(17). The first parameter holds that number and the others are nil.")


# ---- between resources -----------------------------------------------------------------------------------------------------------------

def _with_colon(s, c) -> dict:
    """exports.shop.buy(...) as exports.shop:buy(...)"""
    at = s.f.text.index(".", c.fn.obj.b) if c.fn.key.k == "Str" and s.f.text[c.fn.obj.b:c.fn.b].lstrip()[:1] == "." else c.fn.obj.b
    return {"file": s.rel, "a": at, "b": at + (s.f.text[at] == "."), "new": ":"}


@checker
def exports_used(ctx):
    report = once(ctx)
    for side, s in scripts_of(ctx):
        for c in s.calls:
            fn = c.fn if c.k == "Call" else None
            if fn is not None and fn.k == "Index" and fn.obj.k == "Index" and fn.obj.obj.k == "Name" and fn.obj.obj.name == "exports" and not fn.obj.obj.decl:
                filler = c.args and (c.args[0].k == "Nil" or fn.key.k != "Str" and c.args[0].k in ("Num", "False", "True", "Str"))  # exports[r][f](0, x) knows
                if c.args and not filler and not (c.args[0].k == "Index" and lp.dotted(c.args[0]) == lp.dotted(fn.obj)):
                    owner = fn.obj.key.value if fn.obj.key.k == "Str" else "resource"
                    what = f"exports.{owner}" if re.fullmatch(r"[A-Za-z_]\w*", str(owner)) else f"exports['{owner}']"
                    name = fn.key.value if fn.key.k == "Str" else "name"
                    report("EXPORT-DOT", s, c.line, f"{what}.{name}(...) drops its first argument", f"{what}:{name}(...)", edit=[_with_colon(s, c)], safe=True)
            if c.k == "Call" and lp.callee(c) == "exports" and len(c.args) > 1:
                holes = {
                    (at.rel, n.line): (n.owner is not f, at, lost)
                    for f, at in side.resolve(c.args[1], s)
                    for at, n in _returns(side, at, f)
                    if (lost := _lost(n.values))
                }
                if holes:
                    first = min(holes, key=lambda x: (holes[x][0], x))  # its own return before one of a function it hands over to
                    name, (_, at, lost) = side.text(c.args[0], s) or "\0", holes[first]
                    rest = [str(line) if rel == at.rel else f"{rel}:{line}" for rel, line in sorted(holes) if (rel, line) != first]
                    keeps = 0 if lost == "nothing" else 1
                    read, where = _values_read(ctx.run).get((ctx.name, name), (0, ""))
                    lines = f" (also line{'s' if len(rest) > 1 else ''} {', '.join(rest[:8])}{', ...' if len(rest) > 8 else ''})" if rest else ""
                    who = f"{where} reads {read} values and gets nil" if read > keeps + 1 else "no caller in this folder reads more than that"
                    report(
                        "EXPORT-NIL",
                        at,
                        first[1],
                        f"callers in other resources get {lost} from this return of '{name}'{lines}; {who}".replace("\0", "*"),
                        "return false, ...",
                        None if read > keeps + 1 else "info",
                    )
        for n in s.nodes:
            if n.k == "Bin" and n.op in ("==", "~=") and n.r.k == "Str" and n.r.value == "function" and n.l.k == "Call" and lp.callee(n.l) == "type" and n.l.args:
                a = n.l.args[0]
                if a.k == "Name" and a.decl and a.decl.kind == "param" and _exported(side, s, n.owner) and not re.search(rf"type\(\s*{a.name}\s*\)\s*[~=]=\s*['\"]table|\btable\b.*{a.name}", s.f.text):
                    report("CALLBACK-TYPE", s, n.line, f"`{a.name}` is a table when another resource passes it", f"type({a.name}) == 'function' or type({a.name}) == 'table'")


def _returns(side, s, fn, depth: int = 0) -> list[tuple]:
    """(script, return) of a function and of the functions it hands over to with `return other(...)`."""
    out = []
    for n in s.nodes:
        if n.k == "Return" and n.owner is fn:
            out.append((s, n))
            if len(n.values) == 1 and n.values[0].k in ("Call", "Method") and depth < 3:
                out += [x for f, at in side.resolve(function_of(n.values[0]), s) if f is not fn for x in _returns(side, at, f, depth + 1)]
    return out


def _values_read(run) -> dict[tuple, tuple[int, str]]:
    """{(resource, export): (most values a caller in the scanned folder reads, where)}"""
    if "_values_read" not in run.__dict__:
        out = run.__dict__["_values_read"] = {}
        code = Code.of(run)
        for res in run.resources:
            for side in (code.side(res, "server"), code.side(res, "client")):
                for s in side.scripts:
                    for c in s.calls:
                        base = names_called(c) if c.k == "Method" else ""
                        up = c.up
                        if not base.startswith("exports.") or up.k not in ("Local", "Assign") or up.values[-1] is not c:
                            continue
                        owner, _, name = base[8:].rpartition(":")
                        count = len(up.decls if up.k == "Local" else up.targets) - len(up.values) + 1
                        if count > out.get((owner, name), (0, ""))[0]:
                            out[owner, name] = (count, f"{res.name}/{s.rel}:{c.line}")
    return run.__dict__["_values_read"]


def _lost(values) -> str:
    """What is left of a result list with a nil in it; from four values on the border can lie behind the hole."""
    nil = [v.k == "Nil" for v in values]
    if len(nil) in (2, 3) and nil[0] and not all(nil):
        return "nothing"
    return "only the first value" if len(nil) == 3 and nil[1] and not nil[2] else ""


@checker
def order(ctx):
    """A file that waits at its top level lets the next file start before it is done."""
    code = Code.of(ctx.run)
    for name in ("server", "client"):
        side = code.side(ctx.res, name)
        late: dict[str, tuple] = {}
        for s in side.listed:
            for n in s.nodes:
                if n.k == "Name" and not n.decl and not n.write and n.name in late and n.owner.k == "Chunk" and not _tested(n) and n.name not in s.globals:
                    first, line, wait = late[n.name]
                    ctx.report("LATE-GLOBAL", s.rel, n.line, f"`{n.name}` is set in {first.rel}:{line} after that file waits (line {wait}), so it is still nil here",
                               "read it inside a function that runs later, or set it before the wait")
            waits = [c.line for c in s.calls if c.owner.k == "Chunk" and side.call_yields(c, s) == 2]
            if waits:
                for n in s.nodes:
                    if n.k == "Name" and n.write and not n.decl and n.owner.k == "Chunk" and n.line >= min(waits) and not any(n.name in x.globals for x in side.scripts if x is not s):
                        late.setdefault(n.name, (s, n.line, min(waits)))


def _exported(side, s, fn) -> bool:
    return any(lp.callee(c) == "exports" and len(c.args) > 1 and any(f is fn for f, _ in side.resolve(c.args[1], s)) for x in side.scripts for c in x.calls)


STARTS = {f"{prefix}{name}": at for prefix in ("", "Citizen.") for name, at in (("CreateThread", 0), ("CreateThreadNow", 0), ("SetTimeout", 1))}


@checker
def thread_arguments(ctx):
    report = once(ctx)
    for side, s in scripts_of(ctx):
        for c in s.calls:
            name = lp.callee(c)
            if name not in STARTS or len(c.args) <= STARTS[name] or (given := c.args[STARTS[name]]).k == "Func":
                continue
            for f, _ in side.resolve(given, s):
                takes = [p.name for p in f.params if not p.name.startswith("_")]
                if takes:
                    what = lp.dotted(given) or "the function"
                    before = "" if name.endswith(("Thread", "Now")) else "ms, "
                    report("THREAD-ARGS", s, c.line, f"the scheduler calls {what} with a number of its own as `{takes[0]}`" + (f", and nil for {', '.join(takes[1:])}" if takes[1:] else ""),
                           f"{name}({before}function() {what}(...) end)", edit=[swap(s, given, f"function() {said(s, given)}() end")])
