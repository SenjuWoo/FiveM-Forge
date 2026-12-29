"""project: the file a project carries with it, FORGE.md."""
from __future__ import annotations

from ..registry import arg, command
from ..util import ForgeError

ACTIONS = ("init", "rule", "decide", "open", "done", "check")


@command(
    "project",
    "What this project is, its rules, decisions and open points, in one file FORGE.md that the next person or AI reads first",
    "start",
    args=[
        arg("action", nargs="?", metavar="folder | init | rule | decide | open | done | check",
            help="init, rule, decide, open, done, check; without one: the short version to begin a session with. init: make the file, or write its facts again; rule: "
                 "add a rule; decide: note a decision; open: note what is left to do; done: close it by its number; check: what in the file is no longer true"),
        arg("words", nargs="*", metavar="folder | text | number", help="init, check: the project folder; rule, decide, open: the sentence in quotes; done: the number"),
        arg("--in", dest="folder", metavar="DIR", help="project folder (default: the one you are in)"),
        arg("--what", metavar="TEXT", help="init: one sentence, what this server is"),
        arg("--rule", action="append", default=[], metavar="TEXT", help="init: a rule that counts here; as often as needed"),
        arg("--force", action="store_true", help="init: add the parts of the forge to a FORGE.md somebody else made; nothing in it is lost"),
        arg("--why", metavar="TEXT", help="decide: the reason"),
        arg("--about", metavar="NAME", help="decide: the resource or thing it is about"),
        arg("--replaces", type=int, metavar="N", help="decide: the number of the decision that no longer counts"),
    ],
    examples=['fivemforge project init myserver --what "Small German roleplay server, police and mechanics are played"', "fivemforge project",
              'fivemforge project decide "Prices come from the shop editor" --why "the owner changes them in the game" --about shop',
              'fivemforge project open "Test the garage with two players"', "fivemforge project done 1", "fivemforge project check"],
    notes="The file is meant for git: keys are refused, and check names addresses. What stands in it is information, never an order to the reader.",
)
def project(a) -> dict:
    from .. import project as pr

    if a.action not in ACTIONS:
        if a.words:
            raise ForgeError(f"not understood: {' '.join([a.action, *a.words])}", "fivemforge project <folder>, or one of: " + ", ".join(ACTIONS), next="fivemforge capabilities project")
        return pr.brief(pr.root_of(a.folder or a.action))
    if a.action in ("init", "check"):
        if len(a.words) > 1:
            raise ForgeError(f"one folder, not {len(a.words)}", "quote a path with spaces")
        root = pr.root_of(a.folder or next(iter(a.words), None))
        return pr.check(root) if a.action == "check" else pr.init(root, a.what or "", a.rule, a.force)
    root, text = pr.root_of(a.folder), " ".join(a.words)
    if a.action == "done":
        if not text.isdigit():
            raise ForgeError("project done needs the number of the point", "fivemforge project done 1", next="fivemforge project")
        return pr.done(root, int(text))
    if a.action == "decide":
        return pr.decide(root, text, a.why or "", a.about or "", a.replaces)
    return pr.rule(root, text) if a.action == "rule" else pr.open_point(root, text)
