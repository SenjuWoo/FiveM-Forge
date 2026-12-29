"""Every way into a resource, who can use it, what it reaches, what is checked on the way, and the hostile calls worth trying.

    rows = ways(code, res)             # one dict per event, callback, command, HTTP handler, usable item, action, NUI callback, state bag handler
    text, n = spec(code, res, rows)    # a *_spec.lua that sends the hostile calls through the simulator

`problems` are findings of `fivemforge check`, sorted to the ways that lead to them: both commands say the same about a line.
"""
from __future__ import annotations

import re

from . import lint
from . import luaparse as lp
from .flow import Code, Entry
from .flow_scripts import function_of, key_of, names_called
from .lint.network import judge
from .lint.values import judge as believed
from .luatokens import KEYWORDS
from .taint_calls import Sink
from .taint_values import CONSOLE, leaf_name

VALUE = ("money+", "item+", "vehicle", "job")
QUIET = ("send", "server")          # no gain in itself
FACTS = {"number": "number", "int": "whole", "finite": "finite", "min": "min", "max": "max", "known": "known", "exists": "exists", "string": "string",
         "short": "short",
         "plain": "only letters, digits, _ and -", "flat": "no slash or dot", "owner": "belongs to the sender", "checked": "checked"}
KINDS = ("event", "callback", "command", "http", "item", "action", "nui", "statebag")
HEAD = {"http": "HTTP", "nui": "NUI callback", "statebag": "state bag"}
ASKED = {"lib.callback.await": 2, "lib.callback": 3, "ESX.TriggerServerCallback": 2, "QBCore.Functions.TriggerCallback": 2, "ESX.AwaitServerCallback": 1}
BAD = {"amount": "-1, 0, 1.5, 0/0, 2^53, '1', nil", "item": "a name nobody sells, {}, nil", "job": "'police', a job that does not exist", "target": "an id nobody has, a player far away, your own id",
       "model": "'rhino', 0, nil", "query": "\"' OR 1=1 -- \"", "command": "'quit'", "path": "'../server.cfg'", "url": "another host",
       "event": "an event of another resource", "coords": "a place far away",
       "entity": "the network id of somebody else's car"}
VALUES = {("times", "factor"): ("1 << 62, four times that is 0", {"max", "known", "checked"}),
          ("loop", "count"): ("2^53, the server counts to it", {"max", "known", "checked"}),
          ("each", "list"): ("the same entry twice, each with the last piece", {"known", "checked"}),
          ("stock", "amount"): ("0/0, 1.5, -1", {"int", "known", "checked"}),
          ("keep", "key"): ("0.5, '01' for 1, a place a metre away", {"int", "known", "checked", "owner"}),
          ("fallback", "key"): ("0.5, which is not in the list", {"int", "known", "checked"})}  # use, role -> what to send, what makes it harmless
LISTED = {"item": ("known",), "job": ("known",), "model": ("known",), "event": ("known",), "url": ("known",), "command": ("known", "plain"),
          "path": ("known", "plain", "flat")}  # role -> what makes a wrong value harmless
KEY = re.compile(r"(?:^|_)(?:id|uuid|identifier|owner|citizenid|plate|phone|number|serial)$", re.I)     # columns that say whose row it is
SAY = ("network", "trades", "economy", "values")     # modules of lint whose rules judge what a client sends


def ways(code: Code, res) -> list[dict]:
    rows = []
    for e in code.entries(res):
        if e.side == "client" and e.kind not in ("nui", "statebag"):
            continue
        rows.append(_way(code, res, e, code.trace(e) if e.fn else None))
    rows += [_way(code, res, h, h) for h in code.js_handlers(res)]
    seen = {(r["side"], r["kind"], r["name"]) for r in rows}
    for side in ("server", "client"):
        for what, kind in (("net", "event"), ("callback", "callback")):
            for name, places in code.names(res, side, what).exact.items():
                if side == "server" and (side, kind, name) not in seen and places[0]:
                    where = places[0]
                    script = isinstance(where[1], int)
                    rows.append({"side": side, "kind": kind, "name": name, "at": f"{where[0]}:{where[1]}" if script
                                 else f"{where[0].rel}:{where[1].line}", "args": [], "who": "everyone", "open": True,
                                 "reaches": [], "guards": {}, "problems": [], "sinks": [], "try": [], "note": "only the name could be read here"
                                 if script else "registered here, no handler in view"})
    rows.sort(key=lambda r: (-weight(r), r["at"]))
    return rows


