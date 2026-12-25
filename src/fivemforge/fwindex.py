"""Builds knowledge/frameworks/index.json: every public call and event of the pinned frameworks, read from their source.

    fivemforge api --rebuild        after a pin in frameworks.py was bumped and `fivemforge setup <set>` was run

Facts only: name, side, parameters with types, return types, file and line, the "use X instead" of a deprecated call.
Lua is read through luaparse; ox_core's server is TypeScript and is read with a small signature scanner; oxmysql makes its exports in a
loop of its built JavaScript, which is read for the names.

Row: [kind, name, side, "parameters", "returns", "file:line", {extra}]
  kind   export | function | method | event | hook | callback | convar
  side   server | client | shared; for an event the side that hears it
  extra  dep = what to use instead; io = "fires" (listen to it) or "handles" (you may trigger it); net = true; from = side that fires it
"""

from __future__ import annotations

import datetime
import re
from pathlib import Path

from . import frameworks
from . import luaparse as lp
from .resources import Resource
from .util import KNOWLEDGE, ForgeError, dumps, read_text, write_text

INDEX = KNOWLEDGE / "frameworks" / "index.json"

# resource -> folder below the framework sources; tables = Lua table prefix -> (kind, public prefix);
# loops = tables whose functions are also exports; exported = only what these files add to such a table is an export;
# skip = files that are not API; lends = a library whose functions it passes on
RESOURCES: dict[str, dict] = {
    "ox_lib": {
        "at": "libs/ox_lib",
        "repo": "overextended/ox",
        "licence": "LGPL-3.0",
        "tables": {"lib.": ("function", "lib."), "cache.": ("function", "cache.")},
        "loops": ["lib."],
        "exported": r"^resource/",
        "files": {
            "imports/math/": {"math.": "lib.math."},
            "imports/table/": {"table.": "lib.table."},
            "imports/string/": {"string.": "lib.string."},
            "modules/Game/Player": {"Player.": "Ox.Game.Player."},
            "modules/Game/Ped": {"Ped.": "Ox.Game.Ped."},
            "modules/Game/Prop": {"Prop.": "Ox.Game.Prop."},
            "modules/Game/Vehicle": {"Vehicle.": "Ox.Game.Vehicle."},
            "modules/Game/Entity": {"GameEntity.": "Ox.Game.Entity."},
            "modules/SemVer": {"SemVer.": "Ox.SemVer."},
            "imports/timer/": {"timer.": "lib.timer()."},
            "imports/addKeybind/": {"keybind_mt.": "lib.addKeybind()."},
            "imports/hook/": {"EventHook.": "lib.hook()."},
        },
        "skip": r"^(dist|locales)/|__addCommand",
    },
    "ox_inventory": {
        "at": "libs/ox_inventory",
        "repo": "overextended/ox_inventory",
        "licence": "GPL-3.0",
        "tables": {},
        "skip": r"^(web|locales|data)/|bridge/",
        "hooks": ["TriggerEventHooks"],
    },
    "ox_target": {
        "at": "libs/ox_target",
        "repo": "overextended/ox_target",
        "licence": "MIT",
        "tables": {"api.": ("export", "")},
        "skip": r"^(web|locales)/|framework/",
    },
    "oxmysql": {
        "at": "libs/oxmysql",
        "repo": "overextended/oxmysql",
        "licence": "LGPL-3.0",
        "tables": {"Builder.": ("function", "Builder."), "Query.": ("method", "Builder.table().")},
        "skip": r"^(web|dist)/|ui\.lua",
    },
    "es_extended": {
        "at": "esx/esx_core/[core]/es_extended",
        "repo": "esx-framework/esx_core",
        "licence": "GPL-3.0",
        "tables": {"ESX.": ("function", "ESX.")},
        "lends": "esx/esx_core/[core]/esx_lib",
        "files": {"server/classes/player/": {"self.": "xPlayer."}, "server/classes/overrides/": {"self.": "xPlayer."}},
        "public": ("server/classes/player.lua", "xPlayer."),
        "skip": r"^(html|locales)/|migration/|fxmanifest",
    },
    "qb-core": {
        "at": "qbcore/qb-core",
        "repo": "qbcore-fivem/qb-core",
        "licence": "GPL-3.0",
        "tables": {
            "QBCore.Functions.": ("function", "QBCore.Functions."),
            "QBCore.Commands.": ("function", "QBCore.Commands."),
            "QBCore.Player.": ("function", "QBCore.Player."),
            "QBCore.Shared.": ("function", "QBCore.Shared."),
            "QBShared.": ("function", "QBCore.Shared."),
        },
        "files": {"server/player": {"Player.": "Player.Functions."}},
        "loops": ["QBCore.Functions."],
        "skip": r"^(html|locale)/",
    },
    "qb-inventory": {
        "at": "qbcore/qb-inventory",
        "repo": "qbcore-fivem/qb-inventory",
        "licence": "GPL-3.0",
        "tables": {},
        "skip": r"^(html|locales|web)/",
    },
    "qbx_core": {
        "at": "qbox/qbx_core",
        "repo": "Qbox-project/qbx_core",
        "licence": "GPL-3.0",
        "tables": {"qbx.": ("function", "qbx.")},
        "files": {
            "server/player": {"self.Functions.": "player.Functions."},
            "bridge/qb/server/functions": {"functions.": "QBCore.Functions."},
            "bridge/qb/client/functions": {"functions.": "QBCore.Functions."},
        },
        "skip": r"^(locales|types\.lua|converted)",
        "hooks": ["triggerEventHooks", "TriggerEventHooks"],
    },
    "qbx_vehicles": {
        "at": "qbox/qbx_vehicles",
        "repo": "Qbox-project/qbx_vehicles",
        "licence": "GPL-3.0",
        "tables": {},
        "skip": r"^locales/",
        "hooks": ["triggerEventHooks"],
    },
    "qbx_vehiclekeys": {
        "at": "qbox/qbx_vehiclekeys",
        "repo": "Qbox-project/qbx_vehiclekeys",
        "licence": "GPL-3.0",
        "tables": {},
        "skip": r"^locales/",
    },
    "qbx_garages": {
        "at": "qbox/qbx_garages",
        "repo": "Qbox-project/qbx_garages",
        "licence": "GPL-3.0",
        "tables": {},
        "skip": r"^locales/",
        "hooks": ["triggerEventHooks"],
    },
    "ox_core": {
        "at": "ox/ox_core",
        "ts": "ox/source",
        "repo": "overextended/ox_core",
        "licence": "LGPL-3.0",
        "tables": {"Ox.": ("function", "Ox.")},
        "skip": r"^(dist|locales|common)/",
    },
    "ND_Core": {
        "at": "nd/ND_Core",
        "repo": "ND-Framework/ND_Core",
        "licence": "GPL-3.0",
        "tables": {"NDCore.": ("function", "NDCore.")},
        "loops": ["NDCore."],
        "files": {"server/player": {"self.": "player."}},
        "skip": r"^(ui|locales)/|compatibility/",
    },
}
TS_CLASSES = {
    "server/player/class.ts": ("OxPlayer", "player."),
    "server/accounts/class.ts": ("OxAccount", "account."),
    "server/vehicle/class.ts": ("OxVehicle", "vehicle."),
    "client/player/index.ts": ("PlayerSingleton", "player."),
}
MYSQL = [
    ("query", "rows, or {affectedRows, insertId}"),
    ("single", "row or nil"),
    ("scalar", "first column of the first row"),
    ("insert", "insertId"),
    ("update", "affectedRows"),
    ("prepare", "one column: value; one row: row; else rows"),
    ("rawExecute", "rows or {affectedRows, insertId}"),
    ("transaction", "boolean"),
]



