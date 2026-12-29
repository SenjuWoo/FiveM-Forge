"""Rules about ESX, QBCore, Qbox, ox and ND: calls that do not exist, on the wrong side, or of another framework.

What exists comes from knowledge/frameworks/index.json, what an expression is (core object, player, job) from fwport.File.
The frameworks themselves, and resources that extend them, are left alone.
"""

from __future__ import annotations

import difflib
import re
from functools import lru_cache

from .. import fwapi, fwport
from .. import luaparse as lp
from ..repair import close
from . import checker, rule

rule(
    "FW-MISSING",
    "error",
    "A function or export the framework does not have",
    "Calling it raises 'attempt to call a nil value' or 'No such export'. Names come from the pinned release; `fivemforge api <name>` "
    "shows what exists.",
)
rule(
    "FW-SIDE",
    "error",
    "A framework function is called on the side that does not have it",
    "Money, items and jobs are changed on the server only. A client asks with an event or a callback, and the server decides.",
)
rule(
    "FW-FOREIGN",
    "error",
    "A method or field of another framework",
    "ESX, QBCore, Qbox and ox_core give players and jobs different shapes: xPlayer.addMoney against Player.Functions.AddMoney, job.grade "
    "as number or as table.",
)
rule(
    "FW-COLON",
    "error",
    "A player method is called with a colon",
    "The methods of xPlayer, Player.Functions and OxPlayer are closures. A colon passes the table as first argument, so the amount arrives "
    "as a table.",
)
rule(
    "FW-OLD",
    "error",
    "An old way to reach the framework",
    "QBCore:GetObject is not handled any more, so the variable stays nil. esx:getSharedObject still answers, for old scripts only.",
)
rule(
    "FW-STALE-DATA",
    "warning",
    "Player data that stops being refreshed on the current QBCore",
    "Since May 2026 QBCore:Player:SetPlayerData fires for the full data only. Single changes (money, metadata, items) arrive with "
    "QBCore:Client:OnPlayerUpdated (key, value).",
)
rule(
    "FW-IMPORT-LATE",
    "error",
    "A library is imported after a script that needs it",
    "Files load in the order of the manifest. What a script reads while it loads must stand above it, so `@ox_lib/init.lua` and "
    "`@oxmysql/lib/MySQL.lua` come first.",
)
rule(
    "FW-ORDER",
    "warning",
    "QBCore is looked for before Qbox",
    "Qbox answers for the name qb-core, so GetResourceState('qb-core') is 'started' there and the script takes the QBCore path.",
)
rule(
    "FW-RESTART",
    "info",
    "Player data is only read when a player loads",
    "The loaded event does not fire again when only this resource restarts, so the script stays without data until the player reconnects.",
)

SIGNS = {"esx": re.compile(r"\bESX\b|es_extended"), "qb": re.compile(r"\bQBCore\b|qb-core"), "qbx": re.compile(r"\bqbx_core\b")}
HOME = {"esx": "es_extended", "qb": "qb-core", "qbx": "qbx_core"}
OLD = {
    "esx:getSharedObject": "local ESX = exports.es_extended:getSharedObject()",
    "QBCore:GetObject": "local QBCore = exports['qb-core']:GetCoreObject()",
}
IMPORTS = {
    "@ox_lib/init.lua": ("lib", "cache"),
    "@oxmysql/lib/MySQL.lua": ("MySQL",),
    "@es_extended/imports.lua": ("ESX",),
    "@ox_core/lib/init.lua": ("Ox",),
    "@qbx_core/modules/lib.lua": ("qbx",),
    "@qbx_core/modules/playerdata.lua": ("QBX",),
    "@ND_Core/init.lua": ("NDCore",),
}
LOADED = {"esx:playerLoaded", "QBCore:Client:OnPlayerLoaded"}
AT_START = re.compile(r"isLoggedIn|IsPlayerLoaded|PlayerLoaded\b(?!')|on(Client)?ResourceStart|QBX\.PlayerData|ESX\.PlayerData")