def weight(r: dict) -> int:
    """What to look at first: findings, then ways that hand something out, then the rest."""
    worst = max(({"error": 40, "warning": 20, "info": 5}[p["level"]] for p in r["problems"]), default=0)
    gain = 10 if any(s.kind in VALUE for s in r["sinks"]) else 6 if any(s.kind not in QUIET for s in r["sinks"]) else 0
    return worst + gain + (3 if r["open"] else 0) + (2 if r["side"] == "server" else 0)


def _way(code: Code, res, e: Entry, t) -> dict:
    """e: the entry, t: its trace. For JavaScript both are the jsflow.Handler."""
    sinks = [s for s in t.sinks if s.what != "error"] if t else []
    who = _who(e, t, sinks) if e.side == "server" else ""
    row = {"side": e.side, "kind": e.kind, "name": e.name, "at": f"{e.rel}:{e.line}", "args": t.args if t else e.params[e.first:], "who": who,
           "open": who == "everyone", "sinks": sinks, "entry": e,
           "reaches": list(dict.fromkeys(f"{s.what}:{s.line}" if s.rel == e.rel else f"{s.what} {s.rel}:{s.line}"
                                         for s in sorted(sinks, key=lambda s: s.kind not in VALUE) if s.kind not in QUIET)),
           "guards": _guards(e, t, sinks), "problems": _problems(code, res, e, t, sinks)}
    through, helper = getattr(e, "through", None), getattr(e, "helper", "")
    if through or helper:
        row["helper"] = helper
        row["via"] = " over ".join(filter(None, [helper, f"{through.kind} {through.name}" if through else ""]))
    if getattr(e, "when", ""):
        row["when"] = f"only while {e.when}"
    if e.kind == "nui":
        row["sends"] = list(dict.fromkeys(f"{s.what}:{s.line}" for s in sinks if s.kind == "server"))
    if not t:
        row["note"] = "the handler could not be found by reading"
    elif getattr(e, "carries", 0):
        row["note"] = f"hands on to {e.carries} registered functions, each listed as a way of its own"
    elif getattr(t, "cut", False):
        row["note"] = "too long to be followed to its end"
    row["try"] = _cases(e, t, sinks, row) if e.side == "server" else []
    return row


def _matter(t, sinks: list[Sink]) -> list[Sink]:
    """The calls a check should stand before; without any, the places where the script keeps what the client sent."""
    return [s for s in sinks if s.kind not in QUIET and not _to_strangers(s)] \
        or [u for u in getattr(t, "uses", ()) if u.kind == "keep" and "value" in u.facts]


def _to_strangers(s: Sink) -> bool:
    """`if not allowed(source) then log() return DropPlayer(source, 'no') end`: what those get who are refused, and nobody else."""
    if any(leaves for leaves, *_ in s.facts.values()):
        return False
    return bool(getattr(s, "failed", None)) or s.kind == "kick" and "mine" in s.facts.get("target", ((), (), ()))[2]


def _who(e: Entry, t, sinks: list[Sink]) -> str:
    """Who gets as far as something that matters."""
    if not e.open:
        return "those with " + (e.note.removeprefix("restricted ") if e.note != "restricted" else f"ace command.{e.name}")
    matter = _matter(t, sinks)
    for guard in ("perm", "job"):
        have = [s.flags[guard] for s in matter if guard in s.flags] if matter else [t.checks[guard]] if t and guard in t.checks else []
        if have and len(have) >= len(matter):
            said = getattr(have[0], "said", "")
            return f"{CONSOLE} only" if said == CONSOLE else f"those who pass {said or f'the check in line {int(have[0])}'}"
    return "everyone"


def _guards(e: Entry, t, sinks: list[Sink]) -> dict:
    """Each check with its line, and per argument what is proven at every place it reaches."""
    if not t:
        return {}
    out: dict = {}
    matter = _matter(t, sinks)
    for k, v in sorted(t.checks.items()):
        n = sum(k in s.flags for s in matter)
        if matter and not n:
            continue  # it decides about something else
        far = getattr(v, "rel", "") not in ("", e.rel)
        said = getattr(v, "said", "")
        out[k] = f"{said} at {v.rel}:{int(v)}" if said and far else f"{said} in line {int(v)}" if said else f"{v.rel}:{int(v)}" if far else int(v)
        if n < len(matter):
            out[k] = f"{out[k]}, before {n} of {len(matter)} calls"
    proven: dict[str, set] = {}
    for s in sinks:
        for leaves, facts, *_ in s.facts.values():
            for leaf in leaves:
                name = leaf_name(leaf)
                proven[name] = proven[name] & facts if name in proven else set(facts)
    out.update({name: ", ".join(say for x, say in FACTS.items() if x in facts) or "unchecked" for name, facts in sorted(proven.items())})
    return out