def oxmysql_exports(base: Path) -> list[list]:
    """`for (const key in MySQL) { exports(key); exports(`${key}_async`); exports(`${key}Sync`) }` in dist/build.js."""
    rel = "dist/build.js"
    text = read_text(base / rel)
    table = re.search(r"^var MySQL = \{\n(.*?)^\};\n((?:MySQL\.\w+ = MySQL\.\w+;\n)*)", text, re.S | re.M)
    if not table or "`${key}_async`" not in text or "`${key}Sync`" not in text:
        raise ForgeError(
            "oxmysql makes its exports in another way than before", "read src/index.ts of the new release and change fwindex.oxmysql_exports"
        )
    first, returns, found = text.count("\n", 0, table.start(1)) + 1, dict(MYSQL), {}
    for m in re.finditer(r"^  (\w+): .*?\(\(([^\n]*?)\) => \{$", table[1], re.M):
        params = [re.sub(r"\s*=.*", "?", p) for p in m[2].replace("[]", "").split(", ") if p and not p.startswith(("invokingResource", "isPromise"))]
        found[m[1]] = (params, first + table[1].count("\n", 0, m.start()), returns.get(m[1], ""))
    for m in re.finditer(r"MySQL\.(\w+) = MySQL\.(\w+);", table[2]):
        found[m[1]] = found[m[2]]
    rows = []
    for name, (params, line, gives) in found.items():
        waits = ", ".join(p for p in params if p != "cb")
        rows.append(["export", name, "server", ", ".join(params), gives, f"{rel}:{line}", {}])
        rows += [["export", name + tail, "server", waits, gives, f"{rel}:{line}", {}] for tail in ("_async", "Sync")]
    single = re.search(r'^exports2\("(\w+)", \(([^)]*)', text, re.M)
    rows.append(["export", single[1], "server", "spec, mode, cb", "", f"{rel}:{text.count(chr(10), 0, single.start()) + 1}", {}])
    return rows


