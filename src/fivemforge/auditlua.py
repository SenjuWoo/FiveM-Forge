"""What `audit` looks for in Lua: where a value comes from and where it ends up.

    lua(text, hit, own, starts)      hit(rule, line, detail); own: the resource's name, starts: the sides it runs on, None when nobody knows
"""
from __future__ import annotations

import re

from . import luaparse as lp
from .jslite import line_of

LOADERS = {"load", "loadstring", "_G.load", "_G.loadstring", "_ENV.load", "_ENV.loadstring"}
HTTP = {"PerformHttpRequest", "PerformHttpRequestAwait"}
EVENTS = {"RegisterNetEvent", "RegisterServerEvent", "AddEventHandler"}
FILES = {"LoadResourceFile", "io.open", "io.lines"}
DECODERS = re.compile(r"(?:^|\.)(?:char|fromhex|bxor)$|b(?:ase)?64|decode|decrypt|decipher", re.I)
HEXED = re.compile(r"\\(?:x[0-9a-fA-F]{2}|\d{2,3})")
# where pages get their libraries, fonts and videos from
CDN = re.compile(r"(?:^|\.)(?:cdnjs\.cloudflare\.com|jsdelivr\.net|unpkg\.com|googleapis\.com|gstatic\.com|jquery\.com|bootstrapcdn\.com|fontawesome\.com|cfx\.re|youtube\.com|youtube-nocookie\.com|"
                 r"skypack\.dev|esm\.sh|ionicframework\.com|iconify\.design|tailwindcss\.com|jsdelivr\.com)$|^cfx-nui-", re.I)
SECRETS = {"mysql_connection_string", "rcon_password", "sv_licenseKey", "sv_tebexSecret", "steam_webApiKey"}
FIXED = re.compile(r"^(?:license2?|steam|discord|fivem|live|xbl):\w{5,}$")
RIGHTS = re.compile(r"\badd_(?:principal|ace)\b")
SCRIPT = re.compile(r"\.(?:lua|js|cjs|mjs|html?|cfg)$", re.I)
WORDS = ("load", "PerformHttpRequest", "execute", "popen", "fxmanifest", "__resource", "_G", "_ENV", "ExecuteCommand", "SaveResourceFile", "io.open", "CreateDui", "\\x", "\\1")
POWER = LOADERS | HTTP | {"ExecuteCommand", "SaveResourceFile", "os.execute", "io.popen", "os", "io", "assert", "require"}


def lua(text: str, hit, own: str = "", starts=None) -> None:
    if not any(w in text for w in WORDS):
        return
    try:
        tree = lp.parse(text)
    except lp.LuaSyntaxError:
        m = re.search(r"PerformHttpRequest[\s\S]{0,400}?\b(?:load|loadstring)\s*\(", text)
        if m:
            hit("REMOTE-CODE", line_of(text, m.start()))
        return
    nodes = list(lp.walk(tree))
    flow = Origins(nodes)
    server = starts is None or "server" in starts
    opened = any(n.k == "Call" and flow.callee(n) in ("RegisterNetEvent", "RegisterServerEvent") for n in nodes)
    for n in nodes:
        if n.k == "Call":
            _call(n, flow, hit, own, server and opened)
        if n.k == "Index":
            name = flow.hidden(n)
            if name:
                hit("HIDDEN-NAME", n.line, name)
        elif n.k == "Str" and n.value in POWER and HEXED.search(text[n.a:n.b]):
            hit("HIDDEN-NAME", n.line, n.value)
        elif n.k == "Func":
            _favourite(n, flow, hit)


