"""Which of its own data files a resource reads by script. A metadata file without a data_file line is forgotten, unless a script opens it.

    reads = OwnReads(res)
    reads("base/pistol.meta")   # True: a literal names it, or a computed path reaches its folder, or an index file lists it

It looks at text, not at values: the folder may stand in a config table and the names in a text file, and both count as long as some script
opens a path that is put together.
"""

from __future__ import annotations

import re
from functools import cached_property

from .resources import Resource
from .util import read_text

OPENS = re.compile(r"\b(?:LoadResourceFile\s*\(\s*(?:[^,()]|\([^()]*\))+,|(?:io\.open|readFileSync|readFile|createReadStream)\s*\()\s*(?=(.*))")
FIXED = re.compile(r"""^(['"`])(?:(?!\1|\$\{).)*\1\s*[,)]""")
LITERAL = re.compile(r"""(['"`])((?:(?!\1)[^\\\n]|\\.)*)\1""")
INDEX = (".txt", ".json", ".lst", ".list", ".csv", ".ini", ".cfg")
BUILT = 400_000  # characters: a longer script is a bundle


class OwnReads:
    def __init__(self, res: Resource):
        self.res = res

    @cached_property
    def _scripts(self) -> list[str]:
        """The scripts, or nothing when none of them opens a file."""
        texts = [read_text(self.res.path / f) for f in self.res.files if f.endswith((".lua", ".js")) and not f.endswith(".min.js")]
        texts = [t for t in texts if len(t) < BUILT]
        return texts if any(OPENS.search(t) for t in texts) else []

    @cached_property
    def _computed(self) -> bool:
        return any(not FIXED.match(m[1]) for t in self._scripts for m in OPENS.finditer(t))

    @cached_property
    def _named(self) -> tuple[set[str], dict[str, set[str]]]:
        """(every literal, {folder: endings behind it}): 'base', 'base/%s.meta' and 'base/' .. name .. '.json' all name the folder base."""
        words, folders = set(), {}
        for text in self._scripts:
            for m in LITERAL.finditer(text):
                word = m[2].replace("\\\\", "/").removeprefix("./").lstrip("/")
                words.add(word)
                start, _, end = re.sub(r"%s|\$\{", "\0", word, count=1).partition("\0")
                rest = text[m.end() : m.end() + 160].split("\n", 1)[0] if len(start) == len(word) else ""
                behind = re.match(r"""\s*\.\.[^,)]*?\.(\w+)['"]""", rest) if rest else re.search(r"\.(\w+)\W*$", end)
                folders.setdefault(start.rstrip("/"), set()).add(behind[1].lower() if behind else "*")
        return words, folders

    @cached_property
    def _listed(self) -> set[str]:
        """Every file name that stands in a text file of the resource, lower case."""
        small = [f for f in self.res.files if f.endswith(INDEX) and (self.res.path / f).stat().st_size < BUILT]
        return {w.rsplit("/", 1)[-1] for f in small for w in re.findall(r"[\w./-]+\.\w+", read_text(self.res.path / f).lower().replace("\\", "/"))}

    def __call__(self, rel: str) -> bool:
        if not self._scripts:
            return False
        words, folders = self._named
        if rel in words:
            return True
        if not self._computed:
            return False
        ending = rel.rsplit(".", 1)[-1].lower()
        return (
            any({"*", ending} & folders.get(rel[: m.start()], set()) for m in re.finditer("/", rel)) or rel.rsplit("/", 1)[-1].lower() in self._listed
        )
