"""Natives called with the wrong values, on the wrong side or for nothing."""
from __future__ import annotations

from .. import luaparse as lp
from .. import natives
from ..flow_sides import natives_named
from ..repair import said, swap
from . import checker, rule
from .scripts import once, scripts_of

rule("NATIVE-ARGS", "error", "A native is called with arguments it cannot take",
     "Natives do not check their arguments: a missing one becomes 0, a string where a number belongs becomes garbage, a table raises `invalid table argument`.")
rule("NATIVE-FLOAT", "error", "A whole number where the native reads a float, or the other way round",
     "Lua keeps 90 and 90.0 apart and the bits are passed as they are: a float parameter reads 90 as 1.3e-43, which is 0, and a whole-number"
     " parameter reads 200.0 as 1128792064. -1 becomes NaN. `/` always gives a float, 400 / 2 included. Only use_experimental_fxv2_oal converts.")
rule("BOOL-COMPARE", "error", "The result of a BOOL native is compared with true",
     "BOOL natives return false or the number 1, so `== true` never holds and `~= true` always does.")
rule("BOOL-OUT", "error", "A BOOL that comes back as an extra result is used as a condition",
     "Extra results are numbers, 0 or 1, and 0 counts as true in Lua: the branch always runs.")


# ---- native calls ----------------------------------------------------------------------------------------------------------------------

WHOLE = {"int", "long", "Entity", "Ped", "Vehicle", "Object", "Player", "Blip", "Cam", "Pickup", "ScrHandle"}
NUMERIC = WHOLE | {"float"}
NEEDED = {"Entity", "Ped", "Vehicle", "Object", "Player", "Blip", "Cam", "func"}  # 0 and nil are usual values for the other types


@checker
def native_calls(ctx):
    report = once(ctx)
    oal = "use_experimental_fxv2_oal" in ctx.manifest.meta
    for side, s in scripts_of(ctx):
        for c in s.calls:
            if c.k != "Call" or c.fn.k != "Name" or c.fn.decl or any(c.fn.name in x.globals for x in side.scripts):
                continue
            rows = [r for r in natives_named(c.fn.name) if side.name[0] in r["s"]]
            if not rows:
                continue
            verdicts = [arguments(c, r, oal, s.f.text) for r in rows]
            if all(verdicts):
                id, message, fix, *change = verdicts[0]
                soft = id == "NATIVE-ARGS" and "missing" in message or "`playbackRate`" in message  # -1 there is common and does no visible harm
                report(id, s, c.line, message, fix, "warning" if soft else None, edit=[swap(s, *change)] if change else None, safe=True)
        if not oal:
            bools(side, s, report)


def arguments(c, row, oal, text: str) -> tuple | None:
    """(rule, message, fix) for the first argument that is wrong, and where the repair is exact the node and what to write there."""
    want = natives.split(row)[0]
    name, given = c.fn.name, c.args
    at = 0
    for i, a in enumerate(given):
        if at >= len(want):
            return None  # surplus values are dropped, which is harmless
        pname, ptype = want[at][0], want[at][1]
        if a.k == "Table" and ptype not in ("object", "Any", "func"):
            return "NATIVE-ARGS", f"{name}: `{pname}` is a {_plain(ptype)}, not a table", f"-- {natives.signature(row)}"
        if a.k == "Str" and ptype in NUMERIC:
            return "NATIVE-ARGS", f"{name}: `{pname}` is a {_plain(ptype)}, not text", f"-- {natives.signature(row)}"
        if a.k == "Func" and ptype not in ("func", "Any", "object"):
            return "NATIVE-ARGS", f"{name}: `{pname}` is a {_plain(ptype)}, not a function", f"-- {natives.signature(row)}"
        whole = a.e if a.k == "Un" and a.op == "-" else a
        if ptype == "float" and whole.k == "Num" and whole.isint and whole.value != 0 and not oal:
            sign = "-" if whole is not a else ""
            return "NATIVE-FLOAT", f"{name}: `{pname}` is a float, {sign}{whole.value} arrives as {'NaN' if sign else '0'}", f"{sign}{whole.value}.0", a, f"{sign}{whole.value}.0"
        if ptype in WHOLE and not oal:
            share = a.decl.value if a.k == "Name" and a.decl and a.decl.kind == "local" and not a.decl.writes and a.decl.value is not None else a
            if whole.k == "Num" and not whole.isint and whole.value != 0:
                return "NATIVE-FLOAT", f"{name}: `{pname}` is a whole number, {whole.value} arrives as a huge one", f"{int(whole.value)}", whole, f"{int(whole.value)}"
            if share.k == "Bin" and share.op == "/":
                return "NATIVE-FLOAT", f"{name}: `{pname}` is a whole number, and / always gives a float, which arrives as a huge number", f"math.floor({lp.dotted(a) or 'a / b'})", \
                    a, f"math.floor({text[a.a:a.b]})"
        if oal and ptype == "float" and a.k == "Call" and lp.callee(a) in ("vector3", "vec3", "vector2", "vec2", "GetEntityCoords"):
            return "NATIVE-ARGS", f"{name}: with use_experimental_fxv2_oal a vector is not split into x, y, z and arrives as 0", "pass v.x, v.y, v.z"
        spread = i == len(given) - 1 and a.k in ("Call", "Method", "Vararg")
        if spread or ptype in ("float", "Vector3") and a.k not in ("Num", "Un") and not _scalar(a):
            return None  # may be a vector or several results; positions are unknown from here on
        at += 1
    missing = [p for p in want[at:] if p[1] in NEEDED or not given and p[1] in ("Hash", "char*")][:1]
    if missing and at < len(want):
        return "NATIVE-ARGS", f"{name}: `{missing[0][0]}` is missing and becomes 0", f"-- {natives.signature(row)}"
    return None


