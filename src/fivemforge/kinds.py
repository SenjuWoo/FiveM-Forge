"""What kind of value an expression gives, read from the text: a number, a text, a vector with three parts.

    kinds = Kinds.of(side)                  # one per side of a resource
    kinds.kind(node, script)                # one of KINDS, or None when the text does not say

Only what is certain counts. A local that gets values of two kinds, a parameter nobody in view fills and a field that is written under a computed
name have no kind, and `x or 5` has one only when both halves agree. nil is no kind: a number here is a number or nothing.
"""
from __future__ import annotations

import re

from . import luaparse as lp
from . import natives
from .flow_scripts import Script, function_of, names_called
from .flow_sides import Side, natives_named

KINDS = ("number", "way", "share", "text", "bool", "table", "func", "vec2", "vec3", "vec4")  # way: a length between two places; share: a / b
NUMBERS = {"number", "way", "share"}
VECTORS = {"vec2", "vec3", "vec4"}
MADE = {
    "tonumber": "number", "tostring": "text", "type": "text", "GetPlayerIdentifierByType": "text", "json.encode": "text", "os.time": "number", "os.date": "text",
    "os.clock": "number", "math.random": "number", "math.floor": "number", "math.ceil": "number", "math.abs": "number", "math.min": "number",
    "math.max": "number", "math.sqrt": "number", "math.tointeger": "number", "joaat": "number", "string.format": "text", "string.lower": "text",
    "string.upper": "text", "string.sub": "text", "string.rep": "text", "string.gsub": "text", "string.len": "number", "table.concat": "text",
    "GetPlayers": "table", "vector2": "vec2", "vec2": "vec2", "vector3": "vec3", "vec3": "vec3", "vector4": "vec4", "vec4": "vec4",
    "GetActivePlayers": "table", "GetGamePool": "table",
}
TEXT_METHODS = {"format": "text", "lower": "text", "upper": "text", "sub": "text", "gsub": "text", "rep": "text", "reverse": "text", "len": "number"}
WHOLE = {"int", "long", "Hash", "Entity", "Ped", "Vehicle", "Object", "Player", "Blip", "Cam", "Pickup", "ScrHandle"}
GIVEN = {**dict.fromkeys(WHOLE, "number"), "float": "number", "char*": "text", "Vector3": "vec3", "object": "table"}
SWIZZLE = re.compile(r"[xyzwrgba]{1,4}")
PLAIN = {"Str": "text", "Num": "number", "Hash": "number", "Table": "table", "Func": "func", "True": "bool", "False": "bool"}


