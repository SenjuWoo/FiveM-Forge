"""explain bad.log --good good.log: what stands only in the log of the bad session."""
import unittest

from support import Temp, run

GOOD = """[     1000] [         FiveM]             MainThrd/ ResourceCache::AddEntry: Saved cache:v1:{sha} to the index cache
[     1100] [       GTAProc]             MainThrd/ Loading mounted data files (total: 194)
[     1200] [       GTAProc]             MainThrd/ can't register cache:/town/a.cwproj: no streaming module (does this file even belong in stream?)
[     1300] [       GTAProc]             MainThrd/ loading CARCOLS_FILE pack:/data/one/carcols.meta.
[     1301] [       GTAProc]             MainThrd/ loading CARCOLS_FILE pack:/data/two/carcols.meta.
[     1400] [       GTAProc]             MainThrd/ Physics ready after {ms} ms
[     1500] [       GTAProc]             MainThrd/ Joined as net id {n}
"""
BAD = """[     2000] [         FiveM]             MainThrd/ ResourceCache::AddEntry: Saved cache:v1:ffffffffffffffff to the index cache
[     2100] [       GTAProc]             MainThrd/ Loading mounted data files (total: 172)
[     2150] [       GTAProc]             MainThrd/ Loaded graphics mod: C:\\games\\plugins/dxgi.dll
[     2200] [       GTAProc]             MainThrd/ can't register cache:/town/a.cwproj: no streaming module (does this file even belong in stream?)
[     2300] [       GTAProc]             MainThrd/ Archetype registration failed (FreeCount=0)
[     2301] [       GTAProc]             MainThrd/ Archetype registration failed (FreeCount=0)
[     2400] [       GTAProc]             MainThrd/ Physics ready after 77 ms
[     2500] [       GTAProc]             MainThrd/ Joined as net id 91
"""


class LogCompare(Temp):
    def setUp(self):
        super().setUp()
        self.bad = self.write("bad.log", BAD)
        self.good = [self.write(f"good{i}.log", GOOD.format(sha="ab" * 8, ms=10 * i, n=i)) for i in (3, 5)]

    def ask(self, *more, code: int | None = None) -> dict:
        return run("explain", self.bad, "--good", self.good[0], "--good", self.good[1], *more, code=code)

    def test_the_problem_that_only_the_bad_one_has(self):
        r = self.ask(code=1)
        self.assertEqual(1, len(r["only_in_the_bad_one"]))
        row = r["only_in_the_bad_one"][0]
        self.assertIn("Archetype registration failed", row["text"])
        self.assertEqual((5, 2), (row["line"], row["count"]))
        self.assertIn("next start", row["fix"])
        self.assertIn("while the player joins", row["fix"])      # two far places at once: the moment in the log tells it

    def test_what_is_in_both_is_not_the_cause(self):
        self.assertIn("no streaming module", " ".join(self.ask()["in_both_so_not_the_cause"]))

    def test_a_graphics_mod_is_new_and_no_problem(self):
        self.assertIn("Loaded graphics mod", " ".join(x["text"] for x in self.ask()["other_new_lines"]))

    def test_what_is_missing_now_is_one_line_with_a_number(self):
        rows = self.ask()["missing_now"]
        self.assertEqual([2], [x.get("count") for x in rows if "CARCOLS" in x["text"]])

    def test_only_numbers_that_stay_the_same_in_good_sessions_count(self):
        rows = self.ask()["other_numbers"]
        self.assertEqual([("Loading mounted data files (total: 194)", "Loading mounted data files (total: 172)")], [(x["was"], x["is"]) for x in rows])

    def test_two_good_sessions(self):
        r = run("explain", self.good[0], "--good", self.good[1], code=0)
        self.assertTrue(r["ok"])
        self.assertIn("tip", r)

    def test_a_wrong_question_says_how_to_ask(self):
        self.assertIn("--good", run("explain", self.bad, "--good", self.dir / "none.log", code=2)["fix"])
        self.assertIn("same file", run("explain", self.bad, "--good", self.bad, code=2)["error"])
        self.assertIn("two logs", run("explain", "some text", "--good", self.good[0], code=2)["fix"])


class GraphicsMod(Temp):
    def test_it_is_normal_and_comes_last(self):
        r = run("explain", self.write("client.log", BAD))
        rows = next(v for v in r.values() if isinstance(v, list) and v and isinstance(v[0], dict) and "means" in v[0])
        mod = [x for x in rows if "graphics mod" in x["text"]]
        self.assertTrue(mod and mod[0]["means"].startswith("normal"), rows)
        self.assertNotIn("stopped", mod[0]["means"])
        self.assertTrue(rows[-1]["means"].startswith("normal"))


if __name__ == "__main__":
    unittest.main()
