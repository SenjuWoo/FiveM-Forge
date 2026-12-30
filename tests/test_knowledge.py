"""What the forge says it knows: a guess is called a guess, first errors of beginners are explained, tables have the rows their source lacks."""
import json
import os
import re
import sys
import unittest
import unittest.mock

from support import ROOT, Temp, needs, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import data, guides, natives
from fivemforge.commands.guiding import BIG


class Words(Temp):
    def test_a_guide_found_by_its_text_is_offered_as_a_guess(self):
        r = run("guide", "monetization", code=0)
        self.assertEqual(r["topic"], "rules-and-listing")
        self.assertIn("monetization", r["meant"])
        self.assertNotIn("meant", run("guide", "maps", code=0))

    def test_a_word_no_guide_is_about_leads_to_the_atlas(self):
        r = run("guide", "ytyp", code=2)
        self.assertEqual(r["next"], "fivemforge atlas ytyp")
        self.assertEqual(run("atlas", "ytyp", code=0)["what"], "ytyp")

    def test_the_catalog_takes_words_in_the_folder_one_stands_in(self):
        self.write("server.cfg", "ensure ox_inventory\n")
        self.resource("resources/ox_inventory", {"data/items.lua": "return { ['bread'] = { label = 'Bread', weight = 1 }, ['water'] = { label = 'Water', weight = 1 } }"})
        here = os.getcwd()
        os.chdir(self.dir)
        self.addCleanup(os.chdir, here)
        self.assertEqual(run("catalog", "items", "bread", code=0), {**run("catalog", ".", "items", "bread", code=0), "seconds": unittest.mock.ANY})


class Connecting(Temp):
    def test_the_first_errors_of_a_beginner_have_an_answer(self):
        for text in ("Connection timed out after 60 seconds", "Failed to getinfo server after 3 attempts", "Couldn't load resource my_map",
                     "Server->client connection timed out. Last seen 60000 msec ago."):
            with self.subTest(text):
                r = run("explain", text, code=0)
                self.assertTrue(r["items"][0]["fix"])
                self.assertIn("cannot-connect", json.dumps(r))


class Tables(unittest.TestCase):
    @needs("gamedata")
    def test_no_name_of_the_documentation_is_missing_from_the_shakes(self):
        text = " ".join(row.get("does") or row.get("d") or json.dumps(row) for row in natives.load() if "ShakeGameplayCam" in json.dumps(row))
        said = set(re.findall(r"\b[A-Z][A-Z0-9_]+_SHAKE(?:_[XZ])?\b", text))
        self.assertGreater(len(said), 60)
        self.assertEqual(said - {row[0] for row in data.table("camera-shakes").rows}, set())

    @needs("gamedata")
    def test_rows_that_were_added_are_there(self):
        added = json.loads((data.data_sources.SHIPPED / "additions.json").read_text(encoding="utf-8"))["tables"]
        for name, more in added.items():
            table = data.table(name.partition("#")[0])
            with self.subTest(name):
                self.assertIn(more["column"], table.columns)
                known = {str(cell) for row in table.rows for cell in row[:2]}
                self.assertGreater(len(known & {str(k) for k in more["more"]}), len(more["more"]) * 0.9)

    def test_one_place_says_how_heavy_a_car_may_be(self):
        self.assertIn("vehicle-model#budget", guides.guides()["optimization"]["body"])
        self.assertIsNone(re.search(r"\d+k", guides.guides()["optimization"]["body"].partition("vehicle-model#budget")[2].split("\n")[0]))

    def test_a_guide_is_shown_whole(self):
        self.assertLessEqual(9000, BIG)


if __name__ == "__main__":
    unittest.main()
