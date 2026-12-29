"""One Lua file as a script: its names, functions, what they return and in which order lines run."""
from __future__ import annotations

from functools import cached_property

from . import luaparse as lp


def key_of(n: lp.Node) -> tuple | None:
    """A name that survives scopes: ('d', id, field, ...) for locals, ('g', name, field, ...) for globals."""
    tail = []
    while n.k == "Index" and n.key.k in ("Str", "Num"):
        tail.append(n.key.value)
        n = n.obj
    while n.k == "Paren":
        n = n.e
    if n.k != "Name":
        return None
    if n.decl is None and n.name in ("_G", "_ENV") and tail:
        return ("g", *reversed(tail))
    return (("d", id(n.decl)) if n.decl else ("g", n.name)) + tuple(reversed(tail))


class Script:
    """One parsed Lua file: parents (`up`) and enclosing functions (`owner`) on every node, functions and globals it defines."""

    def __init__(self, f):
        self.f, self.rel, self.res, self.sides = f, f.rel, f.res, f.sides
        self.functions: dict[tuple, list] = {}
        self.values: dict[tuple, list] = {}   # key -> what else is assigned to it: names, calls, tables
        self.locals: dict[int, lp.Decl] = {}
        self.params: dict[int, tuple] = {}    # id(parameter) -> (its function, position)
        self.globals: dict[str, int] = {}
        self.dynamic = False  # defines globals under computed names
        self.returned = None
        self.nodes = self._index(f.tree) if f.tree else []
        self.calls = [n for n in self.nodes if n.k in ("Call", "Method")]
        for n in self.nodes:
            if n.k == "LocalFunction":
                self.locals[id(n.decl)] = n.decl
                self._define(("d", id(n.decl)), n.fn)
            elif n.k == "Local":
                for d, v in zip(n.decls, n.values):
                    self.locals[id(d)] = d
                    self._value(("d", id(d)), v)
            elif n.k == "Func":
                for i, d in enumerate(n.params):
                    self.params[id(d)] = (n, i)
            elif n.k == "Function":
                k = key_of(n.target)
                if k:
                    self._define(k, n.fn)
                    self._global(k, n.line)
            elif n.k == "Assign":
                for i, t in enumerate(n.targets):
                    k = key_of(t)
                    if k:
                        self._global(k, t.line)
                        if i < len(n.values):
                            self._value(k, n.values[i])
                    elif t.k == "Index" and t.obj.k == "Name" and not t.obj.decl and t.obj.name in ("_G", "_ENV"):
                        self.dynamic = True
            elif n.k == "Call" and n.fn.k == "Name" and not n.fn.decl:
                if n.fn.name in ("rawset", "setmetatable") and n.args and n.args[0].k == "Name" and n.args[0].name in ("_G", "_ENV"):
                    if n.fn.name == "rawset" and len(n.args) > 1 and n.args[1].k == "Str":
                        self.globals.setdefault(n.args[1].value, n.line)
                    else:
                        self.dynamic = True
                elif n.fn.name == "load" and len(n.args) < 4:
                    self.dynamic = True
        body = f.tree.body if f.tree else []
        if body and body[-1].k == "Return" and body[-1].values:
            self.returned = body[-1].values[0]

    @cached_property
    def turns(self) -> dict[tuple, list]:
        """(name, id(declaration)) -> [(function, kind of the value)] of every assignment to it."""
        out: dict[tuple, list] = {}
        for n in self.nodes:
            if n.k == "Assign":
                for t, v in zip(n.targets, n.values):
                    if t.k == "Name":
                        out.setdefault((t.name, id(t.decl)), []).append((t.owner, v.k))
        return out

    @cached_property
    def shared(self) -> set[int]:
        """Locals that change and that more than one function uses: what they hold at a given moment is not known from the text."""
        at: dict[int, set] = {}
        for n in self.nodes:
            if n.k == "Name" and n.decl is not None and n.decl.writes:
                at.setdefault(id(n.decl), set()).add(id(n.owner))
            elif n.k == "Local":
                for d in n.decls:
                    if d.writes:
                        at.setdefault(id(d), set()).add(id(n.owner))
            elif n.k == "Func":
                for d in n.params:
                    if d.writes:
                        at.setdefault(id(d), set()).add(id(n))
        return {d for d, owners in at.items() if len(owners) > 1}

    @cached_property
    def returns(self) -> dict[int, list]:
        """id(function) -> its return statements with a value."""
        out: dict[int, list] = {}
        for n in self.nodes:
            if n.k == "Return" and n.values:
                out.setdefault(id(n.owner), []).append(n)
        return out

    @staticmethod
    def _index(tree) -> list:
        order, stack = [], [(tree, None, tree)]
        while stack:
            n, up, owner = stack.pop()
            n.up, n.owner = up, owner
            order.append(n)
            inner = n if n.k == "Func" else owner
            kids = list(lp.children(n))
            kids.reverse()
            for c in kids:
                stack.append((c, n, inner))
        return order

    def _define(self, key: tuple, fn: lp.Node) -> None:
        self.functions.setdefault(key, []).append(fn)

    def _global(self, key: tuple, line: int) -> None:
        if key[0] == "g" and len(key) == 2:
            self.globals.setdefault(key[1], line)

    def _value(self, key: tuple, v: lp.Node) -> None:
        if v.k == "Func":
            self._define(key, v)
        else:
            self.values.setdefault(key, []).append(v)
            if v.k == "Table":
                for k, x in v.items:
                    if k is not None and k.k in ("Str", "Num"):
                        self._value((*key, k.value), x)


def names_called(n: lp.Node) -> str:
    """Dotted name of a callee, `?` for the part that is no plain name: `exports.ox_lib:notify`, `?:format`, `?.new`."""
    known = getattr(n, "called", None)
    if known is None:
        if n.k == "Method":
            known = f"{lp.dotted(n.obj) or '?'}:{n.name}"
        else:
            fn = n.fn
            known = lp.dotted(fn) or (f"?.{fn.key.value}" if fn.k == "Index" and fn.key.k == "Str" else "?")
        n.called = known
    return known


def function_of(call: lp.Node) -> lp.Node:
    """The expression that gives the called function; for `a:b()` that is `a.b`."""
    if call.k == "Call":
        return call.fn
    if not hasattr(call, "function"):
        call.function = lp.Node("Index", call.line, obj=call.obj, key=lp.Node("Str", call.line, value=call.name))
    return call.function
