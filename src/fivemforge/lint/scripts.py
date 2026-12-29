"""Lua and JavaScript that compiles and still does not work: names, natives, yielding, loops, exports, cleanup."""
from __future__ import annotations

import re
from difflib import get_close_matches
from functools import cache

from .. import jslite, natives, simbuild
from .. import luaparse as lp
from ..flow import GONE, LUA_GLOBALS, SIDE_GLOBALS, Code, function_of, names_called, natives_named
from ..repair import above, at_end, before, close, first, said, swap
from ..taint import trace
from . import checker, rule

rule("UNKNOWN-GLOBAL", "error", "A name that nothing defines on this side is called or indexed",
     "It is nil, so the call raises `attempt to call a nil value (global 'x')`. Causes: a typo, a file missing from the manifest, a script on the wrong side.")
rule("NATIVE-SIDE", "error", "A native that does not exist on this side", "Client natives are nil on the server and the other way round.")
rule("NATIVE-ENHANCED", "error", "A native only FiveM for GTAV Enhanced has", "On Legacy it is nil. Where both editions have to work, ask for the native itself, `if not CreateVoiceChannel then return end`, or on a client for IsGameEnhancedVersion().")
rule("NATIVE-ARGS", "error", "A native is called with arguments it cannot take",
     "Natives do not check their arguments: a missing one becomes 0, a string where a number belongs becomes garbage, a table raises `invalid table argument`.")
rule("NATIVE-FLOAT", "error", "A whole number where the native reads a float, or the other way round",
     "Lua keeps 90 and 90.0 apart and the bits are passed as they are: a float parameter reads 90 as 1.3e-43, which is 0, and a whole-number"
     " parameter reads 200.0 as 1128792064. -1 becomes NaN. `/` always gives a float, 400 / 2 included. Only use_experimental_fxv2_oal converts.")
rule("BOOL-COMPARE", "error", "The result of a BOOL native is compared with true",
     "BOOL natives return false or the number 1, so `== true` never holds and `~= true` always does.")
rule("BOOL-OUT", "error", "A BOOL that comes back as an extra result is used as a condition",
     "Extra results are numbers, 0 or 1, and 0 counts as true in Lua: the branch always runs.")
rule("SOURCE-LATE", "error", "`source` is read after the handler has waited",
     "`source` is a global the scheduler sets for the time the handler runs. After Wait, an await or in a later callback it is nil or another player.")
rule("LOOP-NO-WAIT", "error", "A loop that never yields", "Scripts share one thread with the game: the client freezes, the server hangs until the loop ends.")
rule("SERVER-FRAME-LOOP", "warning", "A server loop runs every tick", "A server tick is 50 ms and shared by all resources. Hardly anything on a server needs it: use an event, or a longer wait.")
rule("CLIENT-IDLE-LOOP", "warning", "A client loop runs every frame without need",
     "Only drawing, control checks and ...ThisFrame natives need each frame. Everything else can look a few times per second.")
rule("NET-EVENT-IN-LOOP", "error", "A client sends an event every frame",
     "The server accepts 50 events per second from one player with a burst of 200. More are dropped, and a flood gets the player kicked.")
rule("EXPORT-DOT", "error", "exports.x.y(...) loses its first argument", "In Lua an export is a method: the value before the colon is dropped by the proxy.")
rule("EXPORT-NIL", "error", "An export or callback returns nil before another value",
     "Several results arrive whole, only what stands behind a nil is lost: `return nil, 'reason'` arrives as nothing, `true, nil, 'x'` as true. Return false, 'reason' or a table.")
rule("LATE-GLOBAL", "warning", "A file reads a global that an earlier file sets only after waiting",
     "Wait and .await work at the top level of a file, but while it waits the next file of the manifest already starts.")
rule("CRON", "error", "A lib.cron expression that never runs, or on other days than it says",
     "ox_lib counts the week from 1 = Sunday to 7 = Saturday. A step such as */2 works for minutes and hours only, and names cannot be listed with commas.")
rule("CALLBACK-TYPE", "warning", "A callback from another resource is rejected by its type",
     "A function that crosses a resource border arrives as a callable table, so type(cb) == 'function' is false.")
rule("THREAD-ARGS", "warning", "A function that takes arguments is handed to SetTimeout or CreateThread as it is",
     "The scheduler calls it with one argument, a number of its own: SetTimeout(500, close) runs close(17). The first parameter holds that number and the others are nil.")
rule("LOCALS-200", "error", "More than 200 local variables in one function", "The compiler refuses the file: `too many local variables`. Put them in tables or split the file.")
rule("REQUIRE", "error", "require without a library that provides it", "The built-in require only knows glm and lmprof. ox_lib and cfxlua-require bring a real one.")
rule("GONE", "error", "A function of an older Lua or FiveM version", "It is nil in Lua 5.4.")
rule("OLD-WAY", "info", "A call from an older tutorial that still works", "New code has a shorter or safer form; copied scripts with these lines often have other faults of their time.")
rule("SANDBOX", "error", "A function the sandbox blocks", "os.execute always fails, io.popen is limited to reading, and clients have neither io nor os.")
rule("XOR", "warning", "^= is bitwise XOR, not power", "`a ^= 2` flips a bit. Power is a = a ^ 2.")
rule("CLEANUP", "warning", "What the script creates stays behind when the resource stops",
     "Peds, objects, vehicles and frozen players survive a restart, and a second start adds another set. Blips, cameras and looped particles go with the resource.")
rule("CLEANUP-NAME", "warning", "A stop handler runs for every resource", "onResourceStop fires for each resource that stops; compare the name with GetCurrentResourceName().")
rule("LOAD-TIMEOUT", "info", "A loading loop without a way out", "When the model or dictionary does not exist the loop never ends and the thread is lost.")
rule("CONTROL-TIMEOUT", "warning", "A loop waits for network control without a limit", "Another player may never give the entity up. Try for a second, then go on or give up.")
rule("SERVER-ENTITY-WAIT", "warning", "A server-created entity is used before it exists",
     "CreateVehicle and CreateObject on the server ask the nearest client to create the entity. Until then natives read 0 from it. A call about the "
     "new entity itself, such as its plate, follows to that client and needs no wait; a player to be seated may be on another client, which does not know it yet.")

WAITS = {"Wait", "Citizen.Wait"}
FRAME = re.compile(r"ThisFrame|^Draw|^(Is|Get|Set|Enable|Disable)(Disabled|All)?\w*Control|^HideHud|^HudWeapon|^BeginTextCommand|^EndTextCommand|^SetText|^AddTextComponent"
                   r"|^RenderSprite|^SetScriptGfx|^PushScaleform|^BeginScaleform|^SetMouseCursor|^BlockWeapon|^SetPedCapsule|^SetGameplayCam|^SetCam|^SetFollow"
                   r"|^SetUseraudio|^DisablePlayerFiring|^SetEntityCoords|^SetEntityRotation|^SetEntityHeading|^SetEntityLocallyInv|^SetPedMoveRate|^SetRunSprint"
                   r"|^SetVehicle|^SetPlayer|^SetPed|^ApplyForce|^SetDuiMouse|^SendDuiMouse|^GetFrameTime|^Hide|^Show|^Mumble|^Network(Is|Get)Player(Talking|Loud)|^StartShapeTest|^GetShapeTest|^StartExpensive")
ASSETS = re.compile(r"^Has\w+Loaded$|^HasStreamed|^RequestScriptAudioBank$|^HasCollision")
CREATES = {
    "CreateObject": "DeleteEntity", "CreateObjectNoOffset": "DeleteEntity", "CreatePed": "DeleteEntity", "CreateVehicle": "DeleteEntity",
    "CreateVehicleServerSetter": "DeleteEntity", "CreateDui": "DestroyDui",
}  # blips, cameras and particles belong to the script thread of the game: they go with the resource
CONTROL = re.compile(r"^NetworkHasControlOf")


def scripts_of(ctx):
    """(side, script) for every script the manifest starts, shared ones on both sides."""
    code = Code.of(ctx.run)
    for name in ("server", "client"):
        side = code.side(ctx.res, name)
        for s in side.listed:
            yield side, s


