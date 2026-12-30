"""The atlas: every entry is complete, says only what exists, and is found by the words of beginners."""
import re
import sys
import unittest

import lines
from support import ROOT, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import atlas, guides, natives
from fivemforge.util import dumps

# What somebody asks -> the entry that has to come first.
ASKED = {
    "what is a ytyp": "ytyp", "was ist ein mlo": "mlo", "que es un recurso": "resource", "what does ensure do": "restart", "what is a hash": "model", "how do i ban somebody": "ban",
    "how do i add items": "item", "wie mache ich ein eigenes auto": "vehicle-metas", "como hago una tienda": "shop", "my own radio station": "radio-station", "why do i fall through the floor": "collision",
    "make the city snowy": "weather-time", "how many players can i have": "onesync", "my car has no sound": "engine-sound", "fxap": "escrow", "zombies": "npc", "what is lua": "lua", "Türen abschließen": "door",
    "Tuer": "door", "change the loading screen": "loading-screen", "webhook": "webhook", "what does escrow mean": "escrow", "routing bucket": "bucket", "third eye": "zone", "backup": "backup", "tattoo": "tattoo",
    "someone is a cheater": "anticheat", "resmon": "resmon", "matricula": "plate-keys", "gefängnis": "job", "elevator": "zone", "how do i use git": "git", "error": "error-message", "invisible wall": "collision",
}
IDEAS = {
    "a bakery where players bake bread and deliver it with a van": {"job", "crafting", "vehicle-metas"},
    "difference between client and server": {"client-side", "server-side"},
    "ein nachtclub mit musik und dj": {"mlo", "radio-station"},
    "a wedding with a photographer": {"synced-scene", "camera"},
    "zombies at night attack the city": {"npc", "weather-time"},
}


class Entries(unittest.TestCase):
    def test_ideas_as_people_say_them(self):
        for idea, first in {"a bar where I can play guitar": "mlo", "hunger and thirst": "needs", "noclip": "staff-tools", "speed camera": "zone", "battle royale": "bucket",
                            "gta 6 map": "ymap", "eine schule": "mlo", "secret bunker": "mlo", "elections for mayor": "nui"}.items():
            with self.subTest(idea):
                self.assertEqual(atlas.find(idea)[0]["id"], first)

    def test_a_sentence_it_does_not_know_goes_to_plan(self):
        r = run("atlas", "something with purple turnips on tuesday", code=1)
        self.assertTrue(r["next"].startswith("fivemforge plan "), r)

    def test_there_is_one_for_everything_and_each_is_whole(self):
        self.assertGreaterEqual(len(atlas.entries()), 150)
        self.assertEqual(len(atlas.entries()), sum(len(g["entries"]) for g in atlas.groups().values()), "an id is there twice")
        for i, e in atlas.entries().items():
            with self.subTest(i):
                self.assertEqual({"id", "term", "words", "plain", "how", "run", "easy", "hard", "example", "traps", "guides"} - {k for k, v in e.items() if v}, set())
                self.assertGreaterEqual(len(e["words"]), 6, "too few ways of asking")
                self.assertLess(len(e["plain"]), 260)
                self.assertTrue(atlas.runs(e["run"]), "this forge has none of its commands")
                self.assertEqual([x for x in e.get("see", []) if x not in atlas.entries() or x == i], [])

    def test_no_word_belongs_to_two(self):
        said = {}
        for e in atlas.entries().values():
            for w in {atlas._stems(w) for w in e["words"]}:
                said.setdefault(w, []).append(e["id"])
        self.assertEqual({" ".join(w): ids for w, ids in said.items() if len(ids) > 1}, {})

    def test_every_command_can_be_typed(self):
        asked = [(e["id"], line) for e in atlas.entries().values() for line in [*e["run"], *(f"guide {g}" for g in e["guides"])]]
        asked += [(t["id"], line) for t in atlas.trees() for way in t["ways"] for line in way["run"]]
        self.assertEqual([(i, line, why) for i, line in asked if (why := lines.problem(line))], [])

    def test_sections_natives_and_links_exist(self):
        known, functions = natives.index()["by_lua"], {r[0] for r in atlas.data.table("runtime-functions").rows}
        for e in atlas.entries().values():
            for g in e["guides"]:
                topic, _, part = g.partition("#")
                if topic in guides.guides() and part:
                    self.assertIn(part, [guides.slug(n) for n, _ in guides.sections(guides.guides()[topic]["body"])], e["id"])
            for n in re.findall(r"`([A-Z][a-z]+(?:[A-Z][A-Za-z]*)+)\(", " ".join([e["how"], e["example"], *e["traps"]])):
                self.assertTrue(n in known or n in functions, f"{e['id']}: {n}")
        for t in atlas.trees():
            self.assertEqual([x for way in t["ways"] for x in way.get("see", []) if x not in atlas.entries()], [], t["id"])

    def test_pictures_name_entries(self):
        for p in atlas.pictures():
            self.assertEqual([x for x in p["about"] if x not in atlas.entries()], [])
            self.assertLessEqual(max(map(len, p["text"].split("\n"))), 100)


