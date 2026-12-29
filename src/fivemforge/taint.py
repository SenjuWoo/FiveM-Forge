"""Where a client's values end up, and what was proven about them on the way.

    t = code.trace(entry)       # flow.Entry -> Trace, made once per run
    t.sinks                     # [Sink]: money, items, jobs, vehicles, SQL, files, commands, events ... in the order they are reached
    t.uses                      # [Sink]: places that hand nothing out but go wrong with a bad value, kinds in USES below
    for sink in [*t.sinks, *t.uses]:
        for v in sink.values:   # one Value per client value and role
            v.name, v.role, v.facts, v.path
    t.checks                    # guard -> line, only guards that stand before something
    t.stale, t.tainted_loops    # `source` read after a wait; loops whose end a client chooses
    t.kept, t.asks              # what this way leaves in the sender's entry of a table, and what it looks for there. Trace(side, entry, memory)
                                # reads the entry again with what the other ways left: `jobs[src] = { spot = spot }`, then `jobs[src].spot`

A handler runs on abstract values. Conditions refine both branches, calls to functions in view are followed, also through the
exports and the core object of another checked resource. What cannot be followed counts as checked, so a finding means that
the code in view does not check. `t.cut` says that the handler was too long to be read to its end.

FACTS a value can have (Value.facts, a frozenset of words):
    number     it is a number (tonumber, math.type); a sum or product of such values is one as well
    int        it has no fraction (floor, % 1 == 0, math.type == 'integer'). floor alone lets NaN and infinity through
    finite     it is not NaN: it passed `n <= max` as a condition that lets through, `n == n`, math.type, `% 1 == 0` or a clamp with
               the fixed bound first. `if n > max then return end` does not prove it, every comparison with NaN is false
    min, max   not negative; not above a bound the server chose
    positive   zero is refused too
    string     type(v) == 'string'
    plain      only letters, digits, _ and - (an anchored pattern, or gsub that removes the rest), with fixed text between: it can
               neither leave a folder nor add a command or a quote
    flat       a pattern refused slashes and dots: it cannot leave a folder
    known      a key that exists in a table of the server, or equal to a value of the server
    exists     the entity, player or row it names exists. That proves nothing about who may use it
    owner      what it names belongs to the sender: compared with a value that comes from `source`, or looked up below it
    short      its length has an upper bound (`#v <= 40`)
    checked    handed to a function that cannot be read here and that decided about it, or free to choose only for those with the right
    typed      type(v) or math.type(v) said number, so the value itself is one and not a text like '01' that tonumber would take
    limit      with `max`: the value itself was compared. `wraps`: only a product of it was, and that can wrap around to a small number
    row        a row of the database was found with it, which does not say whose row that is

Value.leaf is the path inside the arguments (`('data', 'count')`), Value.raw says that it is that argument itself and not something
computed from it, Value.path lists the calls between the entry and the sink as (resource, file, line, function).

USES (Trace.uses, same form as sinks; `node` and `script` give the syntax tree):
    times      `price * count`, role `factor`. A 64-bit integer wraps around without a max: then the factor has the tag `times`
    loop       the end of a numeric loop, role `count`
    each       a loop over a list, role `list`: the client's own, or one put together from it
    key        `t[v]` read (role `key`), `what` names the table
    keep       `t[k] = v` in a table that outlives the call, roles `key` and `value`
    stock      `row.count = row.count - n`, role `amount`
    fallback   `t[v] or t[#t]`, role `key`: a wrong key gives the last entry
    free       `if price <= 0 then return true end`, role `price`
    filter     `list[k] = nil`: something is taken out of the client's table, role `table`
    range      a distance to a place the client names is compared, role `place`
    whose      it, or what was looked up with it, is compared with something of the sender, role `value`
    text       a name put together from the plate or a state of an entity, role `id`; `what` is the text, \\0 for what is not known
    param      a value bound to a ? of a statement, role = column name or `value`; `what` is the SQL text. `owner` is proven when the same
               condition holds a value of the server as well, the sender's key for example

TAGS (third part of Sink.facts[role]) say where a value comes from, not what is proven about it. For rules: `times` a product of a client
value without a max, `cast` it went through tonumber, `whole` json.encode of a client's table as it came, `clientdist` a distance to a
place the client names, `plate` and `bag` the plate or a state of an entity.
"""
from __future__ import annotations

