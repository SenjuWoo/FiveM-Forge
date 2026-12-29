"""What sim/drive.lua has to call, and what it saw, in words.

    rows = ways(code, found)          # every event, callback, command, page callback, item and HTTP handler, with arguments a player would send
    drive = plan(code, found)         # the part of the engine's plan
    report(raw["drive"], look_report) # the observations as findings of `fivemforge check`: rules RUN-...

Arguments come from the resource itself: what its own client sends, the key of the table a value is looked up in, a place out of its config. The
rest is guessed from the name; a guess is told to the reader, because an error it causes may be the guess's.
"""
from __future__ import annotations

import re

from . import luaparse as lp
from .flow import Code, names_called
from .lint import Ctx, rank
from .surface import MOVES, PLACED, good_arguments, items_named, literal, place_of, sent_as, shape, written

SECONDS = 60  # of this PC's time for one drive; what is left then is named
SPOTS = 12
CLOSES = re.compile(r"SetNuiFocus\(\s*false")
JOB = re.compile(r"""\bjob(?:\.name|Name)?\s*[=~]=\s*(["'])(\w+)\1""", re.I)
GUESS = ((r"^(?:target|player|playerid|serverid|targetid|other|victim|id|src|to)$", "other.id"),
         (r"net_?id$|^net$|^entity$|vehicle$|^veh$|^car$", "car.net"),
         (r"plate", "'FORGE 01'"),
         (r"coords?$|^pos(?:ition)?$|location$", "HERE"),
         (r"model|hash$", "'adder'"),
         (r"^job", "'police'"),
         (r"amount|count|price|quantity|qty|number|index|slot|grade|level|value|money|duration|seconds|^(?:n|i|x|y|z|num|time)$", "1"),
         (r"^(?:is|has|can|should)[A-Z_]|state$|status$|toggle|enabled?$|^bool", "true"),
         (r"^(?:hunger|thirst|stress|health|armou?r|fuel|percent)", "50"),
         (r"^(?:data|info|payload|options|settings|args)$", "{}"))
FRAMEWORK = re.compile(r"(?:esx|QBCore|qbx_core|ox|ND)(?::|$)")  # its own events: it sends them itself, with what belongs in them


def guess(name: str) -> str:
    return next((value for pattern, value in GUESS if re.search(pattern, name, re.I)), "'test'")


def ways(code: Code, found) -> list[dict]:
    rows, seen = [], set()
    for res in found:
        for e in code.entries(res):
            kind = "received" if e.kind == "event" and e.side == "client" else e.kind
            if kind not in ("event", "callback", "command", "nui", "item", "http", "received", "statebag") or "*" in e.name or e.name == "?" or e.carries:
                continue
            if kind == "received" and FRAMEWORK.match(e.name) and not code.names(res, "server", "send").exact.get(e.name):
                continue
            key = kind, e.side, e.name
            if key in seen:
                continue
            seen.add(key)
            row = _way(code, res, e, kind)
            if row:
                rows.append(row)
    return rows


def _way(code: Code, res, e, kind: str) -> dict | None:
    row = {"kind": kind, "side": e.side, "name": e.name, "resource": res.name, "at": f"@{e.script.res.name if e.script else res.name}/{e.rel}:{e.line}",
           "good": "", "guessed": [], "args": [], "closed": not e.open}
    if not e.fn or kind == "http":
        return row
    if kind == "statebag":
        return {**row, "last": e.fn.end, **_state(code, res, e)}
    row["last"] = e.fn.end
    trace, body = code.trace(e), _body(e)
    if hit := JOB.search(body):
        row["job"] = hit[2]
    given = ["..."]
    if e.through:
        if not (sent := sent_as(code, e)):
            return None
        e_sent, given = sent
        row["name"], row["kind"] = e_sent.name, e_sent.kind
    goods, guessed = arguments(code, res, e, kind)
    row["good"] = ", ".join(a for x in given for a in (goods if x == "..." else [x]))
    names = [a for a in trace.args if a != "..."]
    row["args"] = [n for x in given for n in (names if x == "..." else ["the name"])]
    row["guessed"] = guessed
    if e.side == "server" and (spot := place_of(code, res, {"entry": e})):
        row["spot"] = spot[0]
    if any(s.kind in ("item-", "item+") for s in trace.sinks):
        row["items"] = sorted({v for s in trace.sinks if s.kind == "item-" and isinstance(v := s.constant.get("item"), str)} or items_named(code, res))[:6]
    row["moves"] = any(s.kind in MOVES for s in trace.sinks)
    return row


