"""Numbers in the texts: what a document counts is counted here again.

`**88** guides` has to be exact. `**100+** guides` stays true while the forge grows; it fails when it is more than there are, or less than two
thirds of it. Write the second form for everything that grows with each package.
"""
import json
import re
import sys
import unittest

from support import ROOT

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import atlas, data, guides, natives, registry, scaffold, util
from fivemforge.commands.recipes import recipes


def sounds():
    return len(json.loads((util.KNOWLEDGE / "data/sound_recipes.json").read_text(encoding="utf-8"))["sounds"])


def commands():
    registry.load()
    return len(registry.COMMANDS)


REAL = {
    "guides": lambda: len(guides.guides()),
    "commands": commands,
    "templates": lambda: len(scaffold.kinds()),
    "building blocks": lambda: len(recipes()),
    "natives": lambda: len(natives.load()),
    "data tables": lambda: len(data.CATALOG),
    "entries of the atlas": lambda: len(atlas.entries()),
    "ready names": sounds,
    "ready ones": sounds,
}
COUNT = re.compile(rf"(?<![\w.,-])(\d[\d,]*)(\+?)\*{{0,2}}\s+({'|'.join(REAL)})\b")
TEXTS = [ROOT / "README.md", ROOT / "AGENTS.md", *sorted((ROOT / "docs").glob("*.md")), *sorted((ROOT / "src/fivemforge/knowledge/guides").glob("*.md"))]


def problem(number, plus, real):
    if plus:
        return f"there are {real}" if number > real or number * 3 < real * 2 else None
    return f"there are {real}: write that, or a round number with +" if number != real else None


class Counts(unittest.TestCase):
    def test_what_the_texts_count_is_true(self):
        wrong, seen = [], set()
        for file in TEXTS:
            for number, plus, what in COUNT.findall(file.read_text(encoding="utf-8")):
                seen.add(what)
                if why := problem(int(number.replace(",", "")), plus, REAL[what]()):
                    wrong.append(f"{file.name}: {number}{plus} {what}, but {why}")
        self.assertEqual(wrong, [])
        self.assertLessEqual({"guides", "commands", "templates", "building blocks", "natives"}, seen, "the readme no longer counts them: is the pattern still right?")

    def test_the_rule(self):
        self.assertIsNone(problem(100, "+", 118))
        self.assertIsNone(problem(118, "", 118))
        self.assertIn("118", problem(120, "+", 118))
        self.assertIn("118", problem(70, "+", 118))
        self.assertIn("118", problem(117, "", 118))


if __name__ == "__main__":
    unittest.main()