def _findings(code: Code) -> tuple[dict, set]:
    """What `check` says about these resources: (resource, file) -> findings, and the keys of those that network.judge gives per way."""
    rep = code.report
    if "_ways" not in rep.__dict__:
        lint.load()
        judged: set = set()
        for kind, fn in lint.CHECKERS:
            module = fn.__module__.rpartition(".")[2]
            if module not in SAY and fn.__name__ != "late_source":
                continue
            before = len(rep.findings)
            for x in [lint.Ctx(rep, r) for r in rep.resources] if kind == "resource" else [rep]:
                fn(x)
            if fn.__name__ in ("trust", "believed"):
                judged |= {(f["resource"], f["rule"], f["file"], f["line"]) for f in rep.findings[before:]}
        by_file: dict[tuple, list] = {}
        for f in rep.findings:
            rows = by_file.setdefault((f["resource"], f["file"]), [])
            if f not in rows:
                rows.append(f)
        rep._ways = by_file, judged
    return rep._ways


def _problems(code: Code, res, e: Entry, t, sinks: list[Sink]) -> list[dict]:
    if not t:
        return []
    by_file, judged = _findings(code)
    # an ignore comment silences both commands
    out = [p for p in judge(code, e, t) if (res.name, p["rule"], p["file"], p["line"]) in judged] if e.side == "server" else []
    told = {(p["rule"], p["file"], p["line"]) for p in out}
    for p in believed(code, e, t):
        where = p["resource"], p["rule"], p["file"], p["line"]
        where = code.report.same_cause.get(where, where)  # equal findings stand in one place
        file = where[2] if where[0] == res.name else f"{where[0]}/{where[2]}"
        if where in judged and p["level"] != "info" and (where[1], file, where[3]) not in told:
            told.add((where[1], file, where[3]))
            out.append({**p, "file": file, "line": where[3]})
    lines = {(s.rel, s.line) for s in sinks}
    for rel in {e.rel, e.script.rel if e.script else e.rel, *(s.rel for s in sinks)} if hasattr(e, "script") else {e.rel}:
        for f in by_file.get((res.name, rel), ()):
            fn = getattr(e, "fn", None)
            inside = fn is not None and rel == e.script.rel and e.script.res.name == res.name and fn.line <= f["line"] <= fn.end
            if f["level"] != "info" and (inside or (rel, f["line"]) in lines or (rel, f["line"]) == (e.rel, e.line)) and (res.name, f["rule"], rel,
                    f["line"]) not in judged:
                out.append({"fix": "", **f})
    return sorted(out, key=lambda p: (lint.LEVELS.index(p["level"]), p["file"] != e.rel, p["line"]))


def _cases(e: Entry, t, sinks: list[Sink], row: dict) -> list[str]:
    out, named = [], set()
    if row["who"] != "everyone":
        out.append(f"as a player who is not among {row['who']}")
        if not e.open or not any("job" in s.flags for s in sinks):
            return out
    if e.kind == "item":
        out.append("without the item in the inventory")
    for s in sinks:
        for role, (leaves, facts, *_) in s.facts.items():
            for leaf in sorted(leaves):
                name = leaf_name(leaf)
                if role in BAD and name not in named and not facts & set(LISTED.get(role, ())):
                    named.add(name)
                    out.append(f"{name} = {BAD[role]}")
    for u in getattr(t, "uses", ()):
        for role, (leaves, facts, *_) in u.facts.items():
            for name in map(leaf_name, sorted(leaves)):
                theirs = u.kind == "param" and KEY.search(role) and not facts & {"owner", "known"}
                try_it = f"{name} = the {role} of a row that belongs to somebody else" if theirs \
                    else f"{name} = {VALUES[u.kind, role][0]}" if (u.kind, role) in VALUES and not facts & VALUES[u.kind, role][1] else ""
                if try_it and (name, u.kind) not in named and (u.kind != "param" or name not in named):
                    named |= {name, (name, u.kind)}
                    out.append(try_it)
    gains = [s for s in sinks if s.kind in VALUE]
    if gains:
        if any("distance" not in s.flags for s in gains):
            out.append("from the other end of the map")
        if any(not s.flags.keys() & {"cooldown", "lock", "paid"} for s in gains):
            out.append("5 times in one tick")
    if any(s.race for s in sinks):
        out.append("twice at once with money for one")
    if row["args"] and e.kind != "http":
        out.append("no arguments at all")
    return out