def _state(code: Code, res, e) -> dict:
    """Whose state the handler of AddStateBagChangeHandler listens to, and a value the resource itself gives this key."""
    bag = e.call.args[1].value if e.call and len(e.call.args) > 1 and e.call.args[1].k == "Str" else ""
    whose = "global" if bag == "global" else "player" if bag.startswith("player") else "entity" if bag.startswith("entity") else ""
    key = re.escape(e.name)
    sets = re.compile(rf"""(?:\bstate:set\(\s*["']{key}["']\s*,\s*|\b(?:state|GlobalState)\.{key}\s*=\s*)(true|false|-?\d+(?:\.\d+)?|'[^'\n]*'|"[^"\n]*")\s*[,)\n;]""")
    said = next((m[1] for f in code.lua(res) if (m := sets.search(f.text))), None)
    return {"bag": whose, "good": said or "true", "guessed": [] if said else ["value"]}


def _body(e) -> str:
    return "\n".join(e.script.f.text.splitlines()[e.fn.line - 1:e.fn.end]) if e.script else ""


def arguments(code: Code, res, e, kind: str) -> tuple[list[str], list[str]]:
    """(the arguments as Lua, the names of those that are a guess)."""
    row = {"entry": e, "name": e.name, "kind": e.kind, "args": code.trace(e).args}
    if kind == "command":
        return _words(code, e)
    if kind == "received":
        return _from_server(code, res, row)
    if kind in ("item", "http"):
        return [], []
    args, guessed = good_arguments(code, res, row)
    names = [a for a in row["args"] if a != "..."]
    if kind == "nui":  # the page sends one object; the second parameter answers
        args, names, guessed = args[:1], names[:1], [n for n in guessed if n in names[:1]]
    return [guess(n) if a == "'x'" and n in guessed else _better(a) for n, a in zip(names, args)], guessed


def _better(text: str) -> str:
    """`{ amount = 'x', plate = 'x' }` with a guess per field, and x, y and z of a place as numbers with a point."""
    text = re.sub(r"\b(\w+) = 'x'", lambda m: f"{m[1]} = {guess(m[1])}", text)
    return re.sub(r"\b([xyzw]) = 1\b(?!\.)", r"\1 = 1.0", text) if all(f"{k} = 1" in text for k in "xyz") else text


def _from_server(code: Code, res, row: dict) -> tuple[list[str], list[str]]:
    sent: list = []
    for spot in code.names(res, "server", "send").exact.get(row["name"], []):
        if spot and not isinstance(spot[1], int):
            args = [literal(a) for a in spot[1].args[2:]]
            if sum(x is not None for x in args) >= sum(x is not None for x in sent):
                sent = args
    names, tree = [a for a in row["args"] if a != "..."], shape(code, row)
    out, guessed = [], []
    for i, name in enumerate(names):
        known = sent[i] if i < len(sent) else None
        if known is None:
            guessed.append(name)
            text = written(tree.get(name, {}), name, [])
            known = guess(name) if text == "'x'" else _better(text)
        out.append(known)
    return out, guessed + (["its values"] if row["entry"].fn.vararg and not sent else [])


