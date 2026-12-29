"""The installer a person sees: START-HERE.bat, Install.ps1 and start-here.sh find Python and start this. It is the one place of the forge that
speaks in sentences and asks a question; every command answers in JSON and never asks.
"""
from __future__ import annotations

import argparse
import subprocess
import sys

from . import __version__, installing
from .util import ROOT, ForgeError

WAYS = {"1": "scripts", "2": "assets", "3": "everything", "0": ""}


def say(text: str = "") -> None:
    print(text, flush=True)


def question(packs: dict) -> str:
    """Which pack; Enter takes the first."""
    say()
    say("What do you want to make?")
    for key, name in WAYS.items():
        if name:
            mb = packs[name]["download_mb"]
            size = f"{mb / 1000:.1f} GB" if mb >= 1000 else f"{mb} MB"
            say(f"  {key}  {packs[name]['for']}\n     {'download: about ' + size if mb else 'all of it is here already'}")
    say("  0  nothing now, I only want to look things up")
    for _ in range(5):
        try:
            got = input("Type 1, 2, 3 or 0 and press Enter (Enter alone means 1): ").strip().rstrip(".")
        except EOFError:
            return "scripts"
        if got in ("", *WAYS):
            return WAYS[got or "1"]
        say(f"  {got!r} is none of them.")
    return "scripts"


def bring(name: str) -> bool:
    from .commands import setup
    say(f"\nBringing the tools for: {name}. This can take a few minutes; a broken download is continued next time.")
    got = setup.bring(setup.pack(name), progress=True)
    new = [d["component"] for d in got["done"] if d["state"] == "installed"]
    say(f"\nReady: {', '.join(d['component'] for d in got['done'])}." + (f" New: {', '.join(new)}." if new else ""))
    for f in got["failed"]:
        say(f"Did not work: {f['component']}: {f['error']}\n  {f.get('fix') or ''}")
    if got["failed"]:
        say(f"Everything else works. To try again: {got['next']}")
    return got["ok"]


def goodbye(agents: bool) -> None:
    say(f"""
FiveM-Forge {__version__} is installed. What now:

  With an AI assistant that can run programs (Claude Code, Codex, Cursor and others):
     open it in the folder of your server or script and write what you want, for example
         Use fivemforge. Make me a drug selling script for my Qbox server and test it.
     {'It already has the instructions.' if agents else 'Tell it to read AGENTS.md in ' + str(ROOT) + ' first.'}

  By hand: open a NEW terminal window{' (Start menu, type `terminal`)' if installing.WINDOWS else ''} and write
         fivemforge plan "a drug selling script for qbox"
     It answers with the commands to use, one after the other.

  When something does not work:  fivemforge doctor --fix
""")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="start-here", description="Installs FiveM-Forge for this user.")
    p.add_argument("--dry-run", action="store_true", help="only say what would be done")
    p.add_argument("--no-path", action="store_true", help="leave the PATH alone")
    p.add_argument("--no-skill", action="store_true", help="leave the AI agents on this PC alone")
    p.add_argument("--setup", nargs="?", const="scripts", choices=[w for w in WAYS.values() if w], help="also bring the tools for this kind of work")
    p.add_argument("--ask", action="store_true", help="ask which tools to bring")
    p.add_argument("--test", action="store_true", help="also run the whole test suite, minutes")
    a = p.parse_args(argv)
    path, skill = not a.no_path, not a.no_skill
    say("== FiveM-Forge ==")
    say(f"folder: {ROOT}")
    say(f"base python: {getattr(sys, '_base_executable', '') or sys.executable}")
    if a.dry_run:
        would = installing.plan(path, skill)
        say("Dry run: nothing will be changed. It would write:")
        say(f"  launcher: {would['launcher']}" + (" (and add it to your PATH)" if would["path"] else ""))
        if "venv" in would:
            say(f"  environment: {would['venv']} (the standard library only, no packages)")
        for s in would["skills"]:
            say(f"  agent skill: {s}")
        return 0
    try:
        got = installing.install(path, skill)
    except (ForgeError, OSError, subprocess.SubprocessError) as e:
        say(f"\nIt did not work: {e}\n{getattr(e, 'fix', '')}")
        return 1
    say(f"launcher works: {got['launcher']}, version {got['version']}")
    if "path" in got:
        say(f"PATH: {got['path']}")
    for s in got.get("skills", []):
        say(f"skill installed: {s}")
    if "no_agent" in got:
        say(got["no_agent"])
    ok, name = True, a.setup or ""
    if a.ask and sys.stdin and sys.stdin.isatty():
        from .registry import COMPONENTS, load
        from .commands import setup
        load()
        name = question(setup.packs({c.id: setup._probe(c) for c in COMPONENTS.values()}))
    elif a.ask:
        name = "scripts"
    if name:
        from .registry import load
        load()
        try:
            ok = bring(name)
        except ForgeError as e:
            ok = False
            say(f"\nThe tools are not here yet: {e}\n{e.fix}")
    if a.test:
        ok = subprocess.run([sys.executable, str(ROOT / "tests" / "run_tests.py")]).returncode == 0 and ok
        say("all tests passed" if ok else "installed, but tests failed")
    goodbye(bool(got.get("skills")))
    return 0 if ok else 1