class Asking(unittest.TestCase):
    def test_beginners_words_lead_to_the_entry(self):
        self.assertEqual({q: (atlas.find(q) or [{"id": None}])[0]["id"] for q in ASKED}, ASKED)

    def test_an_idea_comes_apart(self):
        for text, ids in IDEAS.items():
            self.assertEqual({e["id"] for e in atlas.parts(text)}, ids, text)

    def test_the_words_of_an_entry_lead_to_it(self):
        lost = [(w, e["id"], [x["id"] for x in atlas.find(w)][:1]) for e in atlas.entries().values() for w in [e["term"], e["id"].replace("-", " "), *e["words"]] if atlas.find(w)[:1] != [e]]
        self.assertEqual(lost, [])


class Command(unittest.TestCase):
    def test_a_word(self):
        r = run("atlas", "what", "is", "an", "mlo", code=0)
        self.assertEqual(r["what"], "MLO")
        self.assertTrue(r["is"] and r["easy"] and r["hard"] and r["traps"] and r["steps"])
        self.assertEqual(r["not_sure_which_way"], "fivemforge atlas tree interior")

    def test_an_idea(self):
        r = run("atlas", next(iter(IDEAS)), code=0)
        self.assertEqual(len(r["made_of"]), 3)
        self.assertTrue(r["next"].startswith('fivemforge plan "a bakery'))

    def test_the_whole_map(self):
        r = run("atlas", code=0)
        self.assertEqual({*r["groups"]}, {*atlas.groups()})
        self.assertLess(len(dumps(r)), 3500)
        for g in r["groups"]:
            self.assertLess(len(dumps(run("atlas", g, code=0))), 6000)
        for t in r["questions"]:
            self.assertEqual(run("atlas", "tree", t, code=0)["question"], r["questions"][t])
        for p in r["pictures"]:
            self.assertGreater(len(run("atlas", "picture", p, code=0)["picture"]), 3)

    def test_what_it_does_not_have(self):
        self.assertEqual(run("atlas", "ytpy", code=1)["next"], "fivemforge atlas ytyp")
        self.assertEqual(run("atlas", "qwertzuiop", code=1)["next"], "fivemforge search qwertzuiop")
        self.assertIn("interior", run("atlas", "tree", "nothing", code=1)["questions"])
        self.assertIn("mlo", run("atlas", "picture", "nothing", code=1)["pictures"])

    def test_guide_and_search_lead_here(self):
        self.assertEqual(run("guide", "ytyp", code=2)["next"], "fivemforge atlas ytyp")
        self.assertIn("fivemforge atlas ytyp", [h["open"] for h in run("search", "ytyp", code=0)["hits"]])

    def test_answers_stay_short(self):
        for i in atlas.entries():
            self.assertLess(len(dumps(run("atlas", i, code=0))), 4500, i)


if __name__ == "__main__":
    unittest.main()