def once(ctx):
    """ctx.report that keeps a shared file from reporting twice."""
    seen = set()

    def report(id, s, line, message, fix="", level=None, **more):
        if (id, s.rel, line, message) not in seen:
            seen.add((id, s.rel, line, message))
            ctx.report(id, s.rel, line, message, fix, level, **more)
    return report


@cache
def near(name: str, side: str) -> str:
    letter = "s" if side == "server" else "c"
    pool = [n for n, rows in natives.index()["by_lua"].items() if any(letter in r["s"] for r in rows) and abs(len(n) - len(name)) < 4]
    hit = get_close_matches(name, [*pool, *LUA_GLOBALS, *SIDE_GLOBALS[side]], 1, 0.86)
    return hit[0] if hit else ""


def _brought(ctx, name: str, side: str) -> list | None:
    """The line of the manifest that loads the library, in front of the scripts that use it."""
    owner, key, path = {"MySQL": ("oxmysql", "server_script", "@oxmysql/lib/MySQL.lua"), "lib": ("ox_lib", "shared_script", "@ox_lib/init.lua"),
                        "cache": ("ox_lib", "shared_script", "@ox_lib/init.lua")}.get(name, ("", "", ""))
    scripts = [e.line for k in ("shared_script", "server_script", "client_script") for e in ctx.manifest.meta.get(k, [])]
    if not owner or owner not in ctx.others or not scripts or name == "MySQL" and side != "server":
        return None
    lines = ctx.manifest.path.read_text("utf-8", "replace").split("\n")
    at = min(scripts)
    while at > 1 and not re.match(r"\s*(shared|server|client)_scripts?\b", lines[at - 1]):
        at -= 1  # the list began further up
    return [above(ctx.res.manifest_path.name, at, f"{key} '{path}'")]


def _known_before(s, use, later, name: str) -> list | None:
    """`local x` above its first use, and its later line without the word local."""
    if later.up.k != "Chunk" or later.k == "Local" and (len(later.decls) != 1 or not later.values) or not s.f.text.startswith("local ", later.a):
        return None
    top = use
    while top.up.k != "Chunk":
        top = top.up
    return [before(s, top, f"local {name}\n"), {"file": s.rel, "a": later.a, "b": later.a + len("local "), "new": ""}]


def visible(n) -> set[str]:
    """The names of the locals, parameters and loop variables that can be used where a node stands."""
    out: set[str] = set()
    while (up := n.up) is not None:
        for d in (*getattr(up, "params", ()), *(getattr(up, "decls", ()) if up.k == "GenFor" else ()), *([up.decl] if up.k == "NumFor" else ())):
            out.add(d.name)
        blocks = [getattr(up, "body", None), getattr(up, "orelse", None), *(body for _, body in getattr(up, "clauses", ()))]
        for body in blocks:
            if isinstance(body, list) and any(x is n for x in body):
                for x in body:
                    if x is n:
                        break
                    out |= {d.name for d in x.decls} if x.k == "Local" else {x.name} if x.k == "LocalFunction" else set()
        n = up
    return out


def _meant(name: str, n) -> str:
    """The local a misspelled name stands for."""
    have = visible(n)
    return next((x for x in sorted(have) if x.lower() == name.lower()), "") or next(iter(get_close_matches(name, [x for x in have if len(x) > 3], 1, 0.84)), "")


NO_DATABASE = "players have no database: ask the server with an event or lib.callback, and let it answer with what the player may see"
LIBRARY = {  # globals that a line in the manifest brings
    "MySQL": "server_script '@oxmysql/lib/MySQL.lua'  -- in fxmanifest.lua, before the script; and dependency 'oxmysql'",
    "lib": "shared_script '@ox_lib/init.lua'  -- in fxmanifest.lua, first of the shared scripts; and dependency 'ox_lib'",
    "cache": "shared_script '@ox_lib/init.lua'  -- in fxmanifest.lua, first of the shared scripts; and dependency 'ox_lib'",
    "ESX": "local ESX = exports.es_extended:getSharedObject()  -- at the top of the file, or shared_script '@es_extended/imports.lua'",
    "QBCore": "local QBCore = exports['qb-core']:GetCoreObject()  -- at the top of the file",
    "QBX": "client_script '@qbx_core/modules/playerdata.lua'  -- in fxmanifest.lua; the server calls exports.qbx_core",
    "Ox": "local Ox = require '@ox_core.lib.init'  -- at the top of the file, with @ox_lib/init.lua in the manifest",
    "NDCore": "shared_script '@ND_Core/init.lua'  -- in fxmanifest.lua",
}


# ---- names -----------------------------------------------------------------------------------------------------------------------

@checker
def names(ctx):
    report = once(ctx)
    for row, more in _names(ctx)["found"]:
        report(*row, **more)


def lost_names(ctx) -> dict[str, list[str]]:
    """{side: names nothing defines} for the sides where a listed script is missing on disk: that script may be where they come from."""
    return _names(ctx)["lost"]


def _names(ctx) -> dict:
    store = ctx.run.__dict__.setdefault("_unknown_names", {})
    if ctx.res.path not in store:
        store[ctx.res.path] = out = {"found": [], "lost": {}}
        _look_up_names(ctx, lambda *row, **more: out["found"].append((row, more)), out["lost"])
    return store[ctx.res.path]


def _look_up_names(ctx, report, lost) -> None:
    code = Code.of(ctx.run)
    gaps = {
        side
        for side in ("server", "client")
        if any(r.get("missing") and r["owner"] == ctx.name and r["rel"].endswith(".lua") for r in code.rows(ctx.res, side))
    }
    dead: dict[tuple, list] = {}
    unknown: dict[tuple, list] = {}
    redm: dict[object, list] = {}  # what a resource for both games calls and FiveM does not have
    both_games = {"common", "rdr3"} & set(ctx.res.manifest.values("game"))
    for side, s in scripts_of(ctx):
        letter = side.name[0]
        tested = names_tested(s)
        both = asks_edition(s)
        for n in s.nodes:
            if n.k != "Name" or n.decl or n.write or n.name in side.globals and n.name not in GONE:
                continue
            up, name = n.up, n.name
            if any(name in x.globals for x in side.scripts) or name in tested or _tested(n):
                continue
            called = up.k == "Call" and up.fn is n
            rows = natives_named(name)
            if rows:
                other = "client" if letter == "s" else "server"
                if not any(letter in r["s"] for r in rows) and s.sides == {side.name} and called:
                    fix = f"call it in a {other} script and send what the {side.name} needs with an event"
                    report("NATIVE-SIDE", s, n.line, f"{name} exists on the {other} only, and this file runs on the {side.name}", fix)
                elif (here := [r for r in rows if letter in r["s"]]) and all(r.get("e") for r in here) and ctx.legacy and called and not both:
                    report("NATIVE-ENHANCED", s, n.line, f"{name} exists on the {side.name} of FiveM for GTAV Enhanced only",
                           f"if not {name} then return end, before it; a resource for Enhanced alone: check it with --edition enhanced")
                continue
            if name in SIDE_GLOBALS["client" if letter == "s" else "server"] and s.sides == {side.name}:
                report("NATIVE-SIDE", s, n.line, f"{name} does not exist on the {side.name}",
                       f"call it in a {'client' if letter == 's' else 'server'} script and send what the {side.name} needs with an event")
            elif name in GONE:
                report("GONE", s, n.line, f"`{name}` does not exist in FiveM's Lua", f"use {GONE[name]}", edit=[swap(s, n, GONE[name])] if name in ("unpack", "loadstring") else None, safe=True)
            elif called or up.k in ("Index", "Method") and up.obj is n:
                unknown.setdefault((s, name), []).append((side, n, called))
            elif len(name) > 3 and not side.dynamic and side.name not in gaps and (up.k == "Bin" or up.k == "Call" and n in up.args) and (meant := _meant(name, n)):
                report("UNKNOWN-GLOBAL", s, n.line, f"`{name}` is defined nowhere, did you mean `{meant}`?", meant, edit=[swap(s, n, meant)], safe=close(name, meant))
    for (s, name), hits in unknown.items():
        if len({h[0].name for h in hits}) < len(s.sides) or all(h[0].dynamic for h in hits) and not near(name, hits[0][0].name):
            continue
        side, n, called = hits[0]
        guess = _meant(name, n) or near(name, side.name)
        if later := next((x for x in s.nodes if x.k in ("LocalFunction", "Local") and x.owner.k != "Func" and x.line > n.line
                          and name in ([x.name] if x.k == "LocalFunction" else [d.name for d in x.decls])), None):
            report("UNKNOWN-GLOBAL", s, n.line, f"`{name}` is made in line {later.line}, below this use: a local is only known from its own line on",
                   f"local {name}  -- at the top of the file, and in line {later.line} without the word local", edit=_known_before(s, n, later, name), safe=True)
            continue
        if side.dynamic and not guess:
            continue
        if side.name in gaps and not guess:
            if name not in lost.setdefault(side.name, []):
                lost[side.name].append(name)
            continue
        if both_games and called and not guess and re.fullmatch(r"([A-Z][a-z0-9]+){2,}|N_0x\w+", name):
            redm.setdefault(s, []).append((n.line, name))
            continue
        gate = None if side.dynamic else _never_set(n, side)
        if gate:
            dead.setdefault((s, gate), []).append((n.line, name))
            continue
        report("UNKNOWN-GLOBAL", s, n.line, f"`{name}` is defined nowhere on the {' or '.join(sorted(s.sides))}" + (f", did you mean {guess}?" if guess else ""),
               NO_DATABASE if name == "MySQL" and side.name == "client" else
               LIBRARY.get(name) or guess or f"define it, or add the file or library that defines {name} to the manifest",
               edit=_brought(ctx, name, side.name) if name in LIBRARY else [swap(s, x, guess) for x in {h[1].a: h[1] for h in hits}.values()] if guess else None,
               safe=name in LIBRARY or bool(guess) and close(name, guess))
    for s, hits in redm.items():
        names = [f"`{x}`" for x in dict.fromkeys(name for _, name in sorted(hits))]
        report("UNKNOWN-GLOBAL", s, min(hits)[0], f"FiveM has no {', '.join(names[:4])}{f' and {len(names) - 4} more' if len(names) > 4 else ''}",
               "right when these are natives of RedM and only RedM gets here: the forge knows those of FiveM", "info")
    for (s, gate), hits in dead.items():
        line, _ = min(hits)
        names = list(dict.fromkeys(name for _, name in sorted(hits)))
        report(
            "UNKNOWN-GLOBAL",
            s,
            line,
            f"this runs only when `{gate}` is set, and nothing sets it: a dead branch that uses {', '.join(f'`{x}`' for x in names[:4])}",
            f"delete the branch, or add the file that defines {gate}",
            "info",
        )


