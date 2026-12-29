"""Stashes that open for everybody."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow import Code
from ..flow_scripts import names_called
from ..taint_values import last_of
from . import checker, rule
from .economy import OWN

rule("STASH-OWNER", "warning", "A personal stash that opens for everybody",
     "A name that contains the player's key is no lock: the inventory asks for the owner only when it was told one.")
ACCESS = re.compile(r"owner|group|job|gang|can|access|allow|check|citizen|identifier|license|player|public|shared|filter|perm|lock|pin|code", re.I)


# ---- stashes ---------------------------------------------------------------------------------------------------------------------------

@checker
def lockers(ctx):
    side = Code.of(ctx.run).side(ctx.res, "server")
    for s in side.listed:
        for c in s.calls:
            name = names_called(c)
            if last_of(name) != "RegisterStash" or not c.args or not _of_a_player(c.args[0]):
                continue
            how = c.args[1] if len(c.args) > 1 else None
            if how is not None and how.k == "Table":
                if any(k is None or ACCESS.search(str(getattr(k, "value", "owner"))) for k, _ in how.items):
                    continue
            elif not name.startswith("exports.ox_inventory") or any(a.k not in ("Nil", "False") for a in c.args[4:6]):
                continue
            label = (side.text(c.args[0], s) or "").replace("\0", "...")
            ctx.report("STASH-OWNER", s.rel, c.line,
                       f"'{label}' is meant for one player, but no owner is given: whoever knows or guesses the name opens it",
                       "give the owner: RegisterStash(id, label, slots, weight, identifier)" if name.startswith("exports.ox_inventory")
                       else "give the owner, or a function that decides who may open it")


def _of_a_player(n: lp.Node, depth: int = 0) -> bool:
    """`'locker_' .. citizenid`, also when the key was put into a local first."""
    for x in lp.walk(n):
        if x.k == "Name" and (OWN.search(x.name) or x.decl and x.decl.kind == "local" and x.decl.value is not None and depth < 3
                              and _of_a_player(x.decl.value, depth + 1)):
            return True
        if x.k == "Index" and x.key.k == "Str" and OWN.search(str(x.key.value)) or x.k in ("Call", "Method") and OWN.search(last_of(names_called(x))):
            return True
    return False
