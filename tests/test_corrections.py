"""What the forge tells people to type exists: guide topics and sections, sub-actions, data tables, settings, components, templates, recipes.
test_agent_contract.py checks the command names and options of the documents; here are the words behind them, in code and data too."""
import argparse
import re
import unittest

from support import ROOT, run

from fivemforge import cli, data, guides, registry

SHIPPED = ("src/fivemforge", "docs", "skills")
WORD = r"[a-z][a-z0-9-]*"


def lines():
    files = [ROOT / n for n in ("README.md", "AGENTS.md", "DECISIONS.md")]
    for base in SHIPPED:
        files += [p for p in (ROOT / base).rglob("*") if p.suffix in (".md", ".json", ".lua", ".py", ".cfg") and "built" not in p.parts]
    for p in files:
        for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").split("\n"), 1):
            if "fivemforge " in line:
                yield f"{p.relative_to(ROOT).as_posix()}:{i}", line


class References(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        registry.load()
        cls.lines = list(lines())
        sub = next(a for a in cli.build_parser()._actions if isinstance(a, argparse._SubParsersAction)).choices
        cls.actions = {}
        for name, parser in sub.items():
            first = next((a for a in parser._actions if not a.option_strings), None)
            if first is not None and first.choices:
                cls.actions[name] = set(first.choices)

    def named(self, command: str):
        """(place, first word after the command) wherever the text shows `fivemforge <command> <word>`."""
        for at, line in self.lines:
            for m in re.finditer(rf"(?<![\w/.-])fivemforge {command} ({WORD})(?![\w.<{{/\\])", line):
                yield at, m[1]

    def test_it_reads_enough_to_mean_something(self):
        self.assertGreater(len(self.lines), 1000)
        self.assertGreater(len(self.actions), 10)

    def test_sub_actions(self):
        wrong = [f"{at}: {command} {word}" for command, known in self.actions.items() for at, word in self.named(command) if word not in known]
        self.assertEqual([], wrong)

    def test_guides_and_their_sections(self):
        topics, wrong = guides.guides(), []
        for at, line in self.lines:
            for m in re.finditer(rf"fivemforge guide ({WORD})(?:#({WORD}))?(?=[`\"',;.:)\s]|$)", line):
                if m[1] not in topics:
                    wrong.append(f"{at}: guide {m[1]}")
                elif m[2] and m[2] not in {guides.slug(n) for n, _ in guides.sections(topics[m[1]]["body"])}:
                    wrong.append(f"{at}: guide {m[1]}#{m[2]}")
        self.assertEqual([], [w for w in wrong if "commands/guiding.py" not in w])

    def test_data_tables(self):
        self.assertEqual([], [f"{at}: data {word}" for at, word in self.named("data") if word not in ("hash", "builds") and not data.known(word)])

    def test_components_templates_and_recipes(self):
        own = ROOT / "src/fivemforge"
        for command, known in (
            ("setup", set(registry.COMPONENTS)),
            ("new", {p.name for p in (own / "templates").iterdir()}),
            ("recipe", {p.name for p in (own / "knowledge/recipes").iterdir()}),
        ):
            self.assertEqual([], [f"{at}: {command} {word}" for at, word in self.named(command) if word not in known])

    def test_settings(self):
        named = {m[1]: at for at, line in self.lines for m in re.finditer(r"fivemforge server setting (\w+)", line)}
        self.assertTrue(named)
        for name, at in named.items():
            self.assertTrue(run("server", "setting", name).get("settings"), f"{at}: {name}")


if __name__ == "__main__":
    unittest.main()
