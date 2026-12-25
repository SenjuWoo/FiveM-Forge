"""Rules for vehicles: metas, model files, ids. The work is in vehicles/checks.py, shared with `vehicle check`."""

from __future__ import annotations

from ..vehicles import checks, fleet
from . import Ctx, rule, server_checker

for _id, (_level, _summary, _why) in checks.DOC.items():
    rule(_id, _level, _summary, _why)


@server_checker
def vehicles(report):
    mine = fleet.Fleet(report.resources)
    if not (mine.metas or mine.broken or mine.unloaded):
        return
    ctx, own = {}, {r.path for r in report.resources}
    around = {r.path: r for r in [*fleet.surroundings(report.resources), *report.others.values()] if r.path not in own}
    for f in checks.run(report.resources, list(around.values()), report.edition, mine):
        if f.res.name not in ctx:
            ctx[f.res.name] = Ctx(report, f.res)
        ctx[f.res.name].report(f.rule, f.file, f.line, f.message, f.fix, f.level)