def _words(code: Code, e) -> tuple[list[str], list[str]]:
    """The words behind a command: from the parameters it declares (lib.addCommand, ESX, QBCore) or from args[1], args[2] in its body."""
    declared = next((v for a in e.call.args if a.k == "Table" for k, v in a.items if k is not None and k.k == "Str" and k.value in ("params", "arguments")
                     and v.k == "Table"), None)
    if declared is None and names_called(e.call) == "QBCore.Commands.Add" and len(e.call.args) > 2 and e.call.args[2].k == "Table":
        declared = e.call.args[2]
    out, guessed = [], []
    for _, row in declared.items if declared is not None else ():
        if row.k != "Table":
            continue
        said = {k.value: literal(v) for k, v in row.items if k is not None and k.k == "Str"}
        name, kind = (said.get("name") or "''").strip("'"), (said.get("type") or "''").strip("'")
        value = "other.id" if kind in ("playerId", "player", "playerId?") else "1" if kind == "number" else guess(name)
        out.append(value if value not in ("HERE", "{}", "car.net", "true") else "1")
        guessed.append(name)
    if out:
        return out, guessed
    called: dict[int, str] = {}  # place -> the name its value gets
    numbers, last = set(), 0
    for n in lp.walk(e.fn):
        if n.k == "Index" and n.key.k == "Num" and lp.dotted(n.obj) in ("args", "arguments") and 0 < n.key.value <= 6:
            last = max(last, int(n.key.value))
        pairs = zip([d.name for d in n.decls], n.values) if n.k == "Local" and n.decls else zip([t.name for t in n.targets if t.k == "Name"], n.values) if n.k == "Assign" else ()
        for name, value in pairs:
            for x in lp.walk(value):
                if x.k == "Index" and x.key.k == "Num" and lp.dotted(x.obj) in ("args", "arguments"):
                    called.setdefault(int(x.key.value), name)
        if n.k == "Call" and lp.callee(n) == "tonumber" and n.args and n.args[0].k == "Index" and n.args[0].key.k == "Num":
            numbers.add(int(n.args[0].key.value))
    for i in range(1, last + 1):
        value = guess(called.get(i, "?"))
        out.append("other.id" if value == "other.id" else "1" if i in numbers or not value.startswith("'") else value)
        guessed.append(called.get(i, f"word {i}"))
    return out, guessed


def spots(code: Code, found) -> list[str]:
    """Places the resources name, the first of each table before the others."""
    out: dict[str, None] = {}
    for res in found:
        for f in code.lua(res):
            for m in PLACED.finditer(f.text):
                x, y, z = map(float, m.groups())
                if abs(x) + abs(y) > 1 and not any(abs(x - a) + abs(y - b) < 8 for a, b, _ in map(_numbers, out)):
                    out[f"vector3({x}, {y}, {z})"] = None
    return list(out)[:SPOTS]


def _numbers(text: str) -> tuple:
    return tuple(map(float, re.findall(r"-?\d+\.?\d*", text.split("(", 1)[1])))


def plan(code: Code, found, seconds: float = SECONDS) -> dict:
    rows = ways(code, found)
    closes = {r.name: any(CLOSES.search(f.text) for f in code.lua(r)) for r in found}
    return {"seconds": seconds, "ways": rows, "spots": spots(code, found), "closes": closes, "items": [w["name"] for w in rows if w["kind"] == "item"]}


# ---- what was seen, as findings --------------------------------------------------------------------------------------------------------------

RULE = {"error": "RUN-ERROR", "sql": "RUN-SQL", "endless": "RUN-ENDLESS", "silent": "RUN-SILENT", "money": "RUN-MONEY", "free": "RUN-FREE",
        "theirs": "RUN-THEIRS", "broke": "RUN-BROKE", "focus": "RUN-FOCUS", "stuck": "RUN-STUCK", "loops": "RUN-LOOPS", "entities": "RUN-LEFT", "warn": "RUN-WARNING"}
AT = re.compile(r"@([\w\-]+)/([^\s:'\"]+):(\d+)")
FIX = {"RUN-SILENT": "answer on every way out, also when something is wrong", "RUN-MONEY": "take the amount from a table of the server and refuse what is not in it",
       "RUN-FREE": "ask on the server for what the player has to do or give first, how near he is, and how often he may",
       "RUN-THEIRS": "work with `source`; another player only after a check of the job, the rights and the distance",
       "RUN-BROKE": "refuse numbers that are NaN, below 1 or not whole before anything is counted with them",
       "RUN-FOCUS": "a RegisterNUICallback for closing that calls SetNuiFocus(false, false), and Escape in the page that calls it",
       "RUN-STUCK": "undo it on every way out: FreezeEntityPosition(ped, false), SetEntityVisible(ped, true), DoScreenFadeIn(500)",
       "RUN-LOOPS": "leave the loop when it is not needed (`while open do`), and start it only when none runs",
       "RUN-LEFT": "delete them in onResourceStop",
       "RUN-ENDLESS": "a Wait in the loop, and a highest number for how often it runs"}


