"""Names nobody defined, sides, frameworks' globals and the order files load in."""
from __future__ import annotations

import re
from difflib import get_close_matches

from .. import luaparse as lp
from .. import simbuild
from ..flow import GONE, Code
from ..flow_sides import SIDE_GLOBALS, natives_named
from ..repair import above, before, close, said, swap
from . import checker, rule
from .scripts import near, once, scripts_of, visible

rule("UNKNOWN-GLOBAL", "error", "A name that nothing defines on this side is called, indexed, joined to a text or counted with",
     "It is nil, so the line raises `attempt to call a nil value (global 'x')`. Causes: a typo, a file missing from the manifest, a script on the wrong side.")
rule("NATIVE-ENHANCED", "error", "A native only FiveM for GTAV Enhanced has", "On Legacy it is nil. Where both editions have to work, ask for the native itself, `if not CreateVoiceChannel then return end`, or on a client for IsGameEnhancedVersion().")
rule("LOCALS-200", "error", "More than 200 local variables in one function", "The compiler refuses the file: `too many local variables`. Put them in tables or split the file.")
rule("REQUIRE", "error", "require without a library that provides it", "The built-in require only knows glm and lmprof. ox_lib and cfxlua-require bring a real one.")
rule("GONE", "error", "A function of an older Lua or FiveM version", "It is nil in Lua 5.4.")
rule("OLD-WAY", "info", "A call from an older tutorial that still works", "New code has a shorter or safer form; copied scripts with these lines often have other faults of their time.")
rule("SANDBOX", "error", "A function the sandbox blocks", "os.execute always fails, io.popen is limited to reading, and clients have neither io nor os.")
rule("XOR", "warning", "^= is bitwise XOR, not power", "`a ^= 2` flips a bit. Power is a = a ^ 2.")


WANTS_A_VALUE = {"..", "+", "-", "*", "/", "//", "%", "^", "<", ">", "<=", ">="}    # nil raises here; == and ~= take it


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


# ---- names -----------------------------------------------------------------------------------------------------------------------------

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
            elif called or up.k in ("Index", "Method") and up.obj is n or up.k == "Bin" and up.op in WANTS_A_VALUE:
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
