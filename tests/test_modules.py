"""Modules: what they promise about themselves, putting them together, the record, the upgrade, the removal, random combinations.

FORGE_COMBINATIONS=60 python tests/run_tests.py test_modules -k combinations     60 mixtures, each in every framework (about half an hour)
"""
import json
import os
import random
import re
import unittest
from concurrent.futures import ProcessPoolExecutor

from support import Temp, needs, run

from fivemforge import merge, modules
from fivemforge.util import ForgeError, read_text

EMPTY = "fx_version 'cerulean'\ngame 'gta5'\nlua54 'yes'\n\nversion '1.0.0'\n"
FRAMEWORKS = ("esx", "qbcore", "qbox", "ox", "none")
RECIPES = modules.known()
NEW = [n for n, r in RECIPES.items() if (r["dir"] / "files/modules").is_dir()]


def mixtures(count: int, seed: int) -> list[list[str]]:
    """Random groups of three to five recipes that may be in one resource and work in every framework."""
    dice, out = random.Random(seed), []
    everywhere = [n for n, r in RECIPES.items() if "auto" in ((r.get("vars") or {}).get("framework") or {"choices": ["auto"]})["choices"]]
    while len(out) < count:
        names = dice.sample(everywhere, dice.randint(3, 5))
        try:
            modules.order(names)
        except ForgeError:
            continue
        out.append(names)
    return out


def prove(folder, names: list[str], frameworks) -> str:
    """'' or what went wrong; runs in a worker process."""
    r = run("new", "script", folder.name, "--in", folder.parent, "--with", ",".join(names), code=None)
    if r["_exit"]:
        return f"{names}: new: {str(r)[:900]}"
    fit = [f for f in frameworks if f != "none" or "framework-layer" not in names]  # that one is about the frameworks
    for argv in (("check", folder), *(("test", folder, "--framework", f) for f in fit)):
        r = run(*argv, code=None)
        trouble = [r[k] for k in ("error", "findings", "failures", "errors", "unhandled", "defaulted") if r.get(k)]
        if trouble or argv[0] == "test" and not r["passed"]:
            return f"{folder.name} {names} {argv[0]} {argv[-1]}: {str(trouble)[:1500]}"
    return ""


class Descriptions(unittest.TestCase):
    def test_every_recipe_says_what_it_needs_and_gives(self):
        for name, r in RECIPES.items():
            with self.subTest(name):
                self.assertEqual({"version", "wish", "globals"} - set(r), set())
                modules.order([name])

    def test_the_names_a_recipe_promises_are_defined_and_no_others(self):
        for name, r in RECIPES.items():
            files = modules.own_files(name, modules.values(name, "town", "auto", "core", {}))
            made = {}
            for path, data in files.items():
                side = modules.side_of(path)
                if side:
                    made.setdefault(side, set()).update(modules.globals_of(data.decode()) - {"Config"})
            promised = {side: set(v) for side, v in (r.get("globals") or {}).items() if v}
            for path, data in modules.parts(name, modules.values(name, "town", "auto", "core", {})).items():  # a library whose code is a shared part
                side = modules.side_of(path)
                if side:
                    made.setdefault(side, set()).update(modules.globals_of(data.decode()) & promised.get(side, set()))
            for other in modules.order([name])[:-1]:  # `function Page.started()` is a field of what another one made
                for side, names in (RECIPES[other].get("globals") or {}).items():
                    made.get(side, set()).difference_update(names)
            with self.subTest(name):
                self.assertEqual({s: v for s, v in made.items() if v}, promised)

    def test_two_recipes_never_promise_the_same_name(self):
        owner = {}
        for name, r in RECIPES.items():
            for side, names in (r.get("globals") or {}).items():
                for word in names:
                    other = owner.setdefault((side, word), name)
                    both = set(r.get("provides", [])) & set(RECIPES[other].get("provides", []))
                    self.assertTrue(other == name or both, f"{word} ({side}): {other} and {name}")

    def test_the_texts_are_there_in_three_languages(self):
        for name in NEW:
            folder = RECIPES[name]["dir"] / "files/locales"
            if not folder.is_dir():
                continue
            en, *others = (json.loads(read_text(folder / f"{x}.json")) for x in ("en", "de", "es"))
            for other in others:
                with self.subTest(name):
                    self.assertEqual(set(en), set(other))
                    for key, text in en.items():
                        self.assertEqual(re.findall(r"%[sd%]", text), re.findall(r"%[sd%]", other[key]), key)


