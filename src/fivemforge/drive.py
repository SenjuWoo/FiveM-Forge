"""What sim/drive.lua has to call, and what it saw, in words.

    rows = ways(code, found)          # every event, callback, command, page callback, item and HTTP handler, with arguments a player would send
    drive = plan(code, found)         # the part of the engine's plan
    observed.report(raw["drive"], ...) # what was seen as findings of `fivemforge check`: rules RUN-...

Arguments come from the resource itself: what its own client sends, the key of the table a value is looked up in, a place out of its config. The
rest is guessed from the name; a guess is told to the reader, because an error it causes may be the guess's.
"""
from __future__ import annotations

import re

from . import luaparse as lp
from .flow import Code
from .flow_scripts import names_called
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
         (r"amount|count|price|quantity|qty|number|index|slot|grade|level|value|money|duration|seconds|^(?:n|i|x|y|z|w|num|time)$", "1"),
         (r"^(?:is|has|can|should)[A-Z_]|state$|status$|toggle|enabled?$|^bool", "true"),
         (r"^(?:hunger|thirst|stress|health|armou?r|fuel|percent)", "50"),
         (r"^(?:data|info|payload|options|settings|args)$", "{}"))
FRAMEWORK = re.compile(r"(?:esx|QBCore|qbx_core|ox|ND)(?::|$)")  # its own events: it sends them itself, with what belongs in them
LOGIN = re.compile(r"(?:^|:)(?:on)?player(?:un)?(?:loaded|load|logout)$", re.I)  # the login of the drive has sent it, together with the data of the player


def guess(name: str) -> str:
    return next((value for pattern, value in GUESS if re.search(pattern, name, re.I)), "'test'")


def ways(code: Code, found) -> list[dict]:
    rows, seen = [], set()
    for res in found:
        for e in code.entries(res):
            kind = "received" if e.kind == "event" and e.side == "client" else e.kind
            if kind not in ("event", "callback", "command", "nui", "item", "http", "received", "statebag") or "*" in e.name or e.name == "?" or e.carries:
                continue
            if kind == "received" and FRAMEWORK.match(e.name) and (LOGIN.search(e.name) or not code.names(res, "server", "send").exact.get(e.name)):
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
    sets = re.compile(rf"""(?:\b(?:state|GlobalState):set\(\s*["']{key}["']\s*,\s*|\b(?:state|GlobalState)\.{key}\s*=\s*)(true|false|-?\d+(?:\.\d+)?|'[^'\n]*'|"[^"\n]*")\s*[,)\n;]""")
    said = next((m[1] for f in code.lua(res) if (m := sets.search(f.text))), None)
    listed = len(e.fn.params) > 2 and _is_table(code.side(e.home.res, e.side), e.fn, e.script, 2)
    return {"bag": whose, "good": said or ("{}" if listed else "true"), "guessed": [] if said else ["value"]}


def _is_table(side, fn: lp.Node, script, n: int, deep: int = 2) -> bool:
    """The function looks into its nth argument, itself or in a function it hands it to: a text there would be an error of the guess."""
    if n >= len(fn.params):
        return False
    for x in lp.walk(fn):
        if x.k != "Name" or x.decl is not fn.params[n]:
            continue
        up = x.up
        if up.k == "Index" and up.obj is x or up.k == "Call" and x in up.args and lp.callee(up) in ("pairs", "ipairs", "next"):
            return True
        if up.k == "Call" and x in up.args and deep:
            at = next(i for i, a in enumerate(up.args) if a is x)
            if any(_is_table(side, body, home, at, deep - 1) for body, home in side.resolve(up.fn, script)):
                return True
    return False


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
    """`{ amount = 'x', plate = 'x' }` with a guess per field, and the place of the player for a table of x, y and z."""
    text = re.sub(r"\{ ((?:[xyzw] = [^{},]+(?:, )?){3,4}) \}", lambda m: "HERE" if {"x", "y", "z"} <= set(re.findall(r"([xyzw]) = ", m[1])) else m[0], text)
    text = re.sub(r"\b(\w+) = 'x'", lambda m: f"{m[1]} = {guess(m[1])}", text)
    return text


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
            at = next((i for i, p in enumerate(row["entry"].fn.params) if p.name == name), 99)
            known = _better(text) if text != "'x'" else "{}" if _is_table(code.side(row["entry"].home.res, "client"), row["entry"].fn, row["entry"].script, at) else guess(name)
        out.append(known)
    if row["entry"].fn.vararg:  # function(...): what the server is seen to send
        if None in sent or not sent:
            guessed.append("its values")
        out += [x if x is not None else "{}" for x in sent[len(names):]]
    return out, guessed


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