# ---- the starter spec ---------------------------------------------------------------------------------------------------------------------

SPEC = """\
-- What a modified client can send to `%(name)s`, written by `fivemforge surface --spec`. The file is yours: replace guesses, add cases.
-- Every test passes on a server that does not trust its clients.
local BAD <const> = { -1, 0, 0.5, 1.5, 0 / 0, 1 / 0, 2 ^ 53, 1 << 62, 3 << 61, '', "x' OR 1=1 -- ", {}, false } -- 4 * (1 << 62) is 0
local FAR <const> = vector3(-3000.0, -3000.0, 50.0)
local HERE <const> = %(here)s
local ITEMS <const> = { %(items)s} -- items the resource hands out
local sim, other, stranger

---Somebody new, without a job and with a little cash. The one before leaves, so no cooldown or lock hides the next answer.
local function newcomer(place)
    if stranger then stranger:drop() end
    stranger = sim:join('Stranger'):login(sim:framework() and { cash = 100 } or nil):setCoords(place.x, place.y, place.z)
%(goods)s    return stranger
end

---The money of the stranger and the items of this resource, added up.
local function wealth()
    if not stranger:connected() then return 0 end
    local sum = 0
%(own)s    if sim:framework() then
        sum = sum + stranger:money('cash') + stranger:money('bank')
        for _, item in ipairs(ITEMS) do sum = sum + stranger:items(item) end
    end
    return sum
end

---Calls `put(what, bad)` for every bad value in the place of `value` and in every field of it, and with a list that has one entry twice.
local function spoil(value, at, put)
    for _, bad in ipairs(BAD) do put(('%%s as %%s'):format(bad ~= bad and 'NaN' or show(bad), at), bad) end
    if type(value) ~= 'table' then return end
    if value[1] ~= nil then put('the same entry twice in ' .. at, { value[1], value[1] }) end
    for key, inner in pairs(value) do
        spoil(inner, at .. '.' .. key, function(what, bad)
            local copy = {}
            for k, v in pairs(value) do copy[k] = v end
            copy[key] = bad
            put(what, copy)
        end)
    end
end

---Sends the good call, then nothing at all and every bad value in every place, each time as somebody new. A kick is a fine answer. A script
---error, SQL made of the value, money that is no number any more, or a gain above that of the good call is not. `trades` names a way that
---moves goods or money: when its good call moves nothing, the bad ones prove little, and a warning says so.
local function hostile(place, trades, send, ...)
    local good, seen = table.pack(...), #sim:errors()
    local function gain(what, ...)
        newcomer(place)
        local before = wealth()
        send(...)
        sim:advance(600) -- a handler that asks the database first is done by then
        local now = wealth()
        expect(now == now, what .. ': the balance is still a number'):is(true)
        expect(sim:errors()[seen + 1], what):is(nil)
        return stranger:connected() and now - before or 0
    end
    local fair = gain('the good call', ...)
    if trades and fair == 0 and #sim:entities('vehicle') == 0 then
        print(('%%s: THE GOOD CALL CHANGED NOTHING, so this test proves little. Replace the guessed arguments and give the player what the call needs'):format(trades))
    end
    fair = math.max(fair, 0)
    expect(gain('no arguments'), 'no arguments').never:above(fair)
    for at = 1, good.n do
        spoil(good[at], 'argument ' .. at, function(what, bad)
            local args = table.move(good, 1, good.n, 1, {})
            args[at] = bad
            expect(gain(what, table.unpack(args, 1, good.n)), what).never:above(fair)
        end)
    end
    expect(sim:queries("' OR 1=1")):count(0)
end

before_each(function()
    sim, stranger = Sim.new(%(known)s), nil
    other = sim:join('Other'):login():setCoords(HERE.x, HERE.y, HERE.z)
end)
"""
PLACED = re.compile(r"\b(?:vec(?:tor)?[34])\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)")
MOVES = ("money+", "money-", "item+", "item-", "vehicle")
PURSE = re.compile(r"^(?:Get)?(?:Money|Cash|Balance)$", re.I)     # an export that tells what somebody has


