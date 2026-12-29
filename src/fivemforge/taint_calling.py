"""What a call gives back, and what happens inside of the function that is called. The part of taint.Trace that calls."""
from __future__ import annotations

import re

from . import luaparse as lp
from . import nanguard
from .flow import ENTRY_CALLS
from .flow_scripts import function_of, key_of, names_called
from .flow_sides import STRING_METHODS, SYNC_CALLERS, natives_named
from .taint_calls import ASYNC_CALLERS, CLOCK, DOES, PASS, PLAYER_OF, PURE, ROUND, classify, is_sql, meaning
from .taint_shapes import _about_sender, _mine, _number, _type, converted, known_text, shape, without
from .taint_values import (
    _MISSING,
    FINITE,
    NIL,
    NONE,
    NUMERIC,
    SURE,
    UNKNOWN,
    Args,
    Dispatch,
    Mark,
    State,
    V,
    common,
    decided,
    holds,
    join,
    last_of,
    merge,
    passed,
    proven,
    refused,
)


class Calling:
    def call(self, n: lp.Node, st: State, used: bool = True) -> V:
        name = names_called(n)
        base, callee = UNKNOWN, None
        last = last_of(name)
        if "funds" in meaning(last):
            self.weighed = True
        if n.k == "Method":
            base = self.eval(n.obj, st)
        elif n.fn.k == "Index":
            base = self.eval(n.fn.obj, st)
            key = key_of(n.fn)
            callee = st.env.get(key) if key else None
            if callee is None:
                callee = self.pick(n.fn, base, st)
        elif n.fn.k == "Name":
            callee = st.env.get(("d", id(n.fn.decl)) if n.fn.decl else ("g", name))
        else:
            callee = self.eval(n.fn, st)
        args = self.arguments(n.args, st)
        if name == "exports" or name.startswith("exports.") and n.k == "Call":
            return UNKNOWN
        if name == "table.insert" and len(args) == 2:
            self.put(n.args[0], args[0], args[1], st)
        if name == "assert" and args:
            st.assume(args[0].t, n.line, self.file())
            return args[0].but(node=None)
        if name == "error":
            st.dead = True
            return UNKNOWN
        if name in SYNC_CALLERS and args:
            rest = args.after(2 if name == "xpcall" else 1)
            hits = [h for h in self.bodies(args[0]) if h[0] not in self.stack]
            if args[0].store and not hits:
                self.dispatch(args[0].store, n, rest, st)
            return V(node=[self.inline(n, hits, rest, st) if hits and self.room() else self.unseen(rest)])
        row = classify(n, name)
        hits = self.targets(n, callee, row, name)
        if hits and self.room():
            v = self.inline(n, hits, args, st, base)
            if v.fields and PLAYER_OF.match(last) and args and _mine(args[0]):  # an object the project builds around the sender's data
                own = {"player", "mine"}
                v = v.but(fields={k: x if x.leaves or x.const or x.fn else x.but(tags=x.tags | own) for k, x in v.fields.items()})
            return v
        if callee is not None and callee.store and not row:  # `people[src].RemoveMoney()` says by its name what it does
            self.dispatch(callee.store, n, args, st)
            return UNKNOWN
        if row:
            self.record(row, n, name, base, args, st, used)
        self.closures(n, name, args, st)
        if self.side.call_yields(n, self.script) == 2:
            st.yielded = st.yielded or (self.path[0][2] if self.path else n.line)  # the line in the handler
            st.yields += 1
        return self.result(n, name, last, base, args, row, st)

    def room(self) -> bool:
        return len(self.stack) - self.floor <= self.DEPTH and self.steps < self.BUDGET

    @staticmethod
    def bodies(v: V) -> list[tuple]:
        """[(function, script, side, names it took along)] behind a value."""
        if not v.fn:
            return []
        return [(*hit, None) for hit in v.fn[3].reach(v.fn[1], v.fn[2])] if v.fn[0] == "g" else [v.fn]

    def targets(self, n: lp.Node, callee: V | None, row: tuple | None, name: str) -> list[tuple]:
        """The functions in view that this call runs. A name the rules know says more than code of another resource."""
        if row and row[0] == "place":
            return []
        hits = self.bodies(callee) if callee is not None and callee.fn else [(*hit, None) for hit in self.side.reach(function_of(n), self.script)]
        if row or name in PASS or name in PURE or name in ENTRY_CALLS:
            hits = [h for h in hits if h[2].res is self.side.res]
        return [h for h in hits if h[0] not in self.stack][:3]

    def dispatch(self, store: tuple, n: lp.Node, args: Args, st: State) -> None:
        table, path, names, raw = store
        if self.inside and table:
            whole = frozenset(leaf for v in args if v.direct for leaf in v.leaves if any(len(x) > len(leaf) and x[:len(leaf)] == leaf for x in names))
            self.dispatches.append(Dispatch(table, path, names, raw, *self.where(n.line), whole, frozenset(st.flags)))

    def nth(self, args: Args, i: int, name: str) -> V:
        """What parameter i of a called function gets."""
        if i < min(len(args), args.open):
            return args[i]
        t = args.tail
        if t is None:
            return NIL
        if i < args.open:
            return UNKNOWN
        if t.direct and len(t.leaves) == 1:
            leaf = next(iter(t.leaves))
            if any(d.name == name for d in self.scope.params):  # another value than the parameter of that name
                name = f"...{name}"
            v = self.client((name,) if leaf == ("...",) else (*leaf, name))
            return v if v.const else v.but(facts=v.facts | t.facts)
        return t

    def arrive(self, fn: lp.Node, args: Args, st: State) -> Args:
        """A registered function is reached: from here on its own parameters name what the client sent."""
        given = [self.nth(args, i, d.name) for i, d in enumerate(fn.params)]
        checked, rest = NONE, False
        if self.entry.start:  # the project's own code in front of the handler may turn NaN away
            w_fn, w_script, _, _, first, _ = self.entry.start
            checked, rest = nanguard.finite(w_fn, w_script, self.entry.picked, first, len(fn.params))
        out, self.args, self.scope = Args(), [], fn

        def renamed(v: V, leaf: tuple, more: frozenset = NONE) -> V:
            if not v.leaves or "player" in v.tags:
                return v
            if v.fields and not v.direct:
                fields = {k: renamed(x, (*leaf, str(k)), more) for k, x in v.fields.items()}
                return v.but(leaves=frozenset().union(*[x.leaves for x in fields.values()]), fields=fields)
            v = V(frozenset([leaf]), proven(v, st) | more, direct=True)
            fixed = self.client(leaf)
            return fixed if fixed.const else v
        for i, (d, v) in enumerate(zip(fn.params, given)):
            if v.leaves and "player" not in v.tags:
                self.args.append(d.name)
            out.append(renamed(v, (d.name,), FINITE if i in checked else NONE))
        if fn.vararg and (args.tail is not None and args.tail.leaves or any(v.leaves for v in args[len(fn.params):])):
            self.args.append("...")
            out.open, out.tail = len(out), V(frozenset([("...",)]), FINITE if rest else NONE, direct=True)
        return out

    def inline(self, n: lp.Node, hits: list, args: Args, st: State, base: V = UNKNOWN) -> V:
        """Runs a function in view with these arguments. Its checks count for the caller when they decide the result."""
        results = []
        method = n.k == "Method" and not names_called(n).startswith("exports.")
        step = (self.side.res.name, self.script.rel, n.line, names_called(n))
        arrived = False
        for fn, script, side, env in hits:
            sub, given = st.below(env), args
            colon = fn.up.k == "Function" and fn.up.method
            if colon and (method or args):
                sub.env.own["self"] = base if method else args[0]
                given = args if method else args.after(1)
            elif method:
                given = args.before(base)
            keep = self.script, self.side, self.returns, self.breaks, self.path, self.inside, self.floor, self.scope
            if not self.inside and (fn is self.entry.fn or id(fn) in self.scopes):
                given = self.arrive(fn, given, st)
                sub.facts = {}
            if fn is self.entry.fn and not self.inside:
                self.path, self.inside, self.floor = [], True, len(self.stack)
                arrived = self.arrived = True
            else:
                self.path = [*self.path, step]
            for i, d in enumerate(fn.params):
                sub.env.own[("d", id(d))] = self.nth(given, i, d.name)
            if fn.vararg:
                rest = given.after(len(fn.params))
                v = rest.tail if rest.tail is not None and rest.open == 0 else UNKNOWN
                for x in rest[:rest.open]:
                    v = x if v is UNKNOWN else join(v, x)
                sub.env.own["..."] = v.but(node=rest)
            self.script, self.side, self.returns, self.breaks = script, side, [], []
            self.stack.append(fn)
            end = self.block(fn.body, sub)
            self.stack.pop()
            if not end.dead:
                self.returns.append((Args(), end))
            if arrived:
                for vals, s in self.returns:
                    if s is end or vals and holds(vals[0]) is not False:
                        self.note(s)
            results += self.returns
            self.script, self.side, self.returns, self.breaks, self.path, self.inside, self.floor, self.scope = keep
        if not results:  # it always raises or never returns
            return UNKNOWN
        before = st.items()
        yes, no, value = [], [], None
        extra: list[V] = []
        for vals, s in results:
            s.dead = False
            v = vals[0] if vals else NIL
            kept, certain = s.items() - before, holds(v)
            if certain is not False:
                yes.append(kept | v.t)
            if certain is not True:
                no.append(kept | v.f)
            if not (v.const and v.const[0] is None):
                w = v.but(facts=v.facts | (proven(v, s) if v.leaves else NONE), t=NONE, f=NONE, node=None)
                value = w if value is None else join(value, w)
            for i, x in enumerate(vals[1:]):
                if i < len(extra):
                    extra[i] = join(extra[i], x)
                else:
                    extra.append(x)
        firsts = [decided(vals[0], s) if vals else None for vals, s in results]
        if len(set(firsts)) > 1 and _MISSING not in firsts and extra:
            value, extra = self.sorted_by_first(firsts, results, value, extra)
        end = merge([s for _, s in results])
        if any(side.res is not self.side.res and not side.waits(fn, script) for fn, script, side, _ in hits):
            end.yielded, end.yields = st.yielded, st.yields  # another resource waits only now and then, as when it loads something
        for k, v in end.env.own.items():  # the callee's locals are gone, what it did to shared names stays
            if isinstance(k, tuple) and (k[0] == "g" or st.env.get(k) is not None):
                st.env.own[k] = v
        st.facts, st.flags, st.failed, st.done = end.facts, end.flags, end.failed, end.done
        st.yielded, st.yields, st.funds = end.yielded, end.yields, end.funds
        out = value or NIL
        if no and holds(out):
            out = out.but(tags=out.tags | {"maybe"})
        t, f = common(yes), common(no)
        const = out.const if len(results) == 1 or value is None else None
        if not arrived and const is None:
            t, f = self.said(t, n, args), self.said(f, n, args)
            if not any(x[1] in ("perm", "job") for x in t | f if x[0] != "fact"):
                sure, unsure = self.named(n, base, args)
                t, f = t | sure, f | unsure
        f |= frozenset(Mark(("failed", x[1]), x.label) for x in t if x[0] == "flag" and x[1] in ("perm", "job"))
        last, mine = last_of(names_called(n)), any(map(_mine, args))
        if "funds" in meaning(last):
            t, f = t | passed("funds") | {("fact", leaf, "known") for x in args for leaf in x.leaves}, f | passed("funds")
            out = out.but(tags=out.tags | {"money"})
        elif PLAYER_OF.match(last) and not out.leaves and not out.const:
            out = out.but(tags=out.tags | {"player"} | ({"mine"} if mine else set()))
        if mine and "mine" not in out.tags:
            out = out.but(tags=out.tags | {"about"})  # looked up for the sender: `#characters(license) >= 3`
        return out.but(t=t, f=f, const=const, node=extra or None)

    @staticmethod
    def sorted_by_first(firsts: list, results: list, value: V | None, extra: list[V]) -> tuple[V | None, list[V]]:
        """The results of a function that stand together, for `local action, amount = parse(data)`."""
        rows: dict = {}
        for first, (vals, s) in zip(firsts, results):
            row = [x.but(facts=x.facts | proven(x, s), t=NONE, f=NONE) if x.leaves else x for x in vals[1:]]
            row += [NIL] * (len(extra) - len(row))
            rows[first] = [join(a, b) for a, b in zip(rows[first], row)] if first in rows else row
        group = object()
        extra = [x.but(among=(group, {k: row[i] for k, row in rows.items()})) for i, x in enumerate(extra)]
        return value and value.but(among=(group, {k: V(const=(k,)) for k in rows})), extra

    def asked(self, n: lp.Node, args: list[V]) -> str:
        """A call in the author's words, with the values that names have in this case: HasRight(src, 'bans')."""
        fixed = [repr(v.const[0]) if a.k in ("Name", "Index", "Bin") and v.const and isinstance(v.const[0], (str, int, float)) else None
                 for a, v in zip(n.args, args)]
        if not any(fixed):
            return self.source(n)
        return f"{names_called(n)}({', '.join(x or self.source(a) for a, x in zip(n.args, fixed))})"

    def said(self, items: frozenset, n: lp.Node, args: list[V]) -> frozenset:
        """The caller's own words for a permission that a function checked."""
        words = self.asked(n, args) if items else ""
        return frozenset(Mark(x, words) if x[0] != "fact" and x[1] in ("perm", "job") else x for x in items)

    def named(self, n: lp.Node, base: V, args: list[V]) -> tuple[frozenset, frozenset]:
        """What a function of this name decides about the sender when its result is tested."""
        name = names_called(n)
        means = meaning(last_of(name)) - {"funds"} | ({"perm"} if {name, last_of(name)} & self.side.code.guards else set())
        if not means or not _about_sender(base, args):
            return NONE, NONE
        yes = no = NONE
        for what in means & {"perm", "job"}:
            yes, no = yes | passed(what, self.asked(n, args)), no | refused(what, self.asked(n, args))
        both = frozenset().union(*[passed(x) for x in means & {"distance", "cooldown"}])
        return yes | both, no | both

    def closures(self, n: lp.Node, name: str, args: Args, st: State) -> None:
        """Functions passed along run with what is known here; behind an async call `source` is gone."""
        for v in args:
            if not v.fn or v.fn[0] == "g" or v.fn[0] in self.stack or not self.room():
                continue
            fn, script, side, env = v.fn
            sub = st.below(env)
            if ASYNC_CALLERS.search(name):
                sub.yielded = sub.yielded or (self.path[0][2] if self.path else n.line)
                sub.yields += 1
            others = [x for x in args if x is not v]
            row = self.database(args) if is_sql(name) else None
            tags = {"mine"} if any(_mine(x) for x in others) else set()
            for i, d in enumerate(fn.params):
                about = frozenset().union(*[x.leaves for x in others])
                sub.env.own[("d", id(d))] = row if row and i == 0 else V(tags=self.field_tags(d.name) | tags, of=about)
            keep = self.script, self.side, self.returns, self.breaks
            self.script, self.side, self.returns, self.breaks = script, side, [], []
            self.stack.append(fn)
            self.block(fn.body, sub)
            self.stack.pop()
            self.script, self.side, self.returns, self.breaks = keep

    def result(self, n: lp.Node, name: str, last: str, base: V, args: Args, row: tuple | None, st: State) -> V:
        a = args[0] if args else UNKNOWN
        leaves = frozenset().union(*[x.leaves for x in args]) if args else NONE
        if name == "tonumber" or name == "math.tointeger":
            if a.const:
                return a if _number(a.const[0]) else UNKNOWN
            got = {"number"} | ({"int", "finite"} if name == "math.tointeger" else set())
            return a.but(facts=a.facts | got, tags=a.tags | {"cast"}, t=frozenset(("fact", x, y) for x in a.leaves for y in got), f=NONE,
                         node=None, fn=None)
        if name in ("type", "math.type"):
            t = frozenset(("fact", x, "number") for x in a.leaves) if name == "math.type" else NONE
            kind = "function" if self.bodies(a) else "table" if a.fields is not None else _type(a.const[0]) if a.const else ""
            return V(a.leaves, tags=frozenset(["type"]), t=t, direct=a.direct, const=(kind,) if kind and name == "type" and not a.leaves else None)
        if ROUND.search(name) and args:
            return a.but(facts=a.facts | {"int"}, tags=a.tags | {"floored"}, t=NONE, f=NONE, node=None, const=None)
        if name in ("math.min", "math.max") and len(args) > 1:
            fact, fixed = "max" if name == "math.min" else "min", any(not x.leaves for x in args)
            facts = set(a.facts if a.leaves else args[1].facts) | ({fact} if fixed else set())
            if fixed and not a.leaves:  # math.max(1, n) gives 1 for NaN, math.max(n, 1) gives NaN
                facts.add("finite")
            return V(leaves, frozenset(facts), a.tags | args[1].tags)
        if name in ("math.clamp", "lib.math.clamp"):
            return V(leaves, a.facts | {"min", "max", "finite"})
        if name == "math.abs":
            return V(leaves, a.facts | {"min"}, a.tags)
        if name == "GetCurrentResourceName" or name == "GetInvokingResource" and self.path:
            return V(const=(self.side.res.name if name == "GetCurrentResourceName" else self.home.name,))
        text = name in PASS or n.k == "Method" and n.name in STRING_METHODS
        if text and last in ("match", "find", "gsub", "rep"):
            return self.pattern(last, [base, *args] if n.k == "Method" else [*args])
        if text:
            return self.passed_on(n, name, last, base, args, leaves, st)
        if name in CLOCK:
            return V(tags=frozenset(["time"]))
        about = {"mine"} if _mine(base) or any(_mine(x) for x in args) else {"other"} if leaves or "other" in base.tags or any("other" in x.tags
                for x in args) else set()
        if last == "GetEntityCoords":
            return V(tags=frozenset({"coords"} | about))
        if last == "GetVehicleNumberPlateText":
            exists = frozenset(("fact", x, "exists") for x in leaves)
            return V(tags=frozenset({"plate"} | about), t=exists, f=exists, of=leaves)
        if last == "Entity":
            v = self.unseen(args)
            return v.but(tags=v.tags | {"bag"} | about)
        if last == "GetPlayerPed":
            return V(a.leaves, tags=frozenset({"ped"} | about), direct=a.direct)
        if name in ("NetworkGetEntityFromNetworkId", "NetToVeh", "NetToEnt", "NetToPed", "NetToObj", "GetVehiclePedIsIn"):
            self.use("key", name, n, {"key": a}, st)
            return V(a.leaves, tags=frozenset({"entity"} | about), direct=a.direct)
        if last in ("GetPlayers", "GetActivePlayers", "GetExtendedPlayers", "GetQBPlayers"):
            return V(tags=frozenset(["players"]))
        if name == "setmetatable":
            return a
        if name in PURE:
            return UNKNOWN
        if is_sql(name):
            return self.database(args)
        tags = set(self.field_tags(last)) | about
        if "funds" in meaning(last):
            return V(tags=frozenset({"money"} | about), t=passed("funds") | {("fact", x, "known") for x in leaves}, f=passed("funds"), of=leaves)
        if row and row[0] in ("money-", "item-"):
            return V(tags=frozenset(["bool"]), t=passed("paid") | {("fact", x, y) for x in leaves for y in ("known", "max", "finite")})
        if PLAYER_OF.match(last) or last in ("Player", "GetPlayerIdentifier", "GetPlayerIdentifierByType", "GetPlayerIdentifiers"):
            what = {"player"} if PLAYER_OF.match(last) else set()
            if a.leaves:
                return V(a.leaves, a.facts, frozenset(what | about), t=frozenset(("fact", x, "exists") for x in a.leaves), direct=a.direct)
            return V(tags=frozenset(what | about))
        yes, no = self.named(n, base, args)
        if natives_named(name):
            exists = frozenset(("fact", x, "exists") for x in leaves)
            return V(tags=frozenset(tags), t=yes | exists, f=no | exists, of=leaves)
        if "money" in tags or "player" in base.tags:
            return V(tags=frozenset(tags | (base.tags & {"player"})), t=yes, f=no, of=leaves)
        if DOES.match(last):  # `local id = db.add(data)`: that it worked says nothing about the data
            return V(tags=frozenset(tags), of=leaves)
        v = self.unseen(args)
        return v.but(tags=v.tags | tags, t=yes | v.t, f=no | v.f)

    @staticmethod
    def unseen(args: list[V]) -> V:
        """The answer of code out of view: whatever it was given may have been checked there."""
        leaves = frozenset().union(*[x.leaves for x in args])
        checked = frozenset(("fact", x, "checked") for x in leaves) | (passed("check") if args else NONE)
        return V(tags=frozenset({"mine"} if any(map(_mine, args)) else {"other"} if leaves else ()), t=checked, f=checked, of=leaves)

    @staticmethod
    def passed_on(n: lp.Node, name: str, last: str, base: V, args: Args, leaves: frozenset, st: State) -> V:
        """Text functions, vectors, tables taken apart: the client's part stays in the result."""
        a = args[0] if args else UNKNOWN
        src = base.leaves | leaves
        if last in ("vec3", "vector3", "vec2", "vector2", "vec4", "vector4"):
            facts = frozenset.intersection(*[proven(x, st) for x in args if x.leaves]) & {"finite", "number", *SURE} if leaves else NONE
            return V(src, facts, frozenset(["clientcoords" if src else "coords"]))
        if last == "format":
            parts = [base, *args] if n.k == "Method" else [*args]
            specs = re.findall(r"%[-+ #0]*\d*(?:\.\d+)?([a-zA-Z])", known_text(parts[0])) if parts else []
            safe = [proven(x, st) & {"number", "int", "known", "checked", "plain"} or (NUMERIC if 0 < i <= len(specs) and specs[i - 1] in "dixXfgeu" else NONE)
                    for i, x in enumerate(parts) if x.leaves]  # %d raises for anything but a number
            values = iter(parts[1:])
            text = re.sub(r"%[-+ #0]*\d*(?:\.\d+)?[a-zA-Z]", lambda m: known_text(next(values, UNKNOWN)), known_text(parts[0])) if parts else "\0"
            whole = [spec in "di" for spec in specs]
            tags = frozenset().union(*[x.tags for x in parts]) & {"mine", "other", "plate", "bag"} | {"text"} | converted(
                [x for i, x in enumerate(parts[1:]) if not (i < len(whole) and whole[i])])  # %d makes 1 of '01'
            return V(src, frozenset(["number"]) if safe and all(safe) else NONE, tags, const=(text,) if "\0" not in text and not src else None,
                     text=text)
        one = base if base.leaves or base.tags & {"plate", "bag"} else a
        if last == "encode" and a.leaves and a.direct:
            return V(src, tags=a.tags & {"mine", "other"} | {"whole"})
        if name in ("table.unpack", "select"):
            return V(src, tags=one.tags & {"mine", "other"}, direct=one.direct)
        if last == "tostring" and a.const:
            return V(const=(known_text(a),)) if known_text(a) != "\0" else UNKNOWN
        if last in ("clone", "deepclone"):
            return a.but(node=None)
        return V(src, one.facts & {"plain", "flat"}, one.tags & {"mine", "other", "plate", "bag"} | ({"text"} if last == "tostring" else NONE),
                 direct=one.direct and len(src) == 1
                 and last in ("tostring", "lower", "upper", "strtrim", "trim"))

    @staticmethod
    def pattern(last: str, args: list[V]) -> V:
        """match, find, gsub and rep with a fixed pattern prove which characters are left."""
        v = args[0] if args else UNKNOWN
        if last == "rep":  # ('?, '):rep(#list): the client chooses how often, not what
            return V(v.leaves, v.facts, frozenset(["text"]), text="" if v.const or v.text == "" else None)
        pat = args[1].const[0] if len(args) > 1 and args[1].const and isinstance(args[1].const[0], str) else None
        literal = last == "find" and len(args) > 3 and holds(args[3])
        if not v.leaves or pat is None or literal and pat not in ("/", "\\", ".."):
            return V(v.leaves | frozenset().union(*[x.leaves for x in args[1:]]), tags=v.tags & {"mine", "other", "plate", "bag"})
        if last == "gsub":
            to = args[2].const[0] if len(args) > 2 and args[2].const else None
            left = without(pat) if to in ("", "_", "-") else NONE
            return V(v.leaves, left | (v.facts & {"plain", "flat"}))
        whole, inside, absent = shape("%.%." if literal and pat == ".." else pat)
        t = {("fact", x, y) for x in v.leaves for y in (*whole, "string")} if v.direct else set()
        f = {("fact", x, y) for x in v.leaves for y in absent} if v.direct else set()
        if last == "find":
            return V(tags=frozenset(["bool"]), t=frozenset(t), f=frozenset(f))
        return V(v.leaves, frozenset(inside), t=frozenset(t), f=frozenset(f))

    @staticmethod
    def database(args: Args) -> V:
        """The answer of a statement. A row that came back says that it exists; with the sender in the condition, that it is theirs."""
        text = known_text(args[0]).lower() if args else ""
        bound = [x for v in args[1:] for x in (v.fields.values() if v.fields else [v])]
        leaves = frozenset().union(*[x.leaves for x in bound])
        mine = any(_mine(x) for x in bound)
        tags = frozenset({"row"} | ({"mine"} if mine else set()))
        verb = re.match(r"\s*(\w*)", text)[1]
        if verb in ("insert", "replace"):
            return V(tags=tags)
        where = mine and re.search(r"\bwhere\b", text)
        also = any(not x.leaves and not x.const for x in bound)  # another condition of the server's own: `WHERE id = ? AND number = ?`
        told = ("exists", "known", "owner") if where else ("exists", "known", "row", "checked") if also else ("exists", "known", "row")
        t = frozenset(("fact", x, y) for x in leaves for y in told)
        if verb in ("update", "delete"):
            t |= passed("check") if where else NONE
            t |= passed("paid") if re.search(r"`?(\w*(?:money|cash|bank|balance|amount|count)\w*)`?\s*=\s*`?\1`?\s*-", text) else NONE
            tags |= {"affected"}
        elif where and not re.search(r"\bfrom\s+`?(?:users|players|characters|accounts)\b", text):  # what the server wrote down about the sender
            return V(tags=tags, t=t | passed("state") | (passed("owns") if leaves else NONE), f=passed("state"), of=leaves)
        return V(tags=tags, t=t, of=leaves)