def _scalar(a) -> bool:
    return a.k == "Index" and a.key.k == "Str" and a.key.value in ("x", "y", "z", "w", "h", "heading", "r", "g", "b", "a") or a.k == "Bin" and (_scalar(a.l) or a.l.k == "Num")


def _plain(t: str) -> str:
    return {"char*": "string", "BOOL": "boolean", "Hash": "model name or hash", "int": "whole number", "float": "number", "func": "function"}.get(t, t)


def bools(side, s, report):
    def result(n, i=0):
        """(native row, its out-parameter) when this expression is result number i of a native."""
        if n.k != "Call" or n.fn.k != "Name" or n.fn.decl or any(n.fn.name in x.globals for x in side.scripts):
            return None
        rows = [r for r in natives_named(n.fn.name) if side.name[0] in r["s"]]
        if len(rows) != 1:
            return None
        if i == 0:
            return (rows[0], None) if rows[0]["r"] == "BOOL" else None
        outs = natives.split(rows[0])[1]
        outs = outs[i - 1:] if rows[0]["r"] != "void" else outs[i:]
        return (rows[0], outs[0]) if outs and outs[0][1].rstrip("*") == "BOOL" else None

    outs = {}
    for n in s.nodes:
        if n.k == "Local" and n.values and n.values[-1].k == "Call":
            first = len(n.values) - 1
            for i, d in enumerate(n.decls[first:]):
                hit = result(n.values[-1], i)
                if hit and not d.writes:
                    outs[id(d)] = (n.values[-1].fn.name, i)
    for n in s.nodes:
        if n.k == "Bin" and n.op in ("==", "~=") and (n.r.k == "True" or n.l.k == "True"):
            v = n.l if n.r.k == "True" else n.r
            if _also_number(n, v, s.f.text):
                continue
            direct = result(v)
            held = outs.get(id(v.decl)) if v.k == "Name" and v.decl else None
            if direct or held:
                name = v.fn.name if direct else held[0]
                report("BOOL-COMPARE", s, n.line, f"{name} gives false or 1, so `{n.op} true` is {'never' if n.op == '==' else 'always'} true",
                       ("not " if n.op == "~=" else "") + (lp.dotted(v.fn) + "(...)" if direct else v.name) if not held or held[1] == 0 else f"{v.name} {n.op} 1",
                       edit=[swap(s, n, ("not " if n.op == "~=" else "") + said(s, v) if not held or held[1] == 0 else f"{v.name} {n.op} 1")], safe=True)
        elif n.k == "Name" and n.decl and id(n.decl) in outs and outs[id(n.decl)][1] > 0 and _condition(n):
            report("BOOL-OUT", s, n.line, f"`{n.name}` from {outs[id(n.decl)][0]} is 0 or 1, and 0 counts as true", f"{n.name} == 1", safe=True,
                   edit=[swap(s, n.up, f"{n.name} ~= 1") if n.up.k == "Un" else swap(s, n, f"{n.name} == 1")])


def _also_number(n, v, text: str) -> bool:
    """`hit == 1 or hit == true`: the same condition asks for the number too, so it holds for both."""
    top = n
    while top.up is not None and (top.up.k == "Paren" or top.up.k == "Bin" and top.up.op in ("and", "or")):
        top = top.up
    return any(
        x.k == "Bin" and x.op in ("==", "~=") and "Num" in (x.l.k, x.r.k) and text[v.a : v.b] in (text[x.l.a : x.l.b], text[x.r.a : x.r.b])
        for x in lp.walk(top)
    )


def _condition(n) -> bool:
    up = n.up
    if up.k == "If":
        return any(c is n for c, _ in up.clauses)
    return up.k in ("While", "Repeat") and up.cond is n or up.k == "Un" and up.op == "not" or up.k == "Bin" and up.op in ("and", "or") and (up.l is n or _condition(up))
