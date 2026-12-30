"""What the drive of drive.py saw, as findings: one per cause, with the call that shows it, and what could not be called."""
from __future__ import annotations

import re

from . import lint, natives, repair, simrun, staging, verdict
from .drive import guess
from .drive import plan as calls_of
from .flow import Code
from .lint import Ctx, rank
from .server import quote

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
        message = AT.sub(lambda m, res=res: f"{m[2]}:{m[3]}" if m[1] == res else f"{m[1]}/{m[2]}:{m[3]}", x["message"])
        message = re.sub(r"^error during NUI callback \S+: ", "", message)
        message = _with_name(re.sub(rf"^{re.escape(file)}:{line}: ", "", message) if file else message)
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


def _with_name(message: str) -> str:
    """`native 000000002f7a49e6: ...`, as the server prints it, with the name a person knows."""
    def name(m):
        known = next((v for k, v in natives.index()["by_hash"].items() if int(k, 16) == int(m[1], 16)), None)
        return f"{known}:" if known else m[0]
    return re.sub(r"\bnative ([0-9a-f]{16}):", name, message)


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
    said = f"{message.rstrip('.')}. Seen with {first['way']} ({first['with']}) by {first['who']}"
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


ONLY_THE_GAME = ["maps, models, pictures, sounds, collisions, the look of pages: only the game shows them"]
LIMIT = 20_000_000  # instructions without a Wait: about a second of a server; more is a loop that a caller made endless


def driving(plan: dict, found: list) -> tuple:
    code = Code(found, plan["resources"])
    return code, calls_of(code, found)


def driven(a, checked, found: list) -> dict:
    """Runs the resources of a check and puts what happened into its report. Returns what was called and what was not."""
    _, mine, plan = staging.plan(a.path, getattr(a, "lib", []), getattr(a, "framework", None))
    code, way = driving(plan, mine)
    raw = simrun.run({"mode": "boot", **staging.world(plan, set()), "targets": {r.name: True for r in mine}, "players": 1, "run": 3000, "login": bool(plan["framework"]),
                      "drive": way, "limit": LIMIT}, 300)
    report(raw.get("drive") or {}, checked, found)
    left = unknown(code, mine, raw.get("drive") or {})
    return {**({"framework": plan["framework"]} if plan["framework"] else {}), **summary(raw.get("drive") or {}, False),
            **({"not_called_at_all": ", ".join(left)} if left else {}), **({"dependencies_not_found": plan["missing"]} if plan["missing"] else {})}


def answer(a, raw: dict, found: list, plan: dict, code: Code, lacking: list[dict]) -> dict:
    checked = lint.Report(found, plan["resources"])
    lint.load()
    rows, full = report(raw.get("drive") or {}, checked, found), getattr(a, "full", True)
    repair.identify(rows, {r.name: r.path for r in found})
    rows = rank.judge(rows)
    errors = sum(f["level"] == "error" for f in rows)
    calm = "nothing went wrong" if (raw.get("drive") or {}).get("left") else "everything was called and nothing went wrong"
    out = {"ok": not errors and not lacking, "says": rank.in_words(rows) if rows else calm,
           **({"framework": plan["framework"]} if plan["framework"] else {}), "called": summary(raw.get("drive") or {}, full),
           "findings": [verdict.row(f, len(found) > 1) for f in (rows if full else rows[:10])]}
    if len(rows) > len(out["findings"]):
        out["more"] = f"{len(rows) - len(out['findings'])} more: --full"
    if lacking:
        out["errors"] = lacking
    if plan["missing"]:
        out["dependencies_not_found"] = plan["missing"]
    not_seen = unknown(code, found, raw.get("drive") or {})
    out["not_checked"] = [*([", ".join(not_seen)] if not_seen else []), *ONLY_THE_GAME]
    where = quote(a.path)
    out["next"] = f"fivemforge check {where} --run" if rows else f"fivemforge check {where}"
    return out
