"""Whether a command line that a guide, a route or the atlas prints can be typed: the command, its action, options, template, guide and table exist.

A place to fill in, `<resource>`, counts as a value. `COMING` names what another package of this version brings: such a line is left out of
answers until the command is there, so it may be written already.
"""
import re
import shlex
import sys

from support import ROOT

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import atlas, cli
from fivemforge.util import ForgeError

COMING = re.compile(r"(crash|clean|format|dev|host|project|migrate|txrecipe|profile|real|uninstall)\b|map (cut|open|place|occluders)\b|audio (radio|siren|room|zone|emitter|play|extract)\b|"
                    r"vehicle (edit|part|kit|replace|merge|split)\b|new (arcade-game|crafting|gathering|heist|mechanic|phone-app|phone-game|quests|speakers|page)\b|guide (crashes|radio-stations|vehicle-edit|modules|mlo-open)\b")


def words(line: str) -> list[str]:
    line = re.sub(r"\s+(?:[#|>&]\s.*| \S.*)$", "", line.removeprefix("fivemforge ").strip())      # a comment, a pipe, or a remark after two spaces
    line = re.sub(r"\s*\[-[^\]]*\]|(?<=\s)\[(\w+)\]|\s*\.\.\.$", r" \1", line)      # [--what may be left out]
    line = re.sub(r"<([^<>]*)>", lambda m: re.sub(r"[^\w.-]+", "-", m[1]).strip("-") if "." in m[1] else "1", line)      # 1 is a name, a path and a number
    return shlex.split(line.replace("\\", "/"))


def problem(line: str, named: bool = False) -> str:
    """'' when the line can be typed or its command is still to come, else what is wrong with it. `named`: a sentence may name a command without its arguments."""
    plain = line.removeprefix("fivemforge ").strip()
    if plain in ("--version", "--help"):
        return ""
    if not atlas.here(plain):
        return "" if COMING.match(plain) else "no such command, action, template, guide or table"
    try:
        argv = words(line)
    except ValueError as e:
        return str(e)
    try:
        if hasattr(cli, "parse"):
            cli.parse(argv)
            return ""
        left = cli.build_parser().parse_known_args(argv)[1]
        return f"not understood: {left}" if left else ""
    except (ForgeError, SystemExit) as e:
        if re.search("(invalid choice:|knows no) '1'", str(e)) or named and re.search("required|missing|needs", str(e)):
            return ""
        return f"{e} {getattr(e, 'fix', '')}".strip()