def _never_set(n, side) -> str:
    """The global that has to be set for this code to run although nothing on this side sets it, or ''."""
    def missing(cond) -> str:
        parts = [cond]
        while parts:
            c = parts.pop()
            if c.k == "Paren":
                parts.append(c.e)
            elif c.k == "Bin" and c.op == "and":
                parts += [c.l, c.r]
            elif (
                c.k == "Name"
                and not c.decl
                and c.name not in side.globals
                and not natives_named(c.name)
                and not any(c.name in x.globals for x in side.scripts)
            ):
                return c.name
        return ""
    while n.up is not None:
        up, gate = n.up, ""
        if up.k == "If":
            gate = next((missing(cond) for cond, body in up.clauses if any(x is n for x in body)), "")
        elif up.k == "Bin" and up.op == "and" and up.r is n:
            gate = missing(up.l)
        elif isinstance(getattr(up, "body", None), list):
            for x in up.body:
                if x is n:
                    break
                cond, body = x.clauses[0] if x.k == "If" else (None, [])
                if body and body[-1].k == "Return" and cond.k == "Un" and cond.op == "not":
                    gate = gate or missing(cond.e)
        if gate:
            return gate
        n = up
    return ""


def names_tested(s) -> set[str]:
    return {n.name for n in s.nodes if n.k == "Name" and not n.decl and _tested(n)}


def asks_edition(s) -> bool:
    """The file finds out where it runs: by the version, by the convar gamename, or by a native that only Enhanced has."""
    if "IsGameEnhancedVersion" in s.f.text or "gta5enhanced" in s.f.text:
        return True
    return any((rows := natives_named(name)) and all(r.get("e") for r in rows) for name in names_tested(s))


def _tested(n) -> bool:
    """`if X then`, `X and X()`, `X or fallback`, `type(X)`: the code knows it may be nil."""
    up = n.up
    if up.k == "Bin" and up.op in ("and", "or", "==", "~=") or up.k == "Un" and up.op == "not" or up.k in ("If", "While"):
        return True
    return up.k == "Call" and up.fn is not n and lp.callee(up) in ("type", "pcall", "tostring")


def _asks_core(s, c, esx: bool) -> list | None:
    """TriggerEvent('...', function(obj) QBCore = obj end) as the export that gives the same object."""
    fn = c.args[1] if len(c.args) > 1 else None
    if c.up.k != "CallStat" or fn is None or fn.k != "Func" or len(fn.body) != 1 or fn.body[0].k != "Assign" or len(fn.params) != 1:
        return None
    body = fn.body[0]
    if len(body.targets) != 1 or body.values[0].k != "Name" or body.values[0].decl is not fn.params[0]:
        return None
    return [swap(s, c.up, f"{said(s, body.targets[0])} = " + ("exports.es_extended:getSharedObject()" if esx else "exports['qb-core']:GetCoreObject()"))]


@checker
def library(ctx):
    """Members that are gone, blocked or not what they look like."""
    report = once(ctx)
    old = {"table.getn": "#t", "table.maxn": "#t", "string.gfind": "string.gmatch", "table.foreach": "for k, v in pairs(t)", "math.mod": "math.fmod"}
    for side, s in scripts_of(ctx):
        for n in s.nodes:
            if n.k == "Index" and n.obj.k == "Name" and not n.obj.decl and n.key.k == "Str":
                name = f"{n.obj.name}.{n.key.value}"
                if name in old:
                    call = n.up if n.up.k == "Call" and n.up.fn is n and len(n.up.args) == 1 else None
                    report("GONE", s, n.line, f"{name} does not exist in Lua 5.4", old[name], safe=True, edit=[swap(s, n, old[name])] if "." in old[name] else
                           [swap(s, call, f"#{said(s, call.args[0])}")] if call and old[name] == "#t" and call.args[0].k in ("Name", "Index") else None)
                elif name in ("os.execute", "os.exit"):
                    report("SANDBOX", s, n.line, "os.execute always returns `Permission denied`" if name == "os.execute" else "os.exit does not exist",
                           "run programs outside the server and talk to them over HTTP")
                elif n.obj.name in ("os", "io") and s.sides == {"client"} and not _tested(n) and "os" not in side.scripts[0].globals:
                    clock = {"time": "GetCloudTimeAsInt()", "clock": "GetGameTimer()", "date": "GetLocalTime()"}.get(n.key.value, "ask the server")
                    report("SANDBOX", s, n.line, f"clients have no `{n.obj.name}` library", clock)
            elif n.k == "Call" and lp.callee(n) == "TriggerEvent" and n.args and n.args[0].k == "Str" and n.args[0].value in ("esx:getSharedObject", "QBCore:GetObject"):
                esx = n.args[0].value.startswith("esx")
                report("OLD-WAY" if esx else "GONE", s, n.line, "the event still answers, but the variable is nil until it does" if esx else "nothing answers 'QBCore:GetObject' any more",
                       "local ESX = exports.es_extended:getSharedObject()" if esx else "local QBCore = exports['qb-core']:GetCoreObject()", edit=_asks_core(s, n, esx), safe=True)
            elif n.k == "Call" and lp.callee(n) == "GetPlayerPed" and s.sides == {"client"} and n.args and n.args[0].k == "Un" and n.args[0].op == "-":
                report("OLD-WAY", s, n.line, "GetPlayerPed(-1) is the own ped", "PlayerPedId()", edit=[swap(s, n, "PlayerPedId()")], safe=True)
            elif n.k == "Table" and "__lt" in (keys := {k.value for k, _ in n.items if k is not None and k.k == "Str"}) and "__le" not in keys and ctx.legacy:
                report("GONE", s, n.line, "`<=` and `>=` do not use __lt any more on servers from September 2026", "__le = function(a, b) return not (b < a) end", "warning")
            elif n.k == "Compound" and n.op in ("^", "^="):
                report("XOR", s, n.line, "`^=` is bitwise XOR", "a = a ^ b for a power, or a = a ~ b if XOR is meant", edit=[swap(s, n, "{0} = {0} ^ {1}".format(said(s, n.target), said(s, n.value)))])
            elif n.k == "Call" and lp.callee(n) == "require" and n.args and not n.fn.decl:
                loaded = any("require" in x.globals or x.dynamic for x in [*side.scripts, *side.imports])
                known = n.args[0].k == "Str" and n.args[0].value in ("glm", "lmprof")
                if not loaded and not side.unknown_imports and not known:
                    report("REQUIRE", s, n.line, "nothing provides require here", "shared_script '@ox_lib/init.lua'  -- in fxmanifest.lua")
    if not simbuild.probe().get("ready"):
        for f in ctx.lua:
            line = too_many_locals(f.tree) if f.tree else 0
            if line:
                ctx.report("LOCALS-200", f.rel, line, "this is local variable number 201 of its function", "group them in tables")