def report(seen: dict, checked, found) -> list[dict]:
    """The observations as findings in the report of a check, one per cause; a finding of the rules at the same line learns that it happened."""
    names = {r.name: r for r in found}
    rows: dict[tuple, dict] = {}
    for x in seen.get("findings") or []:
        res, file, line = _place(x, names)
        if not res:
            continue
        message = AT.sub(lambda m: f"{m[2]}:{m[3]}" if m[1] == res else f"{m[1]}/{m[2]}:{m[3]}", x["message"])
        message = re.sub(rf"^{re.escape(file)}:{line}: ", "", message) if file else message
        rule, hostile = RULE[x["what"]], x["who"] in HOSTILE
        part = ("hostile" if hostile else re.sub(r"\d+", "#", message)) if rule in ("RUN-ERROR", "RUN-SQL") else message if rule == "RUN-WARNING" else x["way"]
        rows.setdefault((rule, res, file, line, part), {"rule": rule, "resource": res, "file": file, "line": line, "message": message, "calls": []})["calls"].append(x)
    usual = {key[1:4] for key in rows if key[0] in ("RUN-ERROR", "RUN-SQL") and key[4] != "hostile"}
    out = []
    for key, f in rows.items():
        if key[4] == "hostile" and key[1:4] in usual:
            continue  # the line fails for players too
        level, said, sure = _said(f)
        if twins := _twins(checked, f):
            call = f["calls"][0]
            for twin in twins if sure or level != "info" else ():
                twin["proven"] = True
                twin.setdefault("ran", f"it happened when it was run, with {call['way']} ({call['with']}): {f['message']}")
            continue
        before = len(checked.findings)
        Ctx(checked, names[f["resource"]]).report(f["rule"], f["file"], f["line"], said, FIX.get(f["rule"], "") or _fix(f["message"], f["rule"]), level, proven=sure)
        out += checked.findings[before:]
    return out


HOSTILE = ("a cheater", "the internet")
MISTAKES = ("a player who mistypes", "the console")
CRASH = ("RUN-ERROR", "RUN-SQL", "RUN-SILENT")


def _said(f: dict) -> tuple[str, str, bool]:
    """(level, the sentence, whether nothing in it is a guess) of one cause."""
    calls, rule, message = f["calls"], f["rule"], f["message"]
    proper = [c for c in calls if c["who"] not in HOSTILE]
    meant = [c for c in proper if c["who"] not in MISTAKES]
    sure = [c for c in meant if not c.get("guessed")]
    first = (sure or meant or proper or calls)[0]
    if rule in CRASH and not proper:
        values = list(dict.fromkeys(c["with"] for c in calls))
        return "info", (f"{message}: a script error, when a cheater sends {first['way']} with {', '.join(values[:3])}{f' and {len(values) - 3} more' if len(values) > 3 else ''}. "
                        "It stops only his own call; what was done before this line stays half done"), True
    level = {"RUN-LEFT": "info", "RUN-WARNING": "info", "RUN-FOCUS": "warning", "RUN-STUCK": "warning", "RUN-LOOPS": "warning", "RUN-BROKE": "warning", "RUN-SILENT": "warning"}.get(rule, "error")
    if rule in CRASH and not sure or rule == "RUN-FREE" and " money" not in message:
        level = "warning"
    said = f"{message}. Seen with {first['way']} ({first['with']}) by {first['who']}"
    if others := len({c["way"] for c in calls}) - 1:
        said += f", and with {others} more"
    if rule in ("RUN-ERROR", "RUN-SQL") and meant and all(c["who"] == "the page" and c["with"] == "{}" for c in meant):
        return "info", said + ": the page of the resource itself would send more than that", True
    if rule not in CRASH or not meant or sure:
        return level, said, True
    said += f"; {', '.join(first['guessed'][:3])} {'is' if len(first['guessed']) == 1 else 'are'} a guess of the forge"
    if rule != "RUN-SILENT" and all(any(guess(n) in NO_IDEA for n in c["guessed"]) or c["way"].startswith(("client event", "state")) for c in meant):
        return "info", f"{said}: with the values the resource really sends it may be right", False
    return level, f"{said}: look whether a player can send that", False


NO_IDEA = ("'test'", "{}")  # what guess() gives for a name that says nothing


PROVES = {"RUN-MONEY": "CLIENT-AMOUNT CLIENT-PRICE CLIENT-ITEM CLIENT-TABLE CLIENT-CART CLIENT-WRAP REWARD-UNLIMITED", "RUN-FREE": "REWARD-OPEN REWARD-UNLIMITED",
          "RUN-THEIRS": "CLIENT-TARGET", "RUN-BROKE": "CLIENT-NAN CLIENT-AMOUNT", "RUN-ENDLESS": "CLIENT-LOOP LOOP-NO-WAIT", "RUN-SILENT": "NUI-ANSWER CALLBACK-SILENT",
          "RUN-FOCUS": "NUI-FOCUS NUI-ESCAPE", "RUN-LOOPS": "THREAD-PILE HANDLER-PILE", "RUN-LEFT": "CLEANUP"}  # what was seen -> the rules that had said so
