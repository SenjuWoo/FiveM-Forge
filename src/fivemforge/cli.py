"""fivemforge command line. Every command prints one JSON document on stdout.

Exit codes: 0 ok, 1 findings, 2 named failure or bad usage (with a fix), 3 forge bug, 130 interrupted.
"""
from __future__ import annotations

import re
import sys
import time

from . import __version__, registry
from .util import ForgeError, emit

PROG = "fivemforge"
HELP = ("--help", "-h", "/?")


def _without_json(argv: list[str]) -> list[str]:
    """--json is accepted anywhere and changes nothing. Words after `--` are left alone."""
    end = argv.index("--") if "--" in argv else len(argv)
    return [x for x in argv[:end] if x != "--json"] + argv[end:]


def parse(argv: list[str]):
    """(the command, the values of its call). ForgeError with the closest right call when the words do not fit."""
    from . import calls
    name, words = argv[0], argv[1:]
    c = registry.load(name)
    if not c:
        raise calls.unknown_command(name, words, registry.index())
    try:
        return c, calls.read(c, words)
    except calls.Wrong as e:
        raise calls.corrected(c, words, e) from None


def _page(words: list[str]) -> list[str]:
    """--help is an answer like every other: the page of `capabilities` for the command and action in front of it."""
    c = registry.load(words[0]) if words else None
    if c and c.name == "new" and len(words) > 1 and not words[1].startswith("-"):
        return ["new", words[1]]  # without a name it shows what this kind takes, and makes nothing
    if not c or not c.lead:
        return ["capabilities", *words[:1]]
    from .calls import action_of
    at, action = action_of(c, words[1:])
    behind = words[at + 2:at + 3] if action == "mailbox" else []
    if action in c.actions:
        return ["capabilities", c.name, action, *behind]
    if action and c.name == "add":
        return ["recipe", action]
    return ["capabilities", c.name, *([action] if action and re.fullmatch(r"[a-z][a-z-]+", action) else [])]


def answer(argv: list[str]) -> object:
    if not argv:
        return {"forge": "FiveM-Forge", "version": __version__, "next": f'{PROG} plan "<what you want to make or fix>"',
                "also": [f"{PROG} doctor", f"{PROG} capabilities"]}
    end = argv.index("--") if "--" in argv else len(argv)
    asked = next((i for i, x in enumerate(argv[:end]) if x in HELP), None)
    c, call = parse(argv if asked is None else _page(argv[:asked]))
    from .server.looked import remind
    from .work.after import after
    result = c.fn(call)
    if c.group == "assets" and isinstance(result, dict):
        from . import proven
        said = proven.line(c.name, _action(c, argv), result)
        if said:
            result["proof"] = said
    return remind(c.name, call, after(c.name, argv, call, result))


def _action(c, argv: list[str]) -> str | None:
    """The action of a call, `build` of `map build x.json`."""
    from .calls import action_of
    return action_of(c, argv[1:])[1] if c.lead else None


def main(argv=None) -> int:
    t0 = time.time()
    argv = _without_json(sys.argv[1:] if argv is None else list(argv))
    if argv[:1] == ["--version"]:
        print(__version__)
        return 0
    if argv[:1] == ["help"]:        # `fivemforge help check`
        argv = ["capabilities", *argv[1:]]
    argv, now = registry.renamed(argv)
    new_name = {"renamed_to": f"{PROG} {now}"} if now else {}
    try:
        result = answer(argv)
        result = {} if result is None else result
    except ForgeError as e:
        name = argv[0] if argv and argv[0] in registry.COMMANDS else ""
        nxt = e.next or (e.fix if e.fix.startswith(PROG + " ") else f"{PROG} capabilities {name}".strip())
        emit({"ok": False, "error": str(e), "fix": e.fix, "next": nxt, **e.extra, **new_name, "exit": e.code})
        return e.code
    except KeyboardInterrupt:
        emit({"ok": False, "error": "interrupted", "exit": 130})
        return 130
    except OSError as e:
        emit({"ok": False, "error": f"{type(e).__name__}: {e}",
              "fix": "check the path, permissions and free space; close programs that hold the file",
              "next": f"{PROG} doctor", "exit": 2})
        return 2
    except Exception:  # noqa: BLE001 - a bug, not bad input
        import traceback
        emit({"ok": False, "error": "internal error (a forge bug)", "traceback": traceback.format_exc()[-4000:],
              "fix": "report it with this traceback", "next": f"{PROG} doctor", "exit": 3})
        return 3
    if isinstance(result, dict):
        result = {"ok": result.pop("ok", True), **result, **new_name}
        result["seconds"] = round(time.time() - t0, 2)
    emit(result)
    return 0 if not isinstance(result, dict) or result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