def too_many_locals(tree) -> int:
    """Line of the 201st local that is alive at once in a function, 0 when there is none."""
    def block(body, alive):
        for n in body:
            if n.k == "Local":
                alive += len(n.decls)
            elif n.k == "LocalFunction":
                alive += 1
            if alive > 200:
                return n.line
            for sub, extra in _blocks(n):
                hit = block(sub, alive + extra)
                if hit:
                    return hit
        return 0
    hit = block(tree.body, 0)
    for n in [] if hit else lp.walk(tree):
        if n.k == "Func":
            hit = hit or block(n.body, len(n.params))
    return hit


def _blocks(n):
    if n.k == "If":
        return [(b, 0) for _, b in n.clauses] + ([(n.orelse, 0)] if n.orelse else [])
    if n.k in ("While", "Repeat", "Do"):
        return [(n.body, 0)]
    if n.k == "NumFor":
        return [(n.body, 4)]
    if n.k == "GenFor":
        return [(n.body, 3 + len(n.decls))]
    return []


# ---- native calls ---------------------------------------------------------------------------------------------------------------------

WHOLE = {"int", "long", "Entity", "Ped", "Vehicle", "Object", "Player", "Blip", "Cam", "Pickup", "ScrHandle"}
NUMERIC = WHOLE | {"float"}
NEEDED = {"Entity", "Ped", "Vehicle", "Object", "Player", "Blip", "Cam", "func"}  # 0 and nil are usual values for the other types


@checker
def native_calls(ctx):
    report = once(ctx)
    oal = "use_experimental_fxv2_oal" in ctx.manifest.meta
    for side, s in scripts_of(ctx):
        for c in s.calls:
            if c.k != "Call" or c.fn.k != "Name" or c.fn.decl or any(c.fn.name in x.globals for x in side.scripts):
                continue
            rows = [r for r in natives_named(c.fn.name) if side.name[0] in r["s"]]
            if not rows:
                continue
            verdicts = [arguments(c, r, oal, s.f.text) for r in rows]
            if all(verdicts):
                id, message, fix, *change = verdicts[0]
                soft = id == "NATIVE-ARGS" and "missing" in message or "`playbackRate`" in message  # -1 there is common and does no visible harm
                report(id, s, c.line, message, fix, "warning" if soft else None, edit=[swap(s, *change)] if change else None, safe=True)
        if not oal:
            bools(side, s, report)


def arguments(c, row, oal, text: str) -> tuple | None:
    """(rule, message, fix) for the first argument that is wrong, and where the repair is exact the node and what to write there."""
    want = natives.split(row)[0]
    name, given = c.fn.name, c.args
    at = 0
    for i, a in enumerate(given):
        if at >= len(want):
            return None  # surplus values are dropped, which is harmless
        pname, ptype = want[at][0], want[at][1]
        if a.k == "Table" and ptype not in ("object", "Any", "func"):
            return "NATIVE-ARGS", f"{name}: `{pname}` is a {_plain(ptype)}, not a table", f"-- {natives.signature(row)}"
        if a.k == "Str" and ptype in NUMERIC:
            return "NATIVE-ARGS", f"{name}: `{pname}` is a {_plain(ptype)}, not text", f"-- {natives.signature(row)}"
        if a.k == "Func" and ptype not in ("func", "Any", "object"):
            return "NATIVE-ARGS", f"{name}: `{pname}` is a {_plain(ptype)}, not a function", f"-- {natives.signature(row)}"
        whole = a.e if a.k == "Un" and a.op == "-" else a
        if ptype == "float" and whole.k == "Num" and whole.isint and whole.value != 0 and not oal:
            sign = "-" if whole is not a else ""
            return "NATIVE-FLOAT", f"{name}: `{pname}` is a float, {sign}{whole.value} arrives as {'NaN' if sign else '0'}", f"{sign}{whole.value}.0", a, f"{sign}{whole.value}.0"
        if ptype in WHOLE and not oal:
            share = a.decl.value if a.k == "Name" and a.decl and a.decl.kind == "local" and not a.decl.writes and a.decl.value is not None else a
            if whole.k == "Num" and not whole.isint and whole.value != 0:
                return "NATIVE-FLOAT", f"{name}: `{pname}` is a whole number, {whole.value} arrives as a huge one", f"{int(whole.value)}", whole, f"{int(whole.value)}"
            if share.k == "Bin" and share.op == "/":
                return "NATIVE-FLOAT", f"{name}: `{pname}` is a whole number, and / always gives a float, which arrives as a huge number", f"math.floor({lp.dotted(a) or 'a / b'})", \
                    a, f"math.floor({text[a.a:a.b]})"
        if oal and ptype == "float" and a.k == "Call" and lp.callee(a) in ("vector3", "vec3", "vector2", "vec2", "GetEntityCoords"):
            return "NATIVE-ARGS", f"{name}: with use_experimental_fxv2_oal a vector is not split into x, y, z and arrives as 0", "pass v.x, v.y, v.z"
        spread = i == len(given) - 1 and a.k in ("Call", "Method", "Vararg")
        if spread or ptype in ("float", "Vector3") and a.k not in ("Num", "Un") and not _scalar(a):
            return None  # may be a vector or several results; positions are unknown from here on
        at += 1
    missing = [p for p in want[at:] if p[1] in NEEDED or not given and p[1] in ("Hash", "char*")][:1]
    if missing and at < len(want):
        return "NATIVE-ARGS", f"{name}: `{missing[0][0]}` is missing and becomes 0", f"-- {natives.signature(row)}"
    return None


def _scalar(a) -> bool:
    return a.k == "Index" and a.key.k == "Str" and a.key.value in ("x", "y", "z", "w", "h", "heading", "r", "g", "b", "a") or a.k == "Bin" and (_scalar(a.l) or a.l.k == "Num")


def _plain(t: str) -> str:
    return {"char*": "string", "BOOL": "boolean", "Hash": "model name or hash", "int": "whole number", "float": "number", "func": "function"}.get(t, t)


