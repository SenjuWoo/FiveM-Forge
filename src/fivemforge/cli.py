"""fivemforge command line. Every command prints one JSON document on stdout.

Exit codes: 0 ok, 1 findings, 2 named failure or bad usage (with a fix), 3 forge bug, 130 interrupted.
"""
from __future__ import annotations

import argparse
import difflib
import re
import sys
import time
import traceback

from . import __version__
from .registry import COMMANDS, load
from .util import ForgeError, emit

PROG = "fivemforge"


MIXES = sys.version_info < (3, 13)     # before, `ui shop --out pics live` took the names for finished at the first option


class _Parser(argparse.ArgumentParser):
    """argparse that raises, so bad usage is a JSON answer with the command to run next."""

    def __init__(self, *args, **options):
        self._mixing = False
        super().__init__(*args, **options)
        self._negative_number_matcher = re.compile(r"-(?:[xyz]$|\.?\d)")  # `--up -y` and `--offset -0.1,0,0` are values, too

    def parse_known_args(self, args=None, namespace=None):
        if not MIXES or self._subparsers or self._mixing:
            return super().parse_known_args(args, namespace)
        self._mixing = True
        try:
            return self.parse_known_intermixed_args(args, namespace)
        finally:
            self._mixing = False

    def error(self, message):
        sub = self.prog.split(" ", 1)[1] if " " in self.prog else ""
        fix = f"{PROG} {sub} --help".replace("  ", " ")
        m = re.match(r"argument (?:<command>|command|action): invalid choice: '([^']*)' \(choose from (.*)\)$", message)
        if m:
            close = difflib.get_close_matches(m[1], re.findall(r"[\w-]+", m[2]), 1, 0.6)
            message = f"no command or action {m[1]!r}"
            if close:
                fix = f"{PROG} {sub} {close[0]}".replace("  ", " ")
        raise ForgeError(f"usage: {message}"[:600], fix, next=fix if m else f"{PROG} capabilities {sub}".strip())


    def print_help(self, file=None):
        """--help is an answer like every other: the JSON of `capabilities`."""
        from .commands.core import capabilities
        emit({"ok": True, **capabilities(argparse.Namespace(name=self.prog.partition(" ")[2].split(), full=False, offset=None, limit=None))})


def populate_parser(sp: argparse.ArgumentParser, c) -> argparse.ArgumentParser:
    taken = {n for a in c.args for n in a.names}
    for a in c.args:
        twin = {"--out": "--in", "--in": "--out"}.get(a.names[0], "")  # where something goes: both words work on every command
        sp.add_argument(*a.names, *([twin] if twin and twin not in taken else []), **a.options)
    return sp


def build_parser() -> argparse.ArgumentParser:
    load()
    p = _Parser(prog=PROG)
    p.add_argument("--version", action="version", version=__version__)
    subs = p.add_subparsers(dest="command", metavar="<command>")
    for c in COMMANDS.values():
        sp = populate_parser(subs.add_parser(c.name), c)
        sp.set_defaults(_fn=c.fn)
    return p


def _strip_json_flag(argv: list[str]) -> list[str]:
    """--json is accepted anywhere and changes nothing. Values after `--` are left alone."""
    out, raw = [], False
    for x in argv:
        raw = raw or x == "--"
        if raw or x != "--json":
            out.append(x)
    return out


def _refuse_empty(a, name: str) -> None:
    """An empty path would silently mean the current folder, and a variable that is not set must not read or write there."""
    for x in COMMANDS[name].args:
        value = getattr(a, x.options.get("dest") or x.names[0].lstrip("-").replace("-", "_"), None)
        if x.names[0].startswith("-") and x.options.get("metavar") not in ("PATH", "DIR", "FILE", "FOLDER"):
            continue
        if any(isinstance(v, str) and not v.strip() for v in (value if isinstance(value, list) else [value])):
            raise ForgeError(f"usage: {x.names[0]} is empty", "a variable that is not set? Write the path or name; the current folder is .",
                             next=f"{PROG} capabilities {name}")


def main(argv=None) -> int:
    t0, name = time.time(), ""
    try:
        a, unknown = build_parser().parse_known_args(_strip_json_flag(sys.argv[1:] if argv is None else list(argv)))
        name = a.command or ""
        if unknown:
            known = [n for x in (COMMANDS[name].args if name else ()) for n in x.names if n.startswith("--")]
            close = difflib.get_close_matches(unknown[0].partition("=")[0], known, 1, 0.6)
            raise ForgeError(f"usage: {name or PROG} does not know {' '.join(unknown)[:200]}" + (f"; did you mean {close[0]}?" if close else ""),
                             f"{PROG} {name} --help".replace("  ", " "), next=f"{PROG} capabilities {name}".strip())
        if name:
            _refuse_empty(a, name)
            result = a._fn(a)
        else:
            from .commands.core import welcome
            result = welcome()
        if result is None:
            result = {}
    except ForgeError as e:
        nxt = e.next or (e.fix if e.fix.startswith(PROG + " ") else f"{PROG} capabilities {name}".strip())
        emit({"ok": False, "error": str(e), "fix": e.fix, "next": nxt, **e.extra, "exit": e.code})
        return e.code
    except SystemExit as e:  # --help and --version print and exit 0
        return int(e.code or 0) if isinstance(e.code, int) or e.code is None else 2
    except KeyboardInterrupt:
        emit({"ok": False, "error": "interrupted", "exit": 130})
        return 130
    except OSError as e:
        emit({"ok": False, "error": f"{type(e).__name__}: {e}",
              "fix": "check the path, permissions and free space; close programs that hold the file",
              "next": f"{PROG} doctor", "exit": 2})
        return 2
    except Exception:  # noqa: BLE001 - a bug, not bad input
        emit({"ok": False, "error": "internal error (a forge bug)", "traceback": traceback.format_exc()[-4000:],
              "fix": "report it with this traceback", "next": f"{PROG} doctor", "exit": 3})
        return 3
    if isinstance(result, dict):
        result = {"ok": result.pop("ok", True), **result}
        result["seconds"] = round(time.time() - t0, 2)
    emit(result)
    return 0 if not isinstance(result, dict) or result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
