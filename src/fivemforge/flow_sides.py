"""One side of one resource: all scripts that run there together, and what a name means in them."""
from __future__ import annotations

import re
from functools import cache, cached_property
from typing import TYPE_CHECKING

from . import luaparse as lp
from . import natives
from .flow_scripts import Script, function_of, key_of, names_called
from .resources import Resource

if TYPE_CHECKING:
    from .flow import Code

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

YIELDS = {"Wait", "Citizen.Wait", "Citizen.Await", "coroutine.yield", "PerformHttpRequestAwait", "lib.waitFor", "lib.progressBar", "lib.progressCircle",
          "lib.inputDialog", "lib.alertDialog", "lib.skillCheck", "lib.playAnim", "ESX.AwaitServerCallback", "ESX.Await", "exports.oxmysql:executeSync"}
_YIELD_RE = re.compile(r"(^|\.)await$|^MySQL\.Sync\.|^lib\.request[A-Z]|^exports\.oxmysql:\w+(_async|Sync)$|^lib\.streamingRequest$")
SYNC_CALLERS = {"pcall", "xpcall"}


# ---- one side of one resource ----------------------------------------------------------------------------------------------------------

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