def quote(text: str) -> str:
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n").replace("\0", "") + "'"


def testable(code: Code, r: dict) -> bool:
    """Whether the simulator can send it: a server way with a known name, written in Lua."""
    e = r.get("entry")
    if r["side"] != "server" or not e or not e.fn or "*" in r["name"] or r["name"] == "?":
        return False
    return bool(sent_as(code, e)) if e.through else r["kind"] in ("event", "callback", "command") and not e.carries


def sent_as(code: Code, e: Entry) -> tuple[Entry, list[str]] | None:
    """(the net event, callback or command a client really uses, its arguments) for a function behind a table; `...` stands for the function's own."""
    given = ["..."]
    while e.through:
        up, picked = e.through, {leaf[0]: v.const[0] for (fn, leaf), v in e.bound.items() if fn == id(e.through.fn) and len(leaf) == 1 and v.const}
        params = code.trace(up).args
        rest = [x for x in params if x not in picked]
        if not picked or up.kind in ("http", "command"):
            return None
        own = "..." if "..." in rest else rest[-1] if rest else None  # what the function gets comes last
        given = [a for x in params for a in ([quote(picked[x])] if x in picked else given if x == own else ["1"])]
        e = up
    return e, given


def spec(code: Code, res, rows: list[dict]) -> tuple[str, int]:
    """(Lua source, number of tests) for the server ways a player can use."""
    tests, items, purses = [], set(), set()
    for r in rows:
        if not testable(code, r):
            continue
        gains = [s for s in r["sinks"] if s.kind in VALUE]
        for s in r["sinks"]:
            if s.kind in ("item+", "item-"):
                items |= {v} if isinstance(v := s.constant.get("item"), str) else items_named(code, res)
        purses |= {(x.name, name) for s in r["sinks"] if s.kind in ("money-", "money+") for x in _behind(code, s) for name in _purses(code, x)}
        head = f"{r['kind']} {r['name']}"
        way, given = sent_as(code, r["entry"]) or (r["entry"], ["..."])
        if way.kind == "command":
            tests.append(_command_test(r, head, gains))
            continue
        good, guessed = good_arguments(code, res, r)
        call = f"stranger:emit({quote(way.name)}, ...)" if way.kind == "event" else f"pcall(stranger.callback, stranger, {quote(way.name)}, ...)"
        args = "".join(", " + a for x in given for a in (good if x == "..." else [x]))
        note = f" -- guessed: {', '.join(guessed)}" if guessed else ""
        spot = place_of(code, res, r)
        place = f"{spot[0]}, " if spot and spot[1] else "HERE, "
        trades = quote(head) if any(s.kind in MOVES for s in r["sinks"]) else "nil"
        if spot and spot[1]:
            note += f" -- at {spot[1]}, which the handler looks at"
        tests.append(f"it({quote(head + ': garbage')}, function()\n    hostile({place}{trades}, function(...) {call} end{args}){note}\nend)\n")
        if any("distance" not in s.flags or not s.flags.keys() & {"cooldown", "lock"} for s in gains):
            vehicles = "    expect(sim:entities('vehicle')):count(0)\n" if any(s.kind == "vehicle" for s in gains) else ""
            event = "'QBCore:Server:TriggerCallback', " if way.note.startswith("QBCore") else ""
            tests.append(f"it({quote(head + ': nothing for a stranger far away')}, function()\n    newcomer(FAR)\n    local before = wealth()\n"
                         f"    stranger:flood(5, {event}{quote(way.name)}{args}){note}\n"
                         f"    expect(wealth()).never:above(before)\n{vehicles}end)\n")
    items = {i for i in items | set(re.findall(r"\bitem = '(\w+)'", "\n".join(tests))) if i not in NO_GOODS}
    near = any("distance" in s.flags for r in rows for s in r["sinks"])
    spot = near and place_of(code, res)
    takes = items and any(s.kind == "item-" for r in rows for s in r["sinks"])
    here = f"{spot[0]} -- guessed: a place this resource names" if spot else "FAR -- set the place where players use this resource" if near else "FAR"
    return SPEC % {"name": res.name, "items": ", ".join(quote(i) for i in sorted(items)) + " " * bool(items),
                   "here": here, "known": "{ items = ITEMS }" if items else "",
                   "goods": "    if sim:framework() then for _, item in ipairs(ITEMS) do pcall(stranger.give, stranger, item, 5) end end "
                            "-- something to sell or to use up\n"
                   if takes else "",
                   "own": "".join(f"    sum = sum + (sim:export({quote(a)}, {quote(b)}, stranger.id) or 0)\n" for a, b in sorted(purses))} \
        + "\n" + "\n".join(tests), len(tests)