def bools(side, s, report):
    def result(n, i=0):
        """(native row, its out-parameter) when this expression is result number i of a native."""
        if n.k != "Call" or n.fn.k != "Name" or n.fn.decl or any(n.fn.name in x.globals for x in side.scripts):
            return None
        rows = [r for r in natives_named(n.fn.name) if side.name[0] in r["s"]]
        if len(rows) != 1:
            return None
        if i == 0:
            return (rows[0], None) if rows[0]["r"] == "BOOL" else None
        outs = natives.split(rows[0])[1]
        outs = outs[i - 1:] if rows[0]["r"] != "void" else outs[i:]
        return (rows[0], outs[0]) if outs and outs[0][1].rstrip("*") == "BOOL" else None

    outs = {}
    for n in s.nodes:
        if n.k == "Local" and n.values and n.values[-1].k == "Call":
            first = len(n.values) - 1
            for i, d in enumerate(n.decls[first:]):
                hit = result(n.values[-1], i)
                if hit and not d.writes:
                    outs[id(d)] = (n.values[-1].fn.name, i)
    for n in s.nodes:
        if n.k == "Bin" and n.op in ("==", "~=") and (n.r.k == "True" or n.l.k == "True"):
            v = n.l if n.r.k == "True" else n.r
            if _also_number(n, v, s.f.text):
                continue
            direct = result(v)
            held = outs.get(id(v.decl)) if v.k == "Name" and v.decl else None
            if direct or held:
                name = v.fn.name if direct else held[0]
                report("BOOL-COMPARE", s, n.line, f"{name} gives false or 1, so `{n.op} true` is {'never' if n.op == '==' else 'always'} true",
                       ("not " if n.op == "~=" else "") + (lp.dotted(v.fn) + "(...)" if direct else v.name) if not held or held[1] == 0 else f"{v.name} {n.op} 1",
                       edit=[swap(s, n, ("not " if n.op == "~=" else "") + said(s, v) if not held or held[1] == 0 else f"{v.name} {n.op} 1")], safe=True)
        elif n.k == "Name" and n.decl and id(n.decl) in outs and outs[id(n.decl)][1] > 0 and _condition(n):
            report("BOOL-OUT", s, n.line, f"`{n.name}` from {outs[id(n.decl)][0]} is 0 or 1, and 0 counts as true", f"{n.name} == 1", safe=True,
                   edit=[swap(s, n.up, f"{n.name} ~= 1") if n.up.k == "Un" else swap(s, n, f"{n.name} == 1")])


def _also_number(n, v, text: str) -> bool:
    """`hit == 1 or hit == true`: the same condition asks for the number too, so it holds for both."""
    top = n
    while top.up is not None and (top.up.k == "Paren" or top.up.k == "Bin" and top.up.op in ("and", "or")):
        top = top.up
    return any(
        x.k == "Bin" and x.op in ("==", "~=") and "Num" in (x.l.k, x.r.k) and text[v.a : v.b] in (text[x.l.a : x.l.b], text[x.r.a : x.r.b])
        for x in lp.walk(top)
    )


def _condition(n) -> bool:
    up = n.up
    if up.k == "If":
        return any(c is n for c, _ in up.clauses)
    return up.k in ("While", "Repeat") and up.cond is n or up.k == "Un" and up.op == "not" or up.k == "Bin" and up.op in ("and", "or") and (up.l is n or _condition(up))


# ---- time ----------------------------------------------------------------------------------------------------------------------------------

def branch(n, loop) -> bool:
    """Something between the node and its loop decides whether it runs."""
    n = n.up
    while n is not loop:
        if n.k in ("If", "Func", "While", "NumFor", "GenFor", "Repeat") or n.k == "Bin" and n.op in ("and", "or"):
            return True
        n = n.up
    return False


def wait_time(c) -> float | None:
    if not c.args:
        return 0
    return c.args[0].value if c.args[0].k == "Num" else None


@checker
def loops(ctx):
    report = once(ctx)
    for side, s in scripts_of(ctx):
        found = [n for n in s.nodes if n.k in ("While", "Repeat")]
        for loop in found:
            endless = loop.k == "While" and loop.cond.k == "True" or loop.k == "Repeat" and loop.cond.k == "False"
            fn = loop.owner
            within = [n for n in lp.walk(loop) if n.owner is fn]
            calls = [n for n in within if n.k in ("Call", "Method") and n is not loop.cond]
            yields = max([side.call_yields(c, s) for c in calls] or [0])
            exits = any(n.k in ("Break", "Return", "Goto") for n in within)
            waits = [c for c in calls if lp.callee(c) in WAITS]
            polled = loop.cond.e if loop.cond.k == "Un" and loop.cond.op == "not" else loop.cond
            asks = lp.callee(polled) if polled.k == "Call" else None
            state = bool(asks and natives_named(asks) and polled.fn.k == "Name" and not polled.fn.decl)
            if yields == 0 and not exits and (endless or state) and not _advances(loop, within):
                what = f"waits for {asks} without yielding" if state else "never yields"
                report("LOOP-NO-WAIT", s, loop.line, f"this loop {what} and freezes the {side.name}", "Wait(0) inside the loop" if state else "Wait(500) inside the loop", edit=_with_wait(s, loop, "Wait(0)" if state else "Wait(500)"), safe=True)
                continue
            bounded = exits or len(waits) == 0
            if not endless and state and not bounded:
                if CONTROL.match(asks):
                    report("CONTROL-TIMEOUT", s, loop.line, f"waits for {asks} for ever", "local stop = GetGameTimer() + 1000; while not ... and GetGameTimer() < stop do")
                elif ASSETS.match(asks) and not _literal(polled) and not _valid_first(s, loop):
                    first = (
                        "check IsModelInCdimage first, or " if "Model" in asks else "check DoesAnimDictExist first, or " if "AnimDict" in asks else ""
                    )
                    report(
                        "LOAD-TIMEOUT",
                        s,
                        loop.line,
                        f"{asks} never becomes true for a name that does not exist",
                        first + "give up after a few seconds",
                    )
            if endless and waits and not exits and not (len(s.sides) == 2 and "IsDuplicityVersion" in s.f.text):
                times = [wait_time(c) for c in waits]
                if None in times or max(times) > (40 if side.name == "server" else 5):
                    continue
                if any(branch(c, loop) for c in waits) and len(waits) == 1:
                    continue
                pace(side, s, loop, calls, min(times), report)


def _with_wait(s, loop, wait: str) -> list | None:
    if loop.body:
        return first(s, loop.body, wait)
    empty = re.search(r"\bdo(\s*)end$", said(s, loop))
    return [{"file": s.rel, "a": loop.a + empty.start(1), "b": loop.a + empty.end(1), "new": f" {wait} "}] if empty else None


STEP = re.compile(r"(?i)next|find|remove|pop|shift|read|match")


def _advances(loop, within) -> bool:
    """The body sets a variable of the condition to something new each round: the next handle, a counter, the next item."""
    asked = {(id(n.decl) if n.decl else n.name) for n in lp.walk(loop.cond) if n.k == "Name"}
    for n in within:
        if n.k == "Compound" and n.target.k == "Name" and (id(n.target.decl) if n.target.decl else n.target.name) in asked:
            return True
        if n.k != "Assign":
            continue
        for i, t in enumerate(n.targets):
            if t.k == "Name" and (id(t.decl) if t.decl else t.name) in asked and n.values:
                value = n.values[min(i, len(n.values) - 1)]
                if value.k == "Index" and value.key.k not in ("Str", "Num"):
                    return True
                if any(
                    x.k == "Name" and x.name == t.name and x.decl is t.decl or x.k in ("Call", "Method") and STEP.search(names_called(x))
                    for x in lp.walk(value)
                ):
                    return True
    return False


def _literal(call) -> bool:
    """The name is written in the code, so it was right once and stays right."""
    a = call.args[0] if call.args else None
    if a is not None and a.k == "Name" and a.decl and a.decl.kind == "local" and a.decl.value is not None:
        a = a.decl.value
    if a is not None and a.k == "Call" and lp.callee(a) in ("joaat", "GetHashKey") and a.args:
        a = a.args[0]
    return a is None or a.k in ("Str", "Hash", "Num")


def _valid_first(s, loop) -> bool:
    checks = ("IsModelInCdimage", "IsModelValid", "IsModelAVehicle", "IsModelAPed", "DoesAnimDictExist", "IsWeaponValid")
    return any(lp.callee(c) in checks and c.owner is loop.owner for c in s.calls)