SENDS = {
    "TriggerEvent": ("same", 1),
    "TriggerClientEvent": ("client", 2),
    "TriggerLatentClientEvent": ("client", 3),
    "TriggerServerEvent": ("server", 1),
    "TriggerLatentServerEvent": ("server", 2),
    "lib.triggerClientEvent": ("client", 2),
    "xPlayer.triggerEvent": ("client", 1),
    "self.triggerEvent": ("client", 1),
    "TriggerLocalEvent": ("same", 1),
}
CALLBACKS = {
    "lib.callback.register",
    "ESX.RegisterServerCallback",
    "ESX.RegisterClientCallback",
    "QBCore.Functions.CreateCallback",
    "QBCore.Functions.CreateClientCallback",
    "Callbacks.RegisterServerCallback",
}
CORE_EVENTS = {
    "playerJoining",
    "playerDropped",
    "playerConnecting",
    "onResourceStart",
    "onResourceStop",
    "onServerResourceStop",
    "onServerResourceStart",
    "onClientResourceStart",
    "onClientResourceStop",
    "gameEventTriggered",
    "entityCreated",
    "entityRemoved",
    "entityCreating",
    "explosionEvent",
    "ptFxEvent",
    "weaponDamageEvent",
    "onClientMapStart",
    "onPlayerNameChanged",
    "chatMessage",
    "respawnPlayerPedEvent",
    "fireEvent",
    "onClientGameTypeStart",
}