ANYWHERE = ("RUN-FOCUS", "RUN-LEFT")


def _twins(checked, f: dict) -> list[dict]:
    """The findings of the rules that say the same: at this line for an error, else of the fitting rule inside the same handler."""
    here = [x for x in checked.findings if x["resource"] == f["resource"] and not x["rule"].startswith("RUN-")]
    if f["rule"] in ("RUN-ERROR", "RUN-SQL"):
        return [x for x in here if (x["file"], x["line"]) == (f["file"], f["line"]) and rank.why(x) not in ("exploit", "tidy")][:1]
    last = max((c.get("last") or 0 for c in f["calls"]), default=0)
    return [x for x in here if x["rule"] in PROVES.get(f["rule"], "").split() and (f["rule"] in ANYWHERE or x["file"] == f["file"] and f["line"] <= x["line"] <= last)]


def _place(x: dict, names: dict) -> tuple[str, str, int]:
    """The first line of the resources under test in the message, else in the trace, else where the way is registered."""
    for text in (x["message"] if x["what"] in ("error", "sql", "endless") else "", x.get("trace") or "", str(x.get("where") or ""), x.get("at") or ""):
        for m in AT.finditer(text):
            if m[1] in names:
                return m[1], m[2], int(m[3])
    res = str(x.get("where") or "").partition("@")[0]
    return (res, "", 0) if res in names else (next(iter(names)), "", 0) if x["what"] == "stuck" else ("", "", 0)


HINTS = ((r"before the model was loaded", "RequestModel(model), then wait until HasModelLoaded(model), then create it"),
         (r"is a float and got the integer", "write the number with .0"),
         (r"is a whole number and got the float", "math.floor(...) or //"),
         (r"attempt to (?:index|call|perform arithmetic on|compare).*nil value(?: \((?:local|global|field|upvalue|method) '([\w?]+)'\))?", "ask `if not {} then return end` before this line"),
         (r"attempt to compare", "make both sides numbers with tonumber and refuse what is none"),
         (r"No such export|has no export", "the export is called something else, or its resource starts later: name it under dependencies"),
         (r"no such table|no such column|doesn't exist", "the .sql file of the resource creates it, or the name differs"))


def _fix(message: str, rule: str) -> str:
    for pattern, fix in HINTS:
        if m := re.search(pattern, message):
            name = m[1] if m.groups() else None
            return fix.format(name) if name and name != "?" else fix.format("the value") if "{}" in fix else fix
    if rule == "RUN-WARNING":
        return ""
    return 'the error and its causes: fivemforge explain "' + message.split("\n")[0][:80].replace('"', "'") + '"'


def summary(seen: dict, complete: bool) -> dict:
    """{"events": "12 of 12 called"} and what was left."""
    names = {"event": "server events", "callback": "server callbacks", "command": "commands", "nui": "page callbacks", "received": "client events", "item": "usable items", "statebag": "state bag handlers",
             "http": "HTTP handlers", "place": "places", "key": "keys", "option": "target options"}
    out = {names[k]: f"{v['called']} of {v['total']}" for k, v in (seen.get("ways") or {}).items() if k in names}
    left = seen.get("left") or []
    return {"calls": seen.get("calls", 0), **out, **({"not_called": left if complete else left[:8] + ([f"{len(left) - 8} more"] if len(left) > 8 else [])} if left else {})}


def unknown(code: Code, found, seen: dict) -> list[str]:
    """What no drive can use, by kind and number, and calls into resources that are not on this PC."""
    rows = {"exports": 0, "ways with a name made at run time": 0, "JavaScript and C# scripts": 0}
    for res in found:
        for e in code.entries(res):
            rows["ways with a name made at run time"] += "*" in e.name or e.name == "?"
        rows["exports"] += sum(len(code.exports(res, side).exact) for side in ("server", "client"))
        rows["JavaScript and C# scripts"] += len(list(code.foreign(res)))
    lacks = [f"what {', '.join(sorted(names))} of {res} does: {res} is not on this PC" for res, names in (seen.get("lacks") or {}).items() if names]
    return [f"{n} {what}" for what, n in rows.items() if n] + lacks