def pace(side, s, loop, calls, ms, report):
    if side.name == "server":
        report("SERVER-FRAME-LOOP", s, loop.line, f"runs every server tick (Wait({ms:g}))", "react to an event, or Wait(500) and more")
        return
    names_in = [names_called(c) for c in calls]
    sends = [c for c, name in zip(calls, names_in) if name in ("TriggerServerEvent", "TriggerLatentServerEvent") and not branch(c, loop)]
    if sends:
        report("NET-EVENT-IN-LOOP", s, sends[0].line, "sends an event every frame; the server allows 50 per second per player and drops the rest", "send on change, or once per second")
    if any(not natives_named(name) and name not in SAFE and name.split(".")[0] not in ("math", "string", "table") for name in names_in):
        return  # what the loop calls may need every frame
    drawing = [c for c, name in zip(calls, names_in) if FRAME.search(name)]
    if not drawing and len(calls) > 1 and not _kept_for_handler(side, s, loop):
        report("CLIENT-IDLE-LOOP", s, loop.line, "runs every frame, though nothing in it draws, reads controls or has to be repeated each frame", "Wait(250) or more")
    elif drawing and all(branch(c, loop) and _by_distance(c, loop) for c in drawing):
        report("CLIENT-IDLE-LOOP", s, loop.line, "runs every frame even when the player is far away", "local sleep = 1000; if near then sleep = 0 ... end; Wait(sleep)")


def _kept_for_handler(side, s, loop) -> bool:
    """The loop stores what was true one frame ago, health before a hit for example, and an event handler compares with it."""
    def key(n):
        return id(n.decl) if n.decl else n.name
    kept = {key(t) for n in lp.walk(loop) if n.k == "Assign" for t in n.targets if t.k == "Name" and (not t.decl or t.decl.line < loop.line)}
    if not kept:
        return False
    handlers = [
        (f, at)
        for x in side.scripts
        for c in x.calls
        if lp.callee(c) in ("AddEventHandler", "RegisterNetEvent") and len(c.args) > 1
        for f, at in side.resolve(c.args[1], x)
    ]
    called = [hit for f, at in handlers for c in at.calls if c.owner is f for hit in side.resolve(function_of(c), at)]
    return any(n.k == "Name" and not n.write and key(n) in kept for f, _ in handlers + called for n in lp.walk(f))


SAFE = {"Wait", "Citizen.Wait", "vector3", "vec3", "vec2", "vector2", "tonumber", "tostring", "pairs", "ipairs", "type", "print", "TriggerServerEvent", "TriggerEvent"}


def _by_distance(n, loop) -> bool:
    n = n.up
    while n is not loop:
        if n.k == "If":
            text = [x for cond, _ in n.clauses for x in lp.walk(cond)]
            if any(x.k == "Bin" and x.op in ("<", "<=") for x in text) and any(x.k == "Un" and x.op == "#" or x.k == "Name" and re.search("dist", x.name, re.I) for x in text):
                return True
        n = n.up
    return False


@checker
def late_source(ctx):
    code = Code.of(ctx.run)
    side = code.side(ctx.res, "server")
    seen = set()
    for e in code.entries(ctx.res):
        if e.side != "server" or e.kind not in ("event", "callback") or not e.fn:
            continue
        late = [x for x in dict.fromkeys(traced(ctx, side, e).stale) if x[:2] not in seen]
        if late:  # one line at the top of the handler repairs all of them
            seen |= {x[:2] for x in late}
            rel, line, since = late[0]
            ctx.report("SOURCE-LATE", rel, line, f"`source` is read after the handler of '{e.name}' has waited (line {since})",
                       "local src = source  -- first line of the handler", also=list(dict.fromkeys(f"{r}:{n}" for r, n, _ in late[1:])),
                       edit=_remembered(e, late), safe=True)
    for rel, sides, text in code.foreign(ctx.res):
        if "server" in sides and rel.endswith((".js", ".ts")) and not minified(text):
            for line, since in js_late_source(text):
                ctx.report("SOURCE-LATE", rel, line, f"`source` is read after an await (line {since})", "const src = source;  // first line of the handler")


def _remembered(e, late: list) -> list | None:
    """`local src = source` as the first line of the handler, and src wherever it read source."""
    s, fn = e.script, e.fn
    if s is None or not fn.body or fn.up is None or any(rel != s.rel or not fn.line <= line <= fn.end for rel, line, _ in late):
        return None
    reads = [n for n in lp.walk(fn) if n.k == "Name" and n.name == "source" and not n.decl and not n.write]
    used = {n.name for n in lp.walk(fn) if n.k == "Name"} | {d.name for n in lp.walk(fn) for d in getattr(n, "decls", None) or ()}
    own = next((x for x in fn.body if x.k == "Local" and len(x.values) == 1 and x.values[0] in reads and len(x.decls) == 1 and not x.decls[0].writes), None)
    if own is not None and not any(n.k == "Name" and n.name == own.decls[0].name and n.decl is not own.decls[0] for n in lp.walk(fn)):
        name, taken = own.decls[0].name, own  # it is remembered, only too late: move the line to the top
        text = s.f.text
        a, b = text.rfind("\n", 0, taken.a) + 1, text.find("\n", taken.b) + 1
        if text[a:taken.a].strip() or not b or text[taken.b:b].strip():
            return None
        moved = [{"file": s.rel, "a": a, "b": b, "new": ""}] if taken is not fn.body[0] else []
        return [*(first(s, fn.body, f"local {name} = source") if moved else []), *moved, *(swap(s, n, name) for n in reads if n is not taken.values[0])]
    name = next((x for x in ("src", "playerId", "sender") if x not in used), None)
    return [*first(s, fn.body, f"local {name} = source"), *(swap(s, n, name) for n in reads)] if name else None


def traced(ctx, side, entry):
    """The trace of an entry, made once per run and shared by the rules."""
    store = ctx.run.__dict__.setdefault("_traces", {})
    key = id(entry)
    if key not in store:
        store[key] = trace(side, entry)
    return store[key]


# ---- between resources -----------------------------------------------------------------------------------------------------------------------

def _with_colon(s, c) -> dict:
    """exports.shop.buy(...) as exports.shop:buy(...)"""
    at = s.f.text.index(".", c.fn.obj.b) if c.fn.key.k == "Str" and s.f.text[c.fn.obj.b:c.fn.b].lstrip()[:1] == "." else c.fn.obj.b
    return {"file": s.rel, "a": at, "b": at + (s.f.text[at] == "."), "new": ":"}


@checker
def exports_used(ctx):
    report = once(ctx)
    for side, s in scripts_of(ctx):
        for c in s.calls:
            fn = c.fn if c.k == "Call" else None
            if fn is not None and fn.k == "Index" and fn.obj.k == "Index" and fn.obj.obj.k == "Name" and fn.obj.obj.name == "exports" and not fn.obj.obj.decl:
                filler = c.args and (c.args[0].k == "Nil" or fn.key.k != "Str" and c.args[0].k in ("Num", "False", "True", "Str"))  # exports[r][f](0, x) knows
                if c.args and not filler and not (c.args[0].k == "Index" and lp.dotted(c.args[0]) == lp.dotted(fn.obj)):
                    owner = fn.obj.key.value if fn.obj.key.k == "Str" else "resource"
                    what = f"exports.{owner}" if re.fullmatch(r"[A-Za-z_]\w*", str(owner)) else f"exports['{owner}']"
                    name = fn.key.value if fn.key.k == "Str" else "name"
                    report("EXPORT-DOT", s, c.line, f"{what}.{name}(...) drops its first argument", f"{what}:{name}(...)", edit=[_with_colon(s, c)], safe=True)
            if c.k == "Call" and lp.callee(c) == "exports" and len(c.args) > 1:
                holes = {
                    (at.rel, n.line): (n.owner is not f, at, lost)
                    for f, at in side.resolve(c.args[1], s)
                    for at, n in _returns(side, at, f)
                    if (lost := _lost(n.values))
                }
                if holes:
                    first = min(holes, key=lambda x: (holes[x][0], x))  # its own return before one of a function it hands over to
                    name, (_, at, lost) = side.text(c.args[0], s) or "\0", holes[first]
                    rest = [str(line) if rel == at.rel else f"{rel}:{line}" for rel, line in sorted(holes) if (rel, line) != first]
                    keeps = 0 if lost == "nothing" else 1
                    read, where = _values_read(ctx.run).get((ctx.name, name), (0, ""))
                    lines = f" (also line{'s' if len(rest) > 1 else ''} {', '.join(rest[:8])}{', ...' if len(rest) > 8 else ''})" if rest else ""
                    who = f"{where} reads {read} values and gets nil" if read > keeps + 1 else "no caller in this folder reads more than that"
                    report(
                        "EXPORT-NIL",
                        at,
                        first[1],
                        f"callers in other resources get {lost} from this return of '{name}'{lines}; {who}".replace("\0", "*"),
                        "return false, ...",
                        None if read > keeps + 1 else "info",
                    )
        for n in s.nodes:
            if n.k == "Bin" and n.op in ("==", "~=") and n.r.k == "Str" and n.r.value == "function" and n.l.k == "Call" and lp.callee(n.l) == "type" and n.l.args:
                a = n.l.args[0]
                if a.k == "Name" and a.decl and a.decl.kind == "param" and _exported(side, s, n.owner) and not re.search(rf"type\(\s*{a.name}\s*\)\s*[~=]=\s*['\"]table|\btable\b.*{a.name}", s.f.text):
                    report("CALLBACK-TYPE", s, n.line, f"`{a.name}` is a table when another resource passes it", f"type({a.name}) == 'function' or type({a.name}) == 'table'")


