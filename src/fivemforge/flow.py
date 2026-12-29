"""What a resource's scripts are made of, beyond syntax: sides, functions across files, yields, events, exports, ways in.

    code = Code.of(report)                  # one per `check` run; Code(resources, others) on its own
    side = code.side(resource, "server")    # the scripts that share one Lua state, their globals and functions
    side.resolve(node.fn, script)           # the functions a callee can be, across files and required modules
    side.yields(fn, script)                 # 2 it yields, 1 it may (it calls code out of view), 0 it does not
    code.names(resource, "server", "net")   # event names registered, handled, triggered or sent, with their places
    code.entries(resource)                  # every way in: events, callbacks, commands, NUI, HTTP, state bags
    side.reach(node.fn, script)             # like resolve, but also through the exports and the core object of another resource
    side.place(node, script)                # (side, key): where the table or function behind an expression is kept
    side.live(node, script)                 # False for the client half of a shared file on the server, and for a file that leaves at once

taint.py follows a client's values through these functions, reach.py finds the ways a project registers through functions of its own.
"""
from __future__ import annotations

import json
import re
from bisect import bisect
from dataclasses import dataclass, field
from functools import cache, cached_property

from . import luaparse as lp
from . import natives
from .resources import Resource
from .util import read_text

LUA_GLOBALS = set("""_G _ENV _VERSION assert collectgarbage coroutine debug error getmetatable io ipairs load math next os pairs pcall print rawequal
rawget rawlen rawset require select setmetatable string table tonumber tostring type utf8 warn xpcall json msgpack promise defer each scrub joaat
vec vec1 vec2 vec3 vec4 vector vector1 vector2 vector3 vector4 ivec ivec1 ivec2 ivec3 ivec4 bvec bvec1 bvec2 bvec3 bvec4 qua quat mat mat2 mat2x2
mat2x3 mat2x4 mat3 mat3x2 mat3x3 mat3x4 mat4 mat4x2 mat4x3 mat4x4 dot cross norm inv slerp Citizen CreateThread Wait SetTimeout ClearTimeout
AddEventHandler RemoveEventHandler RegisterNetEvent TriggerEvent RegisterResourceAsEventHandler Entity Player GlobalState exports source
PerformHttpRequest AddStateBagChangeHandler""".split())
SIDE_GLOBALS = {
    "client": {"LocalPlayer", "RegisterNUICallback", "RegisterNuiCallback", "SendNUIMessage", "SendNuiMessage", "TriggerServerEvent",
               "TriggerLatentServerEvent"},
    "server": {"GetPlayerEP", "GetPlayerIdentifiers", "GetPlayerTokens", "GetPlayers", "PerformHttpRequestAwait", "RconLog", "RconPrint",
               "RegisterServerEvent", "TriggerClientEvent", "TriggerLatentClientEvent"},
}
GONE = {  # globals of older Lua or FiveM versions -> what to write
    "unpack": "table.unpack", "loadstring": "load", "setfenv": "load(code, name, 't', env)", "getfenv": "_ENV", "loadfile": "load(LoadResourceFile(...))",
    "dofile": "a script entry in fxmanifest.lua", "package": "ox_lib's require", "bit32": "the operators & | ~ << >>", "module": "a table returned by the file",
}

YIELDS = {"Wait", "Citizen.Wait", "Citizen.Await", "coroutine.yield", "PerformHttpRequestAwait", "lib.waitFor", "lib.progressBar", "lib.progressCircle",
          "lib.inputDialog", "lib.alertDialog", "lib.skillCheck", "lib.playAnim", "ESX.AwaitServerCallback", "ESX.Await", "exports.oxmysql:executeSync"}
_YIELD_RE = re.compile(r"(^|\.)await$|^MySQL\.Sync\.|^lib\.request[A-Z]|^exports\.oxmysql:\w+(_async|Sync)$|^lib\.streamingRequest$")
SYNC_CALLERS = {"pcall", "xpcall"}

# ---- scripts ---------------------------------------------------------------------------------------------------------------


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


# ---- one side of one resource ------------------------------------------------------------------------------------------------