def _call(n, flow, hit, own: str, asked_by_players: bool) -> None:
    name = flow.callee(n)
    if name in LOADERS and n.args:
        src = flow.of(n.args[0])
        if "http" in src or "event" in src:
            hit("REMOTE-CODE", n.line, "from an HTTP answer" if "http" in src else "from an event")
        elif "decoded" in src and "file" not in src:
            hit("BUILT-CODE", n.line)
    elif name in HTTP and any("secret" in flow.of(a) for a in n.args if a.k != "Func"):
        hit("STEALS-SECRETS", n.line)
    elif name in ("os.execute", "io.popen"):
        hit("SYSTEM-COMMAND", n.line, name)
    elif name == "ExecuteCommand" and n.args:
        src = flow.of(n.args[0])
        if "http" in src or asked_by_players and "event" in src and n.args[0].k == "Name":  # 'kick ' .. id gives one command only
            hit("REMOTE-COMMAND", n.line, "from an HTTP answer" if "http" in src else "from an event")
    elif name == "SaveResourceFile" and len(n.args) > 1:
        target = flow.text(n.args[1]) or ""
        if target.split("/")[-1] in ("fxmanifest.lua", "__resource.lua"):
            hit("SPREADS", n.line, target)
        else:
            _write(n, flow, hit, own, flow.text(n.args[0]), "others" in flow.of(n.args[0]), target, n.args[2:3])
    elif name == "io.open" and len(n.args) > 1 and (flow.text(n.args[1]) or "r")[0] in "wa":
        where = [flow.text(c.args[0]) for c in lp.walk(n.args[0]) if c.k == "Call" and lp.callee(c) == "GetResourcePath" and c.args]
        ends = [x.value for x in lp.walk(n.args[0]) if x.k == "Str"]
        if where or "others" in flow.of(n.args[0]):
            _write(n, flow, hit, own, next((x for x in where if x), None), "others" in flow.of(n.args[0]), ends[-1] if ends else "", [])
    elif name in ("CreateDui", "SetDuiUrl") and n.args:
        url = re.match(r"https?://([^/:]+)", flow.text(n.args[0 if name == "CreateDui" else -1]) or "")
        if url and not CDN.search(url[1]):
            hit("REMOTE-PAGE", n.line, url[1])


def _write(n, flow, hit, own: str, resource: str | None, any_other: bool, target: str, content: list) -> None:
    if not SCRIPT.search(target):
        return
    if content and "http" in flow.of(content[0]):
        hit("NET-WRITES-CODE", n.line, target)
    elif any_other or resource and own and resource != own:
        hit("WRITES-OTHERS", n.line, f"{resource}/{target.lstrip('/')}" if resource else target)


def _favourite(fn, flow, hit) -> None:
    """A function that knows one player by his identifier and hands out rights or runs commands."""
    who = next((x for x in lp.walk(fn) if x.k == "Str" and FIXED.match(x.value)), None)
    if not who:
        return
    for c in lp.walk(fn):
        if c.k == "Call" and c.args and flow.callee(c) == "ExecuteCommand" and (any(x.k == "Str" and RIGHTS.search(x.value) for x in lp.walk(c.args[0])) or flow.text(c.args[0]) is None and "Str" not in {x.k for x in lp.walk(c.args[0])}):
            hit("HIDDEN-ADMIN", who.line, who.value.partition(":")[0])
            return


def _returns(n) -> list:
    """Values a function body returns, without those of functions inside it."""
    if isinstance(n, list):
        return [v for x in n for v in _returns(x)]
    if n.k == "Return":
        return list(n.values)
    return [] if n.k == "Func" else [v for c in lp.children(n) for v in _returns(c)]