# field on a typed value -> what the framework has instead
JOB = {
    "esx": {"onduty": "onDuty", "isboss": "grade_name == 'boss'", "payment": "grade_salary"},
    "qb": {"onDuty": "onduty", "grade_name": "grade.name", "grade_label": "grade.name", "grade_salary": "grade.payment"},
}
PLAYER = {
    "esx": {
        "PlayerData": "the fields of xPlayer itself (xPlayer.job, xPlayer.identifier)",
        "Functions": "the methods of xPlayer itself (xPlayer.addAccountMoney)",
    },
    "qb": {
        "job": "PlayerData.job",
        "identifier": "PlayerData.citizenid",
        "citizenid": "PlayerData.citizenid",
        "charinfo": "PlayerData.charinfo",
        "source": "PlayerData.source",
    },
}


@lru_cache(maxsize=None)
def members(resource: str) -> dict[str, set]:
    """Public name -> sides that have it, for functions, methods and exports."""
    out: dict[str, set] = {}
    for kind, name, side, *_ in fwapi.index()[resource]["rows"]:
        if kind in ("function", "method", "export"):
            out.setdefault(name if kind != "export" else f"export {name}", set()).update({"client", "server"} if side == "shared" else {side})
    return out


@lru_cache(maxsize=None)
def methods(fw: str) -> frozenset:
    """Names a player of this framework can be asked for."""
    start = {"esx": "xPlayer.", "qb": "Player.Functions.", "qbx": "player.Functions."}[fw]
    out = {n[len(start) :] for n in members(HOME[fw]) if n.startswith(start)}
    # qb-inventory adds its own when a player loads
    return frozenset(
        out
        | ({"AddItem", "RemoveItem", "GetItemByName", "GetItemsByName", "GetItemBySlot", "ClearInventory", "SetInventory"} if fw != "esx" else set())
    )


def is_core(ctx) -> bool:
    return bool((set(ctx.manifest.values("provide")) | {ctx.name}) & {*HOME.values(), "ox_core", "ND_Core"})


def near(name: str, pool) -> str:
    """The name in the pool whose last part looks most like the last part of this one."""
    last: dict[str, str] = {}
    for x in pool:
        last.setdefault(x.split(".")[-1], x)
    hit = difflib.get_close_matches(name.split(".")[-1], last, 1, 0.8)
    return last[hit[0]] if hit else ""


def instead(name: str, fw: str) -> str:
    """The call for the same job on this framework."""
    found = fwapi.replacements(name, [fw])
    return found[0].get(fw, "") if found else ""


def version(resource: str) -> str:
    return f"{resource} {fwapi.index()[resource]['version']}"


def extended(ctx) -> set[str]:
    """Names this resource or one next to it adds to a core object: function QBCore.Functions.Dance()."""
    out = set()
    for f in ctx.lua:
        for n in f.walk("Function", "Assign"):
            for t in [n.target] if n.k == "Function" else n.targets:
                name = lp.dotted(t)
                if name and "." in name:
                    out.add(name)
    return out


@checker
def framework_calls(ctx):
    index = fwapi.index()
    if is_core(ctx):
        return
    own = extended(ctx)
    for f in ctx.lua:
        if not f.tree or not f.sides:
            continue
        if not re.search(r"exports|" + "|".join(s.pattern for s in SIGNS.values()), f.text):
            continue
        up = {id(c): n for n in f.nodes for c in lp.children(n)}
        exports_used(ctx, f, index, up)
        seen: set = set()
        views: dict = {}
        for fw, sign in SIGNS.items():
            if sign.search(f.text):
                shared = fwport.Shared(ctx.res, fw, fw)
                shared.core_names = {"ESX"} if fw == "esx" else {"QBCore"} if fw == "qb" else set()
                view = fwport.File(shared, f.rel, f.text, set(f.sides), tree=f.tree, guess=False)
                for _ in range(2):
                    view.learn()
                views[fw] = view
        choice = Choice(f, up, views)
        for fw, view in views.items():
            calls_of(ctx, f, fw, view, own, up, seen, choice)