def show(n: lp.Node) -> str:
    """Short text of an argument: enough to recognise what is passed."""
    if n.k == "Str":
        return f"'{n.value}'"
    if n.k == "Num":
        return str(n.value)
    if n.k in ("Nil", "True", "False"):
        return n.k.lower()
    if n.k == "Vararg":
        return "..."
    if n.k == "Name":
        return n.name
    if n.k == "Index":
        d = lp.dotted(n)
        return d or show(n.obj) + "[]"
    if n.k in ("Call", "Method"):
        return (lp.callee(n) or "result") + "()"
    if n.k == "Table":
        keys = [k.value for k, _ in n.items if k is not None and k.k == "Str"]
        return "{ " + ", ".join(keys[:14]) + (", ..." if len(keys) > 14 else "") + " }" if keys else "{}"
    if n.k == "Func":
        return "function"
    if n.k == "Paren":
        return show(n.e)
    if n.k == "Bin" and n.op in ("or", "and"):
        return show(n.l if n.op == "or" else n.r)
    return "value"


class File:
    def __init__(self, rel: str, side: str, path: Path):
        self.rel, self.side = rel, side
        self.tree = lp.parse(read_text(path))
        self.nodes = list(lp.walk(self.tree))
        self.docs: dict[int, str] = {}
        for line, text in self.tree.comments:
            for i, part in enumerate(text.split("\n")):
                self.docs[line + i] = part.strip().lstrip("-").strip()

    def doc(self, line: int) -> list[str]:
        out, i = [], line - 1
        while i in self.docs:
            out.insert(0, self.docs[i])
            i -= 1
        return out


def signature(f: File, fn: lp.Node | None, line: int, drop: int = 0) -> tuple[str, str, dict]:
    types, optional, returns, extra = {}, set(), [], {}
    for t in f.doc(line):
        m = re.match(r"@param\s+([\w.]+)(\??)\s+(.*)", t)
        if m:
            types[m[1]] = _type(m[3])
            if m[2] or types[m[1]].endswith("?") or re.search(r"\bnil\b", types[m[1]]):
                optional.add(m[1])
        elif t.startswith("@return"):
            returns.append(_type(t[7:].strip()))
        elif t.startswith("@deprecated") or "[deprecated]" in t.lower():
            extra["dep"] = re.sub(r"^@deprecated\s*|\[deprecated\]", "", t, flags=re.I).strip() or "deprecated"
    if fn is None:
        return "", ", ".join(returns), extra
    names = [p.name for p in fn.params][drop:] + (["..."] if fn.vararg else [])
    shown = []
    for n in names:
        t = types.get(n, "").rstrip("?")
        shown.append(n + ("?" if n in optional else "") + (f": {t}" if t and t not in ("any", "nil") else ""))
    return ", ".join(shown), ", ".join(r for r in returns if r), extra


def _type(text: str) -> str:
    """The type at the start of an annotation, without the prose behind it."""
    out, depth = "", 0
    text = text.strip()
    for i, c in enumerate(text):
        if c in "<({[":
            depth += 1
        elif c in ">)}]":
            depth -= 1
        if c == " " and depth <= 0:
            rest = text[i + 1 :]
            if not (rest.startswith("|") or out.endswith(("|", ",", ":"))):
                break
            continue
        out += c
    return out if len(out) <= 90 else out[:89] + "…"


def _lua_files(res: Resource, skip: str) -> list[File]:
    sides: dict[str, set] = {}
    for side in ("client", "server"):
        for s in res.script_files(side, {}):
            if s["owner"] == res.name and not s.get("missing") and s["rel"].endswith(".lua"):
                sides.setdefault(s["rel"], set()).add(side)
    out = []
    for rel in res.files:
        if not rel.endswith(".lua") or rel == "fxmanifest.lua" or re.search(skip, rel):
            continue
        s = sides.get(rel)
        by_name = "client" if re.search(r"(^|/)client", rel) else "server" if re.search(r"(^|/)server", rel) else "shared"
        side = by_name if by_name != "shared" or not s else (next(iter(s)) if len(s) == 1 else "shared")
        out.append(File(rel, side, res.path / rel))
    return out


def _public(text: str) -> set[str]:
    return set(re.findall(r"---@field (\w+)", text))


