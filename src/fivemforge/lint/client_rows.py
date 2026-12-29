"""Rows, lists, keys and places a client picks."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow_scripts import function_of, key_of, names_called
from ..server import cfg, is_server
from ..taint_calls import CLOCK, COUNT, LIMIT, LOOSE, classify, meaning
from ..taint_values import last_of
from . import rule
from .client_way import GAIN, Way, _mentions, _spot, assigned, cleared, exact_of, first_of, line_of, names_of, place, table_of
from .network import GOOD, spoken, staff

rule("CLIENT-ROW", "warning", "A client picks a row of the database and nobody asks whose it is",
     "Ids are counted up, so all of them can be tried. That a row was found or changed does not say that it belongs to the sender.")
rule("CLIENT-RIGHT", "error", "A client changes who may do what",
     "A role, a rank or an entry in the list of admins is written with a value of the sender, and nothing before it asks for the sender's own "
     "right. That the role exists is no permission: ask your own check, or IsPlayerAceAllowed(source, ...), first.")
rule("CLIENT-CART", "warning", "The same line twice in a client's list passes a check that looks at one line at a time",
     "Two lines with the last piece each are fine on their own. Add the counts up per item before the comparison, or refuse repeats.")
rule("CLIENT-KEY", "warning", "What may happen only once is remembered under something the client chooses",
     "Another spelling, or a position one metre away, is a new key, so the cooldown or the empty box is new as well.")
rule("CLIENT-SPOT", "warning", "A payout believes the place the client names",
     "Everybody stands next to the point he names himself. The place has to come from a list of the server, or from the entity itself.")
rule("CLIENT-SAVED", "warning", "A client's whole table is stored as it came",
     "Every field in it comes back later as if the server had written it, paid parts included, and its size has no limit. Copy the fields you know.")
rule("CLIENT-PLATE", "warning", "Storage is named after the plate or a state of a vehicle",
     "Whoever drives it can change the plate, and its states as well unless sv_stateBagStrictMode is on. Then it opens another vehicle's storage.")
NUMBER = {"cast", "floored"}   # tags of a value that went through tonumber or math.floor
KEY = re.compile(r"(?:^|_)(?:id|uuid|identifier|owner|citizenid|plate|phone|number|serial)$", re.I)      # columns that say whose row it is
COUNTER = re.compile(r"\bset\s+`?(\w+)`?\s*=\s*(?:greatest\(\s*)?`?\1`?\s*[+-][^,]*(?:,\s*0\s*\))?\s*where\b", re.I)   # likes = likes + 1
STORAGE = re.compile(r"trunk|glove|boot|stash|storage|inventory|locker|cargo", re.I)
HELD = re.compile(r"(?:^|\.)(?:\w*locks?|busy\w*|active\w*|loading|saving|pending|spawning\w*|processing|opening)$", re.I)  # let go after the request
FREELY = re.compile(r"skin|appearance|outfit|cloth|setting|keybind|layout|position|theme|note|draft", re.I)  # a player may choose all of it
THINGS = re.compile(r"list|items|objects|props|furniture|decor|data|placed|coords|pos$", re.I)


# ---- rows of the database --------------------------------------------------------------------------------------------------------------

def rows(w: Way) -> None:
    asked: set = set()  # compared with something of the sender so far; a search in the cache after the statement is too late
    for u in w.t.uses:
        if u.kind == "whose":
            asked |= u.facts["value"][0]
        if u.kind != "param":
            continue
        verb = re.match(r"(update|delete)\b", u.what, re.I)
        ((role, (leaves, facts, _)),) = u.facts.items()
        if not verb or not KEY.search(role) or facts & {"owner", "checked"} or "known" in facts and "row" not in facts \
                or u.flags.keys() & {"perm", "job", "check"} or leaves & asked or COUNTER.search(u.what):
            continue
        where = re.split(r"\bwhere\b", u.what, flags=re.I)
        if len(where) < 2 or not re.search(rf"\b{re.escape(role)}`?\s*(?:=|in\b)", where[-1], re.I):
            continue
        w.add("CLIENT-ROW", place(u), f"{names_of(leaves)} from the client ({w.name}) picks the row in `{table_of(u.what)}` that this "
              f"{verb[1].upper()} changes, and nothing asks whose it is", f"WHERE {role} = ? AND owner = ?, with the sender's own identifier")


RIGHTS = re.compile(r"(?:^|[._])(?:is_?)?(?:player|user|staff)?_?(?:roles?|ranks?|admins?|staff|moderators?|perm(?:ission)?s?|aces?)$", re.I)
SURELY = re.compile(r"admin|staff|moderator|perm|(?:^|[._])aces?$", re.I)     # a part in a robbery can be called a role as well
WRITES = re.compile(r"\s*(?:insert|replace|update)\b", re.I)
MAY = {"perm", "job", "check", "owns"}


def rights(w: Way) -> None:
    """The first place where a role is kept or stored. Stored it is an error: then it means more than one round of a game.
    An entry of the sender in a table of the script is no right, most cores have one for everybody who joined; it can be one, so a warning."""
    found = []
    for u in w.t.uses:
        if u.kind not in ("keep", "param") or u.flags.keys() & MAY:
            continue
        role, (leaves, facts, _) = next(((k, x) for k, x in u.facts.items() if k != "key"), ("", ((), (), ())))
        if not leaves or "checked" in facts:  # `owner` says whose row it is; a role for oneself is still a role
            continue
        if u.kind == "keep":
            where = u.what
            if getattr(u.node, "k", "") == "Index" and u.node.key.k == "Str":  # Players[target].admin = admin
                where = spelled(u.node)
            hit, sure = RIGHTS.search(where), SURELY.search(where)
        else:
            into = re.search(r"\(([^()]*)\)\s*values", u.what, re.I)
            columns = [c for c in (re.findall(r"\w+", into[1]) if into else [role]) if RIGHTS.search(c) or c.lower() == "group"]
            sure, where = True, table_of(u.what)
            named_so = {str(leaf[-1]).lower() for leaf in leaves} & {c.lower() for c in columns}
            hit = WRITES.match(u.what) and columns and (not into or RIGHTS.search(where) or named_so)
        if hit and (sure or "state" not in u.flags):
            found.append((u, leaves, where, sure))
    for s in w.sinks("right"):  # SetMetaData('admin', on)
        leaves = frozenset().union(*[x[0] for x in s.facts.values() if "checked" not in x[1]])
        if leaves and not s.flags.keys() & MAY:
            key = next(x.value for x in s.node.args[:2] if x.k == "Str")
            found.append((s, leaves, f"{'state:' * (s.what == 'set')}{s.what}('{key}')", True))
    if found:
        u, leaves, where, _ = next((x for x in found if "state" not in x[0].flags), found[0])
        known = u.flags.get("state")
        w.add(
            "CLIENT-RIGHT",
            place(u),
            f"{names_of(leaves)} from the client ({w.name}) go{'es' * (len(leaves) == 1)} into `{where}`, and "
            + (f"line {int(known)} only asks whether the script knows them, not whether the sender may do that" if known
               else "nobody asks whether the sender may do that"),
            "if not IsPlayerAceAllowed(source, 'command.setrole') then return end, or your own check, as the first line",
            None if any(sure for *_, sure in found) and not known else "warning",
        )


def spelled(n) -> str:
    """`Players[...].admin` for the place a value is written to."""
    if n.k == "Index":
        return spelled(n.obj) + (f".{n.key.value}" if n.key.k == "Str" else "[...]")
    return n.name if n.k == "Name" else "..."


def saved(w: Way) -> None:
    filtered = {x for u in w.uses("filter", "table") for x in u.facts["table"][0]}
    for u in (u for u in w.t.uses if u.kind == "param"):
        ((role, (leaves, facts, tags)),) = u.facts.items()
        if "whole" in tags and not facts & (GOOD - {"owner"} if "owner" in facts else GOOD) and not leaves & filtered and "perm" not in u.flags:
            table = table_of(u.what)
            w.add("CLIENT-SAVED", place(u),
                  f"{names_of(leaves)} is the client's own table ({w.by(leaves)}) and goes into `{table}`.{role} with every field it has",
                  f"a new table with the fields you know, each one checked: {{ name = tostring({spoken(exact_of(leaves))}.name) }}; what costs money stays as the server has it",
                  "info" if FREELY.search(f"{table} {role}") else None, cause=table)
    shown = {x for s in w.sinks("broadcast") if not s.flags.keys() & {"perm", "distance", "clientdistance"}
             for x in s.facts.get("payload", ((),))[0]}
    for u in w.uses("keep", "value"):
        leaves, facts, _ = u.facts["value"]
        if "value" in u.raw and leaves & shown and not leaves & filtered and not facts & {*GOOD, "typed", "string", "number"} \
                and THINGS.search(first_of(leaves)):
            w.add("CLIENT-SAVED", place(u),
                  f"{names_of(leaves)} ({w.name}) is kept and sent to every player as it came: things can stand anywhere on the map",
                  "compare each position with the place it belongs to before you keep it", "info")


# ---- lists -----------------------------------------------------------------------------------------------------------------------------

def carts(w: Way) -> None:
    loops = w.uses("each", "list")
    for i, u in enumerate(loops):
        if staff(u) or (hit := _line_by_line(u.node)) is None:
            continue
        roots = {x[0] for x in u.facts["list"][0]}
        later = next((v for v in loops[i + 1:] if v.node is not u.node and roots & {x[0] for x in v.facts["list"][0]} and _hands_out(v.node)), None)
        if later:
            w.add("CLIENT-CART", line_of(hit, u), f"the same thing twice in {names_of(u.facts['list'][0])} ({w.name}) passes this check twice, and "
                  f"{_spot(later, place(u))} hands it out twice",
                  "add the counts up per item first, or if seen[slot] then return end seen[slot] = true")


def _line_by_line(loop: lp.Node) -> lp.Node | None:
    """The comparison of one line's count with the stock, when nothing in the loop remembers the lines before."""
    known = loop.__dict__.get("by_line", 0)
    if known != 0:
        return known
    loop.by_line, mine = None, _made_of(loop)
    hit = None
    for n in lp.walk(loop):
        if n.k in ("Assign", "Compound"):
            for t in n.targets if n.k == "Assign" else [n.target]:
                if t.k == "Index" and (COUNT.search(str(t.key.value)) if t.key.k == "Str" else _mentions(t.key, mine)):
                    return None  # it counts, or it takes at once
        elif n.k == "Bin" and n.op in ("<", ">", "<=", ">=") and hit is None:
            for a, b in ((n.l, n.r), (n.r, n.l)):
                if a.k == "Index" and a.key.k == "Str" and COUNT.search(str(a.key.value)) and not (a.obj.k == "Name" and a.obj.decl in loop.decls) \
                        and _mentions(b, mine):
                    hit = n
        elif n.k in ("Call", "Method") and hit is None and "funds" in meaning(last_of(names_called(n))) and n.up.k != "CallStat" \
                and len([a for a in n.args if _mentions(a, mine)]) > 1:
            hit = n
    loop.by_line = hit
    return hit