class Side:
    def __init__(self, code: "Code", res: Resource, name: str):
        self.code, self.res, self.name = code, res, name
        mine = [code.script(f) for f in code.lua(res)]
        self.scripts = [s for s in mine if name in s.sides or not s.sides]
        rows = code.rows(res, name)
        started = {r["rel"] for r in rows if r["owner"] == res.name}
        self.listed = [s for s in mine if s.rel in started]  # run at start; the others are modules someone may require
        self.imports, self.unknown_imports = [], []
        for row in rows:
            if row["owner"] == res.name or not row["rel"].endswith(".lua"):
                continue
            other = code.others.get(row["owner"])
            if row.get("missing") or not other:
                self.unknown_imports.append(f"@{row['owner']}/{row['rel']}")
            else:
                self.imports.append(code.script(code.file(other, row["rel"], {name})))
        self._yields: dict[int, int] = {}
        self._waits: dict[tuple, bool] = {}
        self._resolved: dict[int, list] = {}
        self._reached: dict[int, list] = {}
        self._places: dict[int, tuple | None] = {}
        self._pruned: dict[int, tuple] = {}
        self._held: set[int] = set()
        self._meta: dict[tuple, tuple] = {}  # table -> place of its metatable

    @cached_property
    def globals(self) -> set[str]:
        out = LUA_GLOBALS | SIDE_GLOBALS[self.name] | natives.unlisted()
        for s in [*self.scripts, *self.imports, *self.ox_modules]:
            out |= set(s.globals)
        return out

    @cached_property
    def ox_modules(self) -> list[Script]:
        """Files behind `ox_lib 'locale'` in the manifest or `lib.locale()` in code: ox_lib loads them and they may define globals."""
        ox, out = self.code.others.get("ox_lib"), []
        if ox and any(s.res is ox for s in self.imports):
            used = {n.key.value for s in self.scripts for n in s.nodes if n.k == "Index" and n.key.k == "Str" and n.obj.k == "Name" and n.obj.name == "lib"}
            for name in {*self.res.manifest.values("ox_lib"), *self.res.manifest.values("ox_libs"), *used}:
                for part in ("shared", self.name):
                    rel = f"imports/{name}/{part}.lua"
                    if (ox.path / rel).is_file():
                        out.append(self.code.script(self.code.file(ox, rel, {self.name})))
        return out

    @cached_property
    def dynamic(self) -> bool:
        """Globals may exist that no assignment in view creates."""
        return bool(self.unknown_imports) or any(s.dynamic or s.f.escrowed or s.f.error for s in self.scripts)

    @cached_property
    def state(self) -> set[tuple]:
        """Tables written while the resource runs, not while its files load: `sessions[src] = ...`."""
        out = set()
        for s in self.scripts:
            for n in s.nodes:
                if n.k == "Assign" and n.owner.k == "Func":
                    out |= {key_of(t.obj) for t in n.targets if t.k == "Index" and t.key.k not in ("Str", "Num")}
                elif n.k == "Call" and n.args and n.owner.k == "Func" and lp.callee(n) in ("table.insert", "table.remove", "rawset"):
                    out.add(key_of(n.args[0]))
        out.discard(None)
        return out

    # -- what runs on this side
    def truth(self, n: lp.Node, script: Script, depth: int = 0) -> bool | None:
        """Whether a condition holds on this side; None when only the running server knows."""
        k = n.k
        if k == "Paren":
            return self.truth(n.e, script, depth)
        if k in ("True", "False", "Nil"):
            return k == "True"
        if k == "Un" and n.op == "not":
            got = self.truth(n.e, script, depth)
            return None if got is None else not got
        if k == "Bin" and n.op in ("and", "or"):
            a, b = self.truth(n.l, script, depth), self.truth(n.r, script, depth)
            stop = n.op == "or"
            return stop if a is stop or b is stop else None if a is None or b is None else b
        if k == "Bin" and n.op in ("==", "~=") and n.r.k == "Str":
            have = self._setting(n.l, script)
            return None if have is None else (have == n.r.value) == (n.op == "==")
        if depth > 4:
            return None
        if k == "Name" and n.decl is not None:
            d = n.decl
            return self.truth(d.value, script, depth + 1) if d.kind == "local" and not d.writes and d.value is not None else None
        if k == "Call":
            if lp.callee(n) == "IsDuplicityVersion":
                return self.name == "server"
            key = None if n.args else key_of(n.fn)
            hits = [(f, s) for s in ([script] if key and key[0] == "d" else self.all_scripts) for f in s.functions.get(key, ())] if key else []
            if len(hits) == 1 and len(hits[0][0].body) == 1 and hits[0][0].body[0].k == "Return" and len(hits[0][0].body[0].values) == 1:
                return self.truth(hits[0][0].body[0].values[0], hits[0][1], depth + 1)
        return None

    def _setting(self, n: lp.Node, script: Script) -> str | None:
        if n.k == "Name" and n.decl is not None and n.decl.kind == "local" and not n.decl.writes and n.decl.value is not None:
            n = n.decl.value
        if n.k == "Index" and lp.dotted(n) == "lib.context":
            return self.name
        if n.k == "Call" and lp.callee(n) == "GetResourceState" and n.args:
            return self.code.started(self.text(n.args[0], script) or "")
        return None

    def _prune(self, script: Script) -> tuple[set[int], dict[int, str]]:
        """(ids of blocks that never run on this side, id of a statement at the top of the file -> the condition it needs)"""
        known = self._pruned.get(id(script))
        if known is not None:
            return known
        dead, when = set(), {}
        self._pruned[id(script)] = (dead, when)

        def said(cond, holds):
            text = " ".join(script.f.text[cond.a:cond.b].split())
            if not holds:
                text = text[4:] if text.startswith("not ") and cond.k == "Un" else f"not ({text})" if cond.k == "Bin" else f"not {text}"
            return text if len(text) < 90 else ""

        def block(body, top, need):
            for i, s in enumerate(body):
                if need:
                    when[id(s)] = need
                if s.k == "Do":
                    block(s.body, top, need)
                if s.k != "If":
                    continue
                taken, open_, left = False, True, []   # taken: an earlier branch always runs; left: conditions of branches that leave
                for cond, inner in s.clauses:
                    got = False if taken else self.truth(cond, script)
                    if got is False:
                        dead.update(map(id, inner))
                    else:
                        block(inner, top, need or (said(cond, True) if got is None and top else ""))
                        if _leaves(inner):
                            left.append((cond, got))
                        taken = got is True
                        open_ = open_ and not taken
                if s.orelse:
                    if taken:
                        dead.update(map(id, s.orelse))
                    else:
                        block(s.orelse, top, need)
                        if _leaves(s.orelse):
                            left.append((None, True if all(id(b[0]) in dead for _, b in s.clauses if b) else None))
                if any(got is True for _, got in left):
                    dead.update(map(id, body[i + 1:]))
                    return
                if top and not need and left and left[0][0] is not None:
                    need = said(left[0][0], False)

        if script.f.tree:
            block(script.f.tree.body, True, "")
            for n in script.nodes:
                if n.k == "Func" and any(x.k == "If" for x in n.body):
                    block(n.body, False, "")
        return dead, when

    def live(self, n: lp.Node, script: Script) -> bool:
        dead = self._prune(script)[0]
        while dead and n is not None:
            if id(n) in dead:
                return False
            n = n.up
        return True

    def needs(self, n: lp.Node, script: Script) -> str:
        """The condition in the way at the top of the file: `Bridge.IsOther()` when the first line leaves without it."""
        when = self._prune(script)[1]
        while when and n is not None:
            if id(n) in when and n.owner.k == "Chunk":
                return when[id(n)]
            n = n.up
        return ""

    # -- where things are kept
    @cached_property
    def all_scripts(self) -> list[Script]:
        """The resource's own files and those it imports from another checked one."""
        mine = set(map(id, self.code.checked))
        return [*self.scripts, *(s for s in self.imports if id(s.res) in mine and s.res is not self.res)]

    @cached_property
    def _kept(self) -> tuple[dict, dict]:
        """(functions, other values) by the key they are kept under, aliases of tables followed: `local F = Kit.Functions`, `F.Buy = ...`"""
        self.__dict__["_kept"] = kept = ({}, {})
        self._keep(self.all_scripts)
        return kept

    def _keep(self, scripts: list[Script]) -> None:
        self._held.update(map(id, scripts))
        for s in scripts:
            for src, out in ((s.functions, self._kept[0]), (s.values, self._kept[1])):
                for key, nodes in src.items():
                    out.setdefault(key, []).extend((n, s) for n in nodes if self.live(n, s))
        for s in scripts:
            for src, out in ((s.functions, self._kept[0]), (s.values, self._kept[1])):
                for key, nodes in src.items():
                    root = self._root(key[:2], s, 0) if len(key) > 2 and key[0] == "d" else None
                    if root and root[0] is self and root[1] != key[:2]:
                        out.setdefault((*root[1], *key[2:]), []).extend((n, s) for n in nodes if self.live(n, s))

    def _spread(self, key: tuple, n: lp.Node, script: Script) -> None:
        """A table without a name of its own, `return { Buy = buy }`, kept under the node."""
        self._kept[1].setdefault(key, []).append((n, script))
        for k, x in n.items:
            if k is not None and k.k in ("Str", "Num"):
                if x.k == "Table":
                    self._spread((*key, k.value), x, script)
                elif x.k in ("Func", "Name", "Index", "Call", "Method", "Bin", "Paren"):
                    self._kept[x.k != "Func"].setdefault((*key, k.value), []).append((x, script))

    def place(self, n: lp.Node, script: Script, depth: int = 0) -> tuple["Side", tuple] | None:
        """(side, key) of the table or function an expression stands for, through locals, fields, exports, imported files and
        the core object of another resource. None when it is not in view."""
        if depth:
            return self._place(n, script, depth)
        if id(n) not in self._places:
            self._places[id(n)] = None
            self._places[id(n)] = self._place(n, script, 0)
        return self._places[id(n)]

    def _place(self, n: lp.Node, script: Script, depth: int):
        while n.k == "Paren":
            n = n.e
        if depth > 9:
            return None
        if n.k == "Bin" and n.op == "or":
            return self._place(n.l, script, depth + 1) or self._place(n.r, script, depth + 1)
        if n.k == "Index":
            base = self._place(n.obj, script, depth + 1)
            if base is None or n.key.k not in ("Str", "Num"):
                return base and (base[0], (*base[1], "*"))
            return base[0]._field(base[1], n.key.value, depth + 1)
        if n.k == "Table":
            key = ("t", id(n))
            if key not in self._kept[1]:
                self._spread(key, n, script)
            return self, key
        if n.k in ("Call", "Method"):
            return self._returned(n, script, depth + 1)
        if n.k != "Name":
            return None
        d = n.decl
        if d is None:
            return (self, ("exports",)) if n.name == "exports" else self._root(("g", n.name), script, depth + 1)
        if d.kind == "self":
            fn = n.owner
            while fn is not None and fn.k == "Func" and not (fn.up.k == "Function" and fn.up.method):
                fn = fn.up.owner if fn.up is not None else None
            return self._place(fn.up.target.obj, script, depth + 1) if fn is not None and fn.k == "Func" else None
        if d.kind == "param":
            return self._handed(d, script, depth + 1)
        return self._root(("d", id(d)), script, depth + 1)

    def _root(self, key: tuple, script: Script, depth: int):
        """Where a local or global itself points: to a table of its own, or to what was assigned to it."""
        nodes = self._kept[1].get(key, ())
        if depth < 10 and not any(v.k == "Table" for v, _ in nodes):
            for v, s in nodes:
                got = self._place(v, s, depth + 1)
                if got and got != (self, key):
                    return got
        return self, key

    def _field(self, key: tuple, name, depth: int):
        new = (*key, name)
        if key[0] != "exports" and depth < 10:
            for v, s in self._kept[1].get(new, ()):
                got = self._place(v, s, depth + 1) if v.k != "Table" else None
                if got and got != (self, new) and got[1][:len(new)] != new:
                    return got
            if key in self._meta and new not in self._kept[0] and new not in self._kept[1] and name != "__index":  # a method of its class
                side, at = self._meta[key]
                side, at = side._field(at, "__index", depth + 1)
                return side._field(at, name, depth + 1)
        return self, new

    def _returned(self, call: lp.Node, script: Script, depth: int):
        """What a call gives back: the core object behind an export, a module, the table a function builds."""
        name = names_called(call)
        if name == "setmetatable" and call.args:
            made, methods = self._place(call.args[0], script, depth), self._place(call.args[1], script, depth) if len(call.args) > 1 else None
            if made and methods and made[0] is self:
                self._meta.setdefault(made[1], methods)
            return made
        mod = self.module(call) if call.k == "Call" else None
        if mod:
            if id(mod) not in self._held:
                self._kept
                self._keep([mod])
            return self._place(mod.returned, mod, depth) if mod.returned is not None else None
        if name in ("tostring", "tonumber", "type", "pairs", "ipairs", "GetPlayerPed", "vector3", "json.decode"):
            return None
        for fn, there, side in self.reach(function_of(call), script, depth):
            for r in there.returns.get(id(fn), ()):
                got = side._place(r.values[0], there, depth + 1)
                if got:
                    return got
        return None

    def _handed(self, d: lp.Decl, script: Script, depth: int):
        """A parameter: only `TriggerEvent('kit:getObject', function(obj) Kit = obj end)` says from here what it will be."""
        fn, at = script.params.get(id(d), (None, 0))
        call = fn.up if fn is not None else None
        if call is None or call.k != "Call" or lp.callee(call) != "TriggerEvent" or not call.args or call.args[0].k != "Str":
            return None
        for other in self.code.checked:
            side = self.code.side(other, self.name)
            for where in self.code.names(other, self.name, "handler").exact.get(call.args[0].value, ()):
                if not where or isinstance(where[1], int) or len(where[1].args) < 2:
                    continue
                for handler, there in side.resolve(where[1].args[1], where[0]):
                    for c in there.calls:
                        if c.owner is handler and c.k == "Call" and c.fn.k == "Name" and c.fn.decl in handler.params and at < len(c.args):
                            return side._place(c.args[at], there, depth + 1)
        return None

    def reach(self, n: lp.Node, script: Script, depth: int = 0) -> list[tuple[lp.Node, Script, "Side"]]:
        """[(function, its script, the side it runs on)] a callee can be, in this resource or in another checked one."""
        known = self._reached.get(id(n))
        if known is None:
            self._reached[id(n)] = []
            known = [(f, s, self) for f, s in self.resolve(n, script)]
            if not known and depth < 9 and n.k in ("Name", "Index"):
                at = self._place(n, script, depth + 1)
                known = at[0].at(at[1]) if at else []
            if not known and n.k == "Index":  # `Kit = exports.kit:get()  function Kit.On(...)` in a file that this resource imports
                key = key_of(n)
                known = [(f, s, self) for f, s in self._kept[0].get(key, ())] if key and key[0] == "g" else []
            self._reached[id(n)] = known
        return known

    def kept(self, key: tuple) -> list[tuple[lp.Node, Script]]:
        """[(expression, script)] assigned to a key, functions apart."""
        return self._kept[1].get(key, [])

    def at(self, key: tuple) -> list[tuple[lp.Node, Script, "Side"]]:
        """The functions kept under a key."""
        if key[0] == "exports":
            return self.code.exported(key[1], self.name, key[2]) if len(key) == 3 else []
        return [(f, s, self) for f, s in self._kept[0].get(key, ())]

    def below(self, key: tuple) -> dict:
        """field -> [(function, script, side)] of a table, functions that stand elsewhere and are only named in it included."""
        out: dict = {}
        functions, values = self._kept
        for k, rows in functions.items():
            if len(k) == len(key) + 1 and k[:-1] == key:
                out[k[-1]] = [(f, s, self) for f, s in rows]
        for k, rows in values.items():
            if len(k) == len(key) + 1 and k[:-1] == key and k[-1] not in out:
                hits = [h for v, s in rows if v.k in ("Name", "Index") for h in self.reach(v, s)]
                if hits:
                    out[k[-1]] = hits
        return out

    # -- functions
    def module(self, call: lp.Node) -> Script | None:
        """The script behind `require 'a.b'`, `lib.require('a.b')` or `lib.load('a.b')`."""
        if call.k != "Call" or lp.callee(call) not in ("require", "lib.require", "lib.load") or not call.args or call.args[0].k != "Str":
            return None
        path, res = call.args[0].value, self.res
        if path.startswith("@"):
            owner, _, path = path[1:].replace("/", ".").partition(".")
            res = self.code.others.get(owner)
        if not res:
            return None
        rel = path.removesuffix(".lua").replace(".", "/")
        for cand in (rel + ".lua", rel + "/init.lua"):
            if (res.path / cand).is_file():
                return self.code.script(self.code.file(res, cand, {self.name}))
        return None

    def resolve(self, n: lp.Node, script: Script, depth: int = 0) -> list[tuple[lp.Node, Script]]:
        """[(function, its script)] a callee expression can be; [] when it is not the resource's own code."""
        known = self._resolved.get(id(n)) if depth == 0 else None
        if known is None:
            known = self._resolve(n, script, depth)
            if depth == 0:
                self._resolved[id(n)] = known
        return known

    def _resolve(self, n: lp.Node, script: Script, depth: int) -> list[tuple[lp.Node, Script]]:
        while n.k == "Paren":
            n = n.e
        if n.k == "Func":
            return [(n, script)]
        key = key_of(n)
        if key is None or depth > 4:
            return []
        if key[0] == "d":
            hits = [(f, script) for f in script.functions.get(key, ())]
            if hits:
                return hits
            decl = _base(n).decl
            if decl.value is None or decl.writes or decl.kind != "local":
                return []
            value, rest = decl.value, key[2:]
            mod = self.module(value) if value.k == "Call" else None
            if mod:
                return self._from_module(mod, rest, depth)
            if value.k in ("Name", "Index"):  # local x = Shared.fn, local M = Shared
                base = key_of(value)
                return self._lookup((*base, *rest), script, value, depth) if base else []
            return []
        return self._lookup(key, script, n, depth)

    def _lookup(self, key: tuple, script: Script, n: lp.Node, depth: int) -> list:
        if key[0] == "d":
            hits = [(f, script) for f in script.functions.get(key, ())]
            if hits or len(key) == 2:
                return hits
            decl = _base(n).decl
            mod = self.module(decl.value) if decl.value is not None and decl.value.k == "Call" else None
            return self._from_module(mod, key[2:], depth) if mod else []
        return self._globals.get(key, [])

    @cached_property
    def _globals(self) -> dict[tuple, list]:
        out: dict[tuple, list] = {}
        for s in self.scripts:
            for key, fns in s.functions.items():
                if key[0] == "g":
                    out.setdefault(key, []).extend((f, s) for f in fns if self.live(f, s))
        return out

    def _from_module(self, mod: Script, rest: tuple, depth: int) -> list:
        ret = mod.returned
        if ret is None:
            return []
        if ret.k == "Table":
            for name in rest[:1]:
                for k, v in ret.items:
                    if k is not None and k.k == "Str" and k.value == name:
                        return self.resolve(v, mod, depth + 1) if len(rest) == 1 else []
            return []
        if ret.k == "Func":
            return [(ret, mod)] if not rest else []
        key = key_of(ret)
        if not key:
            return []
        hits = [(f, mod) for f in mod.functions.get((*key, *rest), ())]
        return hits or (self._globals.get((*key, *rest), []) if key[0] == "g" else [])

    # -- yielding: 2 = it yields, 1 = it may (code out of view), 0 = no
    def call_yields(self, call: lp.Node, script: Script) -> int:
        name = names_called(call)
        if name in YIELDS or _YIELD_RE.search(name):
            return 2
        if call.k == "Method" and name.startswith("?:"):
            return 0 if name[2:] in STRING_METHODS else 1
        if name in SYNC_CALLERS:
            return max([self.yields(f, s) for f, s in (self.resolve(call.args[0], script) if call.args else [])] or [1])
        if name.startswith("exports."):
            return 1
        hits = self.resolve(function_of(call), script)
        if hits:
            return max(self.yields(f, s) for f, s in hits)
        base = name.replace(":", ".").split(".")[0]
        if call.k == "Call" and call.fn.k == "Name" and not call.fn.decl:
            return 0 if name in LUA_GLOBALS or name in SIDE_GLOBALS[self.name] or natives_named(name) else 1
        if base in ("string", "table", "math", "json", "msgpack", "os", "io", "utf8", "debug", "coroutine", "Citizen", "vector3"):
            return 0
        return 1

    def yields(self, fn: lp.Node, script: Script) -> int:
        known = self._yields.get(id(fn))
        if known is not None:
            return known
        self._yields[id(fn)] = 0  # recursion
        best = 0
        for c in script.calls:
            if c.owner is fn:
                best = max(best, self.call_yields(c, script))
                if best == 2:
                    break
        self._yields[id(fn)] = best
        return best

    def waits(self, fn: lp.Node, script: Script, depth: int = 0) -> bool:
        """It waits on every call, not only when there is something to load."""
        key = (id(fn), depth)
        if key not in self._waits:
            self._waits[key] = any(names_called(c) in YIELDS or bool(_YIELD_RE.search(names_called(c)))
                                   or depth < 3 and any(self.waits(f, x, depth + 1) for f, x in self.resolve(function_of(c), script))
                                   for s in fn.body if s.k in ("Local", "Assign", "CallStat", "Return") for c in lp.walk(s)
                                   if c.k in ("Call", "Method") and c.owner is fn)
        return self._waits[key]

    # -- constant text
    def text(self, n: lp.Node, script: Script, depth: int = 0) -> str | None:
        """A string known without running, with \\0 where a part is not; None when it is no string at all."""
        if n.k == "Str":
            return n.value
        if n.k == "Num":
            return str(n.value)
        if n.k == "Paren":
            return self.text(n.e, script, depth)
        if depth > 5:
            return "\0"
        if n.k == "Bin" and n.op == "..":
            return (self.text(n.l, script, depth + 1) or "\0") + (self.text(n.r, script, depth + 1) or "\0")
        if n.k == "Bin" and n.op == "or":
            return self.text(n.l, script, depth + 1)
        if n.k == "Name" and n.decl and n.decl.kind == "local" and not n.decl.writes and n.decl.value is not None:
            return self.text(n.decl.value, script, depth + 1)
        if n.k == "Call" and lp.callee(n) == "GetCurrentResourceName":
            return self.res.name
        if n.k == "Index" and lp.dotted(n) == "cache.resource":
            return self.res.name
        if n.k == "Method" and n.name == "format":
            fmt = self.text(n.obj, script, depth + 1)
            if fmt is not None:
                parts = iter([self.text(a, script, depth + 1) or "\0" for a in n.args])
                return re.sub(r"%[-+ #0]*\d*(?:\.\d+)?[a-zA-Z]", lambda m: next(parts, "\0"), fmt)
        if n.k in ("Nil", "True", "False", "Table", "Func"):
            return None
        if n.k == "Index" and (at := self.place(n, script)):  # Config.Events.buy
            rows = at[0].kept(at[1])
            if len(rows) == 1 and rows[0][0].k in ("Str", "Num"):
                return str(rows[0][0].value)
        return "\0"


