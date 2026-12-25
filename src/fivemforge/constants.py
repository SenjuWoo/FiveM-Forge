"""What an expression can be, read from the constants of its resource, without running anything.

    v = Constants(files)            # the LuaFile objects of one resource
    v.texts(node, file)             # every text it can be: ('SELECT * FROM %s'):format(cfg.Table) -> ['SELECT * FROM kit_cars']
    v.literals(node, file)          # the literal nodes behind Config.Upload.Key, in table constructors and assignments

A part that is not known is `\\0` in a text. `cfg.Table` is looked up by the end of its path, so it does not matter how the table came into
this file: as a global, as a local copy, or as what a module returned.
"""
from __future__ import annotations

import re
from itertools import islice, product

from . import luaparse as lp

UNKNOWN = "\0"
MOST = 8  # alternatives of one expression that are followed


class File:
    """One parsed file: what its functions are called, and what is assigned to its locals."""

    def __init__(self, f):
        self.f = f
        self.names: dict[int, tuple] = {}      # id(function) -> how it is called
        self.functions: dict[tuple, list] = {}
        self.params: dict[int, tuple] = {}     # id(parameter) -> (function, position)
        self.assigned: dict[int, list] = {}    # id(local) -> every value written to it
        self.slots: dict[tuple, list] = {}     # `rooms[id] = value`: every value written under a key that is no constant
        self.loops: dict[int, lp.Node] = {}    # id(loop variable) -> what ipairs or pairs goes through
        self.calls: dict[tuple, list] = {}
        self.returns: dict[int, list] = {}
        for n in f.nodes:
            if n.k == "LocalFunction":
                self._function(("d", id(n.decl)), n.fn)
            elif n.k == "Function":
                self._function(self.key(n.target), n.fn)
            elif n.k == "Local":
                for d, v in zip(n.decls, n.values):
                    self.assigned.setdefault(id(d), []).append(v)
                    if v.k == "Func":
                        self._function(("d", id(d)), v)
            elif n.k == "Assign":
                for t, v in zip(n.targets, n.values):
                    if t.k == "Name" and t.decl:
                        self.assigned.setdefault(id(t.decl), []).append(v)
                    elif t.k == "Index" and t.key.k not in ("Str", "Num") and self.key(t.obj):
                        self.slots.setdefault(self.key(t.obj), []).append(v)
                    if v.k == "Func":
                        self._function(self.key(t), v)
            elif n.k == "Compound" and n.target.k == "Name" and n.target.decl:
                self.assigned.setdefault(id(n.target.decl), []).append(lp.Node("Bin", n.line, op=n.op[:-1], l=n.target, r=n.value))
            elif n.k == "GenFor" and len(n.values) == 1 and len(n.decls) > 1:
                rows = n.values[0]
                if rows.k == "Call" and lp.callee(rows) in ("ipairs", "pairs") and rows.args:
                    self.loops[id(n.decls[1])] = rows.args[0]
            elif n.k == "Call":
                k = self.key(n.fn)
                if k:
                    self.calls.setdefault(k, []).append(n)
            if n.k == "Func":
                for i, d in enumerate(n.params):
                    self.params[id(d)] = (n, i)
                self._returns(n)

    def _function(self, key, fn) -> None:
        if key and fn.k == "Func":
            self.names[id(fn)] = key
            self.functions.setdefault(key, []).append(fn)

    def _returns(self, fn) -> None:
        stack, out = list(fn.body), []
        while stack:
            n = stack.pop()
            if n.k == "Return":
                out += n.values[:1]
            if n.k not in ("Func", "LocalFunction", "Function"):
                stack.extend(lp.children(n))
        self.returns[id(fn)] = out

    @staticmethod
    def key(n: lp.Node) -> tuple | None:
        if n.k == "Name" and n.decl:
            return ("d", id(n.decl))
        name = lp.dotted(n)
        return ("g", name) if name else None