def _returns(side, s, fn, depth: int = 0) -> list[tuple]:
    """(script, return) of a function and of the functions it hands over to with `return other(...)`."""
    out = []
    for n in s.nodes:
        if n.k == "Return" and n.owner is fn:
            out.append((s, n))
            if len(n.values) == 1 and n.values[0].k in ("Call", "Method") and depth < 3:
                out += [x for f, at in side.resolve(function_of(n.values[0]), s) if f is not fn for x in _returns(side, at, f, depth + 1)]
    return out


def _values_read(run) -> dict[tuple, tuple[int, str]]:
    """{(resource, export): (most values a caller in the scanned folder reads, where)}"""
    if "_values_read" not in run.__dict__:
        out = run.__dict__["_values_read"] = {}
        code = Code.of(run)
        for res in run.resources:
            for side in (code.side(res, "server"), code.side(res, "client")):
                for s in side.scripts:
                    for c in s.calls:
                        base = names_called(c) if c.k == "Method" else ""
                        up = c.up
                        if not base.startswith("exports.") or up.k not in ("Local", "Assign") or up.values[-1] is not c:
                            continue
                        owner, _, name = base[8:].rpartition(":")
                        count = len(up.decls if up.k == "Local" else up.targets) - len(up.values) + 1
                        if count > out.get((owner, name), (0, ""))[0]:
                            out[owner, name] = (count, f"{res.name}/{s.rel}:{c.line}")
    return run.__dict__["_values_read"]


def _lost(values) -> str:
    """What is left of a result list with a nil in it; from four values on the border can lie behind the hole."""
    nil = [v.k == "Nil" for v in values]
    if len(nil) in (2, 3) and nil[0] and not all(nil):
        return "nothing"
    return "only the first value" if len(nil) == 3 and nil[1] and not nil[2] else ""


@checker
def order(ctx):
    """A file that waits at its top level lets the next file start before it is done."""
    code = Code.of(ctx.run)
    for name in ("server", "client"):
        side = code.side(ctx.res, name)
        late: dict[str, tuple] = {}
        for s in side.listed:
            for n in s.nodes:
                if n.k == "Name" and not n.decl and not n.write and n.name in late and n.owner.k == "Chunk" and not _tested(n) and n.name not in s.globals:
                    first, line, wait = late[n.name]
                    ctx.report("LATE-GLOBAL", s.rel, n.line, f"`{n.name}` is set in {first.rel}:{line} after that file waits (line {wait}), so it is still nil here",
                               "read it inside a function that runs later, or set it before the wait")
            waits = [c.line for c in s.calls if c.owner.k == "Chunk" and side.call_yields(c, s) == 2]
            if waits:
                for n in s.nodes:
                    if n.k == "Name" and n.write and not n.decl and n.owner.k == "Chunk" and n.line >= min(waits) and not any(n.name in x.globals for x in side.scripts if x is not s):
                        late.setdefault(n.name, (s, n.line, min(waits)))


def _exported(side, s, fn) -> bool:
    return any(lp.callee(c) == "exports" and len(c.args) > 1 and any(f is fn for f, _ in side.resolve(c.args[1], s)) for x in side.scripts for c in x.calls)


STARTS = {f"{prefix}{name}": at for prefix in ("", "Citizen.") for name, at in (("CreateThread", 0), ("CreateThreadNow", 0), ("SetTimeout", 1))}


@checker
def thread_arguments(ctx):
    report = once(ctx)
    for side, s in scripts_of(ctx):
        for c in s.calls:
            name = lp.callee(c)
            if name not in STARTS or len(c.args) <= STARTS[name] or (given := c.args[STARTS[name]]).k == "Func":
                continue
            for f, _ in side.resolve(given, s):
                takes = [p.name for p in f.params if not p.name.startswith("_")]
                if takes:
                    what = lp.dotted(given) or "the function"
                    before = "" if name.endswith(("Thread", "Now")) else "ms, "
                    report("THREAD-ARGS", s, c.line, f"the scheduler calls {what} with a number of its own as `{takes[0]}`" + (f", and nil for {', '.join(takes[1:])}" if takes[1:] else ""),
                           f"{name}({before}function() {what}(...) end)", edit=[swap(s, given, f"function() {said(s, given)}() end")])


# ---- start and stop ------------------------------------------------------------------------------------------------------------------------------

STOP = ("onResourceStop", "onClientResourceStop")


