"""The router: requests of all kinds against the goals, the four kinds of answers, the menu, and the data behind them.

`python -X utf8 tests/test_route.py` prints the numbers; with `--misses` also what went wrong among the requests that may be tuned on.
"""
import json
import re
import sys
import unittest
from collections import Counter

from support import FIXTURES, ROOT, run

from fivemforge import guides, scaffold, search
from fivemforge.route import cards, ranking, words
from fivemforge.route.decide import decide
from fivemforge.util import dumps, load_json


# A route that came after the requests were written, and does the same job for a part of them.
LATER = {"mlo-build": {"mlo-ready"}, "stuck-joining": {"cannot-join"}, "publish-server": {"cannot-join"}, "server-performance": {"what-costs"},
         "find-data": {"find-thing"}, "map-remove": {"map-house-away", "replace-building"}, "hosted-mailbox": {"dev-hosted"}}


def measure(name: str) -> tuple[Counter, list[str]]:
    """Per language and for all: how many were asked, right at first, right among the first three, sure, sure and wrong."""
    known, out, misses = {it["id"] for it in cards.wishes()}, Counter(), []
    for lang, text, wants in load_json(FIXTURES / name)["requests"]:
        if wants[0] not in known and not wants[0].startswith("kind:"):
            continue        # the route it was written for is not in this copy
        got, wants = decide(text), [*wants, *(n for w in wants for n in LATER.get(w, ()))]
        right = [i in wants for i in got["offered"][:3]]
        kind, sure = f"kind:{got['kind']}" in wants, got["kind"] in ("do", "gap")
        first = kind or right[:1] == [True]
        for k in (lang, "all"):
            out.update({(k, "asked"): 1, (k, "first"): first, (k, "three"): kind or any(right), (k, "sure"): sure, (k, "wrong"): sure and not first})
        if not first:
            misses.append(f"{got['kind']} {text!r}: {got['offered'][:3]}, wanted {wants[:3]}")
    return out, misses


class Goals(unittest.TestCase):
    """The aim is 80, 95 and 5 in 100. A floor lies a little below what is reached, so that a new route cannot make it worse unseen."""

    def level(self, name: str, first: float, three: float, sure: float) -> None:
        got, _ = measure(name)
        share = {k: round(got["all", k] / got["all", "asked"], 3) for k in ("first", "three", "sure", "wrong")}
        self.assertGreater(got["all", "asked"], 100)
        self.assertGreaterEqual(share["first"], first, share)
        self.assertGreaterEqual(share["three"], three, share)
        self.assertLessEqual(share["wrong"], 0.05, share)
        self.assertGreaterEqual(share["sure"], sure, f"a router that is never sure helps nobody: {share}")

    def test_requests_nobody_tuned_on(self):
        self.level("plan_unseen.json", 0.74, 0.88, 0.38)

    def test_requests_as_people_speak(self):
        self.level("plan_spoken.json", 0.78, 0.90, 0.42)


class Answers(unittest.TestCase):
    def test_a_clear_wish_gets_its_steps(self):
        r = run("plan", "a shop where players buy fishing gear, for qbox", code=0)
        self.assertEqual((r["kind"], r["route"]), ("do", "shop-script"))
        self.assertIn("framework=qbox", dumps(r["steps"]))
        self.assertEqual(r["next"], next(s["run"] for s in r["steps"] if s.get("run")))
        self.assertLessEqual({"<name>", "<resource>"}, r["fill_in"].keys())

    def test_a_doubt_is_a_choice(self):
        r = run("plan", "make the thing with the lights better", code=0)
        self.assertEqual(r["kind"], "choose")
        self.assertGreaterEqual(len(r["choose"]), 3)
        for line in r["choose"]:
            self.assertIn(run(*line["next"].split()[1:], code=0)["kind"], ("do", "gap"), line)

    def test_no_thing_is_a_question(self):
        for text in ("it does not work", "es geht nicht", "no funciona"):
            with self.subTest(text):
                r = run("plan", text, code=0)
                self.assertEqual(r["kind"], "ask")
                self.assertIn("explain", r["next"])

    def test_what_no_tool_makes(self):
        for text in ("fivem on ps5", "a script for gta 6", "make me an aimbot"):
            with self.subTest(text):
                r = run("plan", text, code=0)
                self.assertEqual(r["kind"], "gap")
                self.assertTrue(r["note"] and r["choose"] and r["next"])

    def test_names_and_framework_stand_in_the_commands(self):
        self.assertIn("sultanrs", dumps(run("plan", "make the sultan rs faster", code=0)["understood"]))
        self.assertIn("framework=qbox", dumps(run("plan", "--route", "job-script", "qbox", code=0)["steps"]))

    def test_three_languages(self):
        for text, route in (("ich möchte einen laden für essen mit qbox", "shop-script"), ("ein auto hinzufügen", "vehicle-new"), ("was jetzt", "what-now"),
                            ("quiero añadir un coche a mi servidor", "vehicle-new"), ("qué puedes hacer", "what-is-possible")):
            with self.subTest(text):
                self.assertEqual(run("plan", text, code=0).get("route"), route)

    def test_wrong_calls_say_what_is_right(self):
        self.assertIn("shop-script", run("plan", "--route", "shop-scrip", code=2)["next"])
        self.assertIn("--menu", run("plan", "--route", "zzzz", code=2)["next"])
        self.assertIn("areas:", run("plan", "--menu", "quantum", code=2)["fix"])
        self.assertEqual(run("plan", "--menu", "vehicle", code=0)["area"], "vehicles")
        self.assertFalse(run("plan", "zzxq vvkw", code=1)["ok"])

    def test_every_answer_is_short_and_has_a_next(self):
        for text in ("a car", "help", "police", "make it better", "x", "a map with a house and a car and a shop and a job for police, and a phone app"):
            with self.subTest(text):
                r = run("plan", text)
                self.assertLess(len(dumps(r).encode()), 8000)
                self.assertTrue(r["next"].startswith("fivemforge "))