class Kinds:
    def __init__(self, side: Side):
        self.side = side
        self._known: dict[int, str | None] = {}
        self._written: dict[int, dict[int, list]] = {}
        self._open: set | None = None

    @staticmethod
    def of(side: Side) -> "Kinds":
        if "_kinds" not in side.__dict__:
            side.__dict__["_kinds"] = Kinds(side)
        return side.__dict__["_kinds"]

    def kind(self, n: lp.Node, script: Script, depth: int = 0) -> str | None:
        while n.k == "Paren":
            n = n.e
        if n.k in PLAIN:
            return PLAIN[n.k]
        if id(n) in self._known:
            return self._known[id(n)]
        if depth > 12:
            return None
        self._known[id(n)] = None  # a value made from itself
        got = self._known[id(n)] = self._kind(n, script, depth + 1)
        return got

    def _kind(self, n: lp.Node, s: Script, depth: int) -> str | None:
        k = n.k
        if k == "Un":
            inner = self.kind(n.e, s, depth)
            if n.op == "#":
                return "way" if inner in VECTORS else "number"
            return "bool" if n.op == "not" else "number" if n.op == "~" else inner
        if k == "Bin":
            return self._joined(n, s, depth)
        if k in ("Call", "Method"):
            return self._called(n, s, depth)
        if k == "Name" and n.decl is not None:
            return self._local(n, s, depth)
        if k == "Name" and n.name == "source":
            return None
        if k == "Index":
            base = self.kind(n.obj, s, depth)
            if base in VECTORS:
                if n.key.k == "Str" and len(n.key.value) > 1 and SWIZZLE.fullmatch(n.key.value):
                    return f"vec{len(n.key.value)}"
                return "number" if n.key.k in ("Str", "Num") and not lacks(base, n.key.value) else None
            if self.words(n.obj, s):
                return "text"
        if k in ("Name", "Index"):
            values = self.values(n, s)
            return same([self.kind(v, there, depth) for v, there in values]) if values else None
        return None

    def values(self, n: lp.Node, s: Script) -> list[tuple[lp.Node, Script]]:
        """Everything that is put into a global or a field, `Config.Spawn`; [] when a part of it is out of view."""
        place = self.side.place(n, s)
        if place is None or "*" in place[1] or place[1][0] == "exports" or place[0] is not self.side:
            return []
        key = place[1]
        if key[0] == "g" and self.side.dynamic or self.side._kept[0].get(key) or any(key[:i] in self.open for i in range(1, len(key))):
            return []
        kept = self.side._kept[1]
        if any(not (above := kept.get(key[:i])) or any(v.k != "Table" for v, _ in above) for i in range(2, len(key))):
            return []  # a field of a row, of a parameter, of what a call gave
        return list(kept.get(key, ()))

    @property
    def open(self) -> set:
        """Tables that get fields under computed names or whole values from a call: `Config[key] = value`, `Config = json.decode(...)`."""
        if self._open is None:
            self._open = set(self.side.state)
            for s in self.side.all_scripts:
                for n in s.nodes:
                    if n.k == "Assign":
                        placed = [self.side.place(t.obj, s) for t in n.targets if t.k == "Index" and t.key.k not in ("Str", "Num")]
                        self._open |= {p[1] for p in placed if p}
            for key, values in self.side._kept[1].items():
                if any(v.k in ("Call", "Method", "Vararg") and names_called(v) not in MADE if v.k != "Vararg" else True for v, _ in values):
                    self._open.add(key)
        return self._open

    def words(self, n: lp.Node, s: Script) -> bool:
        """The list of words behind a command: `args` of RegisterCommand(name, function(source, args) ... end)."""
        d = n.decl if n.k == "Name" else None
        if d is None or d.kind != "param" or d.writes:
            return False
        fn, at = s.params.get(id(d), (None, 0))
        return at == 1 and fn is not None and handed_to(fn) == "RegisterCommand"

    def _local(self, n: lp.Node, s: Script, depth: int) -> str | None:
        d = n.decl
        if d.kind == "param":
            fn, at = s.params.get(id(d), (None, 0))
            command = fn is not None and not d.writes and handed_to(fn) == "RegisterCommand"
            return ("number", "table", "text")[at] if command and at < 3 else None
        if d.kind == "loop":
            return self._looped(d, n, s, depth)
        put = self.assigned(s).get(id(d)) if d.kind == "local" else None
        if not put or None in put:
            return None
        return same([self.result(v, at, s, depth) for v, at in put])

    def assigned(self, s: Script) -> dict[int, list]:
        """{local: [(value, which of its results)]}; None in the list for nothing, or for a value that is not known from here."""
        if id(s) not in self._written:
            out: dict[int, list] = {}
            for n in s.nodes:
                if n.k in ("Local", "Assign"):
                    names = n.decls if n.k == "Local" else [t.decl if t.k == "Name" else None for t in n.targets]
                    for i, d in enumerate(names):
                        if d is None:
                            continue
                        if i < len(n.values):
                            out.setdefault(id(d), []).append((n.values[i], 0))
                        elif n.values and n.values[-1].k in ("Call", "Method", "Vararg"):
                            out.setdefault(id(d), []).append((n.values[-1], i - len(n.values) + 1))
                        else:
                            out.setdefault(id(d), []).append(None)
                elif n.k == "Compound" and n.target.k == "Name" and n.target.decl:
                    out.setdefault(id(n.target.decl), []).append(None)
                elif n.k == "LocalFunction":
                    out.setdefault(id(n.decl), []).append((n.fn, 0))
            self._written[id(s)] = out
        return self._written[id(s)]

    def result(self, v: lp.Node, at: int, s: Script, depth: int = 0) -> str | None:
        """The kind of result number `at` of an expression."""
        if at == 0:
            return self.kind(v, s, depth)
        row = self.native(v)
        if not row:
            return None
        outs, i = natives.split(row)[1], at - (row["r"] != "void")
        return GIVEN.get(outs[i][1].rstrip("*")) if 0 <= i < len(outs) else None

    def _looped(self, d: lp.Decl, n: lp.Node, s: Script, depth: int) -> str | None:
        loop = n.up
        while loop is not None and not (loop.k == "NumFor" and loop.decl is d or loop.k == "GenFor" and d in loop.decls):
            loop = loop.up
        if loop is None or loop.k == "NumFor":
            return loop and "number"
        call = loop.values[0] if loop.values else None
        if call is None or call.k != "Call" or not call.args or lp.callee(call) not in ("ipairs", "pairs"):
            return None
        listed = call.args[0]
        if listed.k == "Name" and listed.decl and (at := self.side.place(listed, s)) and at[1] in self.open:
            return "number" if loop.decls[0] is d and lp.callee(call) == "ipairs" else None  # entries are put in later
        while listed.k == "Name" and listed.decl and listed.decl.kind == "local" and not listed.decl.writes and listed.decl.value is not None:
            listed = listed.decl.value
        what = lp.callee(listed) if listed.k == "Call" and not any(lp.callee(listed) in x.globals for x in self.side.scripts) else ""
        if loop.decls[0] is d:
            return "number" if lp.callee(call) == "ipairs" or what in ("GetPlayers", "GetActivePlayers", "GetGamePool") else None
        return {"GetPlayers": "text", "GetActivePlayers": "number", "GetGamePool": "number"}.get(what) or self._listed(listed, s, depth)

    def _listed(self, n: lp.Node, s: Script, depth: int) -> str | None:
        """The kind of the entries of a table that is written out: { vector4(...), vector4(...) }."""
        place = self.side.place(n, s) if n.k in ("Name", "Index") else None
        rows = [(n, s)] if n.k == "Table" else self.values(n, s) if place else []
        if not rows or place and place[1] in self.open:
            return None
        items = [(v, there) for t, there in rows if t.k == "Table" for _, v in t.items]
        return same([self.kind(v, there, depth) for v, there in items]) if items and all(t.k == "Table" for t, _ in rows) else None

    def _joined(self, n: lp.Node, s: Script, depth: int) -> str | None:
        op = n.op
        if op in ("==", "~=", "<", ">", "<=", ">="):
            return "bool"
        if op == "..":
            return "text"
        if op == "and":
            return None
        a, b = self.kind(n.l, s, depth), self.kind(n.r, s, depth)
        if op == "or":
            return same([a, b])
        if a in VECTORS or b in VECTORS:
            return a if a in VECTORS else b
        if a in NUMBERS and b in NUMBERS:
            soft = next((x for x in ("way", "share") if x in (a, b)), "number")
            return "share" if op == "/" else soft if op in ("+", "-", "*") else "number"
        return "number" if op in ("//", "%", "&", "|", "~", "<<", ">>") and (a in NUMBERS or b in NUMBERS) else None

    def native(self, call: lp.Node) -> dict | None:
        """The one native a call reaches on this side, when no script has a function of that name."""
        if call.k != "Call" or call.fn.k != "Name" or call.fn.decl or any(call.fn.name in x.globals for x in self.side.scripts):
            return None
        rows = [r for r in natives_named(call.fn.name) if self.side.name[0] in r["s"]]
        return rows[0] if len(rows) == 1 else None

    def _called(self, n: lp.Node, s: Script, depth: int) -> str | None:
        name = names_called(n)
        if n.k == "Method":
            return TEXT_METHODS.get(n.name) if self.kind(n.obj, s, depth) == "text" else None
        first = name.split(".")[0]
        if name in MADE and not (n.fn.k == "Name" and n.fn.decl) and not any(first in x.globals for x in self.side.scripts):
            if MADE[name] in VECTORS and len(n.args) < int(name[-1]):
                return None  # vector3(v): a table or another vector
            return MADE[name]
        row = self.native(n)
        if row:
            return GIVEN.get(row["r"])
        hits = self.side.resolve(function_of(n), s)
        if len(hits) != 1:
            return None
        fn, there = hits[0]
        back = there.returns.get(id(fn), [])
        if not back or any(r.values[0].k in ("Nil", "Vararg") for r in back):
            return None
        return same([self.kind(r.values[0], there, depth) for r in back])


def handed_to(fn: lp.Node) -> str:
    """The call that a function is written into: 'RegisterCommand'."""
    up = fn.up
    return lp.callee(up) or "" if up is not None and up.k == "Call" and any(a is fn for a in up.args) else ""


def lacks(base: str, key) -> bool:
    """A vector3 has no w, and `h` or `heading` are part of no vector."""
    return key in ("h", "heading") or isinstance(key, str) and len(key) == 1 and key in "xyzw"[int(base[3]):]


def same(kinds: list) -> str | None:
    if None in kinds:
        return None
    return kinds[0] if len(set(kinds)) == 1 else "number" if set(kinds) <= NUMBERS else None
