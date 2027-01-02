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
from . import hearing, notes, room, steps, what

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
    return list(kept.get("testing") or {}) if made and not devcopy.is_link(Path(kept["server"]) / "resources") else []


def done(project: Path, names: list[str], force: bool = False) -> dict:
    """Take the accepted resources off the test server; the others stay and say what they wait for."""
    on, known, kept = holds(project), what.resources_of(project), notes.read(project)
    if wrong := [n for n in names if n not in on]:
        raise ForgeError(f"{', '.join(wrong)} is not in test", f"in test: {', '.join(on) or 'nothing'}", next=steps.again(project))
    if not on:
        return {"ok": True, "note": "nothing that was in test lies on the test server; what is still there is for the next test"}
    waiting = {} if force else _waiting(project, names or on, known, kept)
    accepted = [n for n in names or on if n not in waiting]
    loaded = list(kept.get("loaded_as") or {})
    stays = _staying(accepted, loaded, known, for_the_look(project, known))
    off = [n for n in accepted if n not in stays]
    aside = _take(project, Path(kept["server"]), off, accepted, kept)
    return {"ok": not (names and waiting), "server": kept["server"], "taken_off": off, "stays": [n for n in loaded if n not in off],
            **({"needed_by": why} if (why := stays) else {}),
            **({"not_accepted_yet": list(waiting.values())} if waiting else {}), **({"changed_there_and_kept": aside} if aside else {}),
            "next": next((row["next"] for row in waiting.values() if "next" in row), steps.again(project))}


def _waiting(project: Path, names: list[str], known: dict[str, Resource], kept: dict) -> dict[str, dict]:
    """Those nobody has accepted: not proven, a question without an answer, a no, or gone from the project, where this copy may be the last one."""
    heard, out = hearing.listen(kept), {}
    for n in names:
        if n not in known:
            out[n] = {"resource": n, "why": "it is not in the project any more, and this may be the last copy; --force puts it aside"}
            continue
        row = steps.standing(steps.job(str(project), [n]))
        note = notes.current(project, known[n], known)      # by `read`, when the log is gone by now; of this test, not of an earlier one
        written = {a.get("asked"): a.get("answer") for a in note.get("answers") or []} if note.get("run") == kept.get("run") else {}
        open_ = [q for i, q in steps.asked_of(kept, known[n]).items() if (heard.answers.get(i, {}).get("answer") or written.get(q)) != "yes"]
        if not row["proven"] or open_:
            out[n] = {"resource": n, "state": row["state"], **({"no_yes_for": open_} if open_ else {}), "next": row.get("next") or steps.again(project, "read")}
    return out


def _staying(accepted: list[str], loaded: list[str], known: dict[str, Resource], look: list[str]) -> dict[str, str]:
    """{accepted resource that stays: for whom}. By the same rule that brought it here. Two that need each other leave together or not at all."""
    needs = {n: set(room.closure([known[n]], known)) - {n} for n in loaded if n in known}
    stays, more = {n: "the picture of the live server" for n in accepted if n in look}, True
    while more:
        off = [n for n in accepted if n not in stays]
        more = {d: n for d in off for n, them in needs.items() if d in them and (n not in off or n not in needs.get(d, ()))}
        stays.update(more)
    return stays


def put_aside(project: Path, server: Path, known: dict[str, Resource]) -> list[str]:
    """Before the test server is made again: what the project does not have any more may lie there for the last time."""
    gone = {n for n in notes.read(project).get("loaded_as") or {} if n not in known}
    return devcopy.drop(server, gone, last=gone) if gone and (server / devcopy.MADE).is_file() else []


def _take(project: Path, server: Path, off: list[str], accepted: list[str], kept: dict) -> list[str]:
    running = process.state(server)["running"]
    known = what.resources_of(project)
    for name in off if running else ():
        process.run(server, f"stop {devcopy.quoted(name)}", 1)
    aside = devcopy.drop(server, set(off), last={n for n in off if n not in known}) if off else []
    left = {k: {n: v for n, v in (kept.get(k) or {}).items() if n not in (off if k == "loaded_as" else accepted)} for k in ("loaded_as", "testing")}
    if not left["testing"]:       # no question of a finished test for the next one who joins
        write_text(server / "resources" / room.NAME / "list.lua",
                   "-- Written by `fivemforge preflight done`.\nPreflight = " + content.lua({"run": kept.get("run") or "", "ask": []}) + "\n")
    for line in ("refresh", f"ensure {room.NAME}") if running and off else ():
        process.run(server, line, 1)
    notes.remember(project, **left, asked=(kept.get("asked") or {}) if left["testing"] else {})
    return aside