def lua_rows(name: str, spec: dict, base: Path) -> tuple[list[list], str]:
    res = Resource(base, name)
    files = _lua_files(res, spec.get("skip", "$^"))
    funcs: dict[str, tuple[File, lp.Node, int]] = {}  # dotted name -> definition, for exports('x', Module.fn)
    found: dict[tuple, list] = {}

    def put(kind, public, side, f, line, fn=None, drop=0, more=None, params=None):
        p, r, extra = signature(f, fn, line, drop)
        if params is not None:
            p = params
        extra.update(more or {})
        key = (kind, public, side, extra.get("io"))
        old = found.get(key)
        row = [kind, public, side, p, r, f"{f.rel}:{line}", extra]
        if old is None or (len(row[3]) > len(old[3]) and kind != "event"):
            found[key] = row

    lent = {}
    for f in _lua_files(Resource(frameworks.root() / spec["lends"]), "$^") if spec.get("lends") else ():
        lent.update({lp.dotted(n.target): n.fn for n in f.nodes if n.k == "Function"})
    public_only = None
    if spec.get("public"):
        public_only = (spec["public"][1], _public(read_text(base / spec["public"][0])))

    def define(f, dotted, fn, line, method):
        if not dotted:
            return
        funcs.setdefault(f"{f.rel}|{dotted}", (f, fn, line))
        funcs.setdefault(dotted, (f, fn, line))
        tables = [
            (
                p,
                "method" if "." in new[:-1] or p.startswith("self") or "()" in new or new[0].islower() and not new.startswith("lib.") else "function",
                new,
            )
            for path, t in (spec.get("files") or {}).items()
            if f.rel.startswith(path)
            for p, new in t.items()
        ]
        tables += [(p, k, new) for p, (k, new) in spec["tables"].items()]
        for prefix, kind, new in tables:
            if not dotted.startswith(prefix):
                continue
            short = dotted[len(prefix) :]
            if short.startswith("_") or not re.fullmatch(r"[\w.]+", short):
                return
            if public_only and new == public_only[0] and short not in public_only[1]:
                return
            if short.endswith("constructor"):
                short = short[:-11] + "new"
            if method and kind == "function" and ("." in short):
                kind = "method"
            put(kind, new + short, f.side, f, line, fn)
            if prefix in spec.get("loops", ()) and re.search(spec.get("exported", ""), f.rel):
                put("export", short, f.side, f, line, fn)
            return

    for f in files:
        for n in f.nodes:
            if n.k == "Function":
                define(f, lp.dotted(n.target), n.fn, n.line, n.method)
            elif n.k == "LocalFunction":
                funcs.setdefault(f"{f.rel}|{n.name}", (f, n.fn, n.line))
            elif n.k == "Assign" and n.values:
                for t, v in zip(n.targets, n.values):
                    d = lp.dotted(t)
                    if v.k == "Func":
                        define(f, d, v, n.line, False)
                    elif v.k == "Call" and lp.callee(v) == "setmetatable" and len(v.args) == 2 and v.args[1].k == "Table" and d:
                        call = next((x for k, x in v.args[1].items if k is not None and k.k == "Str" and k.value == "__call"), None)
                        if call is not None and call.k == "Func" and d.startswith(tuple(spec["tables"])):
                            put("function", d, f.side, f, call.line, call, drop=1)
                    elif v.k == "Table" and d and d.startswith(tuple(spec["tables"])):
                        for k, x in v.items:
                            if k is not None and k.k == "Str" and x.k == "Func":
                                define(f, f"{d}.{k.value}", x, x.line, False)
                    elif v.k in ("Name", "Index") and d and d.startswith(tuple(spec["tables"])):
                        src = funcs.get(f"{f.rel}|{lp.dotted(v)}")
                        if src:
                            define(f, d, src[1], src[2], False)
                        elif (
                            lp.dotted(v) in lent or v.k == "Name" and v.decl is None and v.name[0].isupper() and d.endswith(f".{v.name}")
                        ):  # ESX.GetPlayers = GetPlayers
                            define(f, d, lent.get(lp.dotted(v)), n.line, False)
    for f in files:
        for n in f.nodes:
            if n.k != "Call":
                continue
            c = lp.callee(n)
            first = n.args[0].value if n.args and n.args[0].k == "Str" else None
            if first is None:
                if c in spec.get("hooks", ()) or c is None:
                    pass
                continue
            if c == "exports" and len(n.args) > 1:
                fn, line, owner = n.args[1], n.line, f
                if fn.k != "Func":
                    d = lp.dotted(fn)
                    hit = funcs.get(f"{f.rel}|{d}") or funcs.get(d)
                    owner, fn, line = hit if hit else (f, None, n.line)
                    found.pop(("export", first, f.side, None), None)
                    p, r, extra = signature(owner, fn, line)
                    found[("export", first, f.side, None)] = ["export", first, f.side, p, r, f"{owner.rel}:{line}", extra]
                else:
                    put("export", first, f.side, f, line, fn)
            elif c in SENDS:
                to, skip = SENDS[c]
                if first.startswith(("__", "@")) or first in CORE_EVENTS:
                    continue
                side = f.side if to == "same" else to
                args = ", ".join(show(a) for a in n.args[skip:])
                put(
                    "event",
                    first,
                    side,
                    f,
                    n.line,
                    None,
                    params=args,
                    more={"io": "fires", **({"net": True} if to != "same" else {}), **({"from": f.side} if to != "same" else {})},
                )
            elif c in ("RegisterNetEvent", "RegisterServerEvent", "AddEventHandler", "ESX.SecureNetEvent"):
                if first.startswith(("__", "@")) or first in CORE_EVENTS:
                    continue
                fn = n.args[1] if len(n.args) > 1 and n.args[1].k == "Func" else None
                net = c != "AddEventHandler"
                old = found.get(("event", first, f.side, "handles"))
                if fn is None and old:
                    if net:
                        old[6]["net"] = True
                    continue
                more = {"io": "handles", **({"net": True} if net or old and old[6].get("net") else {})}
                found.pop(("event", first, f.side, "handles"), None)
                put("event", first, f.side, f, n.line, fn, more=more, params=None if fn else "")
            elif c in CALLBACKS:
                fn = n.args[1] if len(n.args) > 1 and n.args[1].k == "Func" else None
                put("callback", first, f.side, f, n.line, fn)
            elif c in ("GetConvar", "GetConvarInt", "GetConvarBool") and ":" in first:
                put("convar", first, "shared", f, n.line, None, params=show(n.args[1]) if len(n.args) > 1 else "")
            elif c in spec.get("hooks", ()):
                put("hook", first, f.side, f, n.line, None, params=show(n.args[1]) if len(n.args) > 1 else "")
    version = res.manifest.first("version", "")
    return list(found.values()), version