def _made_of(loop: lp.Node) -> set:
    """The variables of a loop and the locals computed from them."""
    mine = set(loop.decls)
    for n in lp.walk(loop):
        if n.k == "Local" and any(_mentions(v, mine) for v in n.values):
            mine |= set(n.decls)
    return mine


def _hands_out(loop: lp.Node) -> bool:
    for n in lp.walk(loop):
        if n.k in ("Assign", "Compound"):
            if any(t.k == "Index" and t.key.k == "Str" and COUNT.search(str(t.key.value)) for t in (n.targets if n.k == "Assign" else [n.target])):
                return True
        elif n.k == "CallStat" and (classify(n.call, names_called(n.call)) or ("",))[0] in ("item+", "item-"):
            return True
    return False


# ---- keys and places -------------------------------------------------------------------------------------------------------------------

def spots(w: Way) -> None:
    ranges = w.uses("range", "place")
    for s in w.sinks(*GAIN):
        leaves, facts, tags = s.facts.get("amount", ((), (), ()))
        if leaves and "clientdist" in tags and "perm" not in s.flags:
            loose = "" if "finite" in facts else ", and NaN passes a check that only refuses what is too far"
            w.add("CLIENT-SPOT", place(s), f"{s.what} pays for the way to a place the client names: {names_of(leaves)} ({w.by(leaves)}){loose}",
                  "let the server draw the places, or measure with GetEntityCoords(GetPlayerPed(src)) at the start and at the end")
        elif "clientdistance" in s.flags and ranges and not s.flags.keys() & {"distance", "perm", "job", "check", "paid", "funds"}:
            near = frozenset().union(*[u.facts["place"][0] for u in ranges])
            if "state" in s.flags and not any(v.leaves & near for v, *_ in w.left.values()):
                continue  # something of the server decides as well
            chosen = s.picked.get("item", frozenset()) - near
            kept = next((u.what for u in w.uses("keep", "key") if {x[0] for x in u.facts["key"][0]} & {x[0] for x in near}), "")
            loose = getattr(s.flags["clientdistance"], "said", "") == LOOSE
            more = [f"{names_of(chosen)} picks what comes out"] * bool(chosen) \
                + [f"`{kept}` is kept under it, so a metre further is a new one"] * bool(kept) + ["NaN passes it from anywhere"] * loose
            w.add("CLIENT-SPOT", place(s), f"the only place checked before {s.what} is {names_of(near)}, which the client names itself ({w.by(near)})"
                  + "".join(f"; {x}" for x in more),
                  "let the client send the name of the place and look its position and its loot up in your own list",
                  cause=f"{w.name} {sorted(near)}")