@checker
def cron(ctx):
    report = once(ctx)
    for side, s in scripts_of(ctx):
        for c in s.calls:
            if lp.callee(c) != "lib.cron.new" or not c.args or c.args[0].k != "Str":
                continue
            fields = c.args[0].value.split()
            if len(fields) != 5:
                report("CRON", s, c.line, f"'{c.args[0].value}' has {len(fields)} fields, it takes 5: minute hour day month weekday", "'0 6 * * mon'")
                continue
            for at, field in ((2, "day"), (3, "month"), (4, "weekday")):
                if fields[at].startswith("*/"):
                    report("CRON", s, c.line, f"the step `{fields[at]}` for the {field} never matches", "write the values out: 1,11,21")
            if fields[2].lower() == "l":
                report("CRON", s, c.line, "`L` runs on the day before the last of the month", "28 for a fixed day, or 1 for the first of the next month")
            day = fields[4].lower()
            if day == "0":
                report("CRON", s, c.line, "weekday 0 is not Sunday here", "sun")
            elif day == "1-5":
                report("CRON", s, c.line, "weekday 1-5 is Sunday to Thursday here", "mon-fri", "warning")
            elif re.fullmatch(r"[a-z]{3}(,[a-z]{3})+", day):
                report("CRON", s, c.line, f"`{day}`: names cannot be listed, this raises an error", ",".join(str(" sunmontuewedthufrisat".find(d) // 3 + 1) for d in day.split(",")))


@checker
def cleanup(ctx):
    code = Code.of(ctx.run)
    for name in ("client", "server"):
        side = code.side(ctx.res, name)
        handled = code.names(ctx.res, name, "handler")
        stops = [(s, c) for t in STOP for s, c in handled.exact.get(t, []) if not isinstance(c, int)]
        text = "\n".join(s.f.text for s in side.scripts)
        for s, c in stops:
            hits = side.resolve(c.args[1], s) if len(c.args) > 1 else []
            for f, at in hits:
                body = [n for n in lp.walk(f)]
                first = min((x for x in body if x.k in ("Call", "Method") and x.owner is f), key=lambda x: x.a, default=None)
                if first is not None and side.call_yields(first, at) == 2:
                    continue  # it begins with a wait, after which its own resource is gone: it is there for the others
                if f.params and not any(n.k == "Name" and n.decl is f.params[0] for n in body) or not f.params and body[1:]:
                    ctx.report("CLEANUP-NAME", at.rel, f.line, "this runs whenever any resource stops", "if resource ~= GetCurrentResourceName() then return end",
                               edit=_only_own_stop(at, f), safe=True)
        if stops or "lib.onStop" in text or code.opaque(ctx.res, name):
            continue
        made: dict[str, tuple] = {}
        for s in side.listed:
            for c in s.calls:
                native = lp.callee(c)
                if native in CREATES and c.fn.k == "Name" and not c.fn.decl and CREATES[native] not in made and not _given_away(side, s, c):
                    made[CREATES[native]] = (s, c, native)
        for undo, (s, c, native) in made.items():
            if native in ("CreateVehicle", "CreateVehicleServerSetter") and name == "server":
                continue  # vehicles of players outlive a restart on purpose
            ctx.report("CLEANUP", s.rel, c.line, f"what {native} makes here stays when the resource stops",
                       f"keep what {native} gives in a variable of the file, and in AddEventHandler('onResourceStop', ...) call {undo} with it", edit=_taken_away(s, c, undo), safe=True)


def _only_own_stop(s, f) -> list | None:
    """The first line that lets other resources stop in peace."""
    if not f.body:
        return None
    if f.params:
        return first(s, f.body, f"if {f.params[0].name} ~= GetCurrentResourceName() then return end")
    head = re.match(r"function\s*\(\s*\)", said(s, f))
    return [{"file": s.rel, "a": f.a, "b": f.a + head.end(), "new": "function(resource)"},
            *first(s, f.body, "if resource ~= GetCurrentResourceName() then return end")] if head else None


def _taken_away(s, c, undo: str) -> list | None:
    """A handler that removes it, when the file keeps it in one variable that is still known at its end."""
    up, name = c.up, ""
    if up.k == "Local" and up.up.k == "Chunk" and up.values == [c]:
        name = up.decls[0].name
    elif up.k == "Assign" and len(up.targets) == 1 and up.targets[0].k == "Name" and not _in_loop(up):
        d = up.targets[0].decl
        name = up.targets[0].name if d is None or any(n.k == "Local" and n.up.k == "Chunk" and d in n.decls for n in s.nodes) else ""
    if not name:
        return None
    gone = f"if {name} then {undo}({name}) end" if undo == "DestroyDui" else f"if {name} and DoesEntityExist({name}) then {undo}({name}) end"
    return [at_end(s.rel, "AddEventHandler('onResourceStop', function(resource)", "    if resource ~= GetCurrentResourceName() then return end", f"    {gone}", "end)")]


def _in_loop(n) -> bool:
    while (n := n.up) is not None:
        if n.k in ("While", "Repeat", "NumFor", "GenFor"):
            return True
    return False


def _given_away(side, s, c) -> bool:
    """What this call makes is gone when its function ends, or belongs to somebody else: the player sits in it, or a function nobody here calls returns it to other resources."""
    d = next((d for d, v in zip(c.up.decls, c.up.values) if v is c), None) if c.up.k == "Local" else \
        next((t.decl for t, v in zip(c.up.targets, c.up.values) if v is c and t.k == "Name"), None) if c.up.k == "Assign" else None
    if not d:
        return False
    for n in s.nodes:
        if n.k == "Name" and n.decl is d and n.owner is c.owner:
            if n.up.k == "Call" and (names_called(n.up) in ("TaskWarpPedIntoVehicle", "SetPedIntoVehicle", "DeleteEntity", "DeleteObject", "DeletePed", "DeleteVehicle")
                                      or names_called(n.up).endswith("AsNoLongerNeeded")):
                return True
            if (
                n.up.k == "Return"
                and c.owner.k == "Func"
                and not any(f is c.owner for x in side.scripts for o in x.calls for f, _ in side.resolve(function_of(o), x))
            ):
                return True
    return False


@checker
def server_entities(ctx):
    side = Code.of(ctx.run).side(ctx.res, "server")
    for s in side.listed:
        if s.sides != {"server"}:
            continue
        for n in s.nodes:
            if n.k != "Local" or not n.values or lp.callee(n.values[0]) not in ("CreateVehicle", "CreateObject") or n.values[0].fn.decl:
                continue
            d = n.decls[0]
            body = [c for c in s.calls if c.owner is n.owner and c.line >= n.line and c is not n.values[0]]
            body.sort(key=lambda c: c.line)
            for c in body:
                name = names_called(c)
                uses = any(a.k == "Name" and a.decl is d for a in c.args)
                if name in ("DoesEntityExist",) or side.call_yields(c, s) >= 1 and name not in ("NetworkGetNetworkIdFromEntity",):
                    break
                if uses and name in ("NetworkGetNetworkIdFromEntity", "SetPedIntoVehicle", "TaskWarpPedIntoVehicle", "Entity"):
                    ctx.report("SERVER-ENTITY-WAIT", s.rel, c.line, f"{name} runs before the entity of line {n.line} exists",
                               f"while not DoesEntityExist({d.name}) do Wait(0) end  -- with a limit" + {"CreateVehicle": "; or CreateVehicleServerSetter", "CreateObject": "; or CreateObjectNoOffset"}[lp.callee(n.values[0])])
                    break


# ---- JavaScript and TypeScript -----------------------------------------------------------------------------------------------------------------------

def minified(text: str) -> bool:
    return len(text) > 400_000 or max((len(x) for x in text.splitlines()), default=0) > 2000


def js_late_source(text: str) -> list[tuple[int, int]]:
    code = jslite.strip(text)
    out = []
    for m in re.finditer(r"\bonNet\s*\([^,]*,\s*async\b[^{]*\{", code):
        start = m.end() - 1
        body = code[start:jslite.closing(code, start)]
        wait = re.search(r"\bawait\b", body)
        if not wait or re.search(r"\b(?:const|let|var)\s+source\b|\(\s*source\b", body[:wait.start()]):
            continue
        late = re.search(r"(?<![.\w$])(?:global\.)?source\b(?!\s*[:=])", body[wait.start():])
        if late:
            out.append((jslite.line_of(code, start + wait.start() + late.start()), jslite.line_of(code, start + wait.start())))
    return out


@checker
def javascript(ctx):
    code = Code.of(ctx.run)
    for rel, sides, text in code.foreign(ctx.res):
        if not rel.endswith((".js", ".ts", ".mjs", ".cjs")) or minified(text) or len(sides) != 1 or "/node_modules/" in f"/{rel}":
            continue
        side = next(iter(sides))
        bare = jslite.strip(text)
        own = set(re.findall(r"\b(?:function|class|const|let|var|import)\s+([A-Z]\w*)", bare)) | set(re.findall(r"[{,]\s*([A-Z]\w*)\s*(?=[,}])", bare))
        for m in re.finditer(r"(?<![.\w$])(?<!function )(?<!new )([A-Z][A-Za-z0-9]{4,})\s*\(", bare):
            name = m[1]
            if name in own:
                continue
            rows = natives_named(name)
            if rows and not any(side[0] in r["s"] for r in rows):
                other = "client" if side == "server" else "server"
                ctx.report("NATIVE-SIDE", rel, jslite.line_of(bare, m.start()), f"{name} exists on the {other} only, and this file runs on the {side}",
                           f"call it in a {other} script and send what the {side} needs with an event")
        for m in re.finditer(r"\bwhile\s*\(\s*(?:true|1)\s*\)\s*\{", bare):
            body = bare[m.end() - 1:jslite.closing(bare, m.end() - 1)]
            if not re.search(r"\b(await|break|return|yield|throw)\b", body):
                ctx.report("LOOP-NO-WAIT", rel, jslite.line_of(bare, m.start()), f"this loop never awaits and freezes the {side}", "await new Promise((r) => setTimeout(r, 500))")
        if side == "server":
            for m in re.finditer(r"(?<![.\w$])setTick\s*\(", bare):
                body = bare[m.end() - 1:jslite.closing(bare, m.end() - 1)]
                if not re.search(r"\bawait\b|\bclearTick\b", body):
                    ctx.report("SERVER-FRAME-LOOP", rel, jslite.line_of(bare, m.start()), "setTick runs every server tick", "setInterval(..., 500)")