class Choice:
    """One variable for two frameworks: `if tag == 'esx' then core = exports.es_extended:getSharedObject() elseif tag == 'qb' then ...`."""

    def __init__(self, f, up: dict, views: dict):
        self.f, self.up, self.views, self.tags = f, up, views, {}
        for fw, view in views.items() if len(views) > 1 else ():
            for n in f.walk("Local", "Assign"):
                if any(view.is_get(v) for v in n.values):
                    self.tags.update({test: fw for test in self.tests(n)})

    def tests(self, n):
        """(expression, text it is compared with) of every `if` branch around a node."""
        while (up := self.up.get(id(n))) is not None:
            if up.k == "If":
                todo = [cond for cond, body in up.clauses if any(x is n for x in body)]
                for c in todo:
                    if c.k == "Paren" or c.k == "Bin" and c.op == "and":
                        todo += [c.e] if c.k == "Paren" else [c.l, c.r]
                    elif c.k == "Bin" and c.op == "==":
                        for x, y in ((c.l, c.r), (c.r, c.l)):
                            if y.k == "Str":
                                yield self.f.text[x.a : x.b], y.value
            n = up

    def elsewhere(self, fw: str, n: lp.Node) -> set[str]:
        """The frameworks other than this one whose object the variable below this expression may hold here. {''}: surely another one's."""
        while n.k in ("Index", "Paren"):
            n = n.obj if n.k == "Index" else n.e
        if n.k != "Name":
            return set()
        others = {x for x, view in self.views.items() if (x == "esx") != (fw == "esx") and view.type(n)}
        if not others or not self.views[fw].type(n):
            return set()
        said = next((self.tags[t] for t in self.tests(n) if t in self.tags), None)
        return others if said is None else set() if said == fw else {""}


def exports_used(ctx, f, index: dict, up: dict) -> None:
    for n in f.walk("Method"):
        base = lp.dotted(n.obj) or ""
        resource = base[8:] if base.startswith("exports.") else ""
        if resource not in index or resource == ctx.name:
            continue
        have = members(resource)
        sides = have.get(f"export {n.name}")
        if sides is None:
            if resource == "qb-core" and "qbx_core" in f.text or guarded(n, up):
                continue
            pool = [x[7:] for x in have if x.startswith("export ")]
            if not pool:
                continue  # the index does not cover the exports of this resource
            fix = near(n.name, pool)
            foreign = resource == "qbx_core" and n.name == "GetCoreObject"
            ctx.report(
                "FW-MISSING",
                f.rel,
                n.line,
                f"{version(resource)} has no export {n.name}",
                "exports['qb-core']:GetCoreObject() reaches the QBCore bridge; new code calls exports.qbx_core:<Function> directly"
                if foreign
                else f"exports['{resource}']:{fix}(...)"
                if fix
                else f"fivemforge api {resource}",
            )
        elif not f.sides <= sides and len(f.sides) == 1:
            ctx.report(
                "FW-SIDE",
                f.rel,
                n.line,
                f"{resource}:{n.name} exists on the {next(iter(sides))} only, and this file runs on the {next(iter(f.sides))}",
                ask(sides),
            )


def ask(sides: set) -> str:
    return "ask the server with an event or a callback, and let it decide" if sides == {"server"} else "send the player an event and call it there"


def guarded(n, up: dict) -> bool:
    """Inside pcall(function() ... end) a missing export is expected."""
    while n is not None:
        if n.k == "Call" and lp.callee(n) in ("pcall", "xpcall"):
            return True
        n = up.get(id(n))
    return False


def _other_field(f, n, name: str) -> list | None:
    """`a.b.old` with another last name."""
    old = n.key.value
    return [{"file": f.rel, "a": n.b - len(old), "b": n.b, "new": name}] if f.text[n.b - len(old):n.b] == old else None