def keys(w: Way) -> None:
    told = {x["line"] for x in w.found if x["rule"] == "CLIENT-SPOT" and "is kept under it" in x["message"]}
    gains = [s for s in w.sinks(*GAIN, "vehicle") if s.flags.keys() & {"lock", "cooldown"}]
    asked, marks = w.uses("key", "key"), w.uses("keep", "key")
    freed = {u.what for u in marks if cleared(u.node)}
    for u in marks:
        leaves, facts, tags = u.facts["key"]
        value = assigned(u.node)
        near = [k for k in asked if k.facts["key"][0] & leaves] + [k for e, theirs in w.origin(leaves) for k in w.code.trace(e).uses
                                                                   if k.kind == "key" and "key" in k.facts and k.facts["key"][0] & theirs]
        if "perm" in u.flags or told or HELD.search(u.what) or not (gains or LIMIT.search(u.what)) or not _done_now(u.node) \
                or u.what in freed and value.k in ("True", "Table") or not any(k.what == u.what for k in near):  # freed: a lock for one request
            continue
        name, table = first_of(leaves), u.what if u.what != "table" else " ".join(u.script.f.text[u.node.obj.a:u.node.obj.b].split())[:40]
        if not facts & {*GOOD, "exists"} and not any(_listed(w, k) and bool(NUMBER & k.facts["key"][2]) == bool(NUMBER & tags) for k in near):
            w.add("CLIENT-KEY", place(u), f"`{table}` remembers what is done under {names_of(leaves)}, which the client chooses ({w.by(leaves)}): "
                  "a slightly different value counts as not done yet",
                  f"{table}[src], or the name of an entry in your own list of places", cause=f"{u.rel} {table}")
        elif "typed" not in facts and (how := _both_ways(u, tags, near)):
            w.add("CLIENT-KEY", place(u), f"{names_of(leaves)} ({w.by(leaves)}) is {how}: '1', '01' and '0x1' are one entry with three keys in "
                  f"`{table}`", f"{name} = math.tointeger(tonumber({name})) as the first line, and only that value from there on",
                  cause=f"{u.rel} {table}")