# ---- TypeScript ------------------------------------------------------------------------------------------------------------


def _balanced(text: str, i: int) -> int:
    """Index just behind the bracket that closes text[i]."""
    depth, quote = 0, ""
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = ""
        elif c in "'\"`":
            quote = c
        elif c in "({[":
            depth += 1
        elif c in ")}]":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise ForgeError("unbalanced TypeScript source", "report it: a forge bug", code=3)


def _split(text: str) -> list[str]:
    out, depth, cur = [], 0, ""
    for i, c in enumerate(text):
        if c in "({[<":
            depth += 1
        elif c in ")}]" or c == ">" and text[i - 1] != "=":
            depth -= 1
        if c == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += c
    return [re.sub(r"\s+", " ", x).strip() for x in [*out, cur] if x.strip()]


def _ts_params(raw: str) -> str:
    return ", ".join(
        re.sub(r"\s*=\s*(?!>)[^,}]+(?=[,}]|$)", " " if "{" in p else "", p.replace("$", "")).replace(" ,", ",").replace(": any", "").strip()
        for p in _split(raw)
    )


def ts_rows(base: Path) -> list[list]:
    rows, seen = [], set()

    def put(kind, name, side, params, returns, rel, line, extra=None):
        key = (kind, name, side, (extra or {}).get("io"))
        if key not in seen:
            seen.add(key)
            rows.append([kind, name, side, params, returns, f"{rel}:{line}", extra or {}])

    for p in sorted(base.rglob("*.ts")):
        rel = p.relative_to(base).as_posix()
        if not rel.startswith(("server/", "client/", "common/")):
            continue
        side, text = rel.split("/")[0].replace("common", "shared"), read_text(p)
        cls = TS_CLASSES.get(rel)
        if cls:
            body = text.index(f"class {cls[0]}")
            for m in re.finditer(r"^  (?:async )?(\w+)(?:<[^>\n]*>)?\((?!\w+\) \{ return)", text[body:], re.M):
                at = body + m.end() - 1
                if m[1] in ("constructor", "if", "for", "while", "switch"):
                    continue
                end = _balanced(text, at)
                ret = re.match(r"\s*:\s*([^{;\n]+)", text[end : end + 200])
                put(
                    "method",
                    cls[1] + m[1],
                    side,
                    _ts_params(text[at + 1 : end - 1]),
                    (ret[1].strip() if ret else ""),
                    rel,
                    text.count("\n", 0, body + m.start()) + 1,
                )
        for m in re.finditer(r"\bexports\(\s*['\"](\w+)['\"]\s*,\s*", text):
            line, rest = text.count("\n", 0, m.start()) + 1, text[m.end() :]
            arrow = re.match(r"(?:async\s*)?\(", rest)
            if arrow:
                at = m.end() + arrow.end() - 1
                end = _balanced(text, at)
                inner = re.match(r"\s*=>\s*(Ox\w+\.\w+)\(", text[end:])
                if not inner:
                    put("export", m[1], side, _ts_params(text[at + 1 : end - 1]), "", rel, line)
                    continue
            target = inner if arrow else re.match(r"([\w.]+)", rest)
            sig = _ts_find(base, side, target[1]) if target else None
            put("export", m[1], side, sig[0] if sig else "", sig[1] if sig else "", sig[2] if sig else rel, sig[3] if sig else line)
        for m in re.finditer(r"\b(emit|emitNet|on|onNet)\(\s*['\"`](ox:[\w:]+)['\"`]", text):
            end = _balanced(text, m.start() + len(m[1]))
            args, line = _split(text[m.end() : end - 1].lstrip(", \n")), text.count("\n", 0, m.start()) + 1
            other = "client" if side == "server" else "server"
            if m[1] == "emit":
                put("event", m[2], side, ", ".join(args), "", rel, line, {"io": "fires"})
            elif m[1] == "emitNet":
                put(
                    "event", m[2], other, ", ".join(args[1:] if side == "server" else args), "", rel, line, {"io": "fires", "net": True, "from": side}
                )
            else:
                fn = re.search(r"\(([^()]*)\)\s*(?::[^=]+)?=>", text[m.end() : end])
                put(
                    "event",
                    m[2],
                    side,
                    _ts_params(fn[1]) if fn else "",
                    "",
                    rel,
                    line,
                    {"io": "handles", **({"net": True} if m[1] == "onNet" else {})},
                )
        for m in re.finditer(r"\bGetConvar(?:Int|Bool)?\(\s*['\"](ox:\w+)['\"]\s*,\s*([^)]*)\)", text):
            put("convar", m[1], "shared", m[2].strip(), "", rel, text.count("\n", 0, m.start()) + 1)
    return rows