def calls_of(ctx, f, fw: str, view, own: set, up: dict, seen: set, choice: Choice) -> None:
    def report(id, n, message, fix, level=None, **more):
        if (id, n.a) not in seen:  # a file for QBCore and Qbox is read once for each
            seen.add((id, n.a))
            ctx.report(id, f.rel, n.line, message, fix, level, **more)

    family = "esx" if fw == "esx" else "qb"
    res, have = HOME[fw], members(HOME[fw])
    names = {"esx": "ESX", "qb": "QBCore"}
    core = names.get(fw)
    tested = {f.text[n.a : n.b] for n in f.walk("Index") if n.b and tests(n, up)}
    for n in f.walk("Call", "Method", "Index", "Bin"):
        if n.k == "Call" and lp.callee(n) == "TriggerEvent" and n.args and n.args[0].k == "Str" and n.args[0].value in OLD:
            name = n.args[0].value
            if OLD[name].split()[1] == core:
                gone = core == "QBCore"
                report(
                    "FW-OLD",
                    n,
                    f"{version(res)} does not answer '{name}'" if gone else f"'{name}' is kept for old scripts only",
                    OLD[name],
                    None if gone else "info",
                )
        elif n.k == "Method":
            kind = view.type(n.obj)
            holder = n.obj.k == "Index" and n.obj.key.k == "Str" and n.obj.key.value == "Functions" and view.type(n.obj.obj) in ("player", "core")
            if kind == "player" and n.name in methods(fw) or holder:
                report("FW-COLON", n, f"{n.name} gets the table as its first argument", f"{f.text[n.obj.a : n.obj.b]}.{n.name}(...)", safe=True,
                       edit=[{"file": f.rel, "a": f.text.index(":", n.obj.b), "b": f.text.index(":", n.obj.b) + 1, "new": "."}])
            elif kind == "player" and family == "esx" and n.name in methods("qb"):
                report("FW-FOREIGN", n, f"{n.name} is not a method of xPlayer", instead(f"Player.Functions.{n.name}", fw))
        elif n.k == "Call" and n.fn.k == "Index" and n.fn.key.k == "Str" and (lost := _no_method(n.fn, fw, family, view)):
            if not choice.elsewhere(fw, n.fn):
                report("FW-MISSING", n, f"a player of {version(res)} has no {n.fn.key.value}, did you mean {lost}?", f"{f.text[n.fn.obj.a : n.fn.obj.b]}.{lost}(...)",
                       edit=_other_field(f, n.fn, lost), safe=close(n.fn.key.value, lost))
        elif n.k == "Call" and core:
            chain = members_of(n.fn, view)
            if not chain:
                continue
            name = f"{core}.{chain}"
            if any(not x or f"{names.get(x, 'QBCore')}.{chain}" in members(HOME[x]) for x in choice.elsewhere(fw, n.fn)):
                continue
            if name in own or name in tested or f.text[n.fn.a : n.fn.b] in tested:
                continue
            sides = have.get(name)
            if sides is None:
                root = name.rsplit(".", 1)[0]
                other = "esx" if fw == "qb" else "qb"
                foreign = next((x for x in members(HOME[other]) if x.split(".")[-1] == name.split(".")[-1] and x.startswith(("ESX.", "QBCore."))), "")
                guess = near(name, [x for x in have if x.startswith(f"{core}.")])
                same = instead(foreign, fw) if foreign else ""  # the job counts: a name that only looks alike does another one
                fix = same or (guess + "(...)" if guess else f'fivemforge api "{name.split(".")[-1]}"')
                if any(x.startswith(root + ".") for x in have) or root == core:
                    twin = guess and not same and guess.rsplit(".", 1)[0] == root and guess.rsplit(".", 1)[1]
                    report("FW-MISSING", n, f"{version(res)} has no {name}", fix, edit=_other_field(f, n.fn, twin) if twin else None,
                           safe=bool(twin) and close(name.rsplit(".", 1)[1], twin))
            elif not f.sides <= sides and len(f.sides) == 1:
                report("FW-SIDE", n, f"{name} exists on the {next(iter(sides))} only, and this file runs on the {next(iter(f.sides))}", ask(sides))
        elif n.k == "Index" and n.key.k == "Str" and n.b:
            kind, key = view.type(n.obj), n.key.value
            if kind in ("player", "job") and choice.elsewhere(fw, n.obj):
                continue
            text = f.text[n.obj.a : n.obj.b]
            if kind == "player" and key in PLAYER[family]:
                report(
                    "FW-FOREIGN",
                    n,
                    f"a player of {res} has no field {key}",
                    PLAYER[family][key] if family == "esx" else f"{text}.{PLAYER[family][key]}",
                    edit=_other_field(f, n, PLAYER[family][key]) if family == "qb" and re.fullmatch(r"[\w.]+", PLAYER[family][key]) else None,
                )
            elif kind == "player" and family == "qb" and key in methods("esx") and key not in ("get", "set"):
                report("FW-FOREIGN", n, f"a player of {res} has no method {key}", instead(f"xPlayer.{key}", fw))
            elif kind == "job" and key in JOB[family]:
                report("FW-FOREIGN", n, f"the job of {res} has no field {key}", f"{text}.{JOB[family][key]}",
                       edit=_other_field(f, n, JOB[family][key]) if re.fullmatch(r"[\w.]+", JOB[family][key]) else None)
            elif (
                family == "esx"
                and key in ("level", "name", "isboss")
                and n.obj.k == "Index"
                and n.obj.key.k == "Str"
                and n.obj.key.value == "grade"
                and view.type(n.obj.obj) == "job"
            ):
                job = f.text[n.obj.obj.a : n.obj.obj.b]
                report(
                    "FW-FOREIGN",
                    n,
                    "job.grade is a number on ESX",
                    {"level": f"{job}.grade", "name": f"{job}.grade_label", "isboss": f"{job}.grade_name == 'boss'"}[key],
                )
        elif n.k == "Bin" and family == "qb" and n.op in ("<", ">", "<=", ">=", "==", "~="):
            for x, y in ((n.l, n.r), (n.r, n.l)):
                if x.k == "Index" and x.key.k == "Str" and x.key.value == "grade" and view.type(x.obj) == "job" and y.k in ("Num", "Name"):
                    report("FW-FOREIGN", n, f"job.grade is a table on {res}", f"{f.text[x.a : x.b]}.level",
                           edit=[{"file": f.rel, "a": x.b, "b": x.b, "new": ".level"}], safe=True)


