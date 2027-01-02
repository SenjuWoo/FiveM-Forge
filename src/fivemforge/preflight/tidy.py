"""The test server stays small: what a person has accepted leaves it again, and what the picture of the live server depends on stays.

What goes live comes out of the project, never out of the test server, so taking a resource off the test server loses nothing.
"""
from __future__ import annotations

import re
from pathlib import Path

from .. import content
from ..resources import Resource
from ..server import devcopy, process, startup
from ..util import ForgeError, write_text
from . import notes, room, steps, what

# Files that change how everything looks, not only the resource they lie in.
LOOK = re.compile(r"(?i)(?:^|/)(?:visualsettings\.dat|[^/]*(?:timecycle|weather|cloudkeyframes)[^/]*\.(?:xml|dat|meta))$")


def for_the_look(project: Path, known: dict[str, Resource]) -> list[str]:
    """Resources the server.cfg starts that change colours, light or weather: without them a car or a map looks different here than live."""
    server = startup.server_of(project)
    if not server:
        return []
    return [r.name for r in startup.read(server, list(known.values())).order
            if r.manifest_path and ("TIMECYCLEMOD_FILE" in str(r.manifest.values("data_file")) or any(LOOK.search(f) for f in r.files))]


def holds(project: Path) -> list[str]:
    """What the test server of this project still has of the last test."""
    kept = notes.read(project)
    made = kept.get("server") and (Path(kept["server"]) / devcopy.MADE).is_file()
    return list(kept.get("testing") or {}) if made else []


def done(project: Path, names: list[str], force: bool = False) -> dict:
    """Take the accepted resources off the test server; the others stay and say what they wait for."""
    on, known, kept = holds(project), what.resources_of(project), notes.read(project)
    if wrong := [n for n in names if n not in on]:
        raise ForgeError(f"{', '.join(wrong)} is not in test", f"in test: {', '.join(on) or 'nothing'}", next=steps.again(project))
    if not on:
        return {"ok": True, "note": "nothing of a test lies on the test server"}
    here = [n for n in names or on if n in known]
    rows = {n: steps.standing(steps.job(str(project), [n])) for n in here}
    waiting = {} if force else {n: row for n, row in rows.items() if not row["proven"]}
    off = [n for n in names or on if n not in waiting]
    stay = [n for n in kept.get("loaded_as") or {} if n not in off]
    needed = {d: n for n in stay if n in known for d in (r.name for r in notes.needed(known[n], known)) if d in off}
    off = [n for n in off if n not in needed]
    out = {"ok": not (names and waiting), "server": kept["server"], "taken_off": off,
           "stays": [n for n in kept.get("loaded_as") or {} if n not in off],
           **({"needed_by": needed} if needed else {}),
           **({"not_accepted_yet": [{"resource": n, "state": row["state"], "next": row["next"]} for n, row in waiting.items()]} if waiting else {})}
    if off:
        out.update(_take(project, Path(kept["server"]), off, kept))
    return {**out, "next": next(iter(waiting.values()))["next"] if waiting else steps.again(project)}


def _take(project: Path, server: Path, off: list[str], kept: dict) -> dict:
    running = process.state(server)["running"]
    for name in off if running else ():
        process.run(server, f"stop {name}", 1)
    aside = devcopy.drop(server, set(off))
    write_text(server / "resources" / room.NAME / "list.lua", "-- Written by `fivemforge preflight done`.\nPreflight = " + content.lua({"run": kept.get("run", ""), "ask": []}) + "\n")
    for line in ("refresh", f"ensure {room.NAME}") if running else ():
        process.run(server, line, 1)
    rest = {k: {n: v for n, v in (kept.get(k) or {}).items() if n not in off} for k in ("loaded_as", "testing")}
    notes.remember(project, **rest, asked={} if not rest["testing"] else kept.get("asked") or {})
    return {"changed_there_and_kept": aside} if aside else {}