def _ts_find(base: Path, side: str, target: str) -> tuple | None:
    """Signature of a function or `Class.method` named in an exports() call."""
    owner, _, name = target.rpartition(".")
    rx = re.compile(
        r"^  static (?:async )?" + name + r"\("
        if owner
        else r"^(?:export )?(?:async )?function " + name + r"\(|^(?:export )?const " + name + r" = (?:async )?\(",
        re.M,
    )
    for p in sorted((base / side.replace("shared", "common")).rglob("*.ts")):
        text = read_text(p)
        start = text.find(f"class {owner} ") if owner else 0
        m = rx.search(text, start) if start >= 0 else None
        if m:
            end = _balanced(text, m.end() - 1)
            ret = re.match(r"\s*:\s*([^{;=\n]+)", text[end : end + 200])
            return (
                _ts_params(text[m.end() : end - 1]),
                (ret[1].strip() if ret else ""),
                p.relative_to(base).as_posix(),
                text.count("\n", 0, m.start()) + 1,
            )
    return None


# ---- putting it together ----------------------------------------------------------------------------------------------------


def _pin(at: str) -> str:
    """Version tag or commit of the part a folder belongs to."""
    group, part = at.split("/")[:2]
    src = frameworks.SETS[group]["parts"][part]
    return re.search(r"/download/([^/]+)/", src[1])[1] if src[0] == "zip" else src[2][:10]


