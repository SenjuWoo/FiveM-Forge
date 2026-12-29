"""Does the project's own code in front of a handler turn NaN away?

    RegisterNetEvent('bank:call', function(name, ...)       the wrapper
        local args = { ... }
        for i = 1, #args do if args[i] ~= args[i] then return end end
        handlers[name](source, table.unpack(args))          the pick
    end)

The wrapper is walked twice for each parameter of the handler: once with some value, which shows where that value arrives, and once with
NaN in its place. When NaN no longer arrives, the wrapper turns it away. Every condition is worked out for the value itself, so a check of
something else, a check the wrong way round, `== math.huge` alone and a check that comes too late are no guard.

Values: True, False, None (nil), "x" the value itself, "all" the list it lies in, "at" its place in that list, "maybe" made of it by code
out of view, ("=", v) a constant, "?" anything else.
"""
from __future__ import annotations

from . import luaparse as lp
from .flow_scripts import names_called

KEEPS = {"tonumber", "math.abs", "math.floor", "math.ceil", "math.min", "math.max", "math.fmod"}  # NaN in, NaN out
CARRY = ("x", "all", "maybe")
RUNS = {"pcall", "xpcall"}


class _Enough(Exception):
    pass


class _Walk:
    def __init__(self, fn: lp.Node, script, picked: tuple, source, place, nan: bool):
        self.fn, self.script, self.picked, self.source, self.place, self.nan = fn, script, picked, source, place, nan
        self.steps, self.depth = 0, 0
        self.arrived: set[tuple] = set()  # (index of the argument, "whole" | "spread" | "value")
        self.own: dict[str, lp.Node] = {}
        for n in script.nodes:
            if n.k == "LocalFunction":
                self.own.setdefault(n.name, n.fn)
            elif n.k in ("Assign", "Local"):
                for t, v in zip(n.targets if n.k == "Assign" else n.decls, n.values):
                    if v.k == "Func":
                        self.own.setdefault(_dotted(t) if n.k == "Assign" else t.name, v)
            elif n.k == "Function":
                self.own.setdefault(_dotted(n.target), n.fn)

    def run(self) -> set[tuple]:
        env = {}
        for d in self.fn.params:
            env[id(d)] = "whole" if d is self.source else "?"
        if self.fn.vararg:
            env["..."] = "all" if self.source == "..." else "?"
        self.block(self.fn.body, env)
        return self.arrived

    # ---- statements: [(how it ends, value, env)] -----------------------------------------------------------------------

    def block(self, body: list, env: dict) -> list[tuple]:
        now, done = [env], []
        for s in body:
            after = []
            for e in now:
                for end in self.statement(s, e):
                    (after if end[0] == "on" else done).append(end)
            now = [e for _, _, e in after]
            if not now:
                break
        return done + [("on", None, e) for e in now]

    def statement(self, s: lp.Node, env: dict) -> list[tuple]:
        self.steps += 1
        if self.steps > 4000:
            raise _Enough
        k = s.k
        if k == "Return":
            vals = [self.eval(v, env) for v in s.values]
            return [("return", vals[0] if vals else None, env)]
        if k in ("Break", "Goto"):
            return [("break" if k == "Break" else "next", None, env)]
        if k == "If":
            out, e = [], env
            for cond, body in s.clauses:
                yes = truth(self.eval(cond, e))
                if yes is not False:
                    out += self.block(body, dict(e))
                if yes is True:
                    return out
            return out + (self.block(s.orelse, dict(e)) if s.orelse else [("on", None, e)])
        if k == "Do":
            return self.block(s.body, env)
        if k in ("NumFor", "GenFor", "While", "Repeat"):
            return self.loop(s, env)
        if k == "Local" and not s.table:
            env = dict(env)
            for d, v in zip(s.decls, self.several(s.values, len(s.decls), env)):
                env[id(d)] = v
            return [("on", None, env)]
        if k == "Assign" and s.values:
            env = dict(env)
            for t, v in zip(s.targets, self.several(s.values, len(s.targets), env)):
                self.assign(t, v, env)
            return [("on", None, env)]
        if k == "LocalFunction":
            return [("on", None, env)]
        for x in _children(s):
            self.eval(x, env)
        return [("on", None, env)]

    def several(self, values: list, wanted: int, env: dict) -> list:
        out = []
        for i, v in enumerate(values):
            if i == len(values) - 1 and v.k in ("Vararg", "Call") and wanted > len(values) and self.spread(v, env):
                out += [self.nth(j + 1) for j in range(wanted - i)]
            else:
                out.append("?" if v.k == "Func" else self.eval(v, env))
        return out + [None if values and values[-1].k not in ("Call", "Method", "Vararg") or not values else "?"] * (wanted - len(out))

    def assign(self, t: lp.Node, v, env: dict) -> None:
        if t.k == "Name":
            env[key(t)] = v
        elif t.k == "Index":
            holder = self.eval(t.obj, env)
            at = self.eval(t.key, env)
            if holder in ("all", "whole") and t.obj.k == "Name" and (at == "at" or at == ("=", self.place)) and v not in CARRY:
                env[key(t.obj)] = "?"  # the value was replaced by something harmless

    def loop(self, s: lp.Node, env: dict) -> list[tuple]:
        env, through = dict(env), False
        if s.k == "GenFor":
            v = s.values[0]
            over = v.args[0] if v.k == "Call" and names_called(v) in ("pairs", "ipairs") and v.args else s.values[1] if len(s.values) > 1 else None
            through = over is not None and self.eval(over, env) in ("all", "whole")
            for i, d in enumerate(s.decls):
                env[id(d)] = ("at" if i == 0 else "x") if through and i < 2 else "?"
        elif s.k == "NumFor":
            first, last = self.eval(s.start, env), self.eval(s.stop, env)
            try:
                step = 1 if s.step is None else lp.constant(s.step)
            except (ValueError, TypeError):
                step = None
            through = step == 1 and self.reaches(first, last) or step == -1 and self.reaches(last, first)
            env[id(s.decl)] = "at" if through else "?"
        else:
            self.eval(s.cond, env)
        out = [] if through else [("on", None, env)]
        for how, v, e in self.block(s.body, env):
            out.append((how, v, e) if how == "return" else ("on", None, e))
        return out

    def reaches(self, low, high) -> bool:
        """Whether a loop between these two passes the place of the value."""
        def number(v):
            return v[1] if isinstance(v, tuple) and isinstance(v[1], (int, float)) else None
        a, b = number(low), number(high)
        if not isinstance(self.place, int) or a is None:
            return False
        return a <= self.place and a % 1 == 0 and (high == "count" or b is not None and b >= self.place)

    # ---- expressions ---------------------------------------------------------------------------------------------------

    def nth(self, i: int):
        return "x" if i == self.place else "?"

    def spread(self, n: lp.Node, env: dict) -> bool:
        """`...`, table.unpack(args) and the like."""
        if n.k == "Vararg":
            return env.get("...") == "all"
        return n.k == "Call" and names_called(n) in ("table.unpack", "unpack") and bool(n.args) and self.eval(n.args[0], env) in ("all", "whole")

    def eval(self, n: lp.Node, env: dict):
        k = n.k
        if k in ("True", "False", "Nil"):
            return {"True": True, "False": False}.get(k)
        if k in ("Num", "Str"):
            return ("=", n.value)
        if k == "Paren":
            return self.eval(n.e, env)
        if k == "Name":
            v = env.get(key(n), "?")
            return "whole" if v == "whole" else v
        if k == "Vararg":
            return self.nth(1) if env.get("...") == "all" else "?"
        if k == "Table":
            if len(n.items) == 1 and self.spread(n.items[0][1], env):
                return "all"
            got = [self.eval(v, env) for _, v in n.items]
            return "maybe" if any(g in CARRY or g == "whole" for g in got) else "?"
        if k == "Index":
            holder, at = self.eval(n.obj, env), self.eval(n.key, env)
            if holder in ("all", "whole"):
                if at == ("=", "n"):
                    return "count"
                if at == "at" or isinstance(self.place, int) and at == ("=", self.place):
                    return "x"
                return "?" if isinstance(at, tuple) and isinstance(at[1], (int, float)) else "maybe"
            return "maybe" if holder in ("x", "maybe") else "?"
        if k == "Un":
            v = self.eval(n.e, env)
            if n.op == "not":
                return {True: False, False: True}.get(truth(v), "?")
            if n.op == "#":
                return "count" if v in ("all", "whole") else "?"
            return v if v in ("x", "maybe") else "?"
        if k == "Bin":
            return self.binary(n, env)
        if k in ("Call", "Method"):
            return self.call(n, env)
        return "?"

    def binary(self, n: lp.Node, env: dict):
        a = self.eval(n.l, env)
        if n.op in ("and", "or"):
            t = truth(a)
            if t is (n.op == "or"):
                return a
            b = self.eval(n.r, env)
            if t is not None:
                return b
            if a == b:
                return a
            if n.op == "and" and truth(b) is False or n.op == "or" and truth(b) is True:
                return truth(b)
            return "maybe" if a in CARRY or b in CARRY else "?"
        b = self.eval(n.r, env)
        value = ("x", "whole")
        if n.op in ("==", "~=", "<", ">", "<=", ">="):
            if a in value or b in value:
                return n.op == "~=" if self.nan else "?"
            if isinstance(a, tuple) and isinstance(b, tuple) and n.op in ("==", "~="):
                return (a[1] == b[1]) is (n.op == "==")
            return "?"
        if a in value or b in value:
            return "maybe" if n.op == ".." else "x"
        return "maybe" if "maybe" in (a, b) else "?"

    def call(self, n: lp.Node, env: dict):
        name = names_called(n)
        got = [None if a.k == "Func" else self.eval(a, env) for a in n.args]
        for a in n.args:  # CreateThread(function() ... end), pcall(function() ... end)
            if a.k == "Func":
                self.block(a.body, dict(env))
        if name in RUNS and n.args and n.args[0].k == "Index" and n.args[0].key.k != "Str":
            self.note(n.args[1 if name == "pcall" else 2:], got[1 if name == "pcall" else 2:], env)
            return "?"
        if self.picks(n):
            self.note(n.args, got, env)
            return "?"
        carries = [i for i, (a, v) in enumerate(zip(n.args, got)) if v in (*CARRY, "whole") or self.spread(a, env)]
        if not carries:
            return "?"
        if name == "type" or name == "math.type":
            v = got[0]
            return ("=", "table") if v == "all" else ("=", "number" if name == "type" else "float") if self.nan and v in ("x", "whole") else "?"
        if name == "select" and len(n.args) == 2 and n.args[1].k == "Vararg":
            return "count" if got[0] == ("=", "#") else "x" if got[0] == "at" or got[0] == ("=", self.place) else "maybe"
        if name == "table.pack":
            return "all" if self.spread(n.args[0], env) else "maybe"
        if name in ("table.unpack", "unpack"):
            return self.nth(1)
        if name in KEEPS:
            return "x" if any(got[i] in ("x", "whole") for i in carries) else "maybe"
        fn = self.own.get(name) if n.k == "Call" else None
        if fn is None or self.depth > 3:
            return "maybe"
        return self.inside(fn, n.args, got, env)

    def inside(self, fn: lp.Node, args: list, got: list, env: dict):
        """A function of the same file with these arguments: what it returns, when every way through it agrees."""
        sub = {k: v for k, v in env.items() if k != "..."}
        last = len(args) - 1
        spread = last >= 0 and self.spread(args[last], env)
        for i, d in enumerate(fn.params):
            sub[id(d)] = self.nth(i - last + 1) if spread and i >= last else got[i] if i < len(got) else None
        if fn.vararg:
            sub["..."] = "all" if spread and last == len(fn.params) else "?"
        self.depth += 1
        ends = self.block(fn.body, sub)
        self.depth -= 1
        out = {v if how == "return" else None for how, v, _ in ends}
        if len(out) == 1:
            return out.pop()
        truths = {truth(v) for v in out}
        if len(truths) == 1 and None not in truths and not any(v in CARRY for v in out):
            return truths.pop()
        return "maybe" if any(v in CARRY for v in out) else "?"

    def picks(self, n: lp.Node) -> bool:
        """The call that runs the handler: it stands where the way to it was found, or calls something picked with a key."""
        f = n.fn if n.k == "Call" else n.obj
        while f.k == "Index" and f.key.k == "Str":
            f = f.obj
        if f.k == "Index":
            return f.key.k != "Num"
        return f.k == "Name" and f.decl is not None and f.name not in self.own and self.picked == (self.script.rel, n.line)

    def note(self, args: list, got: list, env: dict) -> None:
        for i, (a, v) in enumerate(zip(args, got)):
            if self.spread(a, env):
                self.arrived.add((i, "spread"))
            elif v in ("x", "maybe"):
                self.arrived.add((i, "value"))
            elif v in ("all", "whole"):
                self.arrived.add((i, "whole"))