class Together(Temp):
    def make(self, name: str, names: str, *more) -> dict:
        return run("new", "script", name, "--in", self.dir, "--with", names, *more, code=0)

    def test_what_a_module_needs_comes_first(self):
        order = modules.order(["fishing", "skills"])
        for name in order:
            for need in RECIPES[name].get("needs", []):
                if not need.endswith("?"):
                    giver = [n for n in order if n == need or need in RECIPES[n].get("provides", [])]
                    self.assertLess(order.index(giver[0]), order.index(name), f"{name} before {need}")
        self.assertEqual(len(order), len(set(order)))

    def test_two_that_do_the_same_are_refused(self):
        r = run("new", "script", "town", "--in", self.dir, "--with", "minigame,minigames", code=2)
        self.assertIn("minigame", r["error"])
        self.assertTrue(r["next"])

    def test_a_ready_choice_takes_more_modules_and_a_framework(self):
        self.assertIn("missions", run("new", "quests", code=0)["modules"])
        r = run("new", "quests", "town", "--in", self.dir, "--with", "pets", "--set", "framework=qbox", code=0)
        self.assertLessEqual({"missions", "people", "pets"}, set(r["modules"]))
        self.assertEqual(merge.record(self.dir / "town")["framework"], "qbox")
        self.assertEqual(run("check", self.dir / "town", code=0)["findings"], [])

    def test_an_unknown_module_names_the_close_ones(self):
        r = run("new", "script", "town", "--in", self.dir, "--with", "fishin", code=2)
        self.assertIn("fishing", r["next"] + r["fix"])
        self.assertFalse((self.dir / "town").exists())

    def test_a_script_with_modules_is_checked_and_remembers_them(self):
        self.make("my-town", "reward,cooldown", "--set", "framework=qbox")
        folder = self.dir / "my-town"
        kept = merge.record(folder)
        self.assertEqual(kept["framework"], "qbox")
        self.assertLessEqual({"reward", "cooldown"}, set(kept["modules"]))
        self.assertEqual(run("check", folder, code=0)["findings"], [])
        r = run("recipe", "--in", folder, code=0)
        self.assertLessEqual({"reward", "cooldown"}, set(r["modules"]))

    def test_a_module_put_in_later_takes_the_framework_of_the_first(self):
        self.make("town", "reward", "--set", "framework=esx")
        run("add", "conditions", self.dir / "town", code=0)
        self.assertEqual(merge.record(self.dir / "town")["framework"], "esx")
        self.assertFalse((self.dir / "town/server/framework/qbox.lua").exists())

    def test_put_in_one_by_one_every_module_still_loads_after_what_it_uses(self):
        folder = self.resource("town", {"server.lua": "-- mine\n"})
        for name in ("daily", "cooldown", "crafting", "skills", "dealer", "fishing", "dispatch-alert", "missions", "crew"):
            run("add", name, folder, code=0)
            order = re.findall(r"'(?:modules/([\w-]+)/)server\.lua'", read_text(folder / "fxmanifest.lua"))
            self.assertEqual(len(order), len(set(order)), order)
            self.assertEqual([(a, b) for i, a in enumerate(order) for b in modules.below(a, order) if order.index(b) > i], [], name)
        self.assertEqual(run("check", folder, code=0)["findings"], [])

    def test_a_name_that_a_script_uses_already_is_found(self):
        self.write("town/fxmanifest.lua", EMPTY + "server_script 'server/main.lua'\n")
        self.write("town/server/main.lua", "Cooldown = {}\nfunction Cooldown.left() return 0 end\n")
        before = read_text(self.dir / "town/fxmanifest.lua")
        r = run("add", "cooldown", self.dir / "town", code=2)
        self.assertIn("Cooldown is defined in server/main.lua", r["error"])
        self.assertEqual(before, read_text(self.dir / "town/fxmanifest.lua"))
        self.assertFalse((self.dir / "town/modules").exists())

    def test_a_script_with_its_own_page_gets_no_second_one(self):
        self.write("town/fxmanifest.lua", EMPTY + "ui_page 'html/index.html'\nfile 'html/index.html'\n")
        self.write("town/html/index.html", "<!doctype html><title>Mine</title>")
        r = run("add", "skills", self.dir / "town", code=2)
        self.assertIn("only one", r["error"])

    def test_the_upgrade_leaves_a_changed_file_alone(self):
        self.make("town", "cooldown")
        folder = self.dir / "town"
        file = folder / "modules/cooldown/server.lua"
        kept = merge.record(folder)
        kept["modules"]["cooldown"]["files"]["modules/cooldown/server.lua"] = "0" * 16  # as if an older forge had written another one
        merge.write_bytes(folder / merge.RECORD, merge.as_json(kept))
        file.write_text(read_text(file) + "-- mine\n", encoding="utf-8")
        r = run("recipe", "--in", folder, "--upgrade", code=0)
        self.assertIn("modules/cooldown/server.lua", r["yours_kept"])
        self.assertIn("-- mine", read_text(file))
        run("recipe", "--in", folder, "--upgrade", "--force", code=0)
        self.assertNotIn("-- mine", read_text(file))

    def test_the_upgrade_brings_files_and_texts_the_old_version_did_not_have(self):
        self.make("town", "conditions")
        folder = self.dir / "town"
        manifest, whole = folder / "fxmanifest.lua", read_text(folder / "fxmanifest.lua")
        self.assertIn("modules/conditions/server.lua", whole)
        kept = merge.record(folder)
        del kept["modules"]["conditions"]["files"]["modules/conditions/server.lua"]
        merge.write_bytes(folder / merge.RECORD, merge.as_json(kept))
        (folder / "modules/conditions/server.lua").unlink()
        merge.write_text(manifest, "\n".join(line for line in whole.split("\n") if "modules/conditions/server.lua" not in line))
        words = json.loads(read_text(folder / "locales/en.json"))
        lost = words.pop("can_job")
        words["can_item"] = "my own words %s"
        merge.write_bytes(folder / "locales/en.json", merge.as_json(words))
        r = run("recipe", "--in", folder, "--upgrade", code=0)
        self.assertEqual(r["manifest_added"], ["server_script 'modules/conditions/server.lua'"])
        after = json.loads(read_text(folder / "locales/en.json"))
        self.assertEqual((after["can_job"], after["can_item"]), (lost, "my own words %s"))
        self.assertEqual(run("check", folder, code=0)["findings"], [])

    def test_a_record_cannot_reach_out_of_the_resource(self):
        self.make("town", "cooldown")
        self.write("precious.txt", "stay")
        kept = merge.record(self.dir / "town")
        kept["modules"]["cooldown"]["files"]["../precious.txt"] = merge.digest(b"stay")
        merge.write_bytes(self.dir / "town" / merge.RECORD, merge.as_json(kept))
        self.assertIn("outside the resource", run("recipe", "cooldown", "--in", self.dir / "town", "--remove", code=2)["error"])
        self.assertTrue((self.dir / "precious.txt").exists())

    def test_taking_one_out_leaves_the_rest_working(self):
        self.make("town", "conditions,cooldown")
        folder = self.dir / "town"
        run("recipe", "cooldown", "--in", folder, "--remove", code=0)
        self.assertFalse((folder / "modules/cooldown").exists())
        self.assertNotIn("modules/cooldown/", read_text(folder / "fxmanifest.lua"))
        self.assertEqual(run("check", folder, code=0)["findings"], [])
        r = run("recipe", "reward", "--in", folder, "--remove", code=2)
        self.assertIn("no record", r["error"])

    @needs("sim", "libs", "esx", "qbcore", "qbox", "ox")
    def test_random_combinations_work_together(self):
        """A few in each run of the suite; FORGE_COMBINATIONS asks for more, and for every framework."""
        count = int(os.environ.get("FORGE_COMBINATIONS", 0))
        jobs = []
        for i, names in enumerate(mixtures(count or 5, 2026)):
            place = self.dir / str(i) / (f"my-town-{i}" if i % 2 else f"my_town_{i}")
            place.parent.mkdir()
            jobs.append((place, names, FRAMEWORKS if count else (FRAMEWORKS[i % len(FRAMEWORKS)],)))
        with ProcessPoolExecutor(int(os.environ.get("FORGE_WORKERS", 4))) as pool:
            wrong = [x for x in pool.map(prove, *zip(*jobs)) if x]
        self.assertEqual("\n".join(wrong), "", f"{len(wrong)} of {len(jobs)}")