def _either_or(a: lp.Node, b: lp.Node) -> bool:
    """Two calls in different branches of one `if`: only one of them runs."""
    branches: dict[int, int] = {}
    for n in (a, b):
        while n.up is not None:
            if n.up.k == "If":
                part = next((i for i, (_, body) in enumerate(n.up.clauses) if any(x is n for x in body)), -1)
                if branches.setdefault(id(n.up), part) != part:
                    return True
            n = n.up
    return False


def _leaves(body: list) -> bool:
    return bool(body) and body[-1].k == "Return"


def _base(n: lp.Node) -> lp.Node:
    while n.k in ("Index", "Paren"):
        n = n.obj if n.k == "Index" else n.e
    return n


STRING_METHODS = {"format", "sub", "gsub", "match", "gmatch", "find", "lower", "upper", "len", "rep", "reverse", "byte", "trim", "strtrim", "strsplit"}


@cache
def _old_names() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for rows in natives.index()["by_lua"].values():
        for r in rows:
            for a in r.get("a") or ():
                out.setdefault(a, []).append(r)
    return out


@cache
def natives_named(name: str) -> list[dict]:
    """Native rows for a Lua name, old names included: a name can be current on one side and an alias on the other."""
    return natives.index()["by_lua"].get(name, []) + _old_names().get(name, [])


