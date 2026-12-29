"""Ways in that a project registers through functions of its own.

    registry = code.registry        # flow.Code, made once
    registry.entries(resource)      # every flow.Entry: those of the platform, and one per name behind a function of the project
    registry.lost[resource.path]    # [(file, line, why)] registrations and tables that could not be followed

A framework hides the platform behind functions like these, and hands them out through an export or an imported file:

    function Kit.OnRequest(name, fn) handlers[name] = fn end          -- kept in a table that one net event calls
    function Kit.Command(name, right, fn)                             -- a check around fn, then the platform's own function
        RegisterCommand(name, function(src, args) if HasRight(src, right) then fn(src, args) end end)
    end

They are found by what they do, not by their names. A function whose parameter reaches a registering function of the platform,
a table under a computed key, or another such function registers something. Every call of it is run on abstract values (Setup)
until it arrives there, with the names, settings and checks it was given. Then every net event, command and callback is traced;
where one calls a function out of a table under a name the client sent, each function in that table is a way in of its own,
and its trace starts at the event, so the checks on the way count for it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

from . import luaparse as lp
from .flow import ENTRY_CALLS, Entry, params_of, way_in
from .flow_scripts import Script, function_of, names_called
from .flow_sides import SYNC_CALLERS, Side
from .taint import Trace
from .taint_shapes import known_text
from .taint_values import UNKNOWN, State, V, holds

STORES = {"table.insert": 1, "rawset": 2}     # calls that put argument n into the table given first
ITEM = re.compile(r"us(?:e|able)_?items?|items?_?us(?:e|able)|useable", re.I)
REGISTERS = re.compile(r"^(?:register|create|add|on|new)_?\w*(?:callback|command|request|event|usable|useable|action|rpc)\w*$|^onserver\w*$", re.I)
KNOWN = ("lib.", "ESX.", "QBCore.", "MySQL.", "Citizen.", "exports.ox_", "exports.qb", "exports.es", "exports['qb", "exports.oxmysql")


@dataclass
class Kept:
    """A function that stands in a table under a name."""
    table: tuple          # (side, key)
    title: str
    value: V
    site: tuple           # (call or function node, script, side) that put it there
    helper: str = ""      # the project's function that was called for it; empty when the table is filled by hand


@dataclass
class Hit:
    """Where the run of a registration arrived."""
    node: lp.Node
    script: Script
    side: Side
    args: list
    calls: tuple          # ((call, script, side, values), ...) from the registration down to here
    table: tuple | None = None
    title: str = ""


class Setup(Trace):
    """Runs a registration on abstract values and notes which platform function or which table it ends in."""
    BUDGET = 4000

    def __init__(self, side: Side, script: Script, call: lp.Node):
        super().__init__(side, Entry("setup", "", side.name, script.rel, call.line, None, script, call, home=side))
        self.inside = False
        self.hits: list[Hit] = []
        self.calls: tuple = ()
        self.nested = 0

    def call(self, n: lp.Node, st: State, used: bool = True) -> V:
        name = names_called(n)
        if name in ENTRY_CALLS:
            self.hits.append(Hit(n, self.script, self.side, self.arguments(n.args, st), self.calls))
            return UNKNOWN
        if name in STORES and len(n.args) > 1:
            args, table = self.arguments(n.args, st), self.side.place(n.args[0], self.script)
            if table and len(args) > STORES[name]:
                self.keep(n, (table[0], (*table[1], "*")), known_text(args[1]) if name == "rawset" else "\0", args[-1])
            return UNKNOWN
        return super().call(n, st, used)

    def inline(self, n, hits, args, st, base=UNKNOWN):
        before, self.calls = self.calls, (*self.calls, (n, self.script, self.side, args))
        out = super().inline(n, hits, args, st, base)
        self.calls = before
        return out

    def closures(self, n, name, args, st):
        if re.search(r"CreateThread$|SetTimeout$", name):
            super().closures(n, name, args, st)

    def assign(self, t, v, st, quiet=False):
        if t.k == "Index" and (v.fn or v.fields):
            table = self.side.place(t, self.script)
            if table and "*" in table[1]:
                key = t
                while key.key.k in ("Str", "Num") and key.obj.k == "Index":
                    key = key.obj
                path = table[1][len(table[1]) - table[1][::-1].index("*"):]
                for name in reversed(path):
                    v = V(fields={name: v})
                self.keep(t, (table[0], table[1][:len(table[1]) - len(path)]), known_text(self.eval(key.key, st)), v)
        super().assign(t, v, st, quiet)

    def keep(self, n: lp.Node, table: tuple, title: str, v: V) -> None:
        self.hits.append(Hit(n, self.script, self.side, [v], self.calls, table, title))

    def name(self, n, st):
        v, d = super().name(n, st), n.decl
        if v.fn and v.fn[0] == "g" and d is not None and d.kind == "local" and not d.writes and d.value is not None and self.nested < 6:
            if d.value.k in ("Bin", "Method", "Call", "Index", "Table", "Paren"):  # `local title = 'shop:' .. name` between a loop and the call
                self.nested += 1
                got = self.eval(d.value, st)
                self.nested -= 1
                if got.const or got.text or got.fields:
                    return got
        return v

    def index(self, n, st):
        v = super().index(n, st)
        if v.const or v.text or v.fn or v.fields or v.leaves:
            return v
        kept = self.written(n)  # Config.Commands.share
        return self.eval(kept[0], State()) if kept and kept[0].k in ("Str", "Num", "True", "False") else v

    def written(self, n: lp.Node) -> tuple[lp.Node, Script] | None:
        """The one value the files give a setting, or a table of settings."""
        at = self.side.place(n, self.script)
        rows = at[0].kept(at[1]) if at else []
        return rows[0] if len(rows) == 1 or rows and rows[0][0].k == "Table" else None

    def loop(self, s, st):
        rounds = self.rounds(s, st) if s.k == "GenFor" else None
        if rounds is None:
            return super().loop(s, st)
        for names in rounds:
            one = st.copy()
            one.env.own.update(names)
            self.block(s.body, one)
        return st

    def rounds(self, s: lp.Node, st: State) -> list[dict] | None:
        """The loop variables of every round, when the table stands in the files."""
        x = s.values[0]
        if x.k != "Call" or lp.callee(x) not in ("pairs", "ipairs") or not x.args:
            return None
        v = self.eval(x.args[0], st)
        kept = self.written(x.args[0]) if v.fields is None else None
        if kept and kept[0].k == "Table":
            keep, self.script = self.script, kept[1]
            v = self.eval(kept[0], State())
            self.script = keep
        if not v.fields:
            return None
        return [{("d", id(d)): x for d, x in zip(s.decls, (V(const=(key,)), value))} for key, value in list(v.fields.items())[:100]]


class Registry:
    DEEP = 3          # tables of handlers behind tables of handlers

    def __init__(self, code):
        self.code = code
        self.lost: dict = {}
        self._rows: dict | None = None
        self._filled: dict[tuple, list[Kept]] = {}
        self._cases: dict[int, list[Entry]] = {}

    def entries(self, res) -> list[Entry]:
        if self._rows is None:
            self._rows = {}
            self._collect()
        return self._rows[res.path] if res.path in self._rows else self.code.direct(res)

    def cases(self, entry: Entry) -> list[Entry]:
        """The functions an event, command or callback hands on to, one entry each."""
        return self._cases.get(id(entry), [])

    def _collect(self) -> None:
        checked = self.code.checked
        rows = {r.path: [] for r in checked}
        for side in ("server", "client"):
            sides = [self.code.side(r, side) for r in checked]
            made, kept, used = self._registrations(side, sides)
            ways = [e for r in checked for e in self.code.direct(r) if e.side == side and id(e.call) not in used] + made
            if side == "server":
                for e in ways:
                    if e.name in ("*", "?") and e.call is not None and not e.helper and e.kind != "statebag":
                        where = "inside a function that nothing in the folder calls" if e.call.owner.k == "Func" else \
                            "under a name only known at run time"
                        self.miss(e.home, e.script, e.line, f"{names_called(e.call)} registers {where}")
                ways += self._handed_on(ways, kept)
            for e in ways:
                if e.home.res.path in rows:
                    rows[e.home.res.path].append(e)
        for path, entries in rows.items():
            entries.sort(key=lambda e: e.side == "client")
            self._rows[path] = entries

    def miss(self, side: Side, script: Script, line: int, why: str) -> None:
        rows = self.lost.setdefault(side.res.path, [])
        if (script.rel, line, why) not in rows:
            rows.append((script.rel, line, why))

    # -- which functions register something
    def _registrations(self, side: str, sides: list[Side]) -> tuple[list[Entry], list[Kept], set[int]]:
        """(ways in found behind functions of the project, functions kept in tables, platform calls they stand for)"""
        places = [(s, sd) for sd in sides for s in sd.all_scripts]
        calls: dict[str, list] = {}
        found: dict[int, tuple] = {}
        for s, sd in places:
            for c in s.calls:
                name = names_called(c)
                calls.setdefault(re.split(r"[.:]", name)[-1], []).append((c, s, sd))
                if c.owner.k == "Func" and (name in ENTRY_CALLS or name in STORES):
                    self._mark(c.args, s, sd, found)
            for n in s.nodes:
                if n.k == "Assign" and n.owner.k == "Func":
                    for t, v in zip(n.targets, n.values):
                        if t.k == "Index" and v.k in ("Name", "Table", "Func", "Bin") and (t.key.k not in ("Str", "Num") or t.obj.k == "Index"):
                            self._mark([v], s, sd, found)
        if not found:
            return [], [], set()
        names = self._names(side, sides)
        sites, inner, done, seen = [], [], set(), set()
        while todo := [x for x in found.values() if id(x[0]) not in done]:
            for fn, script, _ in todo:
                done.add(id(fn))
                for name in names.get(id(fn), ()):
                    for c, s, sd in calls.get(name, ()):
                        if (id(c), id(sd)) in seen or names_called(c) in ENTRY_CALLS or not any(h[0] is fn for h in sd.reach(function_of(c), s)):
                            continue
                        if not self._gives_function(c, s, sd) or not sd.live(c, s):
                            continue
                        seen.add((id(c), id(sd)))
                        (inner if self._mark(c.args, s, sd, found) else sites).append((c, s, sd))
        made: dict[tuple, Entry] = {}
        kept: dict[tuple, Kept] = {}
        used: set[int] = set()
        passed: set[int] = set()
        for c, s, sd in sites:
            self._run(c, s, sd, made, kept, used, passed)
        for c, s, sd in inner:  # inside a function nobody in view calls: what is written there still registers
            if id(c) not in passed and any(a.k in ("Func", "Table") for a in c.args):
                self._run(c, s, sd, made, kept, used, passed)
        return list(made.values()), list(kept.values()), used

    @staticmethod
    def _mark(nodes: list, s: Script, sd: Side, found: dict) -> bool:
        """Notes the functions whose parameters occur in these expressions."""
        hit, todo, depth = False, [(n, 0) for n in nodes], 0
        while todo:
            node, depth = todo.pop()
            for n in lp.walk(node):
                fn = None
                if n.k == "Vararg" and n.owner.k == "Func":
                    fn = n.owner
                elif n.k == "Name" and n.decl is not None:
                    if id(n.decl) in s.params:
                        fn = s.params[id(n.decl)][0]
                    elif n.decl.kind == "local" and depth < 2 and n.decl.value is not None \
                            and n.decl.value.k in ("Name", "Bin", "Func", "Table", "Method", "Call"):
                        todo.append((n.decl.value, depth + 1))
                if fn is not None and not any(fn is x for x in nodes) and not _within(fn, nodes):
                    hit = True
                    found.setdefault(id(fn), (fn, s, sd))
        return hit

    @staticmethod
    def _gives_function(c: lp.Node, s: Script, sd: Side) -> bool:
        for a in c.args:
            if a.k in ("Func", "Vararg", "Index") or a.k == "Table" and any(x.k in ("Func", "Name", "Index") for _, x in a.items):
                return True
            if a.k == "Name" and (sd.reach(a, s) or a.decl is not None and (
                    a.decl.kind in ("param", "loop") or a.decl.value is not None and a.decl.value.k in ("Index", "Bin", "Table"))):
                return True
        return False

    def _names(self, side: str, sides: list[Side]) -> dict[int, set[str]]:
        """id(function) -> the names it can be called by, exports and second names included."""
        out: dict[int, set] = {}
        again: dict[str, set] = {}
        for sd in sides:
            functions, values = sd._kept
            for key, rows in functions.items():
                for fn, s in rows:
                    name = key[-1] if len(key) > 2 or key[0] == "g" else s.locals[key[1]].name if key[0] == "d" and key[1] in s.locals else None
                    if isinstance(name, str):
                        out.setdefault(id(fn), set()).add(name)
            for key, rows in values.items():
                for v, s in rows:
                    if v.k in ("Name", "Index"):
                        old = v.name if v.k == "Name" else v.key.value if v.key.k == "Str" else None
                        new = key[-1] if len(key) > 2 or key[0] == "g" else s.locals[key[1]].name if key[0] == "d" and key[1] in s.locals else None
                        if old and isinstance(new, str) and new != old:
                            again.setdefault(old, set()).add(new)
            self.code.exported(sd.res.name, side, "")
            for name, hits in self.code._exported.get((sd.res.path, side), {}).items():
                for fn, *_ in hits:
                    out.setdefault(id(fn), set()).add(name)
        for names in out.values():
            todo = list(names)
            while todo:
                for new in again.get(todo.pop(), ()):
                    if new not in names:
                        names.add(new)
                        todo.append(new)
        return out

    # -- what one registration makes
    def _run(self, c: lp.Node, s: Script, sd: Side, made: dict, kept: dict, used: set, passed: set) -> None:
        run = Setup(sd, s, c)
        for names in self._loops(run, c):
            run.steps, st = 0, State()
            st.env.own.update(names)
            run.eval(c, st)
        nets = {known_text(h.args[0]) for h in run.hits
                if not h.table and h.args and names_called(h.node) in ("RegisterNetEvent", "RegisterServerEvent")}
        rows = {(h.table, h.title): h.args[0] for h in run.hits if h.table and "\0" not in h.title}  # `commands[def.name] = def` on the way
        for h in run.hits:
            passed.update(id(call) for call, *_ in h.calls)
            site, handler = self._site(h)
            if h.table:
                k = Kept(h.table, h.title.replace("\0", "*"), h.args[0], site, _called(site[0]) if h.calls else "")
                kept.setdefault((id(h.table[0]), h.table[1], k.title, id(site[0])), k)
                continue
            used.add(id(h.node))
            e = self._entry(h, site, handler, nets)
            if e:
                e.bound = rows
                made.setdefault((e.kind, e.name, id(site[0])), e)

    def _loops(self, run: Setup, c: lp.Node) -> list[dict]:
        """One set of loop variables per time the call runs while the file loads."""
        around, n = [], c
        while n is not None and n is not c.owner:
            if n.k == "GenFor":
                around.append(n)
            n = n.up
        out: list[dict] = [{}]
        for s in reversed(around):
            more = []
            for names in out:
                st = State()
                st.env.own.update(names)
                more += [{**names, **x} for x in run.rounds(s, st) or [{}]]
            out = more[:200]
        return out

    @staticmethod
    def _site(h: Hit) -> tuple[tuple, tuple | None]:
        """((node, script, side) in the author's code, the function given there): the outermost call that hands a function over."""
        ends = {id(b[0]) for v in h.args for b in _functions(v)}
        for call, script, side, args in h.calls:
            given = [b for v in args for b in _functions(v)]
            if given:
                return (call, script, side), next((b for b in given if id(b[0]) in ends), given[-1])
        own = [b for v in h.args for b in _functions(v)]
        return (h.calls[0][:3] if h.calls else (h.node, h.script, h.side)), own[-1] if own else None

    def _entry(self, h: Hit, site: tuple, handler: tuple | None, nets: set) -> Entry | None:
        args = h.args
        first = [v.fields[1] if v.fields and 1 in v.fields else v for v in args]
        name = names_called(h.node)
        row = way_in(name, len(args), h.side.name, lambda i: known_text(first[i]),
                     lambda i: None if args[i].const and args[i].const[0] is None else known_text(args[i]),
                     lambda i: holds(args[i]) is False, lambda i, key: _field(args[i], key))
        if not row:
            return None
        kind, title, place, start, open, note = row
        node, script, side = site
        if name.startswith("Add") and kind == "event" and title not in nets and title not in self.code.names(side.res, side.name, "net").exact:
            return None
        runs = _functions(args[place])
        runs = runs[0] if runs else None
        if handler is None or runs is None:
            handler = runs
        e = Entry(kind, (title or "?").replace("\0", "*"), side.name, script.rel, node.line,
                  handler[0] if handler else None, handler[1] if handler else script, node, start, open, note,
                  when=side.needs(node, script), home=side, runs=handler[2] if handler else None, helper=_called(node) if h.calls else "")
        e.params = params_of(e.fn)
        if runs is not None and (runs[0] is not handler[0] or runs[3] is not None and runs[0].up is not node):
            e.start = (*runs, start, kind)
        if "\0" in (title or "\0") and kind != "nui":
            self.unnamed(site, _called(node))
        return e

    def unnamed(self, site: tuple, helper: str) -> None:
        self.miss(site[2], site[1], site[0].line, f"{helper} is given a name that is only known at run time")

    # -- tables of functions
    def _handed_on(self, ways: list[Entry], kept: list[Kept]) -> list[Entry]:
        """One entry per function that a client can pick by its name."""
        tables: dict[tuple, list[Kept]] = {}
        for k in kept:
            tables.setdefault((id(k.table[0]), k.table[1]), []).append(k)
        mine = {r.path for r in self.code.report.resources} | {k.table[0].res.path for k in kept}
        out: list[Entry] = []
        cases: dict[tuple, list[Entry]] = {}
        queue = [(e, 0) for e in ways if e.fn and e.home.res.path in mine and e.kind != "statebag"]
        while queue:
            e, depth = queue.pop(0)
            t, seen = self.code.trace(e), set()
            for d in t.dispatches:
                table = (id(d.table[0]), d.table[1])
                if (table, d.path) in seen or d.table in e.bound:
                    continue
                seen.add((table, d.path))
                rows = [k for k in tables.get(table, ()) if _at(k.value, d.path)]
                if d.names:  # an item the server read from a slot picks among registered handlers too, but not in every table
                    rows += self._by_hand(d.table, d.path)
                if d.names and not rows:
                    self.miss(e.home, e.script, d.line, f"{e.kind} {e.name} calls a function by a name the client sends, "
                                                        "and none is registered in the folder: give the one that has the other resources too")
                e.carries += len(rows)
                for k in rows:
                    sub = self._case(e, d, k)
                    cases.setdefault((id(k.site[0]), k.title, d.path), []).append(sub)
                    self._cases.setdefault(id(e), []).append(sub)
                    if depth < self.DEEP and sub.fn:
                        queue.append((sub, depth + 1))
        for subs in cases.values():
            best = min(subs, key=lambda x: (not x.open, len(self.code.trace(x).checks) if x.fn else 9)) if len(subs) > 1 else subs[0]
            if len(subs) > 1:
                also = sorted({f"{x.through.kind} {x.through.name}" for x in subs if x is not best})
                best.note = "; ".join(filter(None, [best.note, "also through " + ", ".join(also[:4])]))
            out.append(best)
        return out

    def _case(self, e: Entry, d, k: Kept) -> Entry:
        node, script, side = k.site
        if "*" in k.title and k.helper:
            self.unnamed(k.site, k.helper)
        handler = _at(k.value, d.path)
        handler = handler[0] if handler else None
        bound = {**e.bound, d.table: k.value}
        if d.raw and len(d.names) == 1 and "*" not in k.title:
            bound[(id(e.fn), next(iter(d.names)))] = V(const=(k.title,))
        table = d.table[1][-2] if len(d.table[1]) > 1 and isinstance(d.table[1][-2], str) else ""
        said = f"{k.helper} {table} {e.name}"
        kind = "item" if ITEM.search(said) else "action" if not k.helper or re.search(r"action", said, re.I) else "callback"
        own = k.site[0] if k.helper else None
        inner = self._inner(k, handler) if own is not None else None
        fn = inner or handler
        sub = replace(e, kind=kind, name=k.title if k.helper else f"{e.name} -> {k.title}", rel=script.rel, line=node.line, fn=fn[0] if fn else None,
                      script=fn[1] if fn else script,
                      call=node, home=side, runs=fn[2] if fn else None, bound=bound, helper=k.helper, through=e, picked=(d.rel, d.line), carries=0,
                      when=side.needs(node, script) or e.when,
                      start=e.start or (e.fn, e.script, e.runs or e.home, None, e.first, e.kind))
        sub.params, sub.first = params_of(sub.fn), 0
        return sub

    @staticmethod
    def _inner(k: Kept, handler: tuple | None) -> tuple | None:
        """The function the author wrote at the registration, when the table holds a wrapper around it."""
        if handler is None or handler[3] is None:
            return None
        node, script, side = k.site
        own = []
        for a in node.args:
            own += [(a, script, side, None)] if a.k == "Func" else [(*h, None) for h in side.reach(a, script)] if a.k in ("Name", "Index") else []
        return None if not own or any(b[0] is handler[0] for b in own) else own[-1]

    def _by_hand(self, table: tuple, path: tuple) -> list[Kept]:
        """`local API = {}  API.cancel = function(src, id) ... end`"""
        side, key = table
        if (id(side), key, path) not in self._filled:
            rows, base = [], key[:-1]
            if key[-1] == "*" and "*" not in base:
                functions, values = side._kept
                for src in (functions, values):
                    for k, hits in src.items():
                        if len(k) != len(base) + 1 + len(path) or k[:len(base)] != base or k[len(base) + 1:] != path or k[len(base)] == "*":
                            continue
                        whole = values.get((*base, k[len(base)]), []) if path else []
                        if len(whole) == 1 and whole[0][0].k == "Table":  # `kick = { need = 'mod', run = function ... }`: the settings count too
                            n, s = whole[0]
                            rows.append(Kept(table, str(k[len(base)]), Setup(side, s, n).eval(n, State()), (n, s, side)))
                            continue
                        for n, s in hits:
                            for hit in ([(n, s, side)] if src is functions else side.reach(n, s) if n.k in ("Name", "Index") else []):
                                v = V(fn=(*hit, None))
                                for name in reversed(path):
                                    v = V(fields={name: v})
                                rows.append(Kept(table, str(k[len(base)]), v, (n, s, side)))
            self._filled[(id(side), key, path)] = rows
        return self._filled[(id(side), key, path)]

    def unread(self, res) -> list[tuple[str, int, str]]:
        """Registrations of a resource that could not be followed."""
        self.entries(res)
        rows = list(self.lost.get(res.path, ()))
        side = self.code.side(res, "server")
        for s in side.scripts:
            for c in s.calls:
                name = names_called(c)
                last = re.split(r"[.:]", name)[-1]
                registers = len(c.args) > 1 and REGISTERS.match(last) and c.args[0].k == "Str" and any(a.k == "Func" for a in c.args)
                if registers and name not in ENTRY_CALLS and name not in SYNC_CALLERS and not name.startswith(KNOWN) \
                        and not side.reach(function_of(c), s) and side.live(c, s):
                    rows.append((s.rel, c.line, f"'{c.args[0].value}' is registered with {name}, whose code is not in the folder"))
        return sorted(set(rows))


def _called(n: lp.Node) -> str:
    """The name of a helper, `Kit.Action():handle` for a method of what a call gave back."""
    name = names_called(n)
    return f"{names_called(n.obj)}():{n.name}" if name.startswith("?:") and n.obj.k in ("Call", "Method") else name


def _within(fn: lp.Node, nodes: list) -> bool:
    n = fn
    while n is not None:
        if any(n is x for x in nodes):
            return True
        n = n.up
    return False


def _functions(v: V) -> list[tuple]:
    """Functions in a value: itself, or the fields of a table."""
    own = Trace.bodies(v)
    return own or [b for x in (v.fields or {}).values() for b in Trace.bodies(x)]


def _at(v: V, path: tuple) -> list[tuple]:
    """The functions at a field of a value; a plain function stands for itself."""
    for name in path:
        if not v.fields or name not in v.fields:
            return []
        v = v.fields[name]
    return Trace.bodies(v)


def _field(v: V, key: str) -> tuple[str | None, bool]:
    if v.fields is None:
        return "\0", False
    x = v.fields.get(key)
    return (None, True) if x is None else (known_text(x), holds(x) is False)
