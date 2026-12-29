"""How a value comes out of an expression: names, tables, sums, comparisons. The part of taint.Trace that reads."""
from __future__ import annotations

from functools import cache

from . import luaparse as lp
from .flow_scripts import key_of, names_called
from .taint_calls import COUNT, DUTY, JOB, LIMIT, LOOSE, MONEY, NOUN, OPPOSITE, ORDINARY, OWNER, PERM, PLAYERS, STAYS
from .taint_shapes import _above, _difference, _either, _negative, _number, _same, converted, known_text, last_as_fallback, sender
from .taint_values import _MISSING, CONSOLE, FINITE, NIL, NONE, SURE, UNKNOWN, Args, State, V, _key, common, holds, join, passed, proven, refused


class Reading:
    def arguments(self, nodes: list, st: State) -> Args:
        out = Args()
        for i, n in enumerate(nodes):
            v = self.eval(n, st)
            if i < len(nodes) - 1 or n.k not in ("Call", "Method", "Vararg"):
                out.append(v)
            elif n.k == "Vararg" and isinstance(v.node, Args):
                out.open = len(out) + v.node.open
                out += v.node
                out.tail = v.node.tail
            else:
                if n.k == "Vararg" or names_called(n) in ("table.unpack", "unpack"):
                    out.open = len(out)
                out.append(v)
                if n.k != "Vararg" and v.node:
                    out += v.node
                out.tail = V(v.leaves, v.facts, v.tags, direct=v.direct)
        return out

    def values(self, nodes: list, st: State, names: list[str]) -> list[V]:
        """One value for each of these variables."""
        out = self.arguments(nodes, st)
        rest = out.tail.but(direct=False) if out.tail is not None else NIL
        return [self.nth(out, i, name) if i >= out.open else out[i] if i < len(out) else rest for i, name in enumerate(names)]

    def assign(self, t: lp.Node, v: V, st: State, quiet: bool = False) -> None:
        key = key_of(t)
        if key:
            st.env.forget(key)
            for gap in [x for x in st.facts if x[:1] == ("-",) and key in x]:
                del st.facts[gap]
            st.env.own[key] = v.but(const=None, text=None) if key[0] == "g" and v.const and v.const[0] is not None else v
            whole = st.env.get(key[:-1]) if len(key) > 2 else None
            if whole is not None and whole.leaves and whole.direct:  # `data.count = math.max(1, data.count)` goes along with data
                st.env.own[key[:-1]] = whole.but(fields={**(whole.fields or {}), key[-1]: self.settle(v, st)})
        if t.k == "Index":
            base = self.eval(t.obj, st)
            idx = self.eval(t.key, st)
            if (idx.leaves or v.leaves) and (key_of(t.obj) in self.side.state or base.tags & {"record", "player", "mine"}):
                self.use("keep", lp.dotted(t.obj) or "table", t, {"key": idx, "value": v}, st)
            if (v.leaves or v.fields and any(x.leaves for x in v.fields.values())) and not idx.leaves and self.inside \
                    and not st.flags.keys() & {"perm", "job"}:
                self.remember(t, base, v, st)
            if not quiet and v.leaves:
                self.ledger(t, "", v, st, t.line)
            if not key:
                self.put(t.obj, base, v, st)

    def remember(self, t: lp.Node, base: V, v: V, st: State) -> None:
        """`jobs[src] = { spot = spot }`: a later request of the same player finds it there."""
        to = self.pick(t, base, st)
        if not (to.store and to.store[0] and "mine" in to.tags):
            return

        def note(path: tuple, x: V) -> None:
            if x.fields is not None and not x.direct:
                for k, y in x.fields.items():
                    note((*path, str(k)), y)
            elif x.leaves and not {"record", "sum"} <= x.tags:  # not a balance that goes up and down
                old, spot = self.kept.get((to.store[0], (*to.store[1], *path))), (to.store[0], (*to.store[1], *path))
                x = x.but(node=t, tags=x.tags & STAYS, text=".".join((self.words(t), *path)), store=None, fn=None, t=NONE, f=NONE)
                self.kept[spot] = x if old is None else join(old, x).but(node=t, text=old.text)
        note((), self.settle(v, st))

    def recall(self, v: V) -> V:
        if not (v.store and v.store[0] and "mine" in v.tags and self.inside):
            return v
        spot = v.store[0], v.store[1]
        self.asks.add(spot)
        old = self.memory.get(spot)
        if old is None:
            return v
        gone = NONE if "owner" in old.facts else {"mine"}  # what the client chose is not the sender's, unless it was proven to be
        return old.but(tags=old.tags | v.tags - gone, store=v.store, t=v.t, f=v.f)

    def put(self, target: lp.Node, base: V, v: V, st: State) -> None:
        """`lines[#lines + 1] = { item = item, count = n }`: what a loop over the list will see, with what is proven now."""
        if base.leaves:
            if base.direct and holds(v) is False:
                self.use("filter", lp.dotted(target) or "table", target, {"table": base}, st)
            return
        key = key_of(target)
        if key and base.fields is not None and st.env.get(key) is not None:
            v, old = self.settle(v, st), base.fields.get("*")
            st.env.own[key] = base.but(fields={**base.fields, "*": v if old is None else join(old, v)})

    def settle(self, v: V, st: State) -> V:
        """The value with what is proven about it here."""
        if v.fields:
            v = v.but(fields={k: self.settle(x, st) for k, x in v.fields.items()})
        return v.but(facts=v.facts | proven(v, st)) if v.leaves else v

    def ledger(self, t: lp.Node, op: str, v: V, st: State, line: int) -> None:
        """`balances[src] = balances[src] + amount`: money the resource keeps itself."""
        if t.k != "Index" or not v.leaves:
            return
        name = lp.dotted(t) or lp.dotted(t.obj) or (str(t.key.value) if t.key.k == "Str" else "")
        if MONEY.search(name) and (op or "sum" in v.tags):
            kind = "money-" if op == "-" or "minus" in v.tags else "money+"
            self.sink(kind, name, t, {"amount": v}, st)
        elif COUNT.search(name) and (op or "sum" in v.tags) and self.eval(t.obj, st).fields is None:
            self.use("stock", name, t, {"amount": v}, st)

    def member(self, base: V, key, st: State) -> V:
        if base.fields and key in base.fields:
            v = base.fields[key]
            if v.fields is not None and "perm" in self.field_tags(str(key)):  # ctx.can.sell, where the server filled in `can`
                v = v.but(tags=v.tags | {"perm"})
            return v.but(tags=v.tags | {"record"}) if "record" in base.tags and "record" not in v.tags else v
        if base.fields and not base.direct and base.leaves and "player" not in base.tags:  # a table of the server with client values in it
            listed = [x for k, x in base.fields.items() if key == "*" and not isinstance(k, str)]
            if listed:
                v = listed[0]
                for x in listed[1:]:
                    v = join(v, x)
                return v
            if base.leaves <= frozenset().union(*[x.leaves for x in base.fields.values()]):
                return UNKNOWN  # the client's part is in the other fields
        name = str(key)
        if base.leaves and "player" not in base.tags:
            if "clientcoords" in base.tags and not base.direct:
                return V(base.leaves, base.facts, base.tags & {"clientcoords", "cast"})
            deep = len(max(base.leaves, key=len)) < 5
            leaves = frozenset((*leaf, name) for leaf in base.leaves) if deep else base.leaves
            if base.direct and self.inside:
                self.read |= leaves
            if deep and self.entry.bound and len(leaves) == 1 and (fixed := self.entry.bound.get((id(self.scope), next(iter(leaves))))) is not None:
                return fixed
            return V(leaves, base.facts & {"known", "checked"}, base.tags & {"clientcoords"}, direct=base.direct)
        tags = self.field_tags(name)
        keep = base.tags & {"player", "money", "job", "coords", "server", "mine", "other", "row", "record", "bag"}
        yes = no = NONE
        if sender(base):
            if "perm" in tags | base.tags and not NOUN.match(name) or "job" in tags and DUTY.search(name):
                what = "perm" if "perm" in tags | base.tags else "job"
                yes, no = passed(what, name), refused(what, name)
            if LIMIT.search(name):
                yes = no = yes | passed("cooldown")
        store = (*base.store[:1], (*base.store[1], name), *base.store[2:]) if base.store else None
        return self.recall(V(tags=tags | keep, t=yes, f=no, of=base.of | (base.leaves if "player" in base.tags else NONE), store=store))

    @staticmethod
    @cache
    def field_tags(name: str) -> frozenset:
        tags = set()
        if MONEY.search(name):
            tags.add("money")
        if JOB.search(name):
            tags.add("job")
        if PERM.search(name):
            tags.add("perm")
        return frozenset(tags)

    def eval(self, n: lp.Node, st: State, used: bool = True) -> V:
        self.steps += 1
        k = n.k
        if k == "Name":
            return self.name(n, st)
        if k in ("Str", "Num"):
            v = getattr(n, "constant", None)
            if v is None:
                v = n.constant = V(const=(n.value,))
            return v
        if k == "Index":
            return self.index(n, st)
        if k in ("Call", "Method"):
            return self.call(n, st, used)
        if k == "Bin":
            return self.binary(n, st)
        if k == "Un":
            v = self.eval(n.e, st)
            if n.op == "not":
                certain = holds(v)
                return V(t=v.f, f=v.t, tags=v.tags & {"mine", "other"}, const=None if certain is None else (not certain,))
            if n.op == "#":
                if "coords" in v.tags or "clientcoords" in v.tags or _difference(n.e):
                    whose = "clientdist" if v.leaves or "clientcoords" in v.tags else "dist"
                    return V(v.leaves, frozenset(["min"]), v.tags & {"mine", "other"} | {whose})
                return V(v.leaves, frozenset(["int", "min", "finite"]), v.tags | {"size"}, direct=v.direct)
            have = proven(v, st)
            turned = {"min"} if "below" in have else {"below"} if "min" in have else set()  # `change(ref, -amount)` after `amount <= 0`
            return V(v.leaves, v.facts - {"min", "max", "positive", "below"} | turned, v.tags, const=(-v.const[0],) if v.const
                     and _number(v.const[0]) else None)
        if k == "Paren":
            return self.eval(n.e, st).but(node=None)
        if k == "Func":
            return V(fn=(n, self.script, self.side, st.env))
        if k == "Table":
            return self.table(n, st)
        if k == "Vararg":
            return st.env.get("...") or UNKNOWN
        if k in ("Nil", "True", "False"):
            return V(const=({"Nil": None, "True": True, "False": False}[k],))
        return V(const=(getattr(n, "value", None),)) if k == "Hash" else UNKNOWN

    def table(self, n: lp.Node, st: State) -> V:
        leaves, tags, fields, place = set(), {"table"}, {}, 0
        for key, x in n.items:
            v = self.eval(x, st)
            if key is None:
                place += 1
                fields[place] = v
                if x.k == "Vararg" and x is n.items[-1][1] and v.leaves and v.direct:
                    return v.but(tags=v.tags | {"table"})  # { ... }
            elif key.k in ("Str", "Num"):
                fields[key.value] = v
            else:
                self.eval(key, st)
            leaves |= {leaf for leaf in v.leaves if not proven(V(frozenset([leaf]), v.facts, direct=v.direct), st) & SURE}
            tags |= v.tags & {"sum", "coords"}
        return V(frozenset(leaves), tags=frozenset(tags), fields=fields if len(fields) < 60 else None)

    def name(self, n: lp.Node, st: State) -> V:
        d = n.decl
        if d is None:
            v = st.env.get(("g", n.name))
            if v is not None:
                return v
            if n.name == "source":
                if self.inside:
                    self.uses_source = True
                    if st.yielded and self.side.name == "server" and self.side.res is self.home:
                        self.stale.append((self.script.rel, n.line, st.yielded))
                return V(tags=frozenset(["src", "mine"]))
            return self.latch(n, V(tags=self.field_tags(n.name) | {"server"}, fn=("g", n, self.script, self.side)))
        v = st.env.get("self" if d.kind == "self" else ("d", id(d)))
        if v is not None and v.among and (sure := st.facts.get(("case", v.among[0]))):
            return v.among[1][next(iter(sure))[1]]
        if v is not None:
            return v.but(const=None, fields=None, text=None) if d.writes and (v.const or v.fields) and id(d) in self.script.shared else v
        if d.kind == "local" and d.value is not None and not d.writes and d.value.k in ("Str", "Num", "True", "False"):  # an upvalue
            return self.eval(d.value, st)
        return self.latch(n, V(tags=self.field_tags(d.name) | {"server"}, fn=("g", n, self.script, self.side)))

    def latch(self, n: lp.Node, v: V) -> V:
        """`if robbed then return end ... robbed = true`: one name for all, turned round by the function that asks for it."""
        turned = {kind for owner, kind in self.script.turns.get((n.name, id(n.decl)), ()) if owner in self.stack} if self.inside and (n.decl is None or n.decl.writes) else ()
        return v.but(t=passed("lock")) if "False" in turned else v.but(f=passed("lock")) if "True" in turned else v

    def reached(self, base: V, n: lp.Node, st: State) -> None:
        """Items[name].price raises when name is unknown, so past it the lookup succeeded."""
        if base.t and not base.leaves and not n.safe:
            st.assume(base.t, n.line, self.file())

    def index(self, n: lp.Node, st: State) -> V:
        key = key_of(n)
        if key and (v := st.env.get(key)) is not None:
            return v
        return self.pick(n, self.eval(n.obj, st), st)

    def pick(self, n: lp.Node, base: V, st: State) -> V:
        """base[key]"""
        self.reached(base, n, st)
        if n.key.k in ("Str", "Num"):
            return self.member(base, n.key.value, st)
        idx = self.eval(n.key, st)
        if idx.const and base.fields and idx.const[0] in base.fields:
            return base.fields[idx.const[0]]
        if not idx.leaves and base.fields and "*" in base.fields:
            return base.fields["*"]
        if idx.const and self.entry.bound and (fixed := self.entry.bound.get((self.side.place(n, self.script), idx.const[0]))) is not None:
            return fixed
        place = None
        if not (base.leaves and "player" not in base.tags):
            place = self.side.place(n, self.script)
            if place is None and base.fn and base.fn[0] == "g":
                held = base.fn[3].place(base.fn[1], base.fn[2])
                place = held and (held[0], (*held[1], "*"))
            if place in self.entry.bound:
                return self.entry.bound[place]
        if base.leaves and "player" not in base.tags:
            if "index" in idx.tags:  # `for i = 1, #lines do lines[i]` is the same as ipairs(lines)
                return self.member(base, "*", st)
            return V(base.leaves, tags=base.tags & {"clientcoords"})
        name = lp.dotted(n.obj) or ""
        last = name.rpartition(".")[2]
        tags = base.tags & {"money", "job", "perm", "player", "server", "mine", "other"} | (idx.tags & {"other"})
        if idx.const and str(idx.const[0]).lower() in ORDINARY:  # level[need] with need = 'user'
            tags |= {"ordinary"}
        store = (place, (), idx.leaves, idx.direct) if place else None
        if PLAYERS.match(last) and not base.leaves and not idx.const:  # Players[src]: the player's own data, as if a function had returned it
            whose = idx.tags & {"mine", "other"} or ({"other"} if idx.leaves else set())
            return V(idx.leaves, tags=frozenset({"player"} | whose), t=frozenset(("fact", x, "exists") for x in idx.leaves),
                     direct=idx.direct)
        limit = passed("cooldown") if LIMIT.search(name) else NONE
        # filled while the server runs, or part of what the player has: an entry is something that happened
        kept = key_of(n.obj) in self.side.state or "player" in base.tags
        if idx.leaves:
            self.use("key", name or "table", n, {"key": idx}, st)
            known = frozenset(("fact", leaf, "known") for leaf in idx.leaves) if idx.direct else NONE
            if not idx.direct and "number" in idx.facts:
                known = frozenset(("fact", leaf, x) for leaf in idx.leaves for x in ("max", "finite", "int"))
            return V(tags=tags | {"lookup"}, t=known | limit | (passed("state") if kept else NONE), f=(passed("lock") | limit) if kept else NONE,
                     of=idx.leaves, store=store)
        if "other" in idx.tags:
            return V(tags=tags, store=store)
        if idx.tags & {"src", "mine"}:
            tags |= {"mine"}
            if PERM.search(name) and not limit:
                return V(tags=tags, t=passed("perm", f"{name}[...]"), f=refused("perm", f"{name}[...]"), store=store)
            if not kept and not limit and "job" in idx.tags | base.tags:
                return V(tags=tags | {"job"}, t=passed("job", f"{name}[...]"), f=refused("job", f"{name}[...]"), store=store)
            if "perm" in idx.tags and not limit:  # level[me.group] is the sender's rank as well
                tags |= {"perm"}
                if not kept and not self.for_all(n.obj):
                    return V(tags=tags, t=passed("perm", f"{name}[...]"), f=refused("perm", f"{name}[...]"), store=store)
        if idx.const is None and (base.fn and kept or "record" in base.tags):  # a table of the resource, by player or by record
            return self.recall(V(tags=tags | {"record"}, t=passed("state") | limit, f=passed("lock") | limit, store=store))
        return self.recall(V(tags=tags, t=limit, f=limit, store=store))

    def for_all(self, table: lp.Node) -> bool:
        """`{ user = 0, admin = 2 }`: a list of all ranks. To be in it is no right."""
        spot = self.side.place(table, self.script)
        return spot is not None and any(spot[0].kept((*spot[1], x)) for x in ORDINARY)

    def arith(self, op: str, a: V, b: V, st: State, n: lp.Node) -> V:
        leaves = a.leaves | b.leaves
        tags = (a.tags | b.tags) & {"money", "coords", "clientcoords", "time", "dist", "clientdist", "mine", "other", "record", "times", "cast"}
        facts = NONE
        both = [x for x in (a, b) if x.leaves]
        if both:
            facts = frozenset.intersection(*[proven(x, st) for x in both])  # what holds here goes with the sum, out of a loop too
            if op == "*":
                for x in both:
                    have = proven(x, st)
                    if not have & SURE and ("max" not in have or "wraps" in have and "limit" not in have and "max" not in x.facts):
                        tags |= {"times"}
                        x = x.but(tags=x.tags | {"times"})
                    self.use("times", "*", n, {"factor": x}, st)
            if op == "-" and not a.leaves and "min" in facts:
                tags |= {"less"}  # what is left of the server's number after the client's
        elif a.const and b.const and _number(a.const[0]) and _number(b.const[0]) and op in ("+", "-", "*"):
            x, y = a.const[0], b.const[0]
            return V(const=(x + y if op == "+" else x - y if op == "-" else x * y,))
        if op in ("+", "-"):
            tags |= {"sum"} | ({"minus"} if op == "-" else set())
            if op == "-":
                facts = facts - {"min", "positive", "below"} | (st.facts.get(self.gap(n.l, n.r), NONE) if n.k == "Bin" else NONE)
        if op == "-" and ("coords" in tags or "clientcoords" in tags):
            tags -= {"sum", "minus"}
        if op == "%" and a.leaves and not b.leaves:
            if b.const and b.const[0] == 1:
                return V(a.leaves, tags=frozenset(["mod"]), direct=a.direct)
            return V(a.leaves, facts | {"max", "min", "finite"})
        return V(leaves, facts, frozenset(tags))

    def binary(self, n: lp.Node, st: State) -> V:
        op = n.op
        if op in ("and", "or"):
            a = self.eval(n.l, st)
            certain = holds(a)
            if op == "or" and last_as_fallback(n):
                self.use("fallback", lp.dotted(n.l.obj) or "table", n, {"key": self.eval(n.l.key, st)}, st)
            if certain is (op == "or"):
                return a
            if op == "or" and "chosen" in a.tags and certain is None:  # `up and add(n) or take(-n)` when up is sure
                return a.but(tags=a.tags - {"chosen"})
            rest = st.copy()
            rest.assume(a.t if op == "and" else a.f, n.line, self.file())
            b = self.eval(n.r, rest)
            st.yielded, st.yields = rest.yielded, rest.yields
            if rest.dead and certain is None:  # `local n = tonumber(n) or error('a number, please')`
                st.assume(a.f if op == "and" else a.t, n.line, self.file())
                return a
            if certain is not None:
                return b.but(tags=b.tags | {"chosen"}) if op == "and" and n.up.k == "Bin" and n.up.op == "or" else b
            if op == "and":
                self.halves[id(n)] = b.f
                # facts found while reading the right side, `stock.count` in `n > 0 and stock.count >= n`, hold as well
                more = frozenset(("fact", leaf, x) for leaf, xs in rest.facts.items() for x in xs - st.facts.get(leaf, NONE)) if rest.facts != st.facts else NONE
                missing = a.f  # `n and n % 1 ~= 0`: where n is nil it is no fraction either
                if a.direct and n.l.k in ("Name", "Index"):
                    missing = a.f | {x for x in b.f if x[0] == "fact" and x[1] in a.leaves and x[2] in ("int", "finite")}
                may = b.leaves and any(x[0] == "flag" and x[1] in ("perm", "job") for x in a.t)  # `IsAdmin(src) and target or src`
                held = b.facts | (proven(b, rest) & FINITE if b.leaves else NONE)  # `n == n and floor(n) or 0`
                return V(b.leaves, held | {"checked"} if may else held, b.tags | a.tags & {"mine", "other", "money", "job", "perm"},
                         a.t | b.t | more,
                         common([missing, a.t | b.f]) | _either(missing, a.t | b.f) if holds(b) is None else a.f, b.fn,
                         (False,) if holds(b) is False else None, b.direct, fields=b.fields, of=b.of, store=b.store)
            v = join(a, b).but(t=common([a.t, a.f | b.t]) | _either(a.t, a.f | b.t), f=a.f | b.f)
            if a.const is None and b.const and a.direct:
                return v.but(direct=True, facts=a.facts)
            return v
        a, b = self.eval(n.l, st), self.eval(n.r, st)
        if op in ("==", "~=", "<", "<=", ">", ">="):
            same = _same(a, b) if op in ("==", "~=") else None
            t, f = self.compare(op, a, b, n)
            for x, y in ((a, b), (b, a)) if op in ("==", "~=") else ():
                if (y.tags & {"src", "mine"} or "row" in x.tags and not y.const) and not y.leaves and x.leaves | x.of and not x.const:
                    self.use("whose", "==", n, {"value": V(x.leaves | x.of)}, st)
            if "clientdist" in a.tags | b.tags and op not in ("==", "~="):
                self.use("range", "#", n, {"place": a if "clientdist" in a.tags else b}, st)
            if op in ("<", ">") and same is None:  # amount > 0 for something below zero
                low, high = (a, b) if op == "<" else (b, a)
                if low.const and _number(low.const[0]) and high.leaves:
                    have = proven(high, st)
                    if "below" in have and low.const[0] >= 0 or "positive" in have and low.const[0] == 0:
                        return V(const=("positive" in have and "below" not in have,))
            return V(tags=frozenset(["bool"]), t=t, f=f, const=None if same is None else (same == (op == "=="),))
        if op == "..":
            leaves = a.leaves | b.leaves
            safe = [proven(x, st) & {"number", "int", "known", "checked", "plain", "flat"} for x in (a, b) if x.leaves]
            text = known_text(a) + known_text(b) if a.const or a.text or b.const or b.text else None
            facts = frozenset.intersection(*safe) or (frozenset(["number"]) if all(x - {"flat"} for x in safe) else NONE) if safe else NONE
            out = V(leaves, facts, (a.tags | b.tags) & {"mine", "other", "plate", "bag"} | {"text"} | converted([a, b]), const=(text,)
                    if text is not None and not leaves and "\0" not in text else None, text=text)
            return self.labelled(out, n, st)
        return self.arith(op, a, b, st, n)

    def labelled(self, v: V, n: lp.Node, st: State) -> V:
        """`'boot_' .. plate`: a name made of something the client of the driver can change."""
        if v.tags & {"plate", "bag"} and v.text and v.text.strip("\0") and self.inside and n.up.k != "Bin":
            self.uses.append(self.spot("text", v.text, n, {"id": v}, st))
        return v

    @staticmethod
    def gap(a: lp.Node, b: lp.Node) -> tuple:
        """The place in State.facts for what is known about a - b of two variables."""
        return ("-", key_of(a), key_of(b)) if a.k == b.k == "Name" else ()

    def compare(self, op: str, a: V, b: V, n: lp.Node) -> tuple[frozenset, frozenset]:
        tags = a.tags | b.tags
        ordered = op in ("<", "<=", ">", ">=")
        both, yes, no = NONE, NONE, NONE
        if ordered:
            if "dist" in tags and ("mine" in tags or "other" not in tags):
                both |= passed("distance")
            if "clientdist" in tags:
                loose = "clientdist" in (a if op in (">", ">=") else b).tags  # `if #(a - b) > 5 then return end`
                yes, no = passed("clientdistance"), passed("clientdistance", LOOSE if loose else "")
            if "time" in tags:
                both |= passed("cooldown")
        if "money" in tags and (ordered or b.const or a.const):
            both |= passed("funds")
        nil = a.const and a.const[0] is None or b.const and b.const[0] is None
        for what in ("job", "perm"):
            theirs = any("other" in x.tags and "mine" not in x.tags for x in (a, b))
            if any(what in x.tags and sender(x) for x in (a, b)) and not theirs and not nil and not (a.leaves or b.leaves):
                const = b.const or a.const
                common = bool(const and str(const[0]).lower() in ORDINARY or "ordinary" in tags)
                turned = bool(op == "~=" or ordered and (op in ("<", "<=")) == (what in a.tags and sender(a)))  # `rank < 3`, `3 > rank`
                text = self.source(n)  # `if role ~= 'boss' then return end`: those who pass are the ones with role == 'boss'
                lets_in = text if common == turned else f"{self.source(n.l)} {OPPOSITE[op]} {self.source(n.r)}"
                good, bad = passed(what, lets_in), refused(what, text)
                yes, no = yes | (bad if common else good), no | (good if common else bad)
                if turned:
                    yes, no = no, yes
        zero = any(x.const and x.const[0] == 0 for x in (a, b))
        kept = "record" in tags and (zero if ordered else not yes)  # what the server wrote down about the sender
        field = {"player", "mine"} <= tags and not (nil or ordered or yes)
        if kept or field or {"row", "mine"} <= tags and not nil or "size" in tags and tags & {"about", "mine"}:
            both |= passed("state")
        t, f = set(both | yes), set(both | no)
        if ordered and n.l.k == n.r.k == "Name":  # `if left < count then give(count - left) end`
            t.add(("fact", self.gap(*((n.r, n.l) if op in ("<", "<=") else (n.l, n.r))), "min"))
            f.add(("fact", self.gap(*((n.l, n.r) if op in ("<", "<=") else (n.r, n.l))), "min"))
        if "affected" in tags and a.tags and b.const and _number(b.const[0]):  # `changed == 0`: the statement found no row
            x = b.const[0]
            (f if {"==": x == 0, "~=": x != 0, "<": 0 < x, "<=": 0 <= x, ">": 0 > x, ">=": 0 >= x}[op] else t).update(a.t)
        if op in (">", ">="):
            a, b, op = b, a, "<" if op == ">" else "<="
        if op in ("<", "<=") and "size" in (a if a.leaves else b).tags:  # the length of a text or a list, not the value
            if a.leaves and not b.leaves:
                t |= {("fact", x, "short") for x in a.leaves}
            elif b.leaves and not a.leaves:
                f |= {("fact", x, "short") for x in b.leaves}
            return frozenset(t), frozenset(f)
        if op in ("<", "<="):  # a < b
            top = "max", "wraps" if "times" in (a if a.leaves else b).tags else "limit"  # `price * n < cash` does not limit n
            if a.leaves and not b.leaves and ("below" in a.facts or "less" in a.tags):  # `balance - n < 0`: what is left bounds n from the other side
                f |= {("fact", x, y) for x in a.leaves for y in top}
            elif a.leaves and not b.leaves:
                t |= {("fact", x, y) for x in a.leaves for y in ("finite", *top)}
                if a.direct and not _negative(b):
                    f |= {("fact", x, y) for x in a.leaves for y in (("min", "positive") if _above(b, op == "<") else ("min",))}
            elif b.leaves and not a.leaves:
                if b.direct and not _negative(a):
                    t |= {("fact", x, y) for x in b.leaves for y in (("min", "finite", "positive") if _above(a, op == "<=") else ("min", "finite"))}
                f |= {("fact", x, y) for x in b.leaves for y in top}
            return frozenset(t), frozenset(f)
        eq, ne = self.equal(a, b)
        for x, y, thing in ((a, b, n.l), (b, a, n.r)):  # `gangs[id].leader == me`: whoever owns a thing decides about it
            if y.tags & {"src", "mine"} and not y.leaves and x.of and not x.leaves and "player" not in x.tags and OWNER.search(_key(thing)):
                eq |= passed("owns", self.source(n).replace("~=", "=="))
        if op == "~=":
            eq, ne = ne, eq
        return frozenset(t | eq), frozenset(f | ne)

    @staticmethod
    def equal(a: V, b: V) -> tuple[set, set]:
        """What a == b proves, and what a ~= b does."""
        t, f = set(), set()
        for x, y in ((a, b), (b, a)):  # it is the sender's own, or belongs to them
            if y.tags & {"src", "mine"} and not y.leaves and not (x.const and x.const[0] is None):
                t |= {("fact", leaf, "owner") for leaf in x.leaves | x.of}
            if "src" in y.tags and x.const and x.const[0] in (0, "", None):  # the console, not a player
                t |= passed("perm", CONSOLE)
        if b.leaves and not a.leaves:
            a, b = b, a
        if a.leaves and b.leaves:
            if a.leaves == b.leaves:
                t |= {("fact", x, y) for x in a.leaves for y in (("finite", "int") if "floored" in a.tags | b.tags else ("finite",))}
        elif a.leaves:
            const = b.const[0] if b.const else _MISSING
            if "type" in a.tags:
                got = {"number": ("number", "typed"), "integer": ("int", "finite", "number", "typed"), "float": ("number", "typed"),
                       "string": ("string",)}.get(const, ()) if isinstance(const, str) else ()
                t |= {("fact", x, y) for x in a.leaves for y in got}
            elif "mod" in a.tags and const == 0:
                t |= {("fact", x, y) for x in a.leaves for y in ("int", "finite", "number")}
            elif const is not None and not isinstance(const, bool) and a.direct and "size" not in a.tags and "other" not in b.tags:
                t |= {("fact", x, "known") for x in a.leaves}
        for x, y in ((a, b), (b, a)):
            if x.among and y.const and y.const[0] in x.among[1]:
                t.add(("fact", ("case", x.among[0]), ("=", y.const[0])))
            if y.const and y.const[0] is not None and x.direct and len(x.leaves) == 1:
                t |= {("fact", ("case", leaf), ("=", y.const[0])) for leaf in x.leaves}
        for x, y in ((a, b), (b, a)):  # lookup == nil and friends
            if y.const and (y.const[0] is None or y.const[0] is False and not (x.leaves and "player" not in x.tags)):
                t |= x.f
                f |= x.t
            elif x.t and not x.leaves and not (y.const and y.const[0] is not True):
                t |= x.t
        return t, f

    def source(self, n: lp.Node) -> str:
        """The text of an expression, for people."""
        text = " ".join(self.script.f.text[n.a:n.b].split()) if n.b else names_called(n) if n.k in ("Call", "Method") else ""
        return text if len(text) <= 70 else text[:67] + "..."