# ---- everything in one run -----------------------------------------------------------------------------------------------------

@dataclass
class Entry:
    """One way into a resource."""
    kind: str            # event, callback, nui, command, http, statebag
    name: str
    side: str
    rel: str
    line: int
    fn: lp.Node | None = None
    script: Script | None = None
    call: lp.Node | None = None
    first: int = 0       # index of the first parameter the other side controls
    open: bool = True    # anyone can trigger it
    note: str = ""
    params: list = field(default_factory=list)
    when: str = ""       # a condition the whole file needs: `Bridge.IsOther()`
    home: "Side | None" = None
    runs: "Side | None" = None   # the resource whose code fn is, when that is not home
    start: tuple | None = None   # what runs first when the project's own code stands before fn (reach.py):
                                 # (function, script, side, names it took along, index of the first client parameter, kind)
    bound: dict = field(default_factory=dict)   # what this case fixes: table of handlers -> its function, client value -> the name
    helper: str = ""     # the project's own function it was registered with
    through: "Entry | None" = None              # the net event that carries it
    picked: tuple = ()   # (file, line) of the call in it that picks this function by name
    carries: int = 0     # how many registered ways this event hands on


CALLBACKS = {"lib.callback.register": 1, "ESX.RegisterServerCallback": 2, "QBCore.Functions.CreateCallback": 2}
USABLE = {"ESX.RegisterUsableItem", "QBCore.Functions.CreateUseableItem", "exports.qbx_core:CreateUseableItem"}
CORES = {"es_extended", "qb-core", "qbx_core", "ox_core", "ND_Core", "vrp"}
ENTRY_CALLS = {"RegisterNetEvent", "RegisterServerEvent", "AddEventHandler", "AddDirectEventHandler", "RegisterCommand", "lib.addCommand",
               "ESX.RegisterCommand", "QBCore.Commands.Add", "RegisterNUICallback", "RegisterNuiCallback", "SetHttpHandler",
               "AddStateBagChangeHandler", *CALLBACKS, *USABLE}
