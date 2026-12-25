"""Moves a resource from one framework to another: the work behind `fivemforge port`.

The rules are data: knowledge/frameworks/port.json. A rule has Lua expressions of the source framework with
placeholders and one template per target. This module finds out what each expression is (the core object, a player, a
job, player data, an item), matches the rules against the syntax tree and replaces only the text of what matched, so
comments, order and formatting of a script stay. Whatever belongs to the old framework and has no exact equivalent is
left as it was and reported with its line in the new file.

    result = port(resource, "qb", "qbx")   # Ported: files, by_hand, notes, converted, kept, needs

The target `own` is a core made with `new framework`. For any other core `calls` maps operations of port.json to templates of its calls.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache

from . import fwapi
from . import luaparse as lp
from .resources import Resource
from .util import KNOWLEDGE, ForgeError, load_json

NAMES = {"esx": "esx", "qbcore": "qb", "qbox": "qbx", "ox": "ox", "own": "own"}  # what the command line calls them
SOURCES = ("esx", "qb", "qbx")
TYPED = {"_core": "core", "_player": "player", "_job": "job", "_data": "data", "_it": "item"}
LISTEN = {"RegisterNetEvent", "RegisterServerEvent", "AddEventHandler"}
SEND = {"TriggerEvent", "TriggerClientEvent", "TriggerServerEvent", "TriggerLatentClientEvent", "TriggerLatentServerEvent"}
ADVICE = {
    "job.set": "job.set",
    "job.duty": "job.duty",
    "job.count": "job.count_on_duty",
    "job": "job.get",
    "data": "data.client",
    "item.usable": "item.usable",
    "item.remove": "item.remove",
    "item.add": "item.add",
    "item": "item.count",
    "callback.register": "callback.register",
    "callback": "callback.call",
    "vehicle": "vehicle.spawn",
    "text_ui": "ui.textui",
}  # rule -> row of ops.json
THREAD = {"CreateThread", "Citizen.CreateThread", "SetTimeout", "Citizen.SetTimeout"}
MARK = re.compile("\x00(\\d+)\x01")
GONE = "\x03"  # a line that holds nothing else disappears
DEFAULT = "\x02"  # an argument that was not given; dropped at the end of a call
SQL = re.compile(r"\b(select|insert|update|delete|alter|create|replace|join|from|into)\b", re.I)
ANSWERING = """-- lib.callback answers with what the handler returns; this lets a handler answer later through a function.
local function answering(handler)
    return function(source, ...)
        local answer = promise.new()
        handler(source, function(...) answer:resolve(table.pack(...)) end, ...)
        local values = Citizen.Await(answer)
        return table.unpack(values, 1, values.n)
    end
