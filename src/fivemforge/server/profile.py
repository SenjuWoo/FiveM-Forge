"""Profiler recordings (`profiler record N`, `profiler saveJSON file`) as numbers per resource and per section.

The file is a Chrome trace. Sections nest: time counts for the innermost one, so a resource is charged for its own work
and not for the export of another resource it called. Everything is per tick (server) or per frame (client).
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from ..util import ForgeError

OWNER = re.compile(r"^(.*) \(([^()]+)\)$")
HOST = "(no resource)"


class Profile:
    """own[resource] and sections[(resource, section)]: {tick number: ms}; calls and longest per section."""

    def __init__(self) -> None:
        self.ticks, self.seconds, self.cut = 0, 0.0, 0
        self.own: dict[str, dict[int, float]] = defaultdict(lambda: defaultdict(float))
        self.sections: dict[tuple[str, str], dict[int, float]] = defaultdict(lambda: defaultdict(float))
        self.calls: dict[tuple[str, str], int] = defaultdict(int)
        self.longest: dict[tuple[str, str], float] = defaultdict(float)


def read(path: Path) -> Profile:
    try:
        data = json.loads(Path(path).read_bytes())
    except OSError as e:
        raise ForgeError(f"cannot read {path}: {e.strerror}", "record one: fivemforge live perf") from e
    except ValueError as e:
        raise ForgeError(f"{path} is not JSON: {e}", "save with `profiler saveJSON <file>`; `profiler save` writes a binary format") from e
    events = data.get("traceEvents") if isinstance(data, dict) else data
    if not isinstance(events, list) or not any(isinstance(e, dict) and e.get("name") == "BeginFrame" for e in events):
        raise ForgeError(f"{path} is no FiveM profiler recording", "in the server console: profiler record 500, then profiler saveJSON run.json",
                         next="fivemforge guide live-testing")
    p, stacks = Profile(), defaultdict(list)
    frame_thread = next(e.get("tid") for e in events if isinstance(e, dict) and e.get("name") == "BeginFrame")
    first = last = None
    for e in events:
        if not isinstance(e, dict) or "ts" not in e:
            continue
        ts = float(e["ts"])
        if e.get("name") == "BeginFrame" and e.get("tid") == frame_thread:
            p.ticks += 1
        if e.get("cat") != "blink.user_timing":
            if e.get("name") in ("BeginFrame", "ActivateLayerTree"):
                first, last = ts if first is None else first, ts
            continue
        stack = stacks[e.get("tid")]
        if e["ph"] == "B":
            m = OWNER.match(e["name"])
            # a scope without a resource in its name belongs to the resource it runs in
            owner, name = (m[2], m[1]) if m else (stack[-1][0] if stack else HOST, e["name"])
            stack.append([owner, name, ts, 0.0])
        elif e["ph"] == "E" and stack:
            owner, name, start, inner = stack.pop()
            took = max(0.0, ts - start) / 1000
            key, tick = (owner, name), p.ticks
            p.own[owner][tick] += max(0.0, took - inner)
            p.sections[key][tick] += took
            p.calls[key] += 1
            p.longest[key] = max(p.longest[key], took)
            if stack:
                stack[-1][3] += took
    p.cut = sum(len(s) for s in stacks.values())
    p.seconds = ((last or 0) - (first or 0)) / 1_000_000
    return p


def _spread(per_tick: dict[int, float], ticks: int) -> dict:
    """mean, p95 and max over all ticks, those without any work included."""
    values = sorted(per_tick.values())
    values = [0.0] * max(0, ticks - len(values)) + values
    return {
        "mean_ms": round(sum(values) / len(values), 3),
        "p95_ms": round(values[min(len(values) - 1, int(len(values) * 0.95))], 3),
        "max_ms": round(values[-1], 3),
    }


def table(p: Profile, top: int = 15, resource: str | None = None) -> dict:
    n = max(1, p.ticks)
    if resource and resource not in p.own:
        raise ForgeError(f"{resource} is not in this recording", "resources in it: " + ", ".join(sorted(p.own)[:30]))
    whole: dict[int, float] = defaultdict(float)
    for per_tick in p.own.values():
        for t, ms in per_tick.items():
            whole[t] += ms
    out: dict = {"ticks": p.ticks, "seconds": round(p.seconds, 1), "all": _spread(whole, n)}
    if not resource:
        rows = sorted(p.own.items(), key=lambda x: -sum(x[1].values()))
        out["resources"] = [{"resource": r, **_spread(per, n)} for r, per in rows[:top]]
        if len(rows) > top:
            out["more_resources"] = len(rows) - top
    picked = [(k, per) for k, per in p.sections.items() if not resource or k[0] == resource]
    picked.sort(key=lambda x: -sum(x[1].values()))
    out["sections"] = [
        {"resource": r, "section": s[:140], **_spread(per, n), "calls": p.calls[r, s], "longest_ms": round(p.longest[r, s], 3)}
        for (r, s), per in picked[:top]
    ]
    spikes = sorted(((k, ms) for k, ms in p.longest.items() if ms >= 10 and (not resource or k[0] == resource)), key=lambda x: -x[1])
    if spikes:
        out["over_10_ms"] = [f"{s[:100]} ({r}): {ms:.1f} ms" for (r, s), ms in spikes[:8]]
    if p.cut:
        out["note"] = f"{p.cut} sections were still running when the recording ended and are not counted"
    return out


def compare(before: Profile, after: Profile, top: int = 15) -> dict:
    def mean(p: Profile, r: str) -> float:
        return sum(p.own[r].values()) / max(1, p.ticks) if r in p.own else 0.0

    rows = []
    for r in set(before.own) | set(after.own):
        a, b = mean(before, r), mean(after, r)
        rows.append(
            {
                "resource": r,
                "before_ms": round(a, 3),
                "after_ms": round(b, 3),
                "change_ms": round(b - a, 3),
                **({"only_in": "after"} if r not in before.own else {"only_in": "before"} if r not in after.own else {}),
            }
        )
    rows.sort(key=lambda x: -abs(x["change_ms"]))
    total = [sum(mean(p, r) for r in p.own) for p in (before, after)]
    return {
        "ticks": [before.ticks, after.ticks],
        "all": {"before_ms": round(total[0], 3), "after_ms": round(total[1], 3), "change_ms": round(total[1] - total[0], 3)},
        "resources": rows[:top],
        "note": "means per tick; only recordings of the same scene with the same number of players can be compared",
    }