_EVENT_CALLS = {"RegisterNetEvent", "RegisterServerEvent", "AddEventHandler", "AddDirectEventHandler", "TriggerEvent", "TriggerServerEvent",
                "TriggerLatentServerEvent",
                "TriggerClientEvent", "TriggerLatentClientEvent", "lib.triggerClientEvent", "lib.callback.register", "lib.callback",
                "lib.callback.await"}


def params_of(fn: lp.Node | None) -> list[str]:
    return [d.name for d in fn.params] + (["..."] if fn.vararg else []) if fn else []


class Names:
    """Names registered or used on one side: exact ones, patterns with an unknown part."""

    def __init__(self):
        self.exact: dict[str, list] = {}
        self.patterns: list[tuple[re.Pattern, str]] = []

    def add(self, text: str | None, where) -> None:
        if text is None:
            return
        if "\0" in text:
            self.patterns.append((re.compile(".*".join(map(re.escape, text.split("\0"))) + r"\Z", re.S), text))
        else:
            self.exact.setdefault(text, []).append(where)

    def __contains__(self, name: str) -> bool:
        return name in self.exact or any(p.match(name) for p, _ in self.patterns)


class Code:
    """Scripts, events and exports of the checked resources and of what they depend on, each worked out once."""

    def __init__(self, resources: list[Resource], others=()):
        from . import lint
        self.report = lint.Report(resources, list(others))
        self.others = self.report.others
        self._init()

    @classmethod
    def of(cls, report) -> "Code":
        code = report.__dict__.get("_code")
        if code is None:
            code = cls.__new__(cls)
            code.report, code.others = report, report.others
            code._init()
            report._code = code
        return code

    def _init(self):
        self._scripts, self._files, self._sides, self._entries, self._direct = {}, {}, {}, {}, {}
        self._ex, self._js, self._js_entries, self._rows = {}, {}, {}, {}
        self._names: dict[tuple, Names] = {}
        self._traces: dict[int, object] = {}
        self._exported: dict[tuple, list] = {}

    # -- several resources at once
    @cached_property
    def checked(self) -> list[Resource]:
        """The checked resources and what they depend on, without the libraries and frameworks the rules know by name."""
        from . import frameworks
        lib, known = frameworks.root().resolve(), {*CORES, *(p for s in frameworks.SETS.values() for p in s["parts"])}
        out = {id(r): r for r in [*self.report.resources, *self.others.values()] if r.manifest_path and r.name not in known
               and lib not in r.path.parents}
        return list(out.values())

    @cached_property
    def guards(self) -> set[str]:
        """Functions that decide about a right though their name does not say so: {"guards": ["pass"]} in the .fivemforge.json of a resource
        or of a folder above it."""
        out: set[str] = set()
        for p in {d / ".fivemforge.json" for r in self.checked for d in (r.path, *list(r.path.parents)[:4])}:
            try:
                own = json.loads(read_text(p)) if p.is_file() else {}
                out |= {x for x in own.get("guards") or () if isinstance(x, str)}
            except (OSError, ValueError, AttributeError, TypeError):
                continue
        return out

    @cached_property
    def _named(self) -> dict[str, Resource]:
        """Name, or name it provides -> checked resource."""
        out = {r.name: r for r in self.checked}
        for r in self.checked:
            for p in r.manifest.values("provide"):
                out.setdefault(p, r)
        return out

    def started(self, name: str) -> str | None:
        """What GetResourceState says about a resource, as far as the checked folder tells."""
        mine = {r.name for r in self.report.resources} | {p for r in self.report.resources if r.manifest_path for p in r.manifest.values("provide")}
        if name in mine:
            return "started"
        return "missing" if name in CORES and mine & CORES else None

    def exported(self, owner: str, side: str, name: str) -> list[tuple[lp.Node, Script, Side]]:
        """The function behind exports[owner]:name(), when a checked resource has it."""
        res = self._named.get(owner)
        if res is None:
            return []
        key = (res.path, side)
        if key not in self._exported:
            rows: dict[str, list] = {}
            self._exported[key] = rows
            sd = self.side(res, side)
            for s in sd.scripts:
                for c in s.calls:
                    if c.k == "Call" and c.fn.k == "Name" and c.fn.name == "exports" and len(c.args) > 1 and (t := sd.text(c.args[0], s)):
                        rows.setdefault(t, []).extend(sd.reach(c.args[1], s))
            for v in res.manifest.values("server_export" if side == "server" else "export"):
                rows.setdefault(v, []).extend((f, s, sd) for f, s in sd._globals.get(("g", v), ()))
        return self._exported[key].get(name, [])

    def trace(self, entry: Entry):
        """The trace of an entry (taint.py), made once."""
        if id(entry) not in self._traces:
            from .taint import Trace
            self._traces[id(entry)] = Trace(entry.runs or entry.home, entry).run()
        return self._traces[id(entry)]

    @cached_property
    def registry(self):
        from .reach import Registry
        return Registry(self)

    def lua(self, res: Resource) -> list:
        return self.report.lua(res) if res.manifest_path else []

    def rows(self, res: Resource, side: str) -> list[dict]:
        """res.script_files(side), listed once."""
        key = (res.path, side)
        if key not in self._rows:
            self._rows[key] = res.script_files(side, self.others)
        return self._rows[key]

    @cached_property
    def metadata_read(self) -> set[str]:
        """Manifest keys some script asks for with GetResourceMetadata."""
        return {n for r in {id(r): r for r in self.others.values()}.values() for f in self.lua(r) if "GetResourceMetadata" in f.text
                for n in re.findall(r"GetResourceMetadata\(.{0,80}?,\s*[\"'](\w+)[\"']", f.text)}

    def file(self, res: Resource, rel: str, sides: set[str]):
        from .lint import LuaFile
        known = next((f for f in self.lua(res) if f.rel == rel), None)
        if known:
            return known
        key = (res.path, rel)
        if key not in self._files:
            self._files[key] = LuaFile(res, rel, sides)
        return self._files[key]

    def script(self, f) -> Script:
        s = self._scripts.get(id(f))
        if s is None:
            s = self._scripts[id(f)] = Script(f)
        return s

    def side(self, res: Resource, name: str) -> Side:
        key = (res.path, name)
        if key not in self._sides:
            self._sides[key] = Side(self, res, name)
        return self._sides[key]

    # -- JavaScript, TypeScript and C#: names only
    def foreign(self, res: Resource) -> list[tuple[str, set[str], str]]:
        """[(file, sides, text without comments)] of the resource's own non-Lua sources."""
        if res.path not in self._js:
            from .jslite import strip_comments
            rows = []
            sides: dict[str, set] = {}
            for side in ("client", "server"):
                for f in self.rows(res, side):
                    if f["owner"] == res.name and not f.get("missing") and f["rel"].endswith((".js", ".mjs", ".cjs", ".ts")):
                        sides.setdefault(f["rel"], set()).add(side)
            for rel in res.files:
                if rel.endswith(".cs") and "/obj/" not in rel:
                    sides[rel] = {"client"} if "client" in rel.lower() else {"server"} if "server" in rel.lower() else {"client", "server"}
            for rel, s in sides.items():
                p = res.path / rel
                if p.stat().st_size < 6_000_000:
                    from .util import read_text
                    rows.append((rel, s, strip_comments(read_text(p))))
            self._js[res.path] = rows
        return self._js[res.path]

    def opaque(self, res: Resource, side: str) -> bool:
        """Part of the resource cannot be read: compiled C#, escrowed or broken Lua."""
        if any(s.f.escrowed or s.f.error for s in self.side(res, side).scripts):
            return True
        return any(f["rel"].endswith(".dll") for f in self.rows(res, side)) and not any(r.endswith(".cs") for r in res.files)

    # -- events
    def names(self, res: Resource, side: str, what: str) -> Names:
        """what: net (RegisterNetEvent), handler, trigger (same side), send (to the other side), callback, ask (callback used)."""
        key = (res.path, side)
        if key not in self._names:
            self._names[key] = self._collect(res, side)
        return self._names[key][what]

    def _collect(self, res: Resource, side: str) -> dict[str, Names]:
        out = {k: Names() for k in ("net", "handler", "trigger", "send", "callback", "ask")}
        sd = self.side(res, side)
        send = {"TriggerServerEvent", "TriggerLatentServerEvent"} if side == "client" else {"TriggerClientEvent", "TriggerLatentClientEvent", "lib.triggerClientEvent"}
        for s in sd.scripts:
            for c in s.calls:
                name = lp.callee(c)
                if not name or not c.args or name not in _EVENT_CALLS or not sd.live(c, s):
                    continue
                where = (s, c)
                if name in ("RegisterNetEvent", "RegisterServerEvent"):
                    t = sd.text(c.args[0], s)
                    out["net"].add(t, where)
                    if len(c.args) > 1:
                        out["handler"].add(t, where)
                elif name in ("AddEventHandler", "AddDirectEventHandler"):
                    out["handler"].add(sd.text(c.args[0], s), where)
                elif name == "TriggerEvent":
                    out["trigger"].add(sd.text(c.args[0], s), where)
                elif name in send:
                    out["send"].add(sd.text(c.args[0], s), where)
                elif name == "lib.callback.register":
                    out["callback"].add(sd.text(c.args[0], s), where)
                elif name in ("lib.callback", "lib.callback.await"):
                    out["ask"].add(sd.text(c.args[0], s), where)
        for rel, sides, text in self.foreign(res):
            if side not in sides:
                continue
            breaks = [m.start() for m in re.finditer("\n", text)]
            for m in _FOREIGN.finditer(text):
                for what in _FOREIGN_USE[m[1]]:
                    out[what].add(m[3], (rel, bisect(breaks, m.start()) + 1))
            for m in _UNNAMED.finditer(text) if not rel.endswith(".cs") else ():
                name = f"{m[2]}\0" if m[2] else "\0"
                out["handler"].add(name, None)
                if m[1] != "on":
                    out["net"].add(name, None)
        return out

    # -- exports
    def exports(self, res: Resource, side: str) -> Names:
        key = (res.path, side)
        if key not in self._ex:
            out = Names()
            sd = self.side(res, side)
            for s in [*sd.scripts, *(x for x in sd.imports)]:
                for c in s.calls:
                    if c.k == "Call" and c.fn.k == "Name" and c.fn.name == "exports" and c.args:
                        out.add(sd.text(c.args[0], s) if len(c.args) > 1 else "\0", (s, c))
                    elif c.args and c.k == "Call" and lp.callee(c) == "AddEventHandler":
                        t = sd.text(c.args[0], s) or ""
                        if t.startswith("__cfx_export_"):
                            m = re.match(r"__cfx_export_(?:[^\0]*?_|\0_?)([^_].*)\Z", t, re.S)
                            out.add(m[1] if m and "\0" not in t else "\0", (s, c))
            for m in ("export", "server_export") if side == "server" else ("export",):
                if (m == "server_export") == (side == "server"):
                    for v in res.manifest.values(m):
                        out.add(v, None)
            for rel, sides, text in self.foreign(res):
                if side in sides:
                    for m in re.finditer(r"""\bexports\(\s*(["'`])([^"'`$]+)\1|\bExports\.Add\(\s*(")([^"]+)"|\[Export\(\s*(")([^"]+)""", text):
                        out.add(m[2] or m[4] or m[6], (rel, 0))
                    if re.search(r"\bexports\(\s*[A-Za-z_$`]|\bglobal\.exports\b|\bglobalThis\.exports\b|\w\.exports\(", text) or len(text) > 200_000:
                        out.add("\0", None)
            self._ex[key] = out
        return self._ex[key]

    # -- entries
    def entries(self, res: Resource) -> list[Entry]:
        if res.path not in self._entries:
            self._entries[res.path] = self.registry.entries(res)
        return self._entries[res.path]

    def direct(self, res: Resource) -> list[Entry]:
        """The ways in that are registered with a function of the platform or of a known framework."""
        if res.path not in self._direct:
            out = []
            for side in ("server", "client"):
                sd = self.side(res, side)
                net = self.names(res, side, "net")
                for s in sd.scripts:
                    for c in s.calls:
                        e = self._entry(sd, s, c, net) if names_called(c) in ENTRY_CALLS and sd.live(c, s) else None
                        if e:
                            e.params, e.home = params_of(e.fn), sd
                            e.when = sd.needs(c, s)
                            out.append(e)
            self._direct[res.path] = out
        return self._direct[res.path]

    def js_handlers(self, res: Resource) -> list:
        """What entries() is for Lua, for the server scripts in JavaScript and TypeScript."""
        if res.path not in self._js_entries:
            from .jsflow import handlers
            net = self.names(res, "server", "net").exact
            files = {rel: text for rel, sides, text in self.foreign(res) if "server" in sides and not rel.endswith(".cs")
                     and max(map(len, text.split("\n"))) < 2000}
            self._js_entries[res.path] = [
                h for rel, text in files.items() for h in handlers(rel, text, net, [x for r, x in files.items() if r != rel])
            ]
        return self._js_entries[res.path]

    def _entry(self, sd: Side, s: Script, c: lp.Node, net: Names) -> Entry | None:
        a = c.args

        def field(i: int, key: str) -> tuple[str | None, bool]:
            v = next((v for k, v in a[i].items if k is not None and k.k == "Str" and k.value == key), None) if a[i].k == "Table" else None
            return (None, True) if v is None else (sd.text(v, s), v.k in ("False", "Nil"))

        def title(i: int) -> str | None:
            return sd.text(a[i].items[0][1] if a[i].k == "Table" and a[i].items else a[i], s)
        row = way_in(names_called(c), len(a), sd.name, title, lambda i: sd.text(a[i], s), lambda i: a[i].k in ("False", "Nil"), field)
        if not row:
            return None
        kind, name, at, first, open, note = row
        if kind == "event" and names_called(c).startswith("Add") and not (
                name and any(not p or isinstance(p[1], int) or not _either_or(p[1], c) for p in net.exact.get(name, ()))):
            return None
        hit = sd.reach(a[at], s)
        return Entry(kind, (name or "?").replace("\0", "*"), sd.name, s.rel, c.line, hit[0][0] if hit else None, hit[0][1] if hit else s, c, first,
                     open, note)