import re

from . import luaparse as lp
from .flow import Entry
from .flow_scripts import key_of
from .flow_sides import Side
from .taint_calling import Calling
from .taint_calls import MONEY_COLUMN, PLAYER_OF, Sink
from .taint_reading import Reading
from .taint_shapes import PARAMETER, _alone, given_away, known_text, short_call, written
from .taint_values import NONE, SURE, UNKNOWN, Args, Dispatch, Env, State, V, at, common, holds, join, merge, proven


class Trace(Reading, Calling):
    BUDGET = 30000
    DEPTH = 6

    def __init__(self, side: Side, entry: Entry, memory: dict | None = None):
        self.side, self.entry, self.script = side, entry, entry.script
        self.memory = memory or {}                    # (table, path) -> what the sender left there with an earlier request
        self.asks: set[tuple] = set()                 # places like that this way looks at
        self.kept: dict[tuple, V] = {}                # and what it leaves there itself
        self.home = (entry.home or side).res
        self.sinks: list[Sink] = []
        self.uses: list[Sink] = []
        self.stale: list[tuple[str, int, int]] = []   # (file, line of the read, line of the yield) for `source`
        self.uses_source = False
        self.checks: dict[str, int] = {}              # guards that stand before something -> line
        self.tainted_loops: list[tuple[str, int, tuple]] = []
        self.dispatches: list[Dispatch] = []
        self.read: set[tuple] = set()                 # client values the code looks at
        self.args: list[str] = entry.params[entry.first:]
        self.cut = False                              # too long, or the way to the handler could not be followed
        self.steps, self.stack, self.path, self.floor = 0, [], [], 0
        self.arrived = False
        self.weighed = False                          # the stock or the balance was looked at so far
        self.scope = entry.fn                         # the function whose parameters the leaves are named after
        self.scopes = {k[0] for k in entry.bound if isinstance(k[0], int)}
        self.inside = not entry.start                 # False while the project's own code runs before the handler
        self.halves: dict[int, frozenset] = {}        # `a and b` -> what holds when b is false
        self.returns: list = []
        self.breaks: list = []

    def run(self) -> "Trace":
        e = self.entry
        if not e.fn:
            return self
        st = State()
        if not e.open:
            st.flags["perm"] = at(e.line, e.rel, e.note)
        fn, first, kind = e.fn, e.first, e.kind
        if e.start:
            fn, self.script, self.side, env, first, kind = e.start
            st.env = Env({}, None, env)
        self.stack.append(fn)
        self.scope = fn
        for i, d in enumerate(fn.params):
            if i < first:
                known = {"src", "mine"} | ({"player"} if PLAYER_OF.match(d.name) else set())
                v = V(tags=frozenset(known)) if i == 0 and kind in ("callback", "command", "item") else UNKNOWN
            elif kind == "statebag" and i == 3:
                v = V(tags=frozenset(["src", "mine"]))
            else:
                v = self.client((d.name,))
            st.env.own[("d", id(d))] = v
        if fn.vararg:
            st.env.own["..."] = self.client(("...",))
        end = self.block(fn.body, st)
        if e.start and not self.arrived:  # what the handler does still counts
            self.__init__(self.side.code.side(e.script.res, e.side), _alone(e), self.memory)
            self.run()
            self.cut = True
        elif not e.start:
            for vals, s in [*self.returns, ([UNKNOWN], end)]:
                if vals and holds(vals[0]) is not False and not (s is end and end.dead):
                    self.note(s)
        return self

    def client(self, leaf: tuple) -> V:
        """A value the client sent, or the name this case is about."""
        fixed = self.entry.bound.get((id(self.scope), leaf))
        return fixed if fixed is not None else V(frozenset([leaf]), direct=True)

    # -- statements
    def block(self, body: list, st: State) -> State:
        for s in body:
            if st.dead:
                break
            if self.steps > self.BUDGET:
                self.cut = True
                break
            self.steps += 1
            st = self.statement(s, st)
        return st

    def statement(self, s: lp.Node, st: State) -> State:
        k = s.k
        if k == "CallStat":
            self.eval(s.call, st, used=False)
        elif k == "Local":
            if s.table is not None:
                base = self.eval(s.table, st)
                for d in s.decls:
                    st.env.own[("d", id(d))] = self.member(base, d.name, st)
            else:
                for d, v in zip(s.decls, self.values(s.values, st, [d.name for d in s.decls])):
                    st.env.own[("d", id(d))] = v
        elif k == "Assign":
            vals = self.values(s.values, st, [getattr(t, "name", "#") for t in s.targets]) if s.table is None else [UNKNOWN] * len(s.targets)
            for t, v in zip(s.targets, vals):
                self.assign(t, v, st)
        elif k == "Compound":
            old, v = self.eval(s.target, st), self.eval(s.value, st)
            new = self.arith(s.op, old, v, st, s)
            self.ledger(s.target, s.op, v, st, s.line)
            self.assign(s.target, new, st, quiet=True)
        elif k == "If":
            return self.if_(s, st)
        elif k in ("While", "Repeat", "NumFor", "GenFor"):
            return self.loop(s, st)
        elif k == "Do":
            return self.block(s.body, st)
        elif k == "Return":
            self.returns.append((self.arguments(s.values, st), st.copy()))
            st.dead = True
        elif k in ("Break", "Goto"):
            self.breaks.append(st.copy())
            st.dead = True
        elif k in ("Function", "LocalFunction"):
            key = key_of(s.target) if k == "Function" else ("d", id(s.decl))
            if key:
                st.env.own[key] = V(fn=(s.fn, self.script, self.side, st.env))
        return st

    def if_(self, s: lp.Node, st: State) -> State:
        ends, weak = [], set()
        before = set(st.flags)
        for cond, body in s.clauses:
            v = self.eval(cond, st)
            certain = holds(v)
            if certain is False:
                continue
            for price in given_away(cond, body):
                self.use("free", self.words(cond), cond, {"price": self.eval(price, st)}, st)
            yes, st = st, st.copy()
            yes.assume(v.t | st.given.get(self.words(cond), NONE), cond.line, self.file())
            st.assume(v.f, cond.line, self.file())
            st.dead = certain is True
            weak |= yes.flags.keys() & st.flags.keys() - before
            ends.append(self.block(body, yes))
            if ends[-1].dead and id(cond) in self.halves:  # `if remote and not IsAdmin(src) then return end`: where remote holds, so does the rest
                st.given = {**st.given, self.words(cond.l): self.halves[id(cond)]}
            if certain:
                break
        ends.append(self.block(s.orelse, st) if s.orelse and not st.dead else st)
        out = merge(ends)
        if weak and not any(x.dead for x in ends):  # `if not seen[id] then seen[id] = {} end` stops nobody
            for x in weak:
                out.flags.pop(x, None)
        return out

    def words(self, n: lp.Node) -> str:
        while n.k == "Paren":
            n = n.e
        return self.script.f.text[n.a:n.b]

    def note(self, st: State) -> None:
        for k, line in st.flags.items():
            self.checks.setdefault(k, line)

    def loop(self, s: lp.Node, st: State) -> State:
        outer, self.breaks, first = self.breaks, [], {}
        for key in written(s):  # a later round starts with what the earlier one left
            v = st.env.get(key)
            if v is not None and (v.const or v.fields or v.text):
                st.env.own[key] = v.but(const=None, fields=None, text=None, tags=v.tags | {"unset"} if holds(v) is False else v.tags)
                if v.const and v.const[0] in (None, False, True):
                    first[key] = v
        before = st.copy()
        before.env.own.update(first)
        if s.k == "While":
            v = self.eval(s.cond, st)
            st.assume(v.t, s.line, self.file())
        elif s.k == "NumFor":
            stop = self.eval(s.stop, st)
            self.eval(s.start, st)
            if stop.leaves:
                self.use("loop", "for", s, {"count": stop}, st)
                if not proven(stop, st) & {"max", *SURE} and "size" not in stop.tags and self.inside and not any(n.k in ("Break", "Return")
                        for n in lp.walk(s)):
                    self.tainted_loops.append((*self.where(s.line), next(iter(sorted(stop.leaves)))))
            st.env.own[("d", id(s.decl))] = V(tags=frozenset(["index"]))
        elif s.k == "GenFor":
            src, counted = UNKNOWN, False
            for x in s.values:
                inner = x.args[0] if x.k == "Call" and lp.callee(x) in ("pairs", "ipairs") and x.args else x
                counted = inner is not x and lp.callee(x) == "ipairs"
                v = self.eval(inner, st)
                src = v if src is UNKNOWN else join(src, v)
            listed = src if src.leaves else (src.fields or {}).get("*", UNKNOWN)
            for i, d in enumerate(s.decls):
                if listed.leaves or listed.fields:
                    self.use("each", "for", s, {"list": listed}, st)
                    v = self.member(src, "*", st) if i else V(tags=frozenset(["index"])) if counted else self.member(src, "#", st)
                elif "players" in src.tags:
                    v = V(tags=frozenset(["other", "player"] if i else ["other"]))
                else:
                    v = V(tags=src.tags & {"mine", "other", "row", "server", "record"}, of=src.of)
                st.env.own[("d", id(d))] = v
        st = self.block(s.body, st)
        if s.k == "Repeat" and not st.dead:
            v = self.eval(s.cond, st)
            st.assume(v.t, s.line, self.file())
        ends = [x for x in [st, *self.breaks] if not x.dead]
        self.breaks = outer
        if s.k in ("NumFor", "GenFor") and ends:  # `for _, need in ipairs(recipe) do if not Has(need) then return end end`: who fails is out
            for k in frozenset.intersection(*[frozenset(x.flags) for x in ends]) - before.flags.keys():
                before.flags[k] = ends[0].flags[k]
            before.funds = before.funds or ends[0].funds
            for k, v in first.items():
                if v.const[0]:  # `local ok = true  for ... do if not Has(need) then ok = false end end`
                    before.env.own[k] = v.but(const=None, t=common([(x.env.get(k) or UNKNOWN).t for x in ends]))
        if not (s.k == "While" and s.cond.k == "True"):
            before.yielded = before.yielded or st.yielded
            before.yields = max(before.yields, st.yields)
            ends.append(before)
        if not ends:
            st.dead = True
            return st
        return merge(ends)

    # -- sinks
    def record(self, row: tuple, n: lp.Node, name: str, base: V, args: Args, st: State, used: bool) -> None:
        kind, roles = row
        got = {role: args[i] for role, i in roles.items() if i < len(args)}
        coords = roles.get("coords")
        if coords is not None and coords < len(args):
            for v in args[coords:coords + 3]:
                if v.leaves:
                    got["coords"] = v
            if kind == "place" and n.args[coords].k == "Table":
                fields = args[coords].fields or {}
                got["coords"] = fields.get("coords") or fields.get("locations") or UNKNOWN
        if kind in ("money+", "money-", "item+", "item-", "job", "right") and "target" not in got:
            if base.leaves:
                got["target"] = base
            elif "player" in base.tags and base.of:  # other.Functions.RemoveMoney(...)
                got["target"] = V(base.of, tags=base.tags)
        if kind == "send":
            to = got.get("target")
            if to and to.const and to.const[0] == -1:
                kind = "broadcast"
                got = {"event": got["event"], "payload": V(frozenset().union(*[a.leaves for a in args[2:]]))}
        if kind == "sql":
            self.sql(n, name, args, st, used)
            return
        if kind == "http" and re.match(r"https?://[^/\0]+/", known_text(got.get("url", UNKNOWN))):  # the host is the server's choice
            got = {}
        self.sink(kind, short_call(n, name), n, got, st, used, {r: v.const[0] for r, v in got.items() if v.const})

    def sql(self, n: lp.Node, name: str, args: Args, st: State, used: bool) -> None:
        listed = args[0].fields if len(args) == 1 and args and args[0].fields else None
        if listed and any(x.fields and "query" in x.fields for x in listed.values()):
            for x in listed.values():  # MySQL.transaction.await({ { query = '... ?', values = { ... } }, ... })
                if x.fields and "query" in x.fields:
                    self.sql_statement(x.fields["query"], x.fields.get("values", UNKNOWN), n, name, st, used)
                else:
                    self.sql_statement(x, UNKNOWN, n, name, st, used)
            return
        self.sql_statement(args[0] if args else UNKNOWN, args[1] if len(args) > 1 else UNKNOWN, n, name, st, used)

    def sql_statement(self, query: V, params: V, n: lp.Node, name: str, st: State, used: bool) -> None:
        text = known_text(query)
        fields = params.fields
        if fields and text:
            spots = [(m[1] or "", m[2], m.end()) for m in PARAMETER.finditer(text)]
            where = re.search(r"\bwhere\b", text, re.I)
            theirs = where and any(not x.leaves and not x.const or "owner" in x.facts and "mine" in x.tags for i, x in fields.items()
                                   if not isinstance(i, int) or 0 < i <= len(spots) and spots[i - 1][2] > where.end())
            for i, x in fields.items():
                col, op, end = spots[i - 1] if isinstance(i, int) and 0 < i <= len(spots) else (i.lstrip("@:") if isinstance(i, str) else "", "", 0)
                if not x.leaves:
                    continue
                self.use("param", " ".join(text.split()), n, {col or "value": x.but(facts=x.facts | {"owner"}) if theirs else x}, st)
                if MONEY_COLUMN.match(col) and re.match(r"\s*(update|insert)\b", text, re.I) and not re.search(r"\bwhere\b", text[:end], re.I):
                    self.sink("money-" if op == "-" or "minus" in x.tags else "money+", f"UPDATE {col}", n, {"amount": x}, st, used)
        self.sink("sql", short_call(n, name), n, {"query": query}, st, used)

    def file(self) -> str:
        """The file being read, with its resource in front when that is another one."""
        return self.script.rel if self.script.res is self.home else f"{self.script.res.name}/{self.script.rel}"

    def where(self, line: int) -> tuple[str, int]:
        """The place in the resource of the entry: for code of another resource, the line that calls into it."""
        if self.script.res is self.home:
            return self.script.rel, line
        return next(((rel, at) for res, rel, at, _ in reversed(self.path) if res == self.home.name), (self.entry.rel, self.entry.line))

    def use(self, kind: str, what: str, n: lp.Node, roles: dict[str, V], st: State) -> None:
        if self.inside:
            self.uses.append(self.spot(kind, what, n, {r: v for r, v in roles.items() if v.leaves}, st))

    def spot(self, kind: str, what: str, n: lp.Node, roles: dict[str, V], st: State) -> Sink:
        return Sink(kind, what, *self.where(n.line), {r: (v.leaves, proven(v, st), v.tags) for r, v in roles.items()}, dict(st.flags),
                    raw=frozenset(r for r, v in roles.items() if v.direct), picked={r: v.of for r, v in roles.items() if v.of},
                    path=(*self.path, (self.side.res.name, self.script.rel, n.line, what)), node=n, script=self.script)

    def sink(self, kind: str, what: str, n: lp.Node, roles: dict[str, V], st: State, used: bool = False, consts: dict | None = None) -> None:
        if not self.inside:
            return
        amount = roles.get("amount")
        if amount and kind[-1] in "+-" and amount.leaves:  # taking -5 is giving 5
            if "below" in proven(amount, st):  # `take(-n)` stands where n is below zero
                kind = kind[:-1] + "-"
                roles = {**roles, "amount": V(amount.leaves, amount.facts - {"below"} | {"min"}, amount.tags)}
            elif "less" in amount.tags and kind[-1] == "-":
                roles = {**roles, "amount": amount.but(facts=amount.facts | {"min"})}
        s = self.spot(kind, what, n, roles, st)
        s.used, s.constant, s.weighed = used, consts or {}, self.weighed
        if kind in ("money-", "item-") and st.funds and st.yields > st.funds[1] and not used and "lock" not in st.flags:
            s.race = (st.funds[0], st.yielded)
        if st.failed and not st.flags.keys() - st.failed[3]:
            s.failed = st.failed[:3]
        s.done = st.done
        st.done |= {len(self.sinks)}
        self.sinks.append(s)
        if kind not in ("send", "server"):
            self.note(st)


# ---- small questions -------------------------------------------------------------------------------------------------------------------

def trace(side: Side, entry: Entry) -> Trace:
    return side.code.trace(entry)