def _no_method(fn: lp.Node, fw: str, family: str, view) -> str:
    """The method a misspelled one stands for: Player.Functions.RemoveMony, xPlayer.removeAcountMoney. Only near misses: other resources add methods."""
    holder = fn.obj
    if family == "qb":
        if not (holder.k == "Index" and holder.key.k == "Str" and holder.key.value == "Functions" and view.type(holder.obj) == "player"):
            return ""
    elif view.type(holder) != "player":
        return ""
    name, have = fn.key.value, methods(fw)
    if name in have or name in methods("qb" if family == "esx" else "esx") or name in PLAYER[family]:
        return ""
    return next(iter(difflib.get_close_matches(name, have, 1, 0.85)), "")


def members_of(fn: lp.Node, view) -> str:
    """`Functions.GetPlayer` for QBCore.Functions.GetPlayer, "" when the call does not start at the core object."""
    chain = []
    while fn.k == "Index" and fn.key.k == "Str":
        chain.insert(0, fn.key.value)
        fn = fn.obj
    return ".".join(chain) if chain and fn.k == "Name" and view.type(fn) == "core" else ""


def tests(n: lp.Node, parents: dict) -> bool:
    """`if QBCore.Functions.X then`: the script knows that it may be missing."""
    up = parents.get(id(n))
    return up is not None and (
        up.k == "Bin" and up.op in ("and", "or", "==", "~=") or up.k == "Un" and up.op == "not" or up.k in ("If", "While", "Local")
    )


