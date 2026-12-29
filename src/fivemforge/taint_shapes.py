"""Shapes of code the interpreter knows: a check written as a function, a latch, a clamp."""
from __future__ import annotations

import re
from dataclasses import replace
from functools import cache

from . import luaparse as lp
from .flow import Entry, params_of
from .flow_scripts import key_of
from .taint_values import NONE, V, holds

PARAMETER = re.compile(r"(\w+)`?\s*=\s*(?:`?\w+`?\s*([+-])\s*)?(?:\?|[@:]\w+)|\?()")
BAD = frozenset("/\\.;\"' \t\n")
_ASCII = frozenset(map(chr, range(128)))
_CLASSES = {"a": str.isalpha, "d": str.isdigit, "l": str.islower, "u": str.isupper, "w": str.isalnum, "s": str.isspace,
            "x": lambda c: c in "0123456789abcdefABCDEF",
            "p": lambda c: c.isprintable() and not c.isalnum() and c != " ", "c": lambda c: not c.isprintable(),
            "g": lambda c: c.isprintable() and c != " "}


def _class(c: str) -> frozenset:
    test = _CLASSES.get(c.lower())
    if not test:
        return frozenset(c)
    hits = frozenset(x for x in _ASCII if test(x))
    return _ASCII - hits if c.isupper() else hits


@cache
def _items(pat: str) -> tuple[bool, bool, tuple]:
    """(anchored at the start, at the end, ((characters, may repeat), ...)) of a Lua pattern."""
    start = pat.startswith("^")
    i, out, end = int(start), [], False
    while i < len(pat):
        c = pat[i]
        i += 1
        if c in "()":
            continue
        if c == "$" and i == len(pat):
            end = True
            break
        if c == "%" and i < len(pat):
            if pat[i] in "bf123456789":
                return False, False, ((_ASCII, True),)
            chars = _class(pat[i])
            i += 1
        elif c == "[":
            no = pat[i:i + 1] == "^"
            i += no
            got: set = set()
            first = True
            while i < len(pat) and (pat[i] != "]" or first):
                first = False
                if pat[i] == "%" and i + 1 < len(pat):
                    got |= _class(pat[i + 1])
                    i += 2
                elif pat[i + 1:i + 2] == "-" and pat[i + 2:i + 3] not in ("", "]"):
                    got |= {x for x in _ASCII if pat[i] <= x <= pat[i + 2]}
                    i += 3
                else:
                    got.add(pat[i])
                    i += 1
            i += 1
            chars = _ASCII - got if no else frozenset(got)
        else:
            chars = _ASCII if c == "." else frozenset(c)
        repeat = pat[i:i + 1] in ("*", "+", "-") and i < len(pat)
        i += pat[i:i + 1] in ("*", "+", "-", "?") and i < len(pat)
        out.append((chars, repeat))
    return start, end, tuple(out)


def _clean(items: tuple) -> frozenset:
    """plain and flat for text made of these parts only. A single fixed dot, as in `%.png`, does no harm."""
    free = [chars for chars, repeat in items if repeat or len(chars) > 1]
    fixed = [chars if not repeat and len(chars) == 1 else None for chars, repeat in items]
    if any(chars & {"/", "\\", "."} for chars in free) or any(a and a == b == {"."} for a, b in zip(fixed, fixed[1:])):
        return NONE
    loose = any(chars & BAD for chars in free) or any(c and c & (BAD - {".", "/"}) for c in fixed)
    return frozenset(["flat"] if loose else ["plain", "flat"])


def _refused(chars: frozenset) -> frozenset:
    """What holds for text without any of these characters."""
    return frozenset(["plain", "flat"]) if BAD <= chars else frozenset(["flat"]) if {"/", "\\"} <= chars else NONE


@cache
def shape(pat: str) -> tuple[frozenset, frozenset, frozenset]:
    """(facts when the whole text matches, facts of the part that matched, facts when nothing matches)"""
    start, end, items = _items(pat)
    clean = _clean(items)
    absent = NONE
    if not start and not end:
        absent = _refused(items[0][0]) if len(items) == 1 else frozenset(["flat"]) if [c for c, _ in items] == [{"."}, {"."}] else NONE
    return clean if start and end else NONE, clean, absent


def without(pat: str) -> frozenset:
    """Facts of a text after gsub(pat, '')."""
    start, end, items = _items(pat)
    return _refused(items[0][0]) if len(items) == 1 and not start and not end else NONE


# ---- small questions -------------------------------------------------------------------------------------------------------------------

def sender(v: V) -> bool:
    """Whether a value can tell something about who sent the request. Settings of the server and other players cannot."""
    return "mine" in v.tags or not v.tags & {"other", "server"}