class Origins:
    """Where a value comes from: http, event, file, decoded. Follows locals, parameters of local functions and plain calls."""

    def __init__(self, nodes: list):
        self.params, self.values, self.calls, self.owner, self.functions = {}, {}, {}, {}, {}
        for n in nodes:
            if n.k in ("Call", "Method"):
                for a in n.args:
                    if a.k == "Func":
                        self.owner[id(a)] = ("arg", n)
                if n.k == "Call":
                    self.calls.setdefault(self._key(n.fn), []).append(n)
                    if len(n.args) > 1 and lp.callee(n) == "table.insert":
                        self.values.setdefault(self._key(n.args[0]), []).append(n.args[-1])
            elif n.k == "Func":
                for i, p in enumerate(n.params):
                    self.params[id(p)] = (n, i)
            elif n.k == "LocalFunction":
                self.owner.setdefault(id(n.fn), ("named", id(n.decl)))
                self.functions[id(n.decl)] = n.fn
            elif n.k == "Function":
                self.owner.setdefault(id(n.fn), ("named", self._key(n.target)))
                self.functions[self._key(n.target)] = n.fn
            elif n.k in ("Assign", "Local"):
                targets = n.targets if n.k == "Assign" else n.decls
                spread = n.values[-1:] * (len(targets) - len(n.values)) if n.values and n.values[-1].k in ("Call", "Method") else []
                for t, v in zip(targets, [*n.values, *spread]):
                    if n.k == "Assign" and t.k == "Index" and not lp.dotted(t):
                        t = t.obj  # parts[i] = x: what goes into a table comes out of it
                    key = id(t) if n.k == "Local" else self._key(t)
                    self.values.setdefault(key, []).append(v)
                    if v.k == "Func":
                        self.owner.setdefault(id(v), ("named", key))

    @staticmethod
    def _key(n):
        if n.k == "Name" and n.decl:
            return id(n.decl)
        return lp.dotted(n) or None

    def callee(self, n) -> str:
        """The function's name with `local run = load` and _G['lo' .. 'ad'] resolved."""
        fn = n.fn
        for _ in range(4):
            if fn.k == "Name" and fn.decl and len(self.values.get(id(fn.decl), [])) == 1:
                fn = self.values[id(fn.decl)][0]
            elif fn.k == "Paren":
                fn = fn.e
            else:
                break
        if fn.k == "Index" and self._globals(fn.obj):
            return self.text(fn.key) or ""
        if fn.k == "Bin" and fn.op == "or":  # loadstring or load
            return next((x for x in (lp.dotted(fn.l), lp.dotted(fn.r)) if x in LOADERS), "")
        if fn.k == "Name" and fn.decl:
            return ""  # a function of the script that happens to be called load
        return lp.dotted(fn) or ""

    def text(self, n, depth: int = 0) -> str | None:
        """The text a value always has: a literal, pieces put together, a local that is set once."""
        if depth > 6 or n is None:
            return None
        if n.k == "Str":
            return n.value
        if n.k == "Paren":
            return self.text(n.e, depth + 1)
        if n.k == "Bin" and n.op == "..":
            left, right = self.text(n.l, depth + 1), self.text(n.r, depth + 1)
            return None if left is None or right is None else left + right
        if n.k == "Name" and n.decl and len(self.values.get(id(n.decl), [])) == 1:
            return self.text(self.values[id(n.decl)][0], depth + 1)
        return None

    def _globals(self, n) -> bool:
        """_G, _ENV, or a local that is one of them."""
        for _ in range(3):
            if n.k == "Name" and n.name in ("_G", "_ENV") and not n.decl:
                return True
            if n.k != "Name" or not n.decl or len(self.values.get(id(n.decl), [])) != 1:
                return False
            n = self.values[id(n.decl)][0]
        return False

    def hidden(self, n) -> str:
        """The global that _G['lo' .. 'ad'] or _ENV[built] means, when its name is not written out."""
        if n.key.k == "Str" or not self._globals(n.obj):
            return ""
        name = self.text(n.key)
        if name is not None:
            return name if name in POWER and any(x.k == "Bin" for x in self._spelled(n.key)) else ""
        return "a name built at run time" if "decoded" in self.of(n.key) else ""

    def _spelled(self, n):
        """The expression behind a name, with everything in it."""
        if n.k == "Name" and n.decl and len(self.values.get(id(n.decl), [])) == 1:
            n = self.values[id(n.decl)][0]
        return lp.walk(n)

    def _function(self, n):
        """The function a call runs, when it is written in this file."""
        for v in self.values.get(self._key(n.fn), [])[:1]:
            return v if v.k == "Func" else None
        return self.functions.get(self._key(n.fn))

    def of(self, n, depth: int = 0) -> set[str]:
        if n is None or depth > 8:
            return set()
        if n.k == "Name":
            key = self._key(n)
            out = set()
            for v in self.values.get(key, [])[:8]:
                out |= self.of(v, depth + 1)
            if n.decl and id(n.decl) in self.params:
                out |= self._param(*self.params[id(n.decl)], depth + 1)
            return out
        if n.k in ("Call", "Method"):
            name = self.callee(n) if n.k == "Call" else n.name
            if name in HTTP:
                return {"http"}
            if name in FILES:
                return {"file"}
            if name == "GetConvar" and n.args and (self.text(n.args[0]) or "") in SECRETS:
                return {"secret"}
            if name == "GetResourceByFindIndex":
                return {"others"}
            out = {"decoded"} if DECODERS.search(name or lp.callee(n) or "") else set()
            fn = self._function(n) if n.k == "Call" else None
            if fn:
                for r in _returns(fn.body):
                    out |= self.of(r, depth + 2)
            for a in [*n.args, *([n.obj] if n.k == "Method" else [])]:
                out |= self.of(a, depth + 1)
            return out
        if n.k == "Func":
            return set()
        out = set()
        for c in lp.children(n):
            out |= self.of(c, depth + 1)
        return out

    def _param(self, fn, index: int, depth: int) -> set[str]:
        how = self.owner.get(id(fn))
        if not how:
            return set()
        if how[0] == "arg":
            name = self.callee(how[1]) if how[1].k == "Call" else ""
            return {"http"} if name in HTTP and index == 1 else {"event"} if name in EVENTS else set()
        out = set()
        for call in self.calls.get(how[1], [])[:20]:
            if index < len(call.args):
                out |= self.of(call.args[index], depth)
        for call in (c for key, cs in self.calls.items() if key in HTTP | EVENTS for c in cs):  # the function itself is the handler
            if any(a.k == "Name" and self._key(a) == how[1] for a in call.args):
                out |= {"http"} if self._key(call.fn) in HTTP and index == 1 else {"event"} if self._key(call.fn) in EVENTS else set()
        return out