def _dotted(n: lp.Node) -> str:
    if n.k == "Name":
        return n.name
    return f"{_dotted(n.obj)}.{n.key.value}" if n.k == "Index" and n.key.k == "Str" else "?"


def _children(s: lp.Node):
    """The expressions of a statement that is only watched for calls."""
    for name in ("call", "value", "target", "cond"):
        x = getattr(s, name, None)
        if isinstance(x, lp.Node):
            yield x


def key(n: lp.Node):
    return id(n.decl) if n.decl is not None else n.name


def truth(v) -> bool | None:
    if v is None or v is False:
        return False
    return None if v in ("?", "maybe") else True


def _arrives(fn, script, picked, source, place, nan) -> set[tuple] | None:
    try:
        return _Walk(fn, script, picked, source, place, nan).run()
    except (_Enough, RecursionError):
        return None


def finite(fn: lp.Node, script, picked: tuple, first: int, count: int) -> tuple[frozenset, bool]:
    """(which of the first `count` parameters of the handler are never NaN, whether that holds for all further ones too)."""
    good: set[int] = set()
    rest = True
    sources = ["..."] * bool(fn.vararg) + [d for i, d in enumerate(fn.params) if i >= first]
    for source in sources:
        seen = _arrives(fn, script, picked, source, 1, False)
        if not seen:
            if seen is None:
                return frozenset(), False
            continue
        for i, how in seen:
            if how != "spread":
                continue  # a single value: the way through the wrapper knows what was checked about it
            for p in range(i, count):
                if _arrives(fn, script, picked, source, p - i + 1, True) == set():
                    good.add(p)
            rest = rest and _arrives(fn, script, picked, source, "any", True) == set()
    return frozenset(good), rest and bool(good or not count)