def way_in(name: str, n: int, side: str, title, said, off, field) -> tuple | None:
    """(kind, name, argument with the function, first parameter the client fills, open to everyone, note) of a call with n arguments
    that registers a way in with a function of the platform or of a known framework.

    title(i) and said(i) give the text of argument i (title takes the first of a list), off(i) says that it is surely nil or false,
    field(i, key) gives (text, off) of a field."""
    if name in ("RegisterNetEvent", "RegisterServerEvent", "AddEventHandler", "AddDirectEventHandler") and n > 1:
        return "event", said(0), 1, 0, True, ""
    if name in CALLBACKS and n > 1 and side == "server":
        return "callback", said(0), 1, CALLBACKS[name], True, name
    if name in USABLE and n > 1 and side == "server":  # the framework looks whether the player has the item, and says which one it is
        return "item", said(0), 1, 9, True, ""
    if name == "RegisterCommand" and n > 1:
        closed = n > 2 and not off(2)
        return "command", said(0), 1, 1, not closed, f"ace command.{said(0) or '?'}".replace("\0", "*") if closed else "everyone"
    if name == "lib.addCommand" and n > 2:
        group, free = field(1, "restricted")
        return "command", title(0), 2, 1, free, "everyone" if free else f"restricted {group or 'to a group list'}".replace("\0", "by a variable")
    if name == "ESX.RegisterCommand" and n > 2:
        group = said(1)
        return "command", title(0), 2, 1, group == "user", f"group {group or 'list'}".replace("\0", "?")
    if name == "QBCore.Commands.Add" and n > 4:
        perm = said(5) if n > 5 else "user"
        return "command", said(0), 4, 1, perm in ("user", None), f"permission {perm or 'user'}".replace("\0", "?")
    if name in ("RegisterNUICallback", "RegisterNuiCallback") and n > 1 and side == "client":
        return "nui", said(0), 1, 0, True, ""
    if name == "SetHttpHandler" and side == "server" and n:
        return "http", "/", 0, 0, True, ""
    if name == "AddStateBagChangeHandler" and n > 2:
        return "statebag", said(0), 2, 2, True, ""
    return None


