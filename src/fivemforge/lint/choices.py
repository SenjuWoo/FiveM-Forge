"""Findings that need a decision, not a guess: how many at once, how often. The ways to decide are offered as exact edits, and
`check --apply <id>:<number>` puts the chosen one into the file.

A choice is {"is": what it means for a player, "edit": [...] as in repair.py}.
"""
from __future__ import annotations

import re
from itertools import chain, count

from .. import luaparse as lp
from ..repair import before, first, indent

WORD = re.compile(r"[A-Za-z_]\w*\Z")
OFTEN = ((10, "every 10 seconds"), (60, "every minute"), (600, "every 10 minutes"))


def _own(e, s) -> bool:
    """The handler stands in this file as written, and not behind the project's own function."""
    return e.fn is not None and e.script is not None and not e.start and e.script is s.script and bool(e.fn.body)


def _leave(e) -> str:
    """The way out of a handler: a callback with a `cb` has to answer, or the page of the player waits."""
    names = [d.name for d in e.fn.params]
    return f"return {names[1]}(false) end" if e.kind == "callback" and e.first == 2 and len(names) > 1 else "return end"


def limit(e, s, name: str, most: int | None) -> list | None:
    """The first line of the handler that lets only a whole number from 1 on through; `name` as leaf_name writes it."""
    parts = name.split(".")
    if not _own(e, s) or e.kind == "command" or not all(WORD.match(p) for p in parts) or parts[0] not in [d.name for d in e.fn.params[e.first:]]:
        return None
    tables = "".join(f"type({'.'.join(parts[:i])}) ~= 'table' or " for i in range(1, len(parts)))
    line = f"if {tables}math.type({name}) ~= 'integer' or {name} < 1{f' or {name} > {most}' if most else ''} then {_leave(e)}"
    return first(e.script, e.fn.body, line) or None


def at_most(e, s, name: str) -> list[dict]:
    rows = [(f"at most {n} at once" if n > 1 else "only one at once", limit(e, s, name, n)) for n in (10, 1, 100)]
    return [{"is": words, "edit": edit} for words, edit in rows if edit]


def _statement(fn: lp.Node, node: lp.Node) -> lp.Node | None:
    """The innermost statement of fn around a node, outside of every loop: inside of one the second round would be stopped."""
    found, blocks = None, [fn.body]
    while blocks:
        inner = next((x for block in blocks for x in block if x.a <= node.a and node.b <= x.b), None)
        if inner is None:
            break
        found = inner
        blocks = [body for _, body in inner.clauses] + [inner.orelse or []] if inner.k == "If" else [inner.body] if inner.k == "Do" else []
    return found


def _player(e, at: lp.Node | None) -> str:
    """The name that holds the player's number at this statement; '' when only the first line knows it."""
    if e.first:
        return e.fn.params[0].name if e.fn.params else ""
    for x in e.fn.body:
        if at is None or x.a >= at.a:
            break
        if x.k == "Local" and len(x.decls) == 1 and len(x.values) == 1 and x.values[0].k == "Name" and x.values[0].name == "source" and not x.decls[0].writes:
            return x.decls[0].name
    return ""


def _above(script, fn: lp.Node, line: str) -> dict | None:
    """A new line above the statement of the file that holds the handler, and above the comment that belongs to it."""
    top = next((x for x in script.f.tree.body if x.a <= fn.a and fn.b <= x.b), None)
    if top is None:
        return None
    text = script.f.text
    at = text.rfind("\n", 0, top.a) + 1
    if text[at:top.a].strip():
        return None
    while at:
        above = text.rfind("\n", 0, at - 1) + 1
        if not text[above:at].lstrip().startswith("--"):
            break
        at = above
    return {"file": script.rel, "a": at, "b": at, "new": line + "\n"}


def how_often(e, s) -> list[dict]:
    """A payout with a pause of its own, written right in front of what pays."""
    if not _own(e, s):
        return []
    script, fn = e.script, e.fn
    taken = {n.name for n in script.nodes if n.k == "Name"}
    table = next(x for x in chain(["lastTime", "lastPayout"], (f"lastPayout{n}" for n in count(2))) if x not in taken)
    at = _statement(fn, s.node) if s.node is not None and fn.a <= s.node.a and s.node.b <= fn.b else None
    player = _player(e, at)
    if not player:
        at, player = None, "source"
    kept = _above(script, fn, f"local {table} = {{}}")
    if not kept:
        return []

    def choice(words: str, *lines: str) -> dict:
        space = "\n" + indent(script, at or fn.body[0])
        put = first(script, fn.body, space.join(lines)) if at is None else [before(script, at, "".join(x + space for x in lines))]
        return {"is": words, "edit": [kept, *put]}
    leave = _leave(e)
    return [choice(f"once {words} for each player", f"if os.time() - ({table}[{player}] or 0) < {n} then {leave}", f"{table}[{player}] = os.time()") for n, words in OFTEN] \
        + [choice("once for each player until the script restarts", f"if {table}[{player}] then {leave}", f"{table}[{player}] = true")]
