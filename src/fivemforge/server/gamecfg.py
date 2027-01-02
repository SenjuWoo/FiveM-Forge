"""The lines of a server.cfg that say which game the players run: the build and the sizes of its pools."""
from __future__ import annotations

import difflib


def check(cfg, edition: str, data: dict, game_build, add) -> None:
    """`data`: the facts, `game_build`: the number behind a value, `add`: takes (rule, line, message, fix, level)."""
    x = cfg.get("sv_enforceGameBuild")
    if x:
        value, builds = x.convar[1].lower(), data["builds"]
        build = game_build(value)
        if edition == "enhanced" and build not in builds["enhanced"]:
            add("CFG-BUILD", x, f"Enhanced runs build {builds['default']} only (or 1, the game without DLC), not {value}", "remove the line")
        elif edition == "legacy" and str(build) not in builds["legacy"]:
            add("CFG-BUILD", x, f"{value} is not a build clients can run", f"newest {builds['default']}; all: " + " ".join(builds["legacy"]))
        elif value in builds["old"]:
            add("CFG-BUILD", x, f"{value} is the old number of build {build}: FiveM still takes it and runs {build}", f"sv_enforceGameBuild {build}", "info")
    for x in cfg.commands("increase_pool_size"):
        pool, size = (x.args + ["", ""])[:2]
        pools = data["pools"][edition]
        limit = pools.get(pool)
        if limit is None:
            close = difflib.get_close_matches(pool, pools, 1, 0.6)
            add(
                "CFG-POOL",
                x,
                f"{pool or 'nothing'} is not a pool that can grow on {edition}",
                f"did you mean {close[0]}?" if close else f"fivemforge server setting increase_pool_size --edition {edition}",
            )
        elif not size.isdigit() or not 0 < int(size) <= limit:
            add("CFG-POOL", x, f"{pool} can grow by at most {limit}, not {size or 'nothing'}", f'increase_pool_size "{pool}" {limit}')