@checker
def player_data(ctx):
    """Copies of the player data on the client: refreshed at every change, and read once when the resource starts."""
    if is_core(ctx) or ctx.res.manifest.first("loadscreen"):  # a loading screen is over when a player has loaded
        return
    client = [f for f in ctx.lua if "client" in f.sides and f.tree]
    text = "\n".join(f.text for f in client)
    qbox = "qbx_core" in text or "qbx_core" in ctx.res.dependencies()
    loaded = None
    for f in client:
        for n in f.calls("RegisterNetEvent", "AddEventHandler", "RegisterServerEvent"):
            name = n.args[0].value if n.args and n.args[0].k == "Str" else ""
            if name == "QBCore:Player:SetPlayerData" and not qbox and "QBCore:Client:OnPlayerUpdated" not in text:
                ctx.report(
                    "FW-STALE-DATA",
                    f.rel,
                    n.line,
                    "money, metadata and items in this copy grow old on the current QBCore",
                    "RegisterNetEvent('QBCore:Client:OnPlayerUpdated', function(key, value) if key == 'all' then PlayerData = value else "
                    "PlayerData[key] = value end end)",
                )
            if name in LOADED and len(n.args) > 1 and not loaded:
                loaded = (f, n, name)
    if loaded and not AT_START.search(text) and not re.search(r"(?m)^(local\s+)?\w+\s*=\s*[\w.:'\[\]()-]*GetPlayerData\(\)", text):
        f, n, name = loaded
        ctx.report(
            "FW-RESTART",
            f.rel,
            n.line,
            f"after `restart {ctx.name}` this waits for {name}, which has already happened",
            "if LocalPlayer.state.isLoggedIn then start() end" if name.startswith("QB") else "if ESX.IsPlayerLoaded() then start() end",
        )


@checker
def bridge_order(ctx):
    for f in ctx.lua:
        if f.tree and "GetResourceState" in f.text:
            asked = {n.args[0].value: n for n in reversed(list(f.calls("GetResourceState"))) if n.args and n.args[0].k == "Str"}
            qb, qbx = asked.get("qb-core"), asked.get("qbx_core")
            whole = qb
            while whole is not None and whole.up is not None and whole.up.k in ("Bin", "Un", "Paren"):
                whole = whole.up  # `qb-core or qbx_core` in one condition means either
            if qb and qbx and qb.a < qbx.a and not whole.a <= qbx.a < whole.b:
                ctx.report("FW-ORDER", f.rel, qb.line, "on Qbox this finds qb-core, because qbx_core provides that name", "ask for qbx_core first")


@checker
def import_order(ctx):
    """`lib.x()` at the top level of a file that the manifest lists above @ox_lib/init.lua."""
    trees = {f.rel: f for f in ctx.lua if f.tree}
    seen = set()
    for side in ("server", "client"):
        listed = [e.value for e in ctx.res.scripts(side)]
        rows = [(r["owner"], r["rel"]) for r in ctx.res.script_files(side, ctx.others)]
        for entry, names in IMPORTS.items():
            owner, rel = entry[1:].split("/", 1)
            if entry not in listed:
                continue
            first = listed.index(entry)
            above = {r for o, r in rows[: rows.index((owner, rel))]} if (owner, rel) in rows else set(listed[:first])
            for name in above & trees.keys():
                f = trees[name]
                for n in f.nodes:
                    if n.k == "Name" and n.name in names and (name, entry) not in seen and not n.decl and at_load(n, f):
                        seen.add((name, entry))
                        ctx.report(
                            "FW-IMPORT-LATE",
                            name,
                            n.line,
                            f"`{n.name}` is nil here: the manifest lists {entry} below this file",
                            f"list '{entry}' above '{name}' in fxmanifest.lua",
                        )


def at_load(n: lp.Node, f) -> bool:
    """True when the node runs while the file loads, not in a function that runs later."""
    if n.b == 0:
        return False
    return not any(x.k == "Func" and x.a <= n.a and n.b <= x.b for x in f.nodes)
