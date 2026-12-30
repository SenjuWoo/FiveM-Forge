"""find: names of the game by what people call them. The questions lie in find_questions.json."""
import json
import re
import sys
import unittest
from unittest import mock

from support import ROOT, Temp, ready, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import data, finder
from fivemforge.registry import COMMANDS, load
from fivemforge.util import KNOWLEDGE, ForgeError, dumps, load_json

QUESTIONS = json.loads((ROOT / "tests/find_questions.json").read_text(encoding="utf-8"))["questions"]
WORDS = load_json(KNOWLEDGE / "words.json")
LISTS = unittest.skipUnless(ready("gamedata") and (data.data_sources.tables_dir() / "anims.json.gz").is_file(), "fivemforge setup gamedata; fivemforge data anims")


@LISTS
class Questions(unittest.TestCase):
    def test_most_are_answered_first_and_nearly_all_among_five(self):
        """A change of the word file may win some and lose one: the floor is the share of all."""
        first, five, lost = 0, 0, []
        for question, kind, names in QUESTIONS:
            r = finder.find(question)
            hits = [" ".join(str(v) for v in h.values() if not isinstance(v, list | dict)) for h in r["hits"]] if r["kind"] == kind else []
            first += bool(hits) and bool(re.search(names, hits[0], re.I))
            if any(re.search(names, h, re.I) for h in hits):
                five += 1
            else:
                lost.append(f"{question}: {r['kind']} {[finder._name(h) for h in r['hits']]}")
        self.assertGreaterEqual(len(QUESTIONS), 150)
        self.assertGreaterEqual(first / len(QUESTIONS), 0.93, lost)
        self.assertGreaterEqual(five / len(QUESTIONS), 0.97, lost)


@LISTS
class Words(unittest.TestCase):
    def test_every_picked_answer_exists(self):
        for kind, _, name, _ in WORDS["picks"]:
            with self.subTest(name):
                hit = finder._picked(kind, name, "")
                if "dict" in hit:
                    table = data.table("anims" if "clip" in hit else "particles")
                    self.assertTrue(any(r[0] == hit["dict"] and (hit["clip"] in r[1] if "clip" in hit else hit["effect"] == r[1]) for r in table.rows))
                elif "set" in hit:
                    self.assertIn([hit["name"], hit["set"]], data.table("sounds").rows)
                else:
                    self.assertGreater(len(hit), 2, "in none of the lists of its kind")

    def test_no_word_is_said_twice(self):
        for part in ("same", "kinds", "nouns"):
            said = [finder.plain(s) for say in (WORDS[part] if part == "same" else WORDS[part].values()) for s in say.split(",")]
            self.assertEqual(sorted({s for s in said if said.count(s) > 1}), [], part)

    def test_every_meaning_leads_to_a_name(self):
        """A word line whose words no name has helps nobody."""
        every = set().union(*(finder._index(k).has for k in finder.SOURCES if k != "speech"))        # its table is large, and only there after somebody asked for it
        text = " ".join(every)
        self.assertEqual([say for say, use in WORDS["same"].items() if not any(part in text for token in use.split() for part in [token.split("+")[0]])], [])

    def test_kinds_are_lists_the_forge_has(self):
        self.assertEqual({*WORDS["kinds"], *WORDS["nouns"]} - {*finder.SOURCES}, set())
        for kind, tables in finder.SOURCES.items():
            for table, names, more in tables:
                if table == "speeches":
                    continue        # large, and only there after somebody asked for it
                self.assertEqual({*names, *more} - {*data.table(table).columns}, set(), kind)


@LISTS
class Command(Temp):
    def test_the_answer_can_be_used(self):
        r = run("find", "cash", "register", code=0)
        self.assertEqual((r["kind"], r["hits"][0]["name"]), ("props", "prop_till_01"))
        self.assertRegex(r["hits"][0]["size"], r"^0\.4 x 0\.6 x 0\.4 m$")
        self.assertIn("CreateObject(`prop_till_01`", r["use"])
        self.assertIn("nobody looked", r["sure"])
        self.assertTrue(r["next"].startswith("fivemforge vanilla preview prop_till_01"))
        self.assertIn("PlaySoundFrontend(-1, 'PURCHASE', 'HUD_LIQUOR_STORE_SOUNDSET', true)", run("find", "sound of a cash register", code=0)["use"])
        self.assertIn("TaskStartScenarioInPlace(ped, 'WORLD_HUMAN_LEANING'", run("find", "someone leaning on a wall", code=0)["use"])
        self.assertIn("SetBlipSprite(blip, 361)", run("find", "icon for a gas station", code=0)["use"])

    def test_it_says_what_it_left_out(self):
        self.assertIn("headless", run("find", "headless chair", code=0)["left_out"])
        self.assertNotIn("left_out", run("find", "fast police car", code=0), "fast is a choice among cars, not a lost word")

    def test_nothing_found_offers_words(self):
        r = run("find", "dumpsterr", code=1)
        self.assertIn("dumpster", r["try"])
        self.assertTrue(r["next"].startswith("fivemforge find dumpster"))
        self.assertTrue(run("find", "xyzzyplugh", code=1)["next"].startswith("fivemforge search"))

    def test_size_and_kind(self):
        for h in run("find", "bench", "--size", "1-2.5", "--limit", "9", code=0)["hits"]:
            self.assertTrue(1 <= max(float(n) for n in re.findall(r"[\d.]+", h["size"])) <= 2.5, h)
        self.assertEqual(run("find", "fire", "--kind", "effects", code=0)["kind"], "effects")
        for bad in ("big", "3-1", "-2"):
            self.assertIn("metres", run("find", "bench", f"--size={bad}", code=2)["fix"])
        self.assertEqual(run("find", "?!", code=2)["next"], 'fivemforge find "cash register"')

    def test_answers_stay_short_and_name_real_commands(self):
        load()
        self.assertLess(len(dumps(run("find", code=0))), 4000)
        for kind in finder.SOURCES:
            with self.subTest(kind):
                r = run("find", "a", "red", "--kind", kind, "--limit", "40", code=None)
                self.assertLess(len(dumps(r)), 8000)
                self.assertIn(r["next"].split()[1], COMMANDS)

    def test_variants_are_one_answer(self):
        hits = run("find", "bench", "--kind", "props", "--limit", "8", code=0)["hits"]
        names = [finder._family(h) for h in hits]
        self.assertEqual(len(names), len(set(names)), names)
        self.assertTrue(any(h.get("variants", 1) > 1 for h in hits))
        self.assertEqual("prop_bench", finder._family({"name": "prop_bench_01a"}))

    def test_a_list_that_is_not_there_does_not_stop_the_others(self):
        real = data.table
        def table(name, *more):
            if name in ("anims", "sounds"):
                raise ForgeError(f"the table {name} is not on this PC", "fetch it", next="fivemforge setup gamedata")
            return real(name, *more)
        with mock.patch.object(finder.data, "table", table):
            r = run("find", "cash", "register", code=0)
            self.assertEqual(r["hits"][0]["name"], "prop_till_01")
            self.assertIn("anims, sounds", r["not_asked"])
            self.assertIn("sounds", run("find", "cash", "register", "--kind", "sounds", code=2)["error"])
        self.assertNotIn("not_asked", run("find", "cash", "register", code=0))


if __name__ == "__main__":
    unittest.main()
