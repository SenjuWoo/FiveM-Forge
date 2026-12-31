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
from functools import cached_property

from . import luaparse as lp
from .flow_scripts import Script, names_called
from .flow_sides import Side, _either_or
from .resources import Resource
from .util import read_text

GONE = {  # globals of older Lua or FiveM versions -> what to write
    "unpack": "table.unpack", "loadstring": "load", "setfenv": "load(code, name, 't', env)", "getfenv": "_ENV", "loadfile": "load(LoadResourceFile(...))",
    "dofile": "a script entry in fxmanifest.lua", "package": "ox_lib's require", "bit32": "the operators & | ~ << >>", "module": "a table returned by the file",
}


# ---- everything in one run -------------------------------------------------------------------------------------------------------------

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
        return {x for own in self._profiles for x in own.get("guards") or () if isinstance(x, str)}

    @cached_property
    def questions(self) -> dict[str, set[str]]:
        """The project's own way to ask the other side: {"questions": {"Core.Ask": "Core.Answer"}} in a .fivemforge.json, or a list of functions
        that answer."""
        out: dict[str, set[str]] = {}
        for own in self._profiles:
            rows = own.get("questions")
            for ask, answers in rows.items() if isinstance(rows, dict) else ():
                out.setdefault(ask, set()).update(x for x in ([answers] if isinstance(answers, str) else answers or ()) if isinstance(x, str))
        return out

    @cached_property
    def _own_calls(self) -> set[str]:
        return {*self.questions, *(x for answers in self.questions.values() for x in answers)}

    @cached_property
    def _profiles(self) -> list[dict]:
        out = []
        for p in sorted({d / ".fivemforge.json" for r in self.checked for d in (r.path, *list(r.path.parents)[:4])}):
            try:
                own = json.loads(read_text(p)) if p.is_file() else None
            except (OSError, ValueError):
                continue
            if isinstance(own, dict):
                out.append(own)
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
        """what: net (RegisterNetEvent), handler, trigger (same side), send (to the other side), callback, ask (callback used), or a function
        of `questions`."""
        key = (res.path, side)
        if key not in self._names:
            self._names[key] = self._collect(res, side)
        return self._names[key][what]

    def _own(self, sd: Side) -> dict[str, Names]:
        out = {name: Names() for name in self._own_calls}
        for s in sd.scripts if out else ():
            for c in s.calls:
                name = lp.callee(c)
                if name in out and c.args and sd.live(c, s):
                    out[name].add(sd.text(c.args[0], s) or "\0", (s, c))
        return out

    def _collect(self, res: Resource, side: str) -> dict[str, Names]:
        sd = self.side(res, side)
        out = {**{k: Names() for k in ("net", "handler", "trigger", "send", "callback", "ask")}, **self._own(sd)}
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
