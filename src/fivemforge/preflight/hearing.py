"""What the person in the game answered and wrote, out of the logs of both sides.

    listen(kept, log)        what was said since the test in `kept` began
    unread(project)          remarks that no `read` has handed on yet, also those of the try before
    wait(project, seconds)   until the person is done, a script fails or the server ends

The helper resource writes lines such as PREFLIGHT|shop|1a2b3c4d|yes, PREFLIGHT|-|said|1.0,2.0,72.0 make it red and PREFLIGHT|-|done|yes. They are
words of a person: nothing in them is an error of a script, whatever they say.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..server import logs, process
from ..util import ForgeError, read_text, short
from . import notes, room

LINE = re.compile(r"PREFLIGHT\|([^|\r\n]*)\|([^|\r\n]*)\|([^|\r\n]*)")
SIGNS = (
    ("a pool of the game ran full", re.compile(r"Pool Full|pool is full", re.I)),
    ("the connection timed out", re.compile(r"\btimed out\b", re.I)),
    ("the game crashed", re.compile(r"\bcrashed\b|unhandled exception|dump was written", re.I)),
)


@dataclass
class Heard:
    answers: dict[str, dict] = field(default_factory=dict)      # id of the question -> {"resource", "asked", "answer"}
    said: list[dict] = field(default_factory=list)              # {"resource"?, "text", "at"}
    build: str = ""
    players: int = 0
    finished: set[str] = field(default_factory=set)             # persons who have nothing to add
    server: list[str] = field(default_factory=list)             # the lines of the server without those of the helper
    game: list[str] = field(default_factory=list)
    file: Path | None = None                                    # log of a game on this PC that joined this test

    @property
    def done(self) -> bool:
        return len(self.finished) >= max(1, self.players)

    def signs(self) -> list[dict]:
        return [{"sign": what, "line": short(logs.strip(x), 200)} for what, rx in SIGNS for x in self.game if rx.search(x)][:6]

    def errors(self, names: list[str]) -> list[dict]:
        return [*room.about(logs.problems(self.server, 40), names), *room.about(logs.problems(self.game, 40), names)]


def listen(kept: dict, log: str | None = None) -> Heard:
    out = Heard()
    if not kept.get("server"):
        return out
    if log and not Path(log).is_file():
        raise ForgeError(f"no file {log}", "the log of the game: %LOCALAPPDATA%/FiveM/FiveM.app/logs/CitizenFX_log_*.log")
    file = Path(log) if log else room.client_log(kept.get("began", 0))
    theirs = _this_run(read_text(file).splitlines(), kept.get("run", "")) if file else []
    ours = room.log_of(Path(kept["server"]), kept)
    at_the_server = {m[0].rstrip() for x in ours if (m := LINE.search(x))}      # also those of a game on another PC
    numbered = any("|done|" in x for x in at_the_server)                        # it writes who is done, the game only that somebody is
    for x in (*(x for x in theirs if (m := LINE.search(x)) and m[0].rstrip() not in at_the_server and not (numbered and m[2] == "done")), *ours):
        if m := LINE.search(x):
            _take(out, m[1], m[2], m[3].strip(), kept.get("asked") or {})
    out.server, out.game = ([x for x in lines if not LINE.search(x)] for lines in (ours, theirs))
    out.file = file if theirs else None
    return out


def _take(out: Heard, resource: str, word: str, rest: str, asked: dict) -> None:
    if word == "run":
        out.build = rest.partition(" ")[2].strip()
    elif word == "players" and rest.isdigit():
        out.players = max(out.players, int(rest))
    elif word == "done":
        out.finished.add(rest)
    elif word == "said":
        at, _, words = rest.partition(" ")
        row = {**({"resource": resource} if resource != "-" else {}), "text": words.strip(), "at": at}
        out.said += [row] * (row not in out.said)
    elif word in asked and rest in ("yes", "no"):
        out.answers[word] = {"resource": resource, "asked": asked[word], "answer": rest}     # the last answer counts


def _this_run(lines: list[str], token: str) -> list[str]:
    """The part of a client log since this test was joined, nothing when it never was. A game that stays open has the earlier ones in front of it."""
    at = [i for i, x in enumerate(lines) if (m := LINE.search(x)) and m[2] == "run" and m[3].split(" ")[0] == token]
    return lines[at[0]:] if at and token else []


def parted(errors: list[dict], counts: list[str]) -> tuple[list[dict], list[dict]]:
    """(errors of these resources or of none in particular, all others)"""
    return [e for e in errors if logs.whose(e) in ("", *counts)], [e for e in errors if logs.whose(e) not in ("", *counts)]


def unread(project: Path) -> list[dict]:
    kept = notes.read(project)
    given = kept.get("given") or []
    return [*(kept.get("unread") or []), *(s for s in listen(kept).said if s not in given)]


def wait(project: Path, seconds: float) -> None:
    kept, until = notes.read(project), time.time() + seconds
    while kept.get("asked") and time.time() < until and process.state(Path(kept["server"]))["running"]:
        now = listen(kept)
        if now.done or parted(now.errors(list(kept.get("loaded_as") or ())), kept.get("counts") or [])[0]:
            return
        time.sleep(1)