def build() -> dict:
    need = sorted({s["at"].split("/")[0] for s in RESOURCES.values()})
    missing = [n for n in need if not frameworks.probe(n)["ready"]]
    if missing:
        raise ForgeError(f"framework sources are missing: {', '.join(missing)}", next=f"fivemforge setup {' '.join(missing)}")
    out = {
        "schema": 1,
        "generated": datetime.date.today().isoformat(),
        "row": ["kind", "name", "side", "parameters", "returns", "at", "extra"],
        "resources": {},
    }
    for name, spec in RESOURCES.items():
        base = frameworks.root() / spec["at"]
        rows, version = lua_rows(name, spec, base)
        if spec.get("ts"):
            ts = ts_rows(frameworks.root() / spec["ts"])
            have = {(r[0], r[1], r[2]) for r in ts}
            rows = [r for r in rows if (r[0], r[1], r[2]) not in have] + ts
        if name == "oxmysql":
            rows += oxmysql_exports(base)
            rows += [
                ["function", f"MySQL.{m}.await", "server", "query: string | table, params?: table", ret, "lib/MySQL.lua", {}] for m, ret in MYSQL
            ]
            rows += [
                ["function", f"MySQL.{m}", "server", "query: string | table, params?: table, cb: function", ret, "lib/MySQL.lua", {}]
                for m, ret in MYSQL
            ]
        elif name == "ox_core":  # classInterface.ts makes these three per class
            rows += [
                ["export", f"{v}{c}{s}", "server", p, "", "server/classInterface.ts", {}]
                for c, i in (("Player", "playerId"), ("Account", "accountId"), ("Vehicle", "vin"))
                for v, s, p in (("Get", "", i), ("Call", "", f"{i}, method: string, ..."))
            ]
        rows.sort(key=lambda r: (r[0], r[1].lower(), r[2], r[6].get("io", "")))
        out["resources"][name] = {"version": version, "repo": spec["repo"], "pin": _pin(spec["at"]), "licence": spec["licence"], "rows": rows}
    return out


def save(data: dict) -> None:
    """One row per line, so a new pin gives a readable diff."""
    parts = []
    for name, r in data["resources"].items():
        head = dumps({k: v for k, v in r.items() if k != "rows"})[:-1]
        parts.append(f'{dumps(name)}:{head},"rows":[\n' + ",\n".join(dumps(row) for row in r["rows"]) + "]}")
    head = dumps({k: v for k, v in data.items() if k != "resources"})[:-1]
    write_text(INDEX, head + ',"resources":{\n' + ",\n".join(parts) + "}}\n")