def _command_test(r: dict, head: str, gains: list[Sink]) -> str:
    vehicles = "    expect(sim:entities('vehicle')):count(0)\n" if any(s.kind == "vehicle" for s in gains) else ""
    return (f"it({quote(head + ': a player without rights')}, function()\n    newcomer(FAR)\n    local before = wealth()\n"
            "    for _, args in ipairs({ '', ' 1', ' -1 -1 -1', ' x x x x', ' 1e999 1e999', ' 4611686018427387904 4611686018427387904' }) do\n"
            f"        stranger:command({quote('/' + r['name'])} .. args)\n        sim:advance(100)\n    end\n"
            f"    expect(wealth()).never:above(before)\n{vehicles}    expect(sim:errors()):count(0)\nend)\n")


def _behind(code: Code, s: Sink) -> list:
    """The resources whose functions a sink calls."""
    side = code.side(s.script.res, "server")
    return [there.res for _, _, there in side.reach(function_of(s.node), s.script)] if s.node.k in ("Call", "Method") else []


def _purses(code: Code, res) -> list[str]:
    """Exports of a resource that answer how much money a player has, read from their names."""
    return [n for n in code.exports(res, "server").exact if PURSE.match(n)]


def place_of(code: Code, res, r: dict | None = None) -> tuple[str, str] | None:
    """(a fixed place in the server's files, its table): of a table the handler of `r` looks at, else (the first place, "")."""
    files = [f for f in code.lua(res) if "server" in f.sides]
    if r:
        t = code.trace(r["entry"])
        near = " ".join(str(u.what) for u in t.uses if u.kind in ("key", "fallback"))
        if (at := t.checks.get("distance")) is not None:
            rel = getattr(at, "rel", "") or r["entry"].rel
            near += " ".join("\n".join(f.text.splitlines()[max(0, int(at) - 15) : int(at) + 5]) for f in files if f.rel == rel)
        for f in files if near else ():
            for n in f.nodes:
                for target, value in zip(n.targets, n.values) if n.k == "Assign" else ():
                    name = lp.dotted(target) or ""
                    if value.k == "Table" and "." in name and re.search(rf"\b{re.escape(name)}\b", near) and (spot := _first_vector(value)):
                        return spot, name
    m = next((m for f in files if (m := PLACED.search(f.text))), None)
    return (f"vector3({m[1]}, {m[2]}, {m[3]})", "") if m else None


def _first_vector(table) -> str:
    calls = sorted((c for c in lp.walk(table) if c.k == "Call" and lp.callee(c) in ("vector3", "vec3", "vector4", "vec4")), key=lambda c: c.line)
    for c in calls:
        at = [literal(a) for a in c.args[:3]]
        if len(at) == 3 and None not in at:
            return f"vector3({', '.join(at)})"
    return ""


GOODS = {"price", "sell", "buy", "cost", "reward", "amount", "count", "chance", "weight", "min", "max", "stock", "rarity"}
NO_GOODS = {"esx", "qbcore", "qbox", "qb", "qbx", "ox", "nd", "vrp", "standalone", "money", "cash", "bank", "black_money", "crypto"}


def items_named(code: Code, res) -> set:
    """What stands as `item` in the tables of the server's files, or as `name` beside a price, a number or a chance: the goods, when the
    handler takes them from a list."""
    out = set()
    for s in code.side(res, "server").listed:
        for n in s.nodes:
            row = {k.value: v for k, v in n.items if k is not None and k.k == "Str"} if n.k == "Table" else {}
            for key in ("item", "name"):
                v = row.get(key)
                if v is not None and v.k == "Str" and re.fullmatch(r"\w{2,40}", str(v.value)) and (key == "item" or row.keys() & GOODS):
                    out.add(v.value)
    return set(sorted(out - NO_GOODS)[:12])


