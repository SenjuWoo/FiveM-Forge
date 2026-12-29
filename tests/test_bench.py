"""The benchmark of `check` may only get better: what it found once it has to find again, and correct code stays quiet. See bench.py."""
import json
import re
import unittest

import bench
from support import ROOT, Temp, needs

HERE = ("mistakes", "slips", "moments", "talk", "database", "pages", "settings", "people")  # the other modules have their cases in fixtures/lint


class Bench(Temp):
    def test_the_cases_are_whole(self):
        chosen = bench.cases()
        self.assertGreaterEqual(sum(c.planted for c in chosen), 128)
        for case in chosen:
            with self.subTest(case.name):
                self.assertRegex(case.name, r"^[a-z0-9-]+$")
                wrong, right = (case.build(self.dir / v, v == "wrong") for v in ("wrong", "right"))
                same = all((wrong / f).read_text("utf-8") == (right / f).read_text("utf-8") for f, _, _ in case.files)
                self.assertEqual(case.planted, not same)

    def test_every_rule_has_a_bug_it_finds(self):
        found = {rule for rules in json.loads(bench.SCORE.read_text("utf-8"))["found"].values() for rule in rules}
        for name in HERE:
            text = (ROOT / "src/fivemforge/lint" / f"{name}.py").read_text("utf-8")
            self.assertEqual(set(), set(re.findall(r'^rule\("([A-Z0-9-]+)"', text, re.M)) - found, name)

    @needs("esx", "qbcore", "qbox", "libs", "ox")
    def test_the_score_only_rises(self):
        chosen = bench.cases()
        was, now = json.loads(bench.SCORE.read_text("utf-8")), bench.score(chosen, bench.judge(chosen, self.dir))
        for name in sorted(was["found"].keys() - now["found"].keys()):
            with self.subTest(name):
                self.fail(f"found before by {', '.join(was['found'][name])}, not any more: python tests/bench.py -k {name}")
        for name, rules in now["false"].items():
            with self.subTest(name):
                self.assertLessEqual(set(rules), set(was["false"].get(name, [])), f"a new false alarm: python tests/bench.py -k {name}")
        if len(now["found"]) > len(was["found"]) or len(now["false"]) < len(was["false"]):
            print("better than the score on file: python tests/bench.py --write")


if __name__ == "__main__":
    unittest.main()