class Data(unittest.TestCase):
    def test_every_route_has_a_line_and_an_area(self):
        """A new route needs `if` and `also` in a card and a place in areas.json; without them it works, with its title as the line."""
        listed = [r for a in load_json(words.FOLDER / "areas.json").values() for r in a["routes"]]
        said = [k for f in (words.FOLDER / "cards").glob("*.json") for k in load_json(f)]
        for where in (listed, said):
            self.assertEqual([], [k for k, n in Counter(where).items() if n > 1])
            self.assertEqual([], [it["id"] for it in guides.intents() if it["id"] not in where])

    def test_the_menu_leads_everywhere(self):
        for area in run("plan", "--menu", code=0)["areas"]:
            with self.subTest(area):
                r = run("plan", "--menu", area, code=0)
                self.assertTrue(r["routes"])
                self.assertLess(len(dumps(r).encode()), 8000)

    def test_gaps_name_routes_that_exist(self):
        known = {it["id"] for it in guides.intents()}
        for it in cards.wishes():
            if it.get("gap"):
                with self.subTest(it["id"]):
                    self.assertTrue(known & set(it["nearest"]))
                    self.assertTrue(it["say"] and len(it["match"]) > 3)

    def test_a_word_has_one_meaning(self):
        """In two rows it would mean whichever came last."""
        tables = {"english": [w for v in load_json(words.FOLDER / "english.json")["ideas"].values() for w in set(v.split())]}
        for lang in ("german", "spanish"):
            tables[lang] = [w.strip() for v in load_json(words.FOLDER / f"{lang}.json")["words"].values() for w in v.split(",")]
        for lang, table in tables.items():
            self.assertEqual([], [w for w, n in Counter(table).items() if n > 1], lang)

    def test_a_step_names_settings_the_template_has(self):
        """`set the prices in config/server.lua` helps nobody when the prices are somewhere else."""
        lost = []
        for intent in guides.intents():
            made = re.search(r"fivemforge new (\S+)", " ".join(s.get("run", "") for s in intent["steps"]))
            named = {f for s in intent["steps"] for f in re.findall(r"(?<![\w/])config/\w+\.lua", s.get("do", ""))}
            if made and made[1] not in ("page", "script") and named:
                lost += [f"{intent['id']}: {f}" for f in named - set(scaffold.files(made[1], "demo")[0])]
        self.assertEqual([], lost)
        steps = next(i for i in guides.intents() if i["id"] == "shop-script")["steps"]
        goods = next(f for f in re.findall(r"config/\w+\.lua", dumps(steps)))
        self.assertIn(b"price =", scaffold.files("shop", "demo")[0][goods])

    def test_what_can_be_made_is_found_by_its_title(self):
        """Every template and recipe, asked for with its own title, is in one of the first three routes or in the search."""
        own, lost = ROOT / "src/fivemforge", []
        made = [(f.parent.name, "new", load_json(f).get("title", f.parent.name)) for f in own.glob("templates/*/template.json")]
        recipes = [(f.parent.name, load_json(f)) for f in own.glob("knowledge/recipes/*/recipe.json")]
        made += [(name, "recipe", r["title"]) for name, r in recipes if r.get("group") != "library"]     # those only help other recipes
        self.assertGreater(len(made), 50)
        steps = {it["id"]: dumps(it["steps"]) for it in cards.wishes()}
        for name, command, title in made:
            call = re.compile(rf"fivemforge {command} {re.escape(name)}(?![\w-])")
            routes = [it["id"] for _, it in ranking.score(title)[0][:3]]
            if not any(call.search(steps[r]) for r in routes) and not any(call.search(h["open"]) for h in search.find(title, 8)["hits"]):
                lost.append(f"{command} {name}: {title!r} leads to {routes}")
        self.assertEqual([], lost)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] != "--misses":
        unittest.main()
    for file in ("plan_unseen.json", "plan_spoken.json"):
        counts, missed = measure(file)
        print(file, json.dumps({lang: {k: round(100 * counts[lang, k] / counts[lang, "asked"]) for k in ("first", "three", "sure", "wrong")}
                                for lang in ("all", "en", "de", "es")}))
        if "--misses" in sys.argv and file != "plan_unseen.json":
            print(*missed, sep="\n")
