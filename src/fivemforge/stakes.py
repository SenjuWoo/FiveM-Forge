"""Who gains when a client lies about a state the server looks at.

    at_stake(side, script, node)     # node: the read of the state, e.g. Player(src).state.onDuty

The call that depends on it when the player who writes the state gets something out of it: money, an item, a job, a vehicle, or an action against
somebody else. "" when a lie costs only that player something ("cuffed", "tased") or merely delays a step ("ready").
"""

from __future__ import annotations

import re

from . import luaparse as lp
from .flow_scripts import Script, function_of, names_called
from .flow_sides import Side
from .taint_calls import classify

GIVES = {"money+", "item+", "job", "vehicle", "open", "exec", "teleport", "kick", "entity", "place"}
SENDER = re.compile(r"_?(source|src|playerid|player|plysrc|playersrc)$", re.I)


def at_stake(side: Side, script: Script, node: lp.Node) -> str:
    owner = _owner(node.obj)
    return _gain(side, script, _depends(script, node), lp.dotted(owner) if owner is not None else None, _is_sender(owner), 0)


def _owner(bag: lp.Node) -> lp.Node | None:
    """X of Player(X).state, also through `local state = Player(X).state`."""
    if bag.k == "Name" and bag.decl is not None and bag.decl.value is not None:
        bag = bag.decl.value
    holder = bag.obj if bag.k == "Index" else None
    return holder.args[0] if holder is not None and holder.k == "Call" and holder.args else None


def _is_sender(owner: lp.Node | None) -> bool:
    """The state belongs to the player who asks, not to the one something happens to."""
    if owner is None or owner.k != "Name":
        return False
    loop = owner.decl is not None and owner.decl.kind not in ("local", "param")
    return not loop and bool(SENDER.match(owner.name))


def _depends(script: Script, node: lp.Node) -> list[lp.Node]:
    """What runs or not because of a condition: the branches, and the rest of the function when a branch leaves it."""
    choice = node
    while choice is not None and choice.k not in ("If", "While"):
        choice = choice.up
    if choice is None:
        return []
    clauses = getattr(choice, "clauses", ())
    end = choice.owner.b if any(body and body[-1].k == "Return" for _, body in clauses) and choice.owner is not None else choice.b
    start = max((cond.b for cond, _ in clauses if cond.a <= node.a), default=node.b)
    return [c for c in script.calls if start <= c.a < end]


def _gain(side: Side, script: Script, calls: list[lp.Node], owner: str | None, sender: bool, depth: int) -> str:
    for c in calls:
        name = names_called(c)
        what = name.rsplit(":", 1)[-1].rsplit(".", 1)[-1]
        kind, roles = classify(c, name) or ("", {})
        at = roles.get("target")
        target = c.args[at] if at is not None and at < len(c.args) else None
        same = target is None or owner is None or lp.dotted(target) == owner
        if kind in GIVES and (same or sender):
            return what
        if sender and kind == "send" and not same and target.k == "Name":
            return f"{what} to {target.name}"
        if depth < 2:
            for fn, at_script in side.resolve(function_of(c), script):
                inner = [x for x in at_script.calls if fn.a <= x.a < fn.b]
                named = next((p.name for p, a in zip(fn.params, c.args) if owner and lp.dotted(a) == owner), owner)
                if hit := _gain(side, at_script, inner, named, sender, depth + 1):
                    return hit
    return ""