class Items(Temp):
    def test_the_items_of_all_modules_go_into_the_inventory(self):
        self.write("srv/resources/ox_inventory/fxmanifest.lua", EMPTY)
        self.write("srv/resources/ox_inventory/data/items.lua", "return {\n\t['coal'] = {\n\t\tlabel = 'Coal',\n\t},\n}\n")
        self.write("srv/resources/qbx_core/fxmanifest.lua", EMPTY)
        self.write("srv/server.cfg", "ensure ox_inventory\n")
        run("new", "script", "dig", "--in", self.dir / "srv/resources", "--with", "mining", code=0)
        r = run("add", "items", self.dir / "srv/resources/dig", "--server", self.dir / "srv", code=0)
        self.assertIn("pickaxe", r["added"])
        self.assertEqual(r["there_already"], ["coal"])
        self.assertIn("['pickaxe']", read_text(self.dir / "srv/resources/ox_inventory/data/items.lua"))
        self.assertIn("pickaxe", read_text(self.dir / "srv/resources/dig/README.md"))

    def test_a_script_without_items_says_so(self):
        run("new", "script", "town", "--in", self.dir, "--with", "cooldown", code=0)
        self.assertIn("brings items", run("add", "items", self.dir / "town", code=2)["error"])


if __name__ == "__main__":
    unittest.main()
