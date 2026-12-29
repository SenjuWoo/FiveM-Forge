"""Values of the wrong kind: a text against a number, a vector3 against a vector4, true inside a text. kinds.py says what a value is."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..kinds import NUMBERS, VECTORS, Kinds, lacks
from ..repair import after, said, swap, respelled
from . import checker, rule
from .logic import PLACE, literal
from .scripts import once, scripts_of

rule("KIND-COMPARE", "error", "Two values that can never be equal are compared",
     "A text and a number are never equal in Lua, not even '5' and 5, and nothing says so: the branch is dead. GetPlayers() and the words behind a "
     "command are texts, source and models are numbers, a convar is a text also when it says true.")
rule("KIND-ORDER", "error", "A text is compared with a number by < or >", "Lua raises `attempt to compare number with string`. The words behind a command are texts.")
rule("KIND-JOIN", "error", "A value that cannot be put into a text", "`..` takes texts, numbers and vectors. true, false, nil and tables raise `attempt to concatenate`.")
rule("VECTOR-MIX", "error", "Two vectors of different length in one calculation",
     "A vector3 minus a vector4 raises an error. A place with a heading is a vector4: take its .xyz for the distance.")
rule("VECTOR-WRITE", "error", "A part of a vector is changed", "Vectors are values like numbers: `v.z = 5` raises `attempt to mutate a vector value`. Make a new one.")
rule("VECTOR-PART", "error", "A vector is asked for a part it does not have", "A vector3 has x, y and z. Its .w is nil, so a heading has to come from a vector4.")
rule("FORMAT-WHOLE", "error", "%d gets a number with a fraction",
     "`%d` raises `number has no integer representation` for 3.5. Distances and coordinates nearly always have a fraction.")
rule("OR-VALUE", "error", "A condition with `or` and a bare value is always true",
     "`job == 'police' or 'ambulance'` asks whether the text 'ambulance' is there, and it always is. The comparison has to be written twice.")
rule("HEALTH-RANGE", "warning", "The health of a ped is read as if it began at 0",
     "A ped has 100 to 200 points and is dead below 101. Half of it is 50 % for a dead player and 100 % for a healthy one.")
rule("PLATE-LONG", "warning", "A number plate with more than eight characters", "The game keeps eight and drops the rest, so the text that is looked up later is another one.")

WORD = {"number": "a number", "way": "a number", "share": "a number", "text": "a text", "bool": "true or false", "table": "a table", "func": "a function"}


def value_of(n):
    """What a local that is set once stands for."""
    n = bare(n)
    while n.k == "Name" and n.decl and n.decl.kind == "local" and not n.decl.writes and n.decl.value is not None:
        n = bare(n.decl.value)
    return n


def shown(s, n, limit: int = 50) -> str:
    text = " ".join(s.f.text[n.a:n.b].split())
    return text if len(text) <= limit else text[:limit - 3] + "..."


def bare(n):
    while n.k == "Paren":
        n = n.e
    return n


@checker
def kinds_of_values(ctx):
    report = once(ctx)
    for side, s in scripts_of(ctx):
        kinds = Kinds.of(side)
        for n in s.nodes:
            if n.k == "Bin":
                _pair(kinds, s, n, report)
            elif n.k == "Assign":
                for t in n.targets:
                    if t.k == "Index" and (base := kinds.kind(t.obj, s)) in VECTORS and t.key.k == "Str":
                        parts = ", ".join("..." if p == t.key.value else f"{shown(s, t.obj)}.{p}" for p in "xyzw"[:int(base[3])])
                        report("VECTOR-WRITE", s, n.line, f"`{shown(s, t)}` cannot be set: a {name(base)} does not change", f"{shown(s, t.obj)} = {name(base)}({parts})")
            elif n.k == "Index" and n.key.k == "Str" and not (n.up.k == "Assign" and any(t is n for t in n.up.targets)):
                base = kinds.kind(n.obj, s)
                if base in VECTORS and lacks(base, n.key.value) and not _has_default(n):
                    report("VECTOR-PART", s, n.line, f"`{shown(s, n)}` is nil: `{shown(s, n.obj)}` is a {name(base)}",
                           "make it a vector4(x, y, z, heading) where it is written, and read .w" if n.key.value in ("w", "h", "heading") else f"a {name(base)} has {', '.join('xyzw'[:int(base[3])])}")
            elif n.k in ("Call", "Method"):
                _format(kinds, s, n, report)
                _plate(s, n, report)


def name(kind: str) -> str:
    return f"vector{kind[3]}"


def _has_default(n) -> bool:
    """`spot.w or 0.0`, `if spot.w then`: the code knows it may be missing."""
    up = n.up
    while up.k == "Paren":
        n, up = up, up.up
    return up.k == "Bin" and up.op in ("or", "and", "==", "~=") or up.k in ("If", "While") or up.k == "Un" and up.op == "not"


def _pair(kinds, s, n, report) -> None:
    op = n.op
    if op == "or":
        return _or_value(s, n, report)
    if op not in ("==", "~=", "<", ">", "<=", ">=", "..", "+", "-"):
        if op == "/" and not n.r.k == "Paren" and n.r.k == "Num" and n.r.value in (2, 200):
            _health(kinds, s, n, report)
        return
    a, b = kinds.kind(n.l, s), kinds.kind(n.r, s)
    if op in ("<", ">", "<=", ">="):
        for x, y in ((n.l, b), (n.r, a)):
            given = value_of(x)
            if y == "number" and given.k == "Bin" and given.op == "or" and kinds.kind(given.l, s) == "text" and kinds.kind(given.r, s) == "number":
                return report("KIND-ORDER", s, n.line, f"`{shown(s, x)}` is a text as soon as {shown(s, given.l)} is given: comparing it with a number raises an error",
                              f"tonumber({shown(s, given.l)}) or {shown(s, given.r)}", edit=[swap(s, given.l, f"tonumber({said(s, given.l)})")], safe=True)
    if op == "..":
        for x, kind in ((n.l, a), (n.r, b)):
            if kind in ("bool", "table", "func") or bare(x).k == "Nil":
                what = "nil" if bare(x).k == "Nil" else WORD[kind]
                fix = f"tostring({shown(s, x)})" if kind == "bool" else f"json.encode({shown(s, x)})" if kind == "table" else "a text or a number"
                report("KIND-JOIN", s, x.line, f"`{shown(s, x)}` is {what}, and `..` raises an error for it", fix,
                       edit=[swap(s, x, {"bool": "tostring({})", "table": "json.encode({})"}[kind].format(said(s, x)))] if kind in ("bool", "table") else None, safe=kind == "bool")
        return
    if a is None or b is None:
        return
    if op in ("+", "-"):
        if a in VECTORS and b in VECTORS and a != b:
            long, short = (n.l, b) if a > b else (n.r, a)
            fix = f"{shown(s, long)}.{'xyzw'[:int(short[3])]}" if bare(long).k in ("Name", "Index") else f"take only {', '.join('xyzw'[:int(short[3])])} of the longer one"
            report("VECTOR-MIX", s, n.line, f"`{shown(s, n.l)}` is a {name(a)} and `{shown(s, n.r)}` a {name(b)}: this raises an error", fix,
                   edit=[after(s, long, f".{'xyzw'[:int(short[3])]}")] if long.k in ("Name", "Index") else None, safe=True)
        return
    left, right = ("number" if x in NUMBERS else x for x in (a, b))
    if left == right or op in ("==", "~=") and ("func" in (left, right) or _setting(kinds, s, n.l) or _setting(kinds, s, n.r)):
        return
    if op in ("==", "~="):
        report("KIND-COMPARE", s, n.line, f"`{shown(s, n.l)}` is {word(left)} and `{shown(s, n.r)}` {word(right)}: they are {'never equal' if op == '==' else 'always different'}",
               meant := _made_equal(kinds, s, n, left, right), edit=[swap(s, n, meant)] if "..." not in meant and n.op in meant else None)
    elif {left, right} == {"text", "number"}:
        text = n.l if left == "text" else n.r
        report("KIND-ORDER", s, n.line, f"`{shown(s, text)}` is a text: comparing it with a number raises an error", f"(tonumber({shown(s, text)}) or 0)",
               edit=[swap(s, text, f"(tonumber({said(s, text)}) or 0)")], safe=True)


def _setting(kinds, s, n) -> bool:
    """`Config.Livery ~= false`: what stands in a config today can be something else tomorrow."""
    n = bare(n)
    return n.k == "Index" and not kinds.words(n.obj, s) and kinds.kind(n.obj, s) not in VECTORS or n.k == "Name" and n.decl is None and n.name != "source"


def word(kind: str) -> str:
    return WORD.get(kind) or f"a {name(kind)}"


def _made_equal(kinds, s, n, left: str, right: str) -> str:
    """The comparison the author meant."""
    a, b = bare(n.l), bare(n.r)
    if {left, right} == {"text", "bool"}:
        const, other = (a, n.r) if left == "bool" else (b, n.l)
        if const.k in ("True", "False"):
            return f"{shown(s, other)} {n.op} '{'true' if const.k == 'True' else 'false'}'"
        return f"tostring({shown(s, n.l if left == 'bool' else n.r)})"
    if {left, right} == {"text", "number"}:
        text, number = (a, b) if left == "text" else (b, a)
        if text.k == "Str" and re.fullmatch(r"-?\d+(\.\d+)?", text.value):
            return f"{shown(s, number)} {n.op} {text.value}"
        if text.k == "Str":
            row = kinds.native(number) if number.k == "Call" else None
            if row and row["r"] == "Hash" or re.search(r"model|hash", shown(s, number), re.I):
                return f"{shown(s, number)} {n.op} `{text.value}`"
            return f"tostring({shown(s, number)}) {n.op} '{text.value}'"
        return f"tonumber({shown(s, text)}) {n.op} {shown(s, number)}"
    return "compare two values of one kind"


def _or_value(s, n, report) -> None:
    """`if job == 'police' or 'ambulance' then`"""
    first, last = bare(n.l), bare(n.r)
    if last.k not in ("Str", "Num", "Hash") or not _asked(n):
        return
    while first.k == "Bin" and first.op == "or":
        first = bare(first.r)
    if first.k != "Bin" or first.op not in ("==", "~="):
        return
    meant = f"{shown(s, first.l)} {first.op} {shown(s, last)}"
    joiner = "or" if first.op == "==" else "and"
    report("OR-VALUE", s, n.line, f"`or {shown(s, last)}` makes this condition true every time", f"{shown(s, first)} {joiner} {meant}", safe=True,
           edit=[swap(s, n.r, f"{said(s, first.l)} == {said(s, last)}")] if joiner == "or" else [swap(s, n, f"{said(s, first)} and {said(s, first.l)} ~= {said(s, last)}")] if bare(n.l) is first else None)


def _asked(n) -> bool:
    """The expression decides whether something runs."""
    up = n.up
    while up.k in ("Paren", "Bin") and (up.k == "Paren" or up.op in ("and", "or")) or up.k == "Un" and up.op == "not":
        n, up = up, up.up
    return up.k == "If" and any(c is n for c, _ in up.clauses) or up.k in ("While", "Repeat") and up.cond is n


def _format(kinds, s, c, report) -> None:
    if c.k == "Method" and c.name == "format":
        text, values = literal(c.obj), c.args
    elif c.k == "Call" and lp.callee(c) == "string.format" and c.args:
        text, values = literal(c.args[0]), c.args[1:]
    else:
        return
    for m, v in zip([m for m in PLACE.finditer(text or "") if m[2] != "%"], values):
        kind = kinds.kind(v, s) if m[2] in "dixX" else None
        exact = bare(v)
        if kind == "way" or exact.k == "Index" and exact.key.k == "Str" and kinds.kind(exact.obj, s) in VECTORS and kind == "number":
            report("FORMAT-WHOLE", s, c.line, f"`{shown(s, v)}` has a fraction, and `%{m[1]}{m[2]}` raises an error for it", f"math.floor({shown(s, v)})",
                   edit=[swap(s, v, f"math.floor({said(s, v)})")], safe=True)
        elif kind == "share":
            report("FORMAT-WHOLE", s, c.line, f"`{shown(s, v)}` is a division: `%{m[1]}{m[2]}` raises an error whenever something is left over",
                   f"math.floor({shown(s, v)})", "warning", edit=[swap(s, v, f"math.floor({said(s, v)})")], safe=True)


def _health(kinds, s, n, report) -> None:
    left = bare(n.l)
    if left.k == "Name" and left.decl and left.decl.kind == "local" and not left.decl.writes and left.decl.value is not None:
        left = bare(left.decl.value)
    if left.k != "Call" or lp.callee(left) != "GetEntityHealth" or not left.args:
        return
    who = left.args[0]
    if who.k == "Name" and who.decl and who.decl.kind == "local" and who.decl.value is not None:
        who = who.decl.value
    if who.k == "Call" and lp.callee(who) in ("PlayerPedId", "GetPlayerPed") or lp.dotted(who) == "cache.ped":
        report("HEALTH-RANGE", s, n.line, "a healthy player has 200 points and a dead one 100, so this is never below 50 %",
               f"({shown(s, bare(n.l))} - 100)" + (" / 100" if n.r.value == 200 else ""))


def _plate(s, c, report) -> None:
    if lp.callee(c) == "SetVehicleNumberPlateText" and len(c.args) > 1:
        text = literal(c.args[1])
        if text is not None and len(text) > 8:
            report("PLATE-LONG", s, c.line, f"'{text}' has {len(text)} characters, the car gets '{text[:8]}'", f"'{text[:8]}'", edit=[respelled(s, c.args[1], text[:8])] if c.args[1].k == "Str" else None, safe=True)
