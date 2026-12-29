"""What a resource does every second, counted by really running it: while nobody uses it, and with a player at each of its places.

The numbers are calls and rounds, not milliseconds: the test engine has another speed than a player's PC. Two loops compare well by them.
"""
from __future__ import annotations

import re

from . import observed, simbuild, simrun, staging
from .server import quote
from .util import ForgeError

FRAMES = 62  # rounds a second of a loop with Wait(0) in the test engine, which draws that often
BUSY = 50  # rounds a second from which a loop is one of every frame
MANY = 12  # resources up to which a folder is run without being asked
CHUNK = re.compile(r"@([\w\-]+)/(.+?\.lua)\[(\d+)\.\.(\d+)\]")


def running(target: str, libs=(), framework=None) -> dict | None:
    """{"idle": rows, "places": [...], "failed": [...]}, or None when the test engine is not built."""
    if not simbuild.probe()["ready"]:
        return None
    _, mine, plan = staging.plan(target, list(libs), framework)
    names = {r.name for r in mine}
    _, way = observed.driving(plan, mine)
    raw = simrun.run({"mode": "boot", **staging.world(plan, set()), "targets": dict.fromkeys(names, True), "players": 1, "run": 3000,
                      "login": bool(plan["framework"]), "measure": {"spots": way["spots"]}, "limit": observed.LIMIT}, 300)
    seen = raw.get("measured")
    if not seen:
        why = (raw.get("errors") or [{}])[0].get("message", "no reason given")
        raise ForgeError(f"the run gave no numbers: {why}", "see what does not start", next=f"fivemforge boot {quote(target)}")
    return {**seen, "failed": sorted({e["where"].partition("@")[0] for e in raw.get("errors") or [] if e.get("kind") == "script"} & names)}


def place(name: str) -> tuple[str, str, int, int] | None:
    """(resource, file, first line, last line) of a loop as the engine names it: thread @shop/client.lua[19..29]."""
    m = CHUNK.search(name)
    return (m[1], m[2], int(m[3]), int(m[4])) if m else None


def loops(seen: dict) -> list[dict]:
    """Every loop once, with its rounds and calls a second when idle and at the place where it does the most; the busiest first."""
    rows: dict[tuple, dict] = {}
    for where, block in [("", seen["idle"]), *((p["name"], p["rows"]) for p in seen["places"])]:
        for r in block:
            for loop in r["loops"]:
                row = rows.setdefault((r["resource"], r["side"], loop["name"]), {"side": r["side"], "name": loop["name"], "idle": (0, 0), "most": (0, 0), "at": ""})
                now = (loop["runs"], loop["natives"])
                if not where:
                    row["idle"] = now
                elif now > row["most"]:
                    row.update(most=now, at=where)
    return sorted(rows.values(), key=lambda r: (-r["idle"][1], -r["idle"][0], -r["most"][1], r["name"]))


def rate(runs: float, natives: float) -> str:
    """'in every frame, with 3 calls into the game'"""
    often = "in every frame" if runs >= BUSY else f"{runs:g} times a second" if runs >= 1 else "less than once a second"
    each = round(natives / runs) if runs else 0
    return often + (f", with {each} call{'s' if each != 1 else ''} into the game each time" if each else "")


def said(loop: dict) -> str:
    """What the loop costs, for a reader who does not program."""
    idle, most, who = loop["idle"], loop["most"], "on the server" if loop["side"] == "server" else "on the PC of each player"
    if idle[0] >= BUSY:
        return f"runs {rate(*idle)}, {who}, also while nobody uses it"
    return f"runs {rate(*most)}, {who}, while he stands at {loop['at']}" if most[0] >= BUSY else f"runs {rate(*idle)}, {who}"


def totals(seen: dict) -> list[dict]:
    """One row for each resource and side that does anything at all."""
    most: dict[tuple, tuple] = {}
    for p in seen["places"]:
        for r in p["rows"]:
            key = (r["resource"], r["side"])
            most[key] = max(most.get(key, (0, "")), (r["natives"], p["name"]))
    out = []
    for r in seen["idle"]:
        near, where = most.get((r["resource"], r["side"]), (0, ""))
        row = {"resource": r["resource"], "side": r["side"], "calls_idle": r["natives"], **({"calls_at_a_place": near, "place": where} if near > r["natives"] * 1.5 + 5 else {}),
               **{k: v for k, v in (("events", r["events"]), ("page_messages", r["pages"])) if v}}
        if len(row) > 3 or r["natives"]:
            out.append(row)
    return sorted(out, key=lambda r: -r["calls_idle"])
