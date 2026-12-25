"""Players on their way in: resources of one server that decide the same thing twice while somebody connects."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..server import cfg, is_server
from . import Ctx, rule, server_checker

rule("CONNECT-TWICE", "warning", "two resources of this server do the same job while a player connects",
     "The server waits for every resource that called deferrals.defer(). Two queues count free slots without each other, "
     "and there is room for one card only: the later one replaces the earlier.")

SLOTS, QUEUE, CONNECTING = re.compile(r"sv_maxclients", re.I), re.compile(r"queue", re.I), re.compile(r"""["']playerConnecting["']""")


@server_checker
def connect_twice(rep):
    server = next((p for p in (rep.root, *rep.root.parents[:2]) if is_server(p)), None) if rep.root else None
    if not server:
        return  # resources in a folder without a server.cfg do not have to run together
    config = cfg.parse(server)
    started = {x.args[0] for x in config.commands("ensure", "start") if x.args}
    queues, cards = [], []
    for res in sorted(rep.resources, key=lambda r: (r.name != "qbx_core", r.name)):
        if not started & {res.name, *res.path.relative_to(server).parts}:
            continue
        files = [f for f in rep.lua(res) if "server" in f.sides]
        if not any(CONNECTING.search(f.text) for f in files):
            continue
        slots = [(res, f.rel, f.text.count("\n", 0, m.start()) + 1) for f in files if QUEUE.search(f.text) for m in [SLOTS.search(f.text)] if m]
        if not (res.name == "qbx_core" and config.value("qbx:enablequeue") == "false"):
            queues += slots[:1]
        calls = [(f, c) for f in files if "presentCard" in f.text for c in f.calls()]
        cards += [(res, f.rel, c.line) for f, c in calls if (lp.callee(c) or "").endswith(".presentCard")][:1]
    one_queue = 'keep one of them; the one of Qbox goes off with: set qbx:enablequeue "false" above `ensure qbx_core`'
    for places, what, fix in ((queues, "runs a queue", one_queue), (cards, "shows cards", "let one resource ask everything, one card after the other")):
        for res, rel, line in places[1:]:
            Ctx(rep, res).report("CONNECT-TWICE", rel, line, f"{places[0][0].name} {what} while players connect too", fix)
