"""Guides tell the truth about commands: every line can be typed, no example is there twice, and a guide fits into one answer."""
import re
import sys
import unittest
from collections import defaultdict

import lines
from support import ROOT

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import guides

LONGEST = 9000      # characters; `guide` prints a longer one only in parts
# These hold one long table or are being taken apart; none of them may grow.
LONGER = {"audio": 10500, "mlo": 9700, "existing-server": 14200, "live-testing": 10400, "mlo-edit": 9900, "team-server": 25000, "test-api": 10300}


def commands(body: str) -> dict[str, bool]:
    """{line: whether a sentence only names it}"""
    out = {x: True for x in re.findall(r"`(fivemforge [^`\n]+)`", body)}
    return {**out, **{x: False for x in re.findall(r"^(fivemforge .+)$", body, re.M)}}


class Guides(unittest.TestCase):
    def test_every_command_line_can_be_typed(self):
        wrong, n = [], 0
        for topic, g in guides.guides().items():
            for line, named in commands(g["body"]).items():
                n += 1
                if why := lines.problem(line, named):
                    wrong.append(f"{topic}: {line}: {why[:200]}")
        self.assertEqual(wrong, [])
        self.assertGreater(n, 900)

    def test_routes_and_errors_print_lines_that_work(self):
        wrong = []
        for it in guides.intents():
            for s in it["steps"]:
                if s.get("run", "").startswith("fivemforge") and (why := lines.problem(s["run"], True)):
                    wrong.append(f"{it['id']}: {s['run']}: {why[:200]}")
        for e in guides.errors():
            for line in re.findall(r"`(fivemforge [^`]+)`", e["fix"]):
                if why := lines.problem(line, True):
                    wrong.append(f"{e['match'][:40]}: {line}: {why[:200]}")
        self.assertEqual(wrong, [])

    def test_no_example_is_told_twice(self):
        seen = defaultdict(set)
        for topic, g in guides.guides().items():
            for code in re.findall(r"^```(?:lua|js|html|css)\n(.*?)^```", g["body"], re.S | re.M):
                if code.count("\n") > 4:
                    seen[re.sub(r"\s+", " ", code)].add(topic)
        self.assertEqual([t for t in seen.values() if len(t) > 1], [])

    def test_links_between_guides_lead_somewhere(self):
        every = guides.guides()
        lost = []
        for topic, g in every.items():
            for other, part in re.findall(r"`(?:fivemforge )?guide ([a-z][a-z-]*)(?:#([a-z0-9-]+))?`", g["body"]):
                if other not in every and not lines.COMING.match(f"guide {other}") or part and other in every and part not in [guides.slug(n) for n, _ in guides.sections(every[other]["body"])]:
                    lost.append(f"{topic}: {other}#{part}")
        self.assertEqual(lost, [])

    def test_a_guide_fits_into_one_answer(self):
        self.assertEqual({t: len(g["body"]) for t, g in guides.guides().items() if len(g["body"]) > LONGER.get(t, LONGEST)}, {})


if __name__ == "__main__":
    unittest.main()
