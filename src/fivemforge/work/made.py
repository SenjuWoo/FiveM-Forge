"""What a template looked like when it came: `.fivemforge-made.json` in the resource that `new` made.

An untouched template passes `check` and `test`, so green says nothing about the wish. With this file `check`, `package` and `next` can say
whether anything of the person is in it yet, and which lines to begin with.

    {"kind", "options", "version", "files": {"<path>": crc32 of the content without line endings}}
"""
from __future__ import annotations

import json
import re
import zlib
from pathlib import Path

from .. import __version__
from ..util import load_json, read_text, write_text

FILE = ".fivemforge-made.json"
CONFIG = re.compile(r"(?:^|/)(?:config/[\w-]+|(?:shared/|server/)?config[\w-]*)\.(?:lua|js|json|ts)$|^interior\.json$")
# What a person has to say himself, in the order he thinks of it: (a line that holds it, what to put there).
OWN = [(re.compile(r"\bvec(?:tor)?[34]?\(|\bcoords\s*=|\"at\":"), "where: stand at the place and take your own numbers"),
       (re.compile(r"\b(?:price|cost|pay|reward|money|fee|wage)\w*['\"]?\s*[=:]", re.I), "how much money"),
       (re.compile(r"\b(?:item|items|needs|gives|name)['\"]?\s*[=:]\s*[{'\"]"), "which items or names"),
       (re.compile(r"\bjobs?['\"]?\s*[=:]\s*[\[{'\"]", re.I), "which jobs may use it"),
       (re.compile(r"\.(?:ogg|mp3|wav|webm|png|jpg)\b", re.I), "your own files"),
       (re.compile(r"\b(?:label|title|text)['\"]?\s*[=:]\s*['\"]", re.I), "the words players read")]


def _mark(data: bytes) -> int:
    return zlib.crc32(data.replace(b"\r\n", b"\n"))


def write(folder: Path, kind: str, options: dict) -> list[str]:
    """Remembers what `new` just made, for each resource in it; returns the lines to begin with."""
    first: list[str] = []
    for one in [folder] if (folder / "fxmanifest.lua").is_file() else sorted(p.parent for p in folder.glob("*/fxmanifest.lua")):
        rows = {f: _mark((one / f).read_bytes()) for f in _files(one)}
        write_text(one / FILE, json.dumps({"kind": kind, "options": options, "version": __version__, "files": rows}, indent=1) + "\n")
        first = first or [f"{one.name}/{x}" if one != folder else x for x in places(one, list(rows))]
    return first


def _files(folder: Path) -> list[str]:
    """Every file of a resource but those of the forge, of git and of npm."""
    found = (p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    return sorted(f for f in found if not any(x.startswith(".") or x == "node_modules" for x in f.split("/")))


def read(folder: Path) -> dict:
    """The record of a resource, {} for one the forge did not make."""
    try:
        got = load_json(folder / FILE)
        return got if isinstance(got.get("files"), dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def state(folder: Path) -> dict:
    """{kind, files, own: files that were changed or added since}, {} when the forge did not make it."""
    was = read(folder)
    if not was:
        return {}
    own = [f for f, mark in was["files"].items() if (folder / f).is_file() and _mark((folder / f).read_bytes()) != mark]
    own += [f for f in _files(folder) if f not in was["files"]]
    return {"kind": was.get("kind", ""), "files": len(was["files"]), "own": sorted(own)}


def places(folder: Path, files: list[str], most: int = 5) -> list[str]:
    """`config/shared.lua:31: where ...`: the first line of each kind of thing only the person can say."""
    out: list[str] = []
    for f in sorted((f for f in files if CONFIG.search(f)), key=lambda f: (f.count("/"), f)):
        lines = read_text(folder / f).splitlines()
        for rx, what in OWN:
            n = next((n for n, line in enumerate(lines, 1) if rx.search(line.split("--")[0]) and not line.lstrip().startswith(("//", "*", "/*"))), 0)
            if n and not any(x.endswith(what) for x in out):
                out.append(f"{f}:{n}: {what}")
    return out[:most]


def note(folder: Path) -> dict:
    """What `check`, `package` and `next` add for a resource that is still the template, {} once something of the person is in it."""
    got = state(folder)
    if not got or got["own"]:
        return {}
    first = places(folder, list(read(folder)["files"]))
    return {"still_the_template": f"nothing of yours is in here yet: all {got['files']} files are the {got['kind']} template as it came, so green says "
                                  "nothing about what was asked for", **({"make_it_yours": first} if first else {})}