class Constants:
    def __init__(self, files: list):
        self.files = files
        self._read: dict[int, File] = {}
        self._keys: dict[int, dict] = {}

    def file(self, f) -> File:
        if id(f) not in self._read:
            self._read[id(f)] = File(f)
        return self._read[id(f)]

    def functions(self, callee: lp.Node, f) -> list[tuple[lp.Node, object]]:
        """[(function, its file)] that a call can enter: a local one of this file, or a global one of any file."""
        key = File.key(callee)
        here = self.file(f).functions.get(key, []) if key else []
        if here or not key or key[0] == "d":
            return [(fn, f) for fn in here]
        word = key[1].rpartition(".")[2]
        return [(fn, g) for g in self.files if word in g.text for fn in self.file(g).functions.get(key, [])]

    def by_key(self, f) -> dict[str, list[tuple[tuple[str, ...], lp.Node, object]]]:
        """last key -> [(path, value, file)] of every table constructor and every `a.b.c = value` of one file."""
        if id(f) in self._keys:
            return self._keys[id(f)]
        out: dict[str, list] = self._keys.setdefault(id(f), {})

        def add(path, value, f):
            if path and value.k != "Table":
                out.setdefault(path[-1], []).append((path, value, f))
            elif value.k == "Table":
                for k, v in value.items:
                    if k is not None and k.k in ("Str", "Num"):
                        add((*path, str(k.value)), v, f)
                    elif k is None and v.k == "Table":
                        add(path, v, f)

        inner = set()
        for n in f.nodes:
            if n.k == "Assign":
                pairs = [(t, v) for t, v in zip(n.targets, n.values)]
            elif n.k == "Local":
                pairs = [(lp.Node("Name", n.line, name=d.name, decl=d), v) for d, v in zip(n.decls, n.values)]
            elif n.k == "Table" and id(n) not in inner:
                pairs = [(None, n)]
            else:
                continue
            for t, v in pairs:
                path = lp.dotted(t) if t is not None else ""
                if path is None or v.k == "Table" and id(v) in inner:
                    continue
                if v.k == "Table":
                    inner.update(id(x) for x in lp.walk(v) if x.k == "Table")
                    add(tuple(path.split(".")) if path else (), v, f)
                elif path and "." in path:
                    add(tuple(path.split(".")), v, f)
        return out

    def literals(self, n: lp.Node, f) -> list[tuple[lp.Node, object]]:
        """[(value, its file)] behind `cfg.Upload.Key`: those whose path ends like this one, as far back as any does."""
        path = lp.dotted(n)
        if not path or "." not in path:
            return []
        want = path.split(".")
        rows = [row for g in self.files if want[-1] in g.text for row in self.by_key(g).get(want[-1], [])]  # the others stay unparsed
        for size in range(len(want), 0, -1):
            hits = [(v, g) for p, v, g in rows if list(p[-size:]) == want[-size:]]
            if hits:
                return hits
        return []

    def texts(self, n: lp.Node, f, depth: int = 0) -> list[str]:
        """Every text this expression can be, at most MOST; [] when it is no text."""
        out = list(dict.fromkeys(self._texts(n, f, depth)))[:MOST]
        return [x for x in out if x != UNKNOWN] or out

    def _texts(self, n, f, depth):
        if n.k == "Str":
            return [n.value]
        if n.k == "Num":
            return [str(n.value)]
        if n.k == "Paren":
            return self._texts(n.e, f, depth)
        if n.k in ("Nil", "True", "False", "Func"):
            return []
        if depth > 6:
            return [UNKNOWN]
        if n.k == "Bin" and n.op == "..":
            left, right = self.texts(n.l, f, depth + 1) or [UNKNOWN], self.texts(n.r, f, depth + 1) or [UNKNOWN]
            return [a + b for a, b in islice(product(left, right), MOST)]
        if n.k == "Bin" and n.op in ("or", "and"):
            return [*(self.texts(n.l, f, depth + 1) if n.op == "or" else ()), *self.texts(n.r, f, depth + 1)]
        if n.k == "Method" and n.name in ("format", "gsub", "sub", "lower", "upper", "rep"):
            shapes = self.texts(n.obj, f, depth + 1)
            return [t for s in shapes for t in self._format(s, n.args, f, depth)] if n.name == "format" else shapes if n.name == "gsub" else [UNKNOWN]
        if n.k == "Call":
            name = lp.callee(n)
            if name == "string.format" and n.args:
                return [t for s in self.texts(n.args[0], f, depth + 1) for t in self._format(s, n.args[1:], f, depth)]
            if name == "table.concat" and n.args and n.args[0].k == "Table" and (len(n.args) == 1 or n.args[1].k == "Str"):
                rows = [self.texts(v, f, depth + 1) or [UNKNOWN] for k, v in n.args[0].items if k is None]
                return [(n.args[1].value if len(n.args) > 1 else "").join(x) for x in islice(product(*rows), MOST)]
            return [UNKNOWN]
        if n.k == "Name" and n.decl:
            return self._local(n.decl, f, depth)
        if n.k == "Index":
            return [t for v, g in self.literals(n, f) if v.k in ("Str", "Bin", "Paren", "Method") for t in self.texts(v, g, depth + 3)] or [UNKNOWN]
        return [UNKNOWN]

    def _local(self, d, f, depth):
        one = self.file(f)
        if id(d) in one.params:
            fn, at = one.params[id(d)]
            calls = one.calls.get(one.names.get(id(fn)), [])
            return [t for c in calls if len(c.args) > at for t in self.texts(c.args[at], f, depth + 2)] or [UNKNOWN]
        if id(d) in one.loops:
            rows = one.loops[id(d)]
            if rows.k == "Name" and rows.decl and len(one.assigned.get(id(rows.decl), [])) == 1:
                rows = one.assigned[id(rows.decl)][0]
            return [t for _, v in rows.items for t in self.texts(v, f, depth + 1)] if rows.k == "Table" and rows.items else [UNKNOWN]
        values = one.assigned.get(id(d), [])
        return [t for v in values for t in self.texts(v, f, depth + 1)] if values else [UNKNOWN]

    def _format(self, shape, args, f, depth):
        holes = re.findall(r"%[-+ #0]*\d*(?:\.\d+)?[a-zA-Z]", shape)
        values = [self.texts(a, f, depth + 1) or [UNKNOWN] for a in args[: len(holes)]] + [[UNKNOWN]] * max(0, len(holes) - len(args))
        out = []
        for row in islice(product(*values), MOST):
            parts = iter(row)
            out.append(re.sub(r"%[-+ #0]*\d*(?:\.\d+)?[a-zA-Z]", lambda m: next(parts), shape).replace("%%", "%"))
        return out