def _listed(w: Way, k) -> bool:
    """The value was looked up in a list the server has from the start."""
    return k.node.k == "Index" and key_of(k.node.obj) not in w.code.side(k.script.res, "server").state and k.what != "table"


def _both_ways(u, tags, near: list) -> str:
    """Whether one value is used as a number in one place and as it came in the other."""
    number = NUMBER
    as_number = [k for k in near if number & k.facts["key"][2] or k.node.k == "Call"]  # natives take '01' for 1
    as_it_came = [k for k in near if k not in as_number and "typed" not in k.facts["key"][1]]
    if any(k.what != u.what for k in as_it_came):
        return ""  # '01' is not in that list
    if not tags & number:
        return "looked up as a number and remembered as it came" if as_number else ""
    return "remembered as a number and looked up as it came" if as_it_came else ""


def _done_now(t: lp.Node) -> bool:
    """`t[k] = true` or a time: it happened, and when."""
    v = assigned(t)
    names = [v] if v is not None else []
    if v is not None:
        names += [x.decl.value for x in lp.walk(v) if x.k == "Name" and x.decl and x.decl.kind == "local" and x.decl.value is not None]
    return v is not None and (v.k == "True" or any(x.k in ("Call", "Method") and names_called(x) in CLOCK for n in names for x in lp.walk(n)))