# Event functions of the JavaScript and C# runtimes and of @communityox/ox_lib -> the lists their first argument belongs to.
_FOREIGN_USE = {
    "onNet": ("net", "handler"), "addNetEventListener": ("net", "handler"), "EventHandler": ("net", "handler"), "RegisterNetEvent": ("net",),
    "on": ("handler",), "addEventListener": ("handler",), "AddEventHandler": ("handler",), "EventHandlers": ("handler",),
    "emit": ("trigger",), "TriggerEvent": ("trigger",),
    "emitNet": ("send",), "TriggerServerEvent": ("send",), "TriggerLatentServerEvent": ("send",), "TriggerClientEvent": ("send",),
    "onClientCallback": ("callback",), "onServerCallback": ("callback",), "triggerServerCallback": ("ask",), "triggerClientCallback": ("ask",),
}
_UNNAMED = re.compile(r"(?<![.\w$])(?:global(?:This)?\.)?(onNet|on|RegisterNetEvent)\(\s*(?:`([^`$]*)\$\{|[A-Za-z_$])")  # on(name, ...), on(`shop:${x}`, ...)
_FOREIGN = re.compile(rf"""\b({'|'.join(_FOREIGN_USE)})(?:<[^>\n]*>)?[(\[]\s*(["'`])([^"'`$\n]+)\2""")