end
"""


@dataclass
class Rule:
    id: str
    pattern: lp.Node
    fixed: dict
    out: object
    gives: str | None = None
    side: str | None = None
    watch: dict = field(default_factory=dict)
    silent: bool = False


@lru_cache(maxsize=1)
def data() -> dict:
    return load_json(KNOWLEDGE / "frameworks" / "port.json")


def expression(text: str) -> lp.Node:
    return lp.parse("return " + text).body[0].values[0]


def call_of(op: str, target: str, calls: dict | None = None):
    """The template of an operation on the target. With `calls`, those of a core the forge does not know, only they may name the core."""
    row, to = next(o["out"] for o in data()["ops"] if o["id"] == op), data()["frameworks"][target]
    if "calls" not in to:
        return row.get(target)
    if calls and op in calls:
        return calls[op]
    out = to["calls"][op] if op in to["calls"] else row.get("ox")
    return None if calls is not None and "<core>" in str(out) else out


@lru_cache(maxsize=None)
def rules(source: str, target: str) -> tuple[Rule, ...]:
    out = []
    for op in data()["ops"]:
        cells = list(op["in"].get(source, ()))
        if source == "qbx":  # a Qbox script may also use the QBCore bridge
            cells += op["in"].get("qb", ())
        for cell in cells:
            text, fixed = cell if isinstance(cell, list) else (cell, {})
            watch = {} if [source, target] in op.get("same", []) else op.get("watch", {})
            out.append(
                Rule(op["id"], expression(text), fixed, call_of(op["id"], target), op.get("gives"), op.get("side"), watch, op.get("silent", False))
            )
    return tuple(out)


@dataclass
class Ported:
    files: dict = field(default_factory=dict)  # relative path -> new text
    by_hand: list = field(default_factory=list)  # {at, what, do}
    notes: dict = field(default_factory=dict)  # sentence -> [at]
    converted: Counter = field(default_factory=Counter)
    kept: Counter = field(default_factory=Counter)  # calls that Qbox still answers through its QB bridge
    needs: set = field(default_factory=set)  # resources the new code calls
    items: set = field(default_factory=set)  # item names in the code
    used: set = field(default_factory=set)  # Shared.used


@dataclass
class Shared:
    """What the files of one resource know about each other."""

    resource: Resource
    source: str
    target: str
    core_names: set = field(default_factory=set)
    globals: dict = field(default_factory=dict)  # global variable -> type
    core_globals: dict = field(default_factory=dict)  # side -> names of core objects that a script stores in a global
    callbacks: set = field(default_factory=set)  # server callbacks registered here
    asked: set = field(default_factory=set)  # server callbacks called here
    items: set = field(default_factory=set)
    listens: set = field(default_factory=set)  # events with a handler here
    calls: dict | None = None  # target `own`: the map file, operation -> template
    used: set = field(default_factory=set)  # operations and events of the source that occur

    @property
    def called(self) -> str:
        return "the core" if self.target == "own" else self.target


def _text(raw: bytes) -> tuple[str, str]:
    try:
        return raw.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("latin-1"), "latin-1"


def _unwrap(n: lp.Node) -> lp.Node:
    while n.k == "Paren":
        n = n.e
    return n


def _func_name(n: lp.Node) -> str:
    return lp.callee(n) or ""


def _str(n: lp.Node | None) -> str | None:
    return n.value if n is not None and n.k == "Str" else None


class File:
    """One script: works out the types first, then renders the new text."""

    def __init__(self, shared: Shared, rel: str, text: str, sides: set[str], tree: lp.Node | None = None, guess: bool = True):
        self.shared, self.rel, self.src, self.sides = shared, rel, text, sides
        self.source, self.target = shared.source, shared.target
        self.side = "server" if "server" in sides else "client"
        self.fw, self.to = data()["frameworks"][self.source], data()["frameworks"][self.target]
        self.rules = [r for r in rules(self.source, self.target) if not r.side or r.side in sides]
        self.nl = "\r\n" if "\r\n" in text else "\n"
        self.tree = tree or lp.parse(text)
        self.duck = self.fw["duck"] if guess else ()  # members that make an unknown variable a player
        self.types: dict[int, str] = {}  # id(Decl) -> type
        self.origin: dict[int, tuple] = {}  # id(Decl) of a player -> (argument it was looked up with, function it lives in)
        self.kinds: dict[int, str | None] = {}
        self.marks: list[tuple] = []
        self.prologue: list[str] = []
        self.core_lines = 0
        self.core_name: str | None = None
        self.answers = False
        self.old_boilerplate = any(self.is_old_get(n) for n in lp.walk(self.tree))
        self.functions = [n for n in lp.walk(self.tree) if n.k == "Func"]
        self.assigned = {
            id(t) for n in lp.walk(self.tree) for t in (n.targets if n.k == "Assign" else [n.target] if n.k == "Compound" else []) if t.k == "Index"
        }

    # -- what is what
    def learn(self) -> None:
        """Types of locals, parameters and globals, from what is assigned to them and how they are used."""
        self.kinds.clear()
        for n in lp.walk(self.tree):
            if n.k == "Local":
                for d, v in zip(n.decls, n.values):
                    self.learn_value(d, None, v)
            elif n.k == "Assign":
                for t, v in zip(n.targets, n.values):
                    if t.k == "Name":
                        self.learn_value(t.decl, t.name, v)
            elif n.k == "GenFor" and len(n.decls) > 1 and n.values[0].k == "Call" and _func_name(n.values[0]) in ("pairs", "ipairs"):
                if n.values[0].args and self.type(n.values[0].args[0]) == "players":
                    self.types[id(n.decls[1])] = "player"
            elif n.k == "Call":
                self.learn_call(n)
            elif n.k == "Index" and n.obj.k == "Name" and n.obj.decl and n.key.k == "Str" and n.key.value in self.duck:
                if self.type(n.obj) is None:
                    self.types[id(n.obj.decl)] = "player"
        self.kinds.clear()

    def learn_value(self, decl, name: str | None, value: lp.Node) -> None:
        kind = "core" if self.is_get(value) else self.type(value)
        if not kind:
            return
        if decl is None:
            self.shared.globals[name] = kind
            if kind == "core":
                self.shared.core_names.add(name)
            return
        self.types[id(decl)] = kind
        if kind == "player":
            hit = self.first(value)
            if hit and "src" in hit[1]:
                self.origin[id(decl)] = (hit[1]["src"], self.function_at(value.a))

    def learn_call(self, n: lp.Node) -> None:
        name = _func_name(n)
        if name in LISTEN and len(n.args) > 1 and _str(n.args[0]) is not None:
            self.shared.listens.add(n.args[0].value)
            row, roles = self.event(n.args[0].value)
            if row and n.args[1].k == "Func":
                for role, d in zip(roles, n.args[1].params):
                    kind = {"player": "player", "data": "data", "job": "job", "lastJob": "job"}.get(role)
                    if kind:
                        self.types[id(d)] = kind
        hit = self.first(n)
        if not hit:
            return
        rule, binds = hit
        if rule.id == "item.usable" and binds["use"].k == "Func" and len(binds["use"].params) > 1 and self.source != "esx":
            self.types[id(binds["use"].params[1])] = "item"
        called = _str(binds.get("name"))
        if called and rule.id == "callback.register":
            self.shared.callbacks.add(called)
        elif called and rule.id in ("callback.async", "callback.await"):
            self.shared.asked.add(called)

    def type(self, n: lp.Node) -> str | None:
        n = _unwrap(n)
        if n.k == "Name":
            if n.decl:
                return self.types.get(id(n.decl))
            return "core" if n.name in self.shared.core_names else self.shared.globals.get(n.name)
        if id(n) not in self.kinds:
            self.kinds[id(n)] = None
            hit = self.first(n) if n.k in ("Index", "Call", "Method") else None
            if hit:
                self.kinds[id(n)] = hit[0].gives
            elif n.k == "Index" and self.type(n.obj) == "players":
                self.kinds[id(n)] = "player"
        return self.kinds[id(n)]

    def is_get(self, n: lp.Node) -> bool:
        """exports.es_extended:getSharedObject(), exports['qb-core']:GetCoreObject(...), exports[Config.Core]:GetCoreObject()"""
        return (
            n.k == "Method"
            and n.name == ("getSharedObject" if self.source == "esx" else "GetCoreObject")
            and n.obj.k == "Index"
            and n.obj.obj.k == "Name"
            and n.obj.obj.name == "exports"
        )

    def is_old_get(self, n: lp.Node) -> bool:
        """TriggerEvent('esx:getSharedObject', function(obj) ESX = obj end), kept for old scripts on ESX, gone on QBCore"""
        return n.k == "Call" and _func_name(n) == "TriggerEvent" and bool(n.args) and _str(n.args[0]) in ("esx:getSharedObject", "QBCore:GetObject")

    def function_at(self, pos: int) -> tuple[int, int]:
        inside = [f for f in self.functions if f.a <= pos < f.b]
        f = min(inside, key=lambda f: f.b - f.a, default=None)
        return (f.a, f.b) if f else (0, len(self.src))

    # -- matching
    def first(self, n: lp.Node) -> tuple[Rule, dict] | None:
        for r in self.rules:
            if r.pattern.k == n.k:
                b = dict(r.fixed)
                if self.match(r.pattern, n, b):
                    return r, b
        return None

    def match(self, p: lp.Node, n: lp.Node, b: dict) -> bool:
        n = _unwrap(n)
        if p.k == "Name" and p.name.startswith("_"):
            return self.bind(p.name, n, b)
        if p.k != n.k:
            return False
        if p.k == "Name":
            return p.name == n.name and n.decl is None
        if p.k == "Str":
            return p.value == n.value
        if p.k == "Index":
            if p.key.k == "Str" and not (n.key.k == "Str" and n.key.value == p.key.value):
                return False
            duck = p.obj.k == "Name" and p.obj.name == "_player" and p.key.k == "Str" and p.key.value in self.duck and self.type(n.obj) is None
            if duck and not (n.obj.k == "Name" and n.obj.decl is None and n.obj.name in ("exports", "lib", "MySQL")):
                b["player"] = n.obj
            elif not self.match(p.obj, n.obj, b):
                return False
            return p.key.k == "Str" or self.match(p.key, n.key, b)
        if p.k == "Method":
            return p.name == n.name and self.match(p.obj, n.obj, b) and self.args(p.args, n.args, b)
        if p.k == "Call":
            return self.match(p.fn, n.fn, b) and self.args(p.args, n.args, b)
        if p.k == "Bin":
            return p.op == n.op and self.match(p.l, n.l, b) and self.match(p.r, n.r, b)
        return False

    def bind(self, name: str, n: lp.Node, b: dict) -> bool:
        if name in TYPED and self.type(n) != TYPED[name]:
            return False
        key = name.strip("_")
        if key in b and isinstance(b[key], lp.Node):  # the same placeholder twice: the same text
            return self.src[b[key].a : b[key].b] == self.src[n.a : n.b]
        if key == "cb" and n.k not in ("Func", "Name"):
            return False
        b[key] = n
        return True

    def args(self, want: list, have: list, b: dict) -> bool:
        for i, p in enumerate(want):
            if p.k == "Vararg":
                b["rest"] = have[i:]
                return True
            if i >= len(have):
                return all(q.k == "Vararg" or q.k == "Name" and q.name.endswith("_") for q in want[i:]) and not b.setdefault("rest", [])
            if not self.match(p, have[i], b):
                return False
        return len(have) <= len(want)

    # -- events
    def event(self, name: str) -> tuple[dict | None, list]:
        for row in data()["events"]:
            if row["side"] in self.sides:
                for event, roles in ([row[self.source]] if self.source in row else []) + row.get("also", {}).get(self.source, []):
                    if event == name:
                        return row, roles
        return None, []

    def heard(self, row: dict) -> list | None:
        """[event of the target, what it passes]."""
        if self.target != "own":
            return row.get(self.target)
        key = f"{row['id']}.{row['side']}"
        self.shared.used.add(f"event.{key}")
        return self.to["heard"].get(key) if self.shared.calls is None else self.shared.calls.get(f"event.{key}")

    # -- writing
    def note(self, kind: str, node: lp.Node | None, *what) -> str:
        """A mark in the text; its line is read when the text is final. A mark that is not in the end result does not count."""
        self.marks.append((kind, node.line if node is not None else 0, *what))
        return f"\x00{len(self.marks) - 1}\x01"

    def hand(self, node: lp.Node, what: str, do: str = "") -> str:
        return self.note("hand", node, re.sub(r"\s+", " ", what)[:110], do or advice(what, self.target, side=self.side))

    def render(self) -> str:
        body = self.slice_block(self.tree, 0, len(self.src))
        if self.answers:
            self.prologue.append(ANSWERING.replace("\n", self.nl))
        self.prologue += [code.replace("\n", self.nl) for name, code in self.to.get("helpers", {}).items() if f"{name}(" in body]
        if self.prologue:  # behind the comments at the top, before the first statement
            at = self.tree.body[0].a
            body = self.src[:at] + "".join(p if p.endswith(self.nl) else p + self.nl for p in self.prologue) + self.nl + body[at:]
        return body

    def slice_block(self, node: lp.Node, a: int, b: int) -> str:
        """source[a:b] with every child of node rendered anew."""
        out, pos = [], a
        for c in sorted((c for c in lp.children(node) if c.b > c.a >= a), key=lambda c: c.a):
            if c.a < pos:
                continue
            out += [self.src[pos : c.a], self.text(c)]
            pos = c.b
        return "".join(out) + self.src[pos:b]

    def plain(self, node: lp.Node) -> str:
        return self.slice_block(node, node.a, node.b)

    def text(self, n: lp.Node) -> str:
        if n.a == n.b:
            return repr(n.value) if n.k == "Str" else ""
        special = getattr(self, "on_" + n.k.lower(), None)
        new = special(n) if special else None
        if id(n) in self.assigned and new is not None and new != self.src[n.a : n.b] and "(" in MARK.sub("", new):  # a call cannot be assigned to
            what = f"{self.src[n.a : n.b]} = ..."
            return self.hand(
                n, what, "assigning to the player object changes nothing on the target: call its setter. " + advice(what, self.target, side=self.side)
            ) + self.raw(n)
        return self.plain(n) if new is None else new

    def raw(self, n: lp.Node) -> str:
        """A call chain of the old framework as it was, its arguments rendered."""
        if n.k == "Index":
            return (
                self.raw(n.obj) + self.src[n.obj.b : n.b]
                if n.key.k == "Str"
                else self.raw(n.obj) + self.src[n.obj.b : n.key.a] + self.text(n.key) + self.src[n.key.b : n.b]
            )
        if n.k in ("Call", "Method"):
            base = n.fn if n.k == "Call" else n.obj
            out, pos = [self.raw(base)], base.b
            for x in n.args:
                out += [self.src[pos : x.a], self.text(x)]
                pos = x.b
            return "".join(out) + self.src[pos : n.b]
        if n.k == "Bin":
            return self.raw(n.l) + self.src[n.l.b : n.r.a] + self.raw(n.r)
        return self.src[n.a : n.b]

    # -- statements
    def on_local(self, n: lp.Node) -> str | None:
        if len(n.decls) == 1 and n.values and self.is_get(n.values[0]):
            return self.core_line(n, n.decls[0].name, "local ")
        if len(n.decls) == 1 and self.old_boilerplate and n.decls[0].name in ("ESX", "QBCore") and (not n.values or n.values[0].k == "Nil"):
            return self.core_line(n, n.decls[0].name, "local ")
        return None

    def on_assign(self, n: lp.Node) -> str | None:
        t = n.targets[0]
        if (
            len(n.targets) == 1
            and t.k == "Name"
            and n.values
            and (self.is_get(n.values[0]) or self.old_boilerplate and self.type(t) == "core" and n.values[0].k == "Nil")
        ):
            return self.core_line(n, t.name, "" if not t.decl else None)
        if (
            len(n.targets) == 1 and t.k == "Index" and self.source == "esx"
        ):  # ESX.PlayerData = ..., ESX.PlayerData.job = job: a copy the target does not need
            base = t if t.key.k == "Str" and t.key.value == "PlayerData" else t.obj
            if base.k == "Index" and base.key.k == "Str" and base.key.value == "PlayerData" and self.type(base.obj) == "core":
                return GONE
        return None

    def core_line(self, n: lp.Node, name: str, local: str | None) -> str:
        self.core_lines += 1
        if self.core_lines > 1 or local is None:
            return GONE
        canonical = name == self.fw["core"] or name in ("ESX", "QBCore")
        self.core_name = self.to["core"] if canonical and self.to["core"] else name
        old = self.src[n.a : n.b]
        return self.note("core", n, name, old, f"{local}{self.core_name} = {self.to['get']}" if self.to["get"] else None, not local)

    def on_while(self, n: lp.Node) -> str | None:
        c = _unwrap(n.cond)
        x = c.l if c.k == "Bin" and c.op == "==" and c.r.k == "Nil" else c.e if c.k == "Un" and c.op == "not" else None
        return GONE if x is not None and self.old_boilerplate and self.type(x) == "core" else None

    def on_callstat(self, n: lp.Node) -> str | None:
        call = n.call
        if self.is_old_get(call):
            name = self.fw["core"] or "QBCore"
            return self.core_line(n, name, "") if name in self.shared.core_names and not self.core_lines else GONE
        new = self.on_event(call) if call.k == "Call" else None
        if new is None:
            hit = self.first(call)
            new = self.apply(call, *hit) if hit else None
        if new is None:
            new = self.plain(n)
        elif not MARK.sub("", new).strip():
            return new + GONE
        new = re.sub(r"\)\.success$", ")", new)  # a field cannot stand alone as a statement
        body = call.args[-1] if call.k == "Call" and call.args and _func_name(call) in THREAD | LISTEN else None
        if body is not None and body.k == "Func" and body.body and new != self.src[n.a : n.b] and self.is_empty(new):
            return GONE
        return new

    @staticmethod
    def is_empty(text: str) -> bool:
        """The call is left with a function that does nothing."""
        return bool(re.search(r"function\s*\([^()]*\)\s*end\s*(,[^()]*)?\)\s*$", re.sub(r"--[^\n]*", "", MARK.sub("", text).replace(GONE, ""))))

    # -- expressions
    def on_call(self, n: lp.Node) -> str | None:
        hit = self.first(n)
        if hit:
            return self.apply(n, *hit)
        name = _func_name(n)
        event = _str(n.args[0]) if n.args else None
        if event and name in SEND and re.search(self.fw["events"], event) and event not in self.shared.listens and not self.still_there(event):
            return self.hand(n, f"{name}('{event}')") + self.plain(n)
        return self.leftover(n)

    def on_index(self, n: lp.Node) -> str | None:
        hit = self.first(n)
        return self.apply(n, *hit) if hit else self.leftover(n)

    def on_bin(self, n: lp.Node) -> str | None:
        hit = self.first(n)
        return self.apply(n, *hit) if hit else None

    def on_method(self, n: lp.Node) -> str | None:
        hit = self.first(n)
        if hit:
            return self.apply(n, *hit)
        base = lp.dotted(n.obj)
        name = base[8:] if base and base.startswith("exports.") else ""
        if name and name != self.shared.resource.name and re.search(self.fw["own"], name):
            if self.target == "qbx" and name == "qb-core":
                return self.note("kept", n, f"exports['qb-core']:{n.name}") + self.raw(n)
            other = data()["resources"].get(name, {}).get(self.target)
            return self.hand(n, f"exports['{name}']:{n.name}", advice(f"{name} {n.name}", self.target, other)) + self.raw(n)
        return None

    def on_name(self, n: lp.Node) -> str | None:
        if self.type(n) == "core" and not n.write:
            if self.target == "qbx":
                return self.note("kept", n, n.name) + n.name
            return self.hand(n, n.name, "the whole core object is passed on here: pass what the receiver needs instead") + n.name
        return None

    def on_str(self, n: lp.Node) -> str | None:
        tables = [t for t in self.fw["tables"] if re.search(rf"\b{t}\b", n.value)] if SQL.search(n.value) else []
        if tables and self.fw["tables"] and {self.source, self.target} != {"qb", "qbx"}:
            return (
                self.hand(n, f"SQL on {', '.join(tables)}: {n.value.strip()}", "write it for the tables of the target, listed under `tables`")
                + self.src[n.a : n.b]
            )
        return None

    def on_event(self, n: lp.Node) -> str | None:
        """RegisterNetEvent and AddEventHandler of a framework event."""
        name = _str(n.args[0]) if n.args else None
        if _func_name(n) not in LISTEN or name is None:
            return None
        row, roles = self.event(name)
        if not row:
            if re.search(self.fw["core_events"], name) and not self.still_there(name):
                return self.hand(n, f"{_func_name(n)}('{name}')") + self.plain(n)
            return None
        there = self.heard(row)
        if there and any(name == e and roles == r for e, r in [there] + row.get("also", {}).get(self.target, [])):
            return None
        if not there:
            return self.hand(
                n, f"{_func_name(n)}('{name}')", f"{self.shared.called} has no event for this: {advice(name, self.target, side=self.side)}"
            ) + self.plain(n)
        event, wanted = there
        server = "server" in self.sides
        done = self.note("done", n, "event." + row["id"])
        handler = n.args[1] if len(n.args) > 1 else None
        if handler is None:
            return done if server else f"{done}RegisterNetEvent('{event}')"
        start = f"{done}{'AddEventHandler' if server else 'RegisterNetEvent'}('{event}', "
        if handler.k != "Func" and roles == wanted:
            return start + self.text(handler) + ")"
        return start + self.handler(n, handler, roles, wanted) + ")"

    def handler(self, n: lp.Node, f: lp.Node, roles: list, wanted: list) -> str:
        """The handler of an event with the parameters the target passes; what it does not pass is looked up first."""
        names, used = {}, []
        if f.k == "Func":
            names = {r: d.name for r, d in zip(roles, f.params)}
            used = [r for r, d in zip(roles, f.params) if d.reads + d.writes > 0]
            if "@src" in roles:
                names["src"], used = "source", ["src"] * any(x.k == "Name" and x.name == "source" and x.decl is None for x in lp.walk(f))
        else:
            names = {r.strip("@"): r.strip("@") for r in roles}
            known = self.function_of(f)
            used = [r for r, d in zip(roles, known.params) if d.reads + d.writes > 0] if known else list(names)
        look = [r for r in used if r not in wanted]
        base = {"player": "src", "src": "player", "job": "src"}
        params = [
            names.get(r, "_") if r in used else {"src": "playerId", "player": "player"}[r] if any(base.get(x) == r for x in look) else "_"
            for r in wanted
        ]
        while params and params[-1] == "_":
            params.pop()
        lines, missing = [], ""
        for r in look:
            have = params[wanted.index(base[r])] if base.get(r) in wanted else None
            if r == "player" and have:
                lines.append(f"local {names[r]} = {self.fill('player.get', {'src': have})}")
            elif r == "src" and have:
                lines.append(f"local {names[r]} = {self.to['source'].format(player=have)}")
            elif r == "data" and "client" in self.sides:
                lines.append(f"local {names[r]} = {self.fill('data.client', {})}")
            elif r == "job" and "groups" in wanted:
                params[:] = ["groups"]
                lines.append(f"local {names[r]} = activeJob(groups)")
            elif r == "job" and have and self.target == "own":
                lines.append(f"local {names[r]} = {self.fill('job.get', {'src': have})}")
            else:
                lines.append(f"local {names[r]}")
                missing += self.hand(
                    n, f"parameter {names[r]} of {_str(n.args[0])}", f"the event of {self.shared.called} does not pass it: find it another way"
                )
        if f.k != "Func":
            passed = ", ".join(names[r.strip("@")] if r in used else "nil" for r in roles[: len(known.params) if known else None])
            before = "".join(x + "; " for x in lines)
            return f"function({', '.join(params)}){missing} {before}{self.text(f)}({passed}) end"
        close = self.src.index(")", f.a) + 1
        body = self.slice_block(f, close, f.b)
        if lines:
            inner = f.body[0] if f.body else None
            gap = re.search(r"\n([ \t]*)$", self.src[close : inner.a]) if inner else None
            lead = self.nl + gap[1] if gap else " "
            body = "".join(lead + x for x in lines) + body
        return f"function({', '.join(params)}){missing}" + body

    def function_of(self, n: lp.Node) -> lp.Node | None:
        """The function a local name stands for."""
        for x in lp.walk(self.tree) if n.k == "Name" and n.decl and not n.decl.writes else ():
            if x.k == "LocalFunction" and x.decl is n.decl:
                return x.fn
            if x.k == "Local" and n.decl in x.decls[: len(x.values)] and x.values[x.decls.index(n.decl)].k == "Func":
                return x.values[x.decls.index(n.decl)]
        return None

    def still_there(self, name: str) -> bool:
        """An event of QBCore that Qbox still knows."""
        return self.target == "qbx" and any(r[1] == name for r in fwapi.index()["qbx_core"]["rows"])

    def leftover(self, n: lp.Node) -> str | None:
        """Members of the old framework no rule covers."""
        chain, x = [], n
        while x.k in ("Index", "Call", "Method"):
            if x.k == "Index" and x.key.k == "Str":
                chain.insert(0, x.key.value)
            x = _unwrap(x.fn if x.k == "Call" else x.obj)
        kind = self.type(x) if x.k == "Name" else None
        if kind == "core" and chain:
            what = f"{x.name}.{'.'.join(chain)}"
            if self.target == "qbx" and self.source != "esx":
                return self.note("kept", n, what) + self.raw(n)
            return self.hand(n, what) + self.raw(n)
        inner = n.fn if n.k == "Call" else n
        if inner.k != "Index" or inner.key.k != "Str":
            return None
        kind = self.type(inner.obj)
        alike = {self.source, self.target} == {"qb", "qbx"}
        if kind in ("player", "job", "data", "item") and not (alike and not (kind == "data" and inner.key.value == "items")):
            what = f"{re.sub(chr(0) + '.*?' + chr(1), '', self.src[inner.a : inner.b])}{'()' if n.k == 'Call' else ''}"
            if kind == "item":
                return self.hand(
                    n,
                    what,
                    "an item of the target has other fields: name, count, label, slot, metadata on ox_inventory; name, amount, label, "
                    "slot, info on qb-inventory; name, count, label on ESX",
                ) + self.raw(n)
            return self.hand(n, what) + self.raw(n)
        return None

    # -- one rule
    def apply(self, n: lp.Node, rule: Rule, b: dict) -> str:
        what = self.src[n.a : n.b] if n.b - n.a < 90 else self.src[n.a : n.b].split("(")[0] + "(...)"
        called = _str(b.get("name")) if rule.id.startswith("callback.") else None
        if called and rule.id != "callback.register" and called not in self.shared.callbacks and self.target in ("qbx", "ox", "own"):
            if self.target == "qbx" and self.source != "esx":
                return self.note("kept", n, f"callback {called}") + self.raw(n)
            return self.hand(
                n,
                what,
                f"another resource registers the callback '{called}': port that one too, then call lib.callback.await('{called}', false, ...)",
            ) + self.raw(n)
        out = rule.out
        if self.target == "own":
            self.shared.used.add(rule.id)
            out = call_of(rule.id, "own", self.shared.calls)
        if self.account(b) not in (None, *self.to["accounts"]):
            return self.hand(
                n, what, f"the target has no account '{b['account'].value}': its accounts are {', '.join(self.to['accounts'])}"
            ) + self.raw(n)
        if isinstance(out, dict):
            out = out.get(self.account(b) or self.side, out.get("*"))
        if rule.id == "item.usable" and self.target != "qbx" or rule.id == "item.usable" and self.source == "esx":
            use = b["use"]
            if use.k != "Func" or len(use.params) > 1 and use.params[1].reads:
                out = None
        if out is None:
            return self.hand(n, what, advice(what, self.target, op=rule.id)) + self.raw(n)
        try:
            new = self.fill_text(out, b, n)
        except LookupError:
            return self.hand(n, what, advice(what, self.target, op=rule.id)) + self.raw(n)
        marks = self.note("done", n, rule.id)
        if _str(b.get("item")):
            self.shared.items.add(b["item"].value)
        if isinstance(b.get("info"), lp.Node) and b["info"].k not in ("Nil", "False") and "{info" not in out:
            marks += self.hand(
                n,
                f"metadata {self.src[b['info'].a : b['info'].b]}",
                "the new call drops it: the inventory of ESX stores no metadata. On a server with ox_inventory: "
                "exports.ox_inventory:AddItem(src, name, n, metadata)",
            )
        same = new == self.src[n.a : n.b]
        note = None if rule.silent else rule.watch.get(self.target, rule.watch.get("*"))
        if self.shared.calls is None:
            note = self.to.get("watch", {}).get(rule.id, note)
        if note and not same and not (rule.id == "money.remove" and self.target != "esx" and self.account(b) == "cash"):
            marks += self.note("watch", n, note)
        if called and rule.id == "callback.register" and called not in self.shared.asked and self.target in ("qbx", "ox", "own"):
            marks += self.note("watch", n, "no client script here calls this callback: a resource that does must now use lib.callback")
        return new if same else marks + new

    def account(self, b: dict) -> str | None:
        """cash, bank ... when the script names the account, None when it comes from a variable."""
        x = b.get("account")
        return x if isinstance(x, str) else self.neutral("account", x.value) if _str(x) else None

    def fill(self, op: str, values: dict) -> str:
        out = call_of(op, self.target, self.shared.calls)
        if out is None:
            raise LookupError(op)
        return self.fill_text(out, values, None)

    def fill_text(self, out: str, b: dict, n: lp.Node | None) -> str:
        def value(name: str, default: str | None) -> str:
            if name == "core":
                return self.core()
            x = b.get(name)
            if default is not None and (x is None or isinstance(x, lp.Node) and x.k in ("Nil", "False")):
                return DEFAULT + default + DEFAULT
            if name == "src" and x is None:
                return self.source_of(b["player"])
            if name == "player" and x is None:
                return self.fill("player.get", b)
            if name == "owner":
                return self.owner_of(b["job"])
            if name == "rest":
                return "".join(", " + self.text(r) for r in b.get("rest", []))
            if name == "answering":
                return self.answering(b["handler"])
            if name in ("account", "type"):
                return self.value(name, x)
            if name == "duty" and x is None:
                raise LookupError(name)
            if x is None:
                raise LookupError(name)
            text = x if isinstance(x, str) else self.text(x)
            return f"({text})" if MARK.sub("", text).startswith("{") and name in ("it", "player", "data", "job") else text

        def optional(m) -> str:
            names = re.findall(r"\{(\w+)\}", m[1])
            return m[1] if all(b.get(x) is not None and not (isinstance(b[x], lp.Node) and b[x].k == "Nil") for x in names) else ""

        out = re.sub(r"<<(.*?)>>", optional, out)
        for need in re.findall(r"\blib\b|exports\.(\w+)|exports\['([\w-]+)'\]", out):
            self.need(next((x for x in need if x), "ox_lib"))
        text = re.sub(r"\{(\w+)(?:\?([^{}]*))?\}", lambda m: value(m[1], m[2]), out)
        text = re.sub(f"(, {DEFAULT}(nil|false){DEFAULT})+(?=\\))", "", text)
        return text.replace(DEFAULT, "")

    def need(self, resource: str) -> None:
        if resource in ("ox_lib", "ox_inventory", "ox_target", "qb-inventory"):
            self.marks.append(("need", 0, resource))

    def core(self) -> str:
        if self.core_name:
            return self.core_name
        known = sorted(x for side, names in self.shared.core_globals.items() if side in self.sides or side == "shared" for x in names)
        self.core_name = self.to["core"] if not known or known[0] in ("ESX", "QBCore") else known[0]
        if not known:
            self.prologue.append(f"local {self.core_name} = {self.to['get']}")
        return self.core_name

    def neutral(self, kind: str, v: str) -> str:
        return data()["values"][kind]["in"].get(self.source, {}).get(v, v)

    def value(self, kind: str, x) -> str:
        """An account or a notification type under the name the target gives it."""
        out = data()["values"][kind]["out"].get(self.target, {})
        if isinstance(x, str):
            return f"'{out.get(x, x)}'"
        if x.k == "Str":
            old, new = x.value, out.get(self.neutral(kind, x.value), self.neutral(kind, x.value))
            return self.text(x) if old == new else f"'{new}'"
        if x.k == "Bin" and x.op in ("and", "or"):  # sold and 'success' or 'primary'
            return (self.value(kind, x.l) if x.op == "or" else self.text(x.l)) + self.src[x.l.b : x.r.a] + self.value(kind, x.r)
        text = self.text(x)
        words = {**{v: v for v in out}, **data()["values"][kind]["in"].get(self.source, {})}
        pairs = [(old, out.get(n, n)) for old, n in words.items() if out.get(n, n) != old]
        if not pairs or x.k in ("Nil", "Num"):
            return text
        if x.k not in ("Name", "Index"):
            return self.note("watch", x, f"a value from a call: {data()['values'][kind]['why']}") + text
        return "(" + " or ".join(f"{text} == '{old}' and '{new}'" for old, new in pairs) + f" or {text})"

    def source_of(self, player: lp.Node) -> str:
        """The server id of a player expression: what it was looked up with when that still has the same value."""
        player = _unwrap(player)
        if player.k == "Name" and player.decl and id(player.decl) in self.origin and player.decl.writes == 0:
            arg, (a, b) = self.origin[id(player.decl)]
            if arg.k == "Name" and arg.decl and not arg.decl.writes:
                rivals = [
                    n
                    for n in lp.walk(self.tree)
                    if a <= n.a <= player.a < (b if n.k.startswith("Local") else n.b)
                    for d in self.declared(n)
                    if d.name == arg.name and d is not arg.decl
                ]
                if not rivals:
                    return arg.name
        hit = self.first(player)
        if hit and hit[0].id == "player.get":
            return self.text(hit[1]["src"])
        return self.to["source"].format(player=self.text(player))

    @staticmethod
    def declared(n: lp.Node) -> list:
        return {
            "Local": lambda: n.decls,
            "GenFor": lambda: n.decls,
            "NumFor": lambda: [n.decl],
            "LocalFunction": lambda: [n.decl],
            "Func": lambda: n.params,
        }.get(n.k, list)()

    def owner_of(self, job: lp.Node) -> str:
        hit = self.first(_unwrap(job))
        if not hit or hit[0].gives != "job" or "player" not in hit[1]:
            raise LookupError("owner")
        return self.text(hit[1]["player"])

    # -- callbacks
    def answering(self, f: lp.Node) -> str:
        """The handler of a server callback for lib.callback.register, which sends what the handler returns."""
        if f.k == "Func" and len(f.params) > 1:
            cb, ends = f.params[1], {}
            self.tail(f.body, True, cb, ends)
            if cb.reads == len([x for x in ends.values() if x]) and not cb.writes:
                head = self.src.index("(", f.a)
                close = self.src.index(")", head) + 1
                params = [d.name for i, d in enumerate(f.params) if i != 1] + ["..."] * f.vararg
                body = self.answers_in(f, close, ends)
                return f"function({', '.join(params)}){body}"
        self.answers = True
        self.need("ox_lib")
        return f"answering({self.text(f)})"

    def tail(self, body: list, last: bool, cb, ends: dict) -> None:
        """Marks each `cb(...)` after which the handler ends anyway: it can become a return."""
        for i, s in enumerate(body):
            end = last and i == len(body) - 1
            nxt = body[i + 1] if i + 1 < len(body) else None
            if (
                s.k == "CallStat"
                and s.call.k == "Call"
                and s.call.fn.k == "Name"
                and s.call.fn.decl is cb
                and (end or nxt is not None and nxt.k == "Return" and not nxt.values)
            ):
                ends[id(s)] = s.call
                if nxt is not None:
                    ends[id(nxt)] = None
            elif s.k == "Return" and len(s.values) == 1 and s.values[0].k == "Call" and s.values[0].fn.k == "Name" and s.values[0].fn.decl is cb:
                ends[id(s)] = s.values[0]
            elif s.k == "If":
                for _, inner in s.clauses:
                    self.tail(inner, end, cb, ends)
                self.tail(s.orelse or [], end, cb, ends)
            elif s.k in ("Do", "While", "Repeat", "NumFor", "GenFor"):
                self.tail(s.body, end and s.k == "Do", cb, ends)

    def answers_in(self, node: lp.Node, a: int, ends: dict) -> str:
        old = self.text

        def text(c: lp.Node) -> str:
            if id(c) in ends:
                call = ends[id(c)]
                return GONE if call is None else "return" + "".join((", " if i else " ") + old(x) for i, x in enumerate(call.args))
            return old(c)

        self.text = text
        try:
            return self.slice_block(node, a, node.b)
        finally:
            self.text = old


def advice(what: str, target: str, other: str | None = None, op: str | None = None, side: str = "") -> str:
    """What to write instead, from the operations table."""
    names = {v: k for k, v in NAMES.items()}
    said = next((text for pattern, text in data()["say"] if re.search(pattern, what)), None)
    if said and not op:
        return said
    if op and op in data()["frameworks"][target].get("hand", {}):
        return data()["frameworks"][target]["hand"][op]
    ids = [ADVICE.get(op) or ADVICE.get(op.split(".")[0]) or op] if op else [o for pattern, o in data()["hints"] if re.search(pattern, what)][:1]
    row = next((o for o in fwapi.ops()["ops"] if o["id"] in ids), None)
    if not row:
        event = re.search(r"\('([^']+)'\)$", what)
        name = event[1] if event else re.sub(r"\(.*", "", what)
        found = [f["what"] for f in sorted(fwapi.replacements(name, [target]), key=lambda f: f["side"] != side)]
        row = next((o for o in fwapi.ops()["ops"] if found and o["title"] == found[0]), None)
    if row and row.get(target):
        note = row.get("note", "")
        return f"{row[target]}{'. ' + note if note else ''}"
    if other:
        return f"{other} does this job on {names[target]}: fivemforge api {other}"
    if target == "own":
        return "the public API of the core has nothing equal: its README lists what there is"
    return f"no equal call on {names[target]} is known to the forge: write what it did there yourself, or drop it"


# ---------------------------------------------------------------- the resource


def detect(resource: Resource, target: str) -> str:
    """The framework a resource is written for."""
    score: Counter = Counter()
    signs = {"esx": r"\bESX\b|es_extended|['\"]esx:", "qb": r"\bQBCore\b|qb-core|qb-inventory", "qbx": r"qbx_core|\bQBX\b"}
    for path in resource.path.rglob("*.lua"):
        if "tests" not in path.relative_to(resource.path).parts:
            text = _text(path.read_bytes())[0]
            for fw, sign in signs.items():
                score[fw] += len(re.findall(sign, text))
    if not +score:
        raise ForgeError(
            f"no call of ESX, QBCore or Qbox in {resource.name}",
            "a resource without a framework runs on every one of them: nothing to port",
            next=f"fivemforge check {resource.name}",
        )
    if score["esx"] and score["qb"] + score["qbx"]:
        raise ForgeError(
            f"{resource.name} already speaks to several frameworks ({', '.join(f'{k} {v}x' for k, v in score.most_common() if v)})",
            "it has its own adapter: add the target there, or say which one to replace with --from esx|qbcore|qbox",
            next=f"fivemforge port {resource.name} --to {_cli(target)} --from qbcore",
        )
    if score["esx"]:
        return "esx"
    if target == "qbx":
        return "qb" if score["qb"] else "qbx"
    return "qbx" if score["qbx"] else "qb"


def _cli(fw: str) -> str:
    return next(k for k, v in NAMES.items() if v == fw)


def scripts(resource: Resource, side: str) -> set[str]:
    return {row["rel"] for row in resource.script_files(side, {}) if row["owner"] == resource.name}


def port(resource: Resource, source: str, target: str, name: str = "core", calls: dict | None = None) -> Ported:
    """`name`: the resource of the core when the target is `own`; `calls`: see call_of."""
    shared = Shared(resource, source, target, calls=calls)
    core = data()["frameworks"][source]["core"]
    shared.core_names = {core} if core else {"QBCore"}
    client, server = scripts(resource, "client"), scripts(resource, "server")
    out, files = Ported(), []
    texts = {p.relative_to(resource.path).as_posix(): _text(p.read_bytes()) for p in sorted(resource.path.rglob("*.lua"))}
    for rel, (text, encoding) in texts.items():
        module = any(rel[:-4] in t or rel[:-4].replace("/", ".") in t for t, _ in texts.values())  # loaded with require or lib.load
        if rel.startswith("tests/") or rel in ("fxmanifest.lua", "__resource.lua") or rel not in client | server and not module:
            continue
        try:
            files.append(
                (
                    File(
                        shared, rel, text, ({"client"} if rel in client else set()) | ({"server"} if rel in server else set()) or {"client", "server"}
                    ),
                    encoding,
                )
            )
        except lp.LuaSyntaxError as e:
            out.by_hand.append(
                {
                    "at": f"{rel}:{e.line}",
                    "what": "the file could not be read",
                    "do": f"{e.message}. An encrypted (escrowed) script cannot be ported: ask its author for that framework",
                }
            )
    for _ in range(3):  # what one pass learns about globals helps the next
        for f, _ in files:
            f.learn()
    for f, _ in files:
        for n in f.tree.body:
            if n.k == "Assign" and n.targets[0].k == "Name" and n.targets[0].decl is None and n.values and f.is_get(n.values[0]):
                side = "shared" if len(f.sides) > 1 else next(iter(f.sides))
                shared.core_globals.setdefault(side, set()).add(n.targets[0].name)
    rendered = [(f, encoding, f.render()) for f, encoding in files]
    left = Counter()  # uses of the old core object that stay, by its name
    for f, _, text in rendered:
        for i in MARK.findall(text):
            mark = f.marks[int(i)]
            if mark[0] == "kept" and not mark[2].startswith(("exports[", "callback ")):
                left[f.rel, mark[2].split(".")[0]] += 1
                left[mark[2].split(".")[0]] += 1
            elif mark[0] == "kept" and mark[2].startswith("callback "):
                left[f.rel, "QBCore"] += 1
                left["QBCore"] += 1
    for f, encoding, text in rendered:
        new = finish(f, text, left, out)
        try:
            lp.parse(new)
        except lp.LuaSyntaxError as e:  # never hand out a script that does not load
            out.by_hand.append(
                {
                    "at": f"{f.rel}:{e.line}",
                    "what": "this file was copied unchanged",
                    "do": f"port it by hand; the forge would have written '{e.message}'. Report it with: fivemforge guide frameworks",
                }
            )
            continue
        if new != f.src:
            out.files[f.rel] = new.encode(encoding)
    out.items = shared.items
    scan_others(resource, shared, out)
    manifest(resource, source, target, out)
    out.used = shared.used
    if target == "own":
        out.files = {rel: content.replace(b"<core>", name.encode()) for rel, content in out.files.items()}
        out.by_hand = [{k: v.replace("<core>", name) for k, v in row.items()} for row in out.by_hand]
        out.notes = {note.replace("<core>", name): at for note, at in out.notes.items()}
    return out


def finish(f: File, text: str, left: Counter, out: Ported) -> str:
    """Decides the line that fetches the core object, drops emptied lines and turns marks into findings."""

    def core(m) -> str:
        mark = f.marks[int(m[1])]
        if mark[0] != "core":
            return m[0]
        _, _, name, old, new, is_global = mark
        if new:
            return new
        return old if left[name if is_global else (f.rel, name)] else GONE

    text = MARK.sub(core, text)
    text = re.sub(
        rf"(?m)^[ \t]*(?:\x00\d+\x01|{GONE})*{GONE}(?:\x00\d+\x01|{GONE})*;?[ \t]*(?:\r?\n|\Z)",
        lambda m: "".join(re.findall("\x00\\d+\x01", m[0])),
        text,
    )
    text = text.replace(GONE, "")
    if text != f.src:
        text = re.sub(r"\A(?:[ \t]*\r?\n)+", "", text)
    clean, line, seen = [], 1, set()
    for i, part in enumerate(MARK.split(text)):
        if i % 2 == 0:
            clean.append(part)
            line += part.count("\n")
            continue
        kind, _, *what = f.marks[int(part)]
        at = f"{f.rel}:{line}"
        if part in seen:
            continue
        seen.add(part)
        if kind == "hand":
            out.by_hand.append({"at": at, "what": what[0], "do": what[1]})
        elif kind == "watch":
            out.notes.setdefault(what[0], []).append(at)
        elif kind == "done":
            out.converted[what[0]] += 1
        elif kind == "kept":
            out.kept[what[0]] += 1
    out.needs |= {m[2] for m in f.marks if m[0] == "need"}
    return "".join(clean)


def scan_others(resource: Resource, shared: Shared, out: Ported) -> None:
    """Scripts in JavaScript and SQL files: found, not rewritten."""
    fw = data()["frameworks"][shared.source]
    alike = {shared.source, shared.target} == {"qb", "qbx"}
    for rel in sorted(scripts(resource, "client") | scripts(resource, "server")):
        if rel.endswith((".js", ".ts")) and (resource.path / rel).is_file():
            for i, line in enumerate(_text((resource.path / rel).read_bytes())[0].splitlines(), 1):
                if len(line) < 500 and re.search(rf"\b{fw['core'] or 'QBCore'}\b|{fw['resource']}", line):
                    out.by_hand.append(
                        {"at": f"{rel}:{i}", "what": line.strip()[:110], "do": "JavaScript is not rewritten: " + advice(line, shared.target)}
                    )
    for path in [] if alike else sorted(resource.path.rglob("*.sql")):
        for i, line in enumerate(_text(path.read_bytes())[0].splitlines(), 1):
            hit = re.search(rf"\b(?:into|update|table|from|references)\b[^\w]*\b({'|'.join(fw['tables'])})\b", line, re.I) if fw["tables"] else None
            if hit:
                out.by_hand.append(
                    {
                        "at": f"{path.relative_to(resource.path).as_posix()}:{i}",
                        "what": line.strip()[:110],
                        "do": "write it for the tables of the target, listed under `tables`",
                    }
                )


def manifest(resource: Resource, source: str, target: str, out: Ported) -> None:
    path = resource.path / "fxmanifest.lua"
    if not path.is_file():
        out.by_hand.append(
            {
                "at": "__resource.lua:1",
                "what": "the old manifest",
                "do": "write an fxmanifest.lua with fx_version 'cerulean' and dependencies; __resource.lua is no longer enough for what "
                "the port uses",
            }
        )
        return
    raw, encoding = _text(path.read_bytes())
    nl = "\r\n" if "\r\n" in raw else "\n"
    fw, to = data()["frameworks"][source], data()["frameworks"][target]
    needs = set(out.needs)
    if target == "ox":
        needs |= {"ox_lib"}
    edits, deps, first_script, dep_nodes, imports = [], [], None, [], set()
    for s in lp.parse(raw).body:
        if s.k != "CallStat" or s.call.k != "Call" or s.call.fn.k != "Name" or not s.call.args:
            continue
        key, arg = s.call.fn.name, s.call.args[0]
        items = [arg] if arg.k == "Str" else [v for k, v in arg.items if k is None and v.k == "Str"] if arg.k == "Table" else []
        if key in ("dependency", "dependencies"):
            deps += [x.value for x in items]
            dep_nodes.append(s)
        elif re.fullmatch(r"(shared|client|server)_scripts?", key):
            first_script = first_script or s
            gone = [x for x in items if x.value in fw["scripts"]]
            for x in items:
                if x.value == "@ox_lib/init.lua":
                    imports.add("ox_lib")
                if target == "qbx" and x.value.startswith("@qb-core/"):
                    edits.append((x.a, x.b, f"'@qbx_core/{x.value[9:]}'"))
                elif x.value.startswith(f"@{fw['resource']}/") and x not in gone:
                    out.by_hand.append(
                        {
                            "at": f"fxmanifest.lua:{x.line}",
                            "what": x.value,
                            "do": "copy that file into the resource, or move its texts to locales/*.json and lib.locale() of ox_lib",
                        }
                    )
            if len(gone) == len(items) and gone:
                edits.append((s.a, line_end(raw, s.b), ""))
            else:
                edits += [
                    (raw.rfind("\n", 0, x.a) + 1 if not raw[raw.rfind("\n", 0, x.a) + 1 : x.a].strip() else x.a, line_end(raw, x.b, ","), "")
                    for x in gone
                ]
    mapped = []
    for d in deps:
        other = data()["resources"].get(d, {}).get(target, d) if target in data()["resources"].get(d, {}) else d
        new = to["resource"] if d == fw["resource"] or source == "qbx" and d == "qb-core" else other
        if new and (new == to["resource"] or not re.search(fw["own"], new) or new == other == d and {source, target} == {"qb", "qbx"}):
            mapped.append(new)
    wanted = list(dict.fromkeys([to["resource"], *mapped, *sorted(needs)]))
    if wanted != deps:
        text = "dependencies {" + nl + "".join(f"    '{d}'," + nl for d in wanted) + "}"
        if dep_nodes:
            edits.append((dep_nodes[0].a, dep_nodes[0].b, text))
            edits += [(s.a, line_end(raw, s.b), "") for s in dep_nodes[1:]]
        else:
            edits.append((len(raw), len(raw), ("" if raw.endswith("\n") else nl) + nl + text + nl))
    if "ox_lib" in needs and "ox_lib" not in imports and first_script:
        edits.append((first_script.a, first_script.a, f"shared_script '@ox_lib/init.lua'{nl}{nl}"))
    new = raw
    for a, b, text in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
        new = new[:a] + text + new[b:]
    if new != raw:
        out.files["fxmanifest.lua"] = new.encode(encoding)


def line_end(text: str, pos: int, skip: str = "") -> int:
    """Behind the line break when only blanks (and one of `skip`) follow pos, else behind the skipped character."""
    m = re.compile(rf"[{re.escape(skip)}]?" if skip else "").match(text, pos)
    end = m.end()
    rest = re.compile(r"[ \t]*(\r?\n|$)").match(text, end)
    return rest.end() if rest else end