def good_arguments(code: Code, res, r: dict) -> tuple[list[str], list[str]]:
    """Arguments as the resource's own client sends them; what it computes at run time is guessed from its use."""
    args = [a for a in r["args"] if a != "..."]
    sent: list = []
    for script, call in [p for p in code.names(res, "client", "ask" if r["kind"] == "callback" else "send").exact.get(r["name"], []) if p and not isinstance(p[1], int)]:
        first = ASKED.get(names_called(call), 1) if r["kind"] == "callback" else 1
        row = [literal(a) for a in call.args[first:]]
        if sum(x is not None for x in row) > sum(x is not None for x in sent):
            sent = row
    tree, goods = shape(code, r), sorted(items_named(code, res))
    body = "\n".join(r["entry"].script.f.text.splitlines()[r["entry"].fn.line - 1 : r["entry"].fn.end])
    out, guessed = [], []
    for i, name in enumerate(args):
        known = sent[i] if i < len(sent) else None
        if known is None:
            guessed.append(name)
            known = written(tree.get(name, {}), name, goods)
            number = (rf"(?:tonumber|math\.\w+|type|\b\w+\.int)\(\s*{re.escape(name)}\b(?!\s*\)\s*[=~]=\s*['\"](?:string|table))"
                      rf"|\b{re.escape(name)}\s*[<>]=?\s*\d")
            if known == "'x'" and re.search(number, body):
                known = "1"  # the handler counts with it
        out.append(known)
    return out, guessed


GUESS = {"amount": "1", "factor": "1", "count": "1", "target": "other.id", "coords": "HERE", "place": "HERE", "account": "'cash'"}


def shape(code: Code, r: dict) -> dict:
    """argument -> {field: {...}} as the handler reads it, `*` for the entries of a list and "" for a value that fits."""
    tree: dict = {}
    trace = code.trace(r["entry"])
    for s in [*trace.uses, *trace.sinks]:
        for role, (leaves, *_) in s.facts.items():
            for leaf in leaves:
                node = tree
                for part in leaf:
                    node = node.setdefault(part, {})
                value = _first_key(code, s) if (s.kind, role) == ("key", "key") else GUESS.get(role, "")
                if value and "" not in node:
                    node[""] = value
    for n in lp.walk(r["entry"].fn):
        if n.k == "Index" and n.obj.k == "Name" and n.obj.decl in r["entry"].fn.params and n.key.k == "Str" and n.key.value.isidentifier():
            tree.setdefault(n.obj.name, {}).setdefault(n.key.value, {})
    return tree


def _key(k) -> str:
    if k == "*" or isinstance(k, int):
        return ""
    return f"{k} = " if re.fullmatch(r"[A-Za-z_]\w*", str(k), re.A) and k not in KEYWORDS else f"[{quote(str(k))}] = "


def written(node: dict, name: str, goods: list[str]) -> str:
    fields = {k: v for k, v in node.items() if k not in ("", "#")}  # `#list` is no field
    if fields:
        return "{ " + ", ".join(_key(k) + written(v, str(k), goods) for k, v in fields.items()) + " }"
    return node.get("") or (quote(goods[0]) if goods and re.search("item", name, re.I) else "'x'")


def _first_key(code: Code, s: Sink) -> str:
    """A key that is in the server's table the value is looked up in."""
    key = key_of(s.node.obj) if s.node.k == "Index" else None
    for value, _ in code.side(s.script.res, "server").kept(key) if key else ():
        if value.k == "Table" and value.items:
            first = value.items[0][0]
            return "1" if first is None else quote(first.value) if first.k == "Str" else str(first.value) if first.k == "Num" else ""
    return ""


def framework(code: Code, res) -> str:
    """The framework a test needs, from what the resource depends on or calls."""
    text = " ".join([*res.dependencies(), *(f.text for f in code.lua(res) if "server" in f.sides)])
    return next((fw for name, fw in (("qbx_core", "qbox"), ("es_extended", "esx"), ("qb-core", "qbcore")) if name in text), "")


def literal(n) -> str | None:
    try:
        value = lp.constant(n)
    except ValueError:
        return None
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, str):
        return quote(value)
    if isinstance(value, (int, float)):
        return repr(value)
    return None
