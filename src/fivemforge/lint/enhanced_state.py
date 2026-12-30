"""What FiveM for GTAV Enhanced cannot do at the moment: one rule for each row of the table `enhanced-breaks` that files can show.

The words, the way around it, the date and the link come from the table, so a repaired defect is one row to change.
"""
from __future__ import annotations

import re

from .. import data
from .. import luaparse as lp
from . import checker, rule, server_checker

LEVELS = {"ENH-GLOBAL": "warning", "ENH-MINIMAP-OVERLAY": "warning", "ENH-MOVE-NETWORK": "warning", "ENH-CLOTH-POOL": "warning", "ENH-DOORS-LOCKED": "warning",
          "ENH-FALL-HEIGHT": "warning", "ENH-TEXTCHAT": "warning"}
NATIVES = {"AddMinimapOverlay": "ENH-MINIMAP-OVERLAY", "SetDiscordAppId": "ENH-DISCORD", "SetRichPresence": "ENH-DISCORD", "SetTextChatEnabled": "ENH-TEXTCHAT",
           "SetPlayerKillFallHeight": "ENH-FALL-HEIGHT"}
SCREEN = re.compile(r"\b(?:onLogLine|startInitFunction(?:Order)?|initFunctionInvok(?:ing|ed)|endInitFunction|startDataFileEntries|onDataFileEntry|endDataFileEntries|performMapLoadFunction)\b")
YLD, STREAM = 8, 1024 ** 3


def rows() -> dict[str, dict]:
    t = data.table("enhanced-breaks")
    return {r[0]: dict(zip(t.columns, r)) for r in t.rows if r[0] != "-"}


HERE = {k: r for k, r in rows().items() if k.startswith("ENH-") and k != "ENH-LOOP-VAR"}    # the others are rules of lint/enhanced.py, maps, clothing and peds
for _id, _r in HERE.items():
    rule(_id, LEVELS.get(_id, "info"), f"Enhanced: {_r['breaks']}", f"State: {_r['state']}. Seen by: {_r['seen_by']}. {_r['link']}")


@checker
def state(ctx):
    if not ctx.enhanced:
        return
    def report(id, file, line, message):
        ctx.report(id, file, line, message, HERE[id]["do"])

    for f in ctx.lua:
        for call in f.calls(*NATIVES):
            report(NATIVES[lp.callee(call)], f.rel, call.line, f"{lp.callee(call)} does not do its work on Enhanced yet")
        for line in sorted(set(_word(f))):
            report("ENH-GLOBAL", f.rel, line, "`global` is used as a name; Lua 5.5 keeps the word for itself")
        if "server" not in f.sides:
            continue
        for call in f.calls("SetVehicleDoorsLocked"):
            report("ENH-DOORS-LOCKED", f.rel, call.line, "the server locks a vehicle")
        first = [c for c in f.calls("PerformHttpRequest") if c.owner.k != "Func"]
        if len(first) > 1:
            report("ENH-HTTP", f.rel, first[1].line, f"{len(first)} requests are sent at once when the script starts")
    files(ctx, report)


def _word(f):
    """Lines where a script of today uses `global` as the name of a variable, a function or a field."""
    if f.tree and "global" in f.text:
        yield from (t.line for t in lp.tokenize(f.text)[0] if t.t == "name" and t.v == "global")


def files(ctx, report) -> None:
    res = ctx.res
    lower = [f for f in res.files if f.startswith(("stream/", "stream_enhanced/"))]
    for ends, id, words in ((".mrf", "ENH-MOVE-NETWORK", "an own move network"), (".ybn", "ENH-COLLISION-LATE", "own collision")):
        hit = [f for f in lower if f.lower().endswith(ends)]
        if hit:
            report(id, hit[0], 1, words + (f" and {len(hit) - 1} more" if len(hit) > 1 else ""))
    guns = [f for f in lower if re.match(r"(?i)w_.+\.ydr$", f.rsplit("/", 1)[-1])]
    if guns and any(str(e.value).startswith("WEAPONINFO") for e in ctx.manifest.meta.get("data_file", [])):
        report("ENH-WEAPON-MODEL", guns[0], 1, "an add-on weapon with a model of its own")
    size = sum((res.path / f).stat().st_size for f in lower if f.startswith("stream_enhanced/"))
    if size > STREAM:
        report("ENH-BIG-STREAM", "stream_enhanced", 1, f"{size / STREAM:.1f} GB in stream_enhanced/")
    if ctx.manifest.meta.get("loadscreen"):
        for f in res.files:
            if f.lower().endswith((".js", ".html")) and (res.path / f).stat().st_size < 700_000:
                text = (res.path / f).read_text(encoding="utf-8", errors="ignore")
                m = SCREEN.search(text)
                if m and "loadProgress" not in text:
                    report("ENH-LOADSCREEN", f, 1, f"the loading screen waits for {m[0]}")
                    break


@server_checker
def cloth_pool(run):
    if run.edition not in ("enhanced", "both"):
        return
    have = {r.name: [f for f in r.files if f.lower().endswith(".yld") and f.startswith("stream")] for r in run.resources}
    if sum(map(len, have.values())) >= YLD:
        from . import Ctx
        name = max(have, key=lambda n: len(have[n]))
        res = next(r for r in run.resources if r.name == name)
        Ctx(run, res).report("ENH-CLOTH-POOL", have[name][0], 1, f"{sum(map(len, have.values()))} pieces with cloth physics on this server, {len(have[name])} of them here", HERE["ENH-CLOTH-POOL"]["do"])