def plates(w: Way) -> None:
    for u in (u for u in w.t.uses if u.kind == "text"):
        tags = u.facts["id"][2]
        if not STORAGE.search(u.what) or "perm" in u.flags or "bag" in tags and strict(w.code.report) and "plate" not in tags:
            continue
        states = list(dict.fromkeys(_states(u.node, w.code.side(u.script.res, "server"), u.script)))
        open_bag = "bag" in tags and not strict(w.code.report)
        what = (f"the state {names_of([(x,) for x in states])}" if states else "a state") if open_bag else "the plate"
        text = u.what.replace("\0", "...")
        w.add("CLIENT-PLATE", place(u), f"'{text}' is named after {what} of a vehicle ({w.name}): the client that drives it can change that and "
              "opens another one's storage" + (", unless sv_stateBagStrictMode is on" if open_bag else ""),
              "remember the plate on the server when the vehicle is made: plates[entity] = plate", None if open_bag else "info", cause=what)


def _states(n: lp.Node, side, script, depth: int = 0) -> list[str]:
    """The states of an entity that a text is made from, also through locals and functions."""
    out = []
    for x in lp.walk(n):
        if x.k == "Index" and x.key.k == "Str" and x.obj.k == "Index" and x.obj.key.k == "Str" and x.obj.key.value == "state":
            out.append(x.key.value)
        elif x.k == "Name" and x.decl and x.decl.kind == "local" and x.decl.value is not None and depth < 3:
            out += _states(x.decl.value, side, script, depth + 1)
        elif x.k in ("Call", "Method") and depth < 3:
            out += [name for fn, there, home in side.reach(function_of(x), script) for name in _states(fn, home, there, depth + 1)]
    return out


def strict(rep) -> bool:
    """sv_stateBagStrictMode is on in the server.cfg above these resources."""
    if "_strict" not in rep.__dict__:
        server = next((p for p in (rep.root, *rep.root.parents[:3]) if is_server(p)), None) if rep.root else None
        rep._strict = server is not None and cfg.parse(server).value("sv_stateBagStrictMode").strip().lower() in ("true", "1")
    return rep._strict