def _mine(v: V) -> bool:
    return "mine" in v.tags or bool(v.fields) and any("mine" in x.tags for x in v.fields.values())


def _about_sender(base: V, args: list[V]) -> bool:
    if _mine(base) or any(_mine(v) for v in args):
        return True
    return "other" not in base.tags and not any("other" in v.tags or v.leaves for v in args)


def _difference(n: lp.Node) -> bool:
    """`#(a - b)` is a distance, whatever a and b came from."""
    while n.k == "Paren":
        n = n.e
    return n.k == "Bin" and n.op == "-"


def converted(parts: list[V]) -> set:
    """Whether every client value in a text went through tonumber: '1' and '01' then give the same text."""
    return {"cast"} if all(x.tags & {"cast", "floored"} for x in parts if x.leaves) else set()


def last_as_fallback(n: lp.Node) -> bool:
    """`ranks[level] or ranks[#ranks]`"""
    known = n.__dict__.get("fallback")
    if known is None:
        a, b = n.l, n.r
        known = n.fallback = a.k == b.k == "Index" and a.key.k not in ("Str", "Num") and b.key.k == "Un" and b.key.op == "#" and bool(
            name := lp.dotted(a.obj)) and name == lp.dotted(b.obj) == lp.dotted(b.key.e)
    return known


def given_away(cond: lp.Node, body: list) -> list[lp.Node]:
    """[price] for `if price <= 0 then return true end`, also behind `or`."""
    known = cond.__dict__.get("free")
    if known is None:
        known, todo = [], [cond] if len(body) == 1 and body[0].k == "Return" and body[0].values and body[0].values[0].k == "True" else []
        while todo:
            n = todo.pop()
            while n.k == "Paren":
                n = n.e
            if n.k == "Bin" and n.op == "or":
                todo += [n.l, n.r]
            elif n.k == "Bin" and n.r.k == "Num" and (n.op in ("<=", "==") and n.r.value == 0 or n.op == "<" and n.r.value in (0, 1)):
                known.append(n.l)
        cond.free = known
    return known


def _either(a: frozenset, b: frozenset) -> frozenset:
    """`if target ~= src and not IsAdmin(src) then return end`: past it, the value is the sender's own or the sender has the right to it."""
    out = set()
    for x, y in ((a, b), (b, a)):
        if any(m[0] == "flag" and m[1] in ("perm", "job") for m in y):
            out |= {("fact", m[1], "checked") for m in x if m[0] == "fact" and m[2] in ("owner", "known", "checked")}
        if ("flag", "lock") in x:  # `if last[src] and now - last[src] < 10 then return end`: never yet, or long ago
            out |= {m for m in y if m == ("flag", "cooldown")}
    return frozenset(out)


def _number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _negative(v: V) -> bool:
    return bool(v.const) and _number(v.const[0]) and v.const[0] < 0


def _above(v: V, strict: bool) -> bool:
    """n >= v (strict: n > v is not needed, `n < v` was refused) means n > 0."""
    return bool(v.const) and _number(v.const[0]) and (v.const[0] > 0 if strict else v.const[0] >= 0)


def _type(x) -> str:
    return "nil" if x is None else "boolean" if isinstance(x, bool) else "string" if isinstance(x, str) else "number"


def _same(a: V, b: V) -> bool | None:
    if a.const and b.const:
        return _type(a.const[0]) == _type(b.const[0]) and a.const[0] == b.const[0]
    for x, y in ((a, b), (b, a)):
        if x.const and x.const[0] is None and holds(y):
            return False
    return None


def known_text(v: V) -> str:
    """The text of a value, \\0 for what is not known."""
    if v.const:
        return str(v.const[0]) if isinstance(v.const[0], str) or _number(v.const[0]) else "\0"
    return v.text if v.text is not None else "\0"


def written(n: lp.Node) -> set:
    """Names that something below a node assigns to."""
    known = n.__dict__.get("written")
    if known is None:
        known = n.written = {key_of(t) for x in lp.walk(n) if x.k in ("Assign", "Compound") for t in (x.targets if x.k == "Assign"
                else [x.target])} - {None}
    return known


def _alone(e: Entry) -> Entry:
    """The entry without the project's own code before it."""
    asks = bool(e.fn.params) and re.match(r"(?:_?src|_?source|player\w*|xplayer|ply|sender)$", e.fn.params[0].name, re.I)
    return replace(e, start=None, bound={}, first=1 if asks else 0, params=params_of(e.fn))


def short_call(n: lp.Node, name: str) -> str:
    return name.replace("?.", "").replace("?:", "")
