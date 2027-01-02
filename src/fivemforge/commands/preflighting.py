"""preflight: does a change need a test before players get it, and the local test itself."""
from __future__ import annotations

from ..registry import arg, command
from ..util import ForgeError

STEPS = {
    "run": "the tests that need no game",
    "start": "a small test server on this PC with the changed resources in it, and the line to join",
    "read": "what the person answered and wrote in the game, script errors, crashes",
    "done": "take what the person has accepted off the test server; frameworks, libraries and what the picture depends on stay",
    "stop": "end the server that start made, and only that one; --game closes the game on it first",
}


@command(
    "preflight",
    "Before a change goes live: does it need a test, which one, and a small server on this PC for it; remembers what was proven",
    "ship",
    args=[
        arg("words", nargs="*", metavar="step | resource",
            help="; ".join(f"{k}: {v}" for k, v in STEPS.items()) + ". Without one of them it only looks. Then the resources (default: what `host plan` would upload)"),
        arg("--server", metavar="DIR", help="project folder (default: the current one)"),
        arg("--since", metavar="REF", help="compare with this git version instead of the last upload; working: only what is not committed"),
        arg("--level", choices=["none", "offline", "server", "game", "players"], help="what the named resources need in your opinion; written down as yours, until they change"),
        arg("--ask", action="append", default=[], metavar="QUESTION", help="start: a yes or no question for the person in the game, \"Does the door open?\"; "
            "`shop: ...` for one of several resources; repeat it. tests/preflight.json of a resource can hold them, too"),
        arg("--run", action="append", default=[], metavar="CMD", help="start: a console command when the player has joined, {id} is their number: items, a job; repeat it"),
        arg("--at", metavar="X,Y,Z", help="start: where the player stands"),
        arg("--into", metavar="DIR", help="start: folder of the test server (default: the one of last time, else <project>-test beside the project)"),
        arg("--port", type=int, metavar="N", help="start: game port (default: the first free one from 30120)"),
        arg("--wait", type=float, metavar="S", help="start: seconds until the server is ready (120); read: wait at most so long until the person is done in the game (0)"),
        arg("--log", metavar="FILE", help="read: this log of the game instead of the newest on this PC"),
        arg("--out", metavar="DIR", help="run: folder for the pictures of pages (preflight_pictures)"),
        arg("--force", action="store_true", help="run: write over pictures in --out; done: also what nobody has accepted"),
        arg("--game", action="store_true", help="stop: also close the game that is on the test server, without its question whether you are sure"),
        arg("--full", action="store_true", help="every resource"),
    ],
    examples=[
        "fivemforge preflight",
        "fivemforge preflight run",
        'fivemforge preflight start shop --ask "Does the door open when you press E?" --run "giveitem {id} water 1"',
        "fivemforge preflight read --wait 600",
        "fivemforge preflight done",
        "fivemforge preflight stop",
        "fivemforge preflight shop --level game",
    ],
    notes="It informs and never blocks: `host push` works without it. A result counts for exactly these bytes: one changed byte in a file the game loads "
    "makes it old, a changed README does not. The test server listens on 127.0.0.1, uses no database and no key of the live one, and a person pastes a "
    "licence key once for all test servers. What goes live comes out of the project, never out of the test server. Guide: fivemforge guide preflight",
)
def preflight(a) -> dict:
    from ..preflight import room, steps, tidy

    words = list(a.words)
    step = words.pop(0) if words and words[0] in STEPS else "look"
    if step in ("read", "stop"):
        if words:
            raise ForgeError(f"{step} takes no resource: it is about the last test", f"fivemforge preflight {step}", next=f"fivemforge preflight {step}")
        project = steps.project_of(a.server)
        return steps.read(project, a.log, a.wait or 0) if step == "read" else room.stop(project, a.game)
    if step == "done":
        return tidy.done(steps.project_of(a.server), words, a.force)
    job = steps.job(a.server, words, a.since or "", a.level or "")
    if step == "run":
        return steps.run(job, a.out, a.force)
    if step == "start":
        return steps.start(job, a.into, a.port, max(1, 120 if a.wait is None else a.wait), a.ask, a.run, a.at)
    return steps.look(job, a.full)
