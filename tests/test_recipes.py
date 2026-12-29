"""recipe: every recipe with every choice of its options works in an empty resource; list, show and insert behave."""
import os
import sys
import unittest
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

from support import ROOT, Temp, needs, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import merge  # noqa: E402
from fivemforge.commands.recipes import recipes  # noqa: E402

FRAMEWORKS = ("esx", "qbcore", "qbox", "ox")
EMPTY = "fx_version 'cerulean'\ngame 'gta5'\n\nversion '1.0.0'\n"


def prove(folder: Path, name: str, chosen: dict) -> str:
    """'' or what went wrong; runs in a worker process."""
    framework = chosen.get("framework")
    on = FRAMEWORKS if framework == "auto" else (framework,) if framework in FRAMEWORKS else ()
    options = [x for k, v in chosen.items() for x in ("--set", f"{k}={v}")]
    for argv in (("recipe", name, "--into", folder, *options), ("check", folder), *([("test", folder, "--framework", f) for f in on] or [("test", folder)])):
        r = run(*argv, code=None)
        trouble = [r[k] for k in ("error", "findings", "failures", "errors", "warnings", "unhandled", "defaulted") if r.get(k)]
        if trouble or argv[0] == "test" and not r["passed"]:
            return f"{name} {chosen} {argv[0]}: {str(trouble)[:1500]}"
    return ""


class EveryRecipe(Temp):
    @needs("sim", "libs", *FRAMEWORKS)
    def test_works_in_an_empty_resource(self):
        jobs = []
        run("server", "create", self.dir / "own", "--framework", "own", code=0)
        for name, r in recipes().items():
            if (r["dir"] / "files/modules").is_dir():  # one framework each here; test_modules mixes them in all
                self.write(f"{name}/my-demo/fxmanifest.lua", EMPTY)
                jobs.append((self.dir / name / "my-demo", name, {"framework": FRAMEWORKS[len(jobs) % len(FRAMEWORKS)]}))
                continue
            options = {k: [*v["choices"], ",".join(v["choices"])] if v.get("many") else v.get("choices") or [v["default"]]
                       for k, v in (r.get("vars") or {}).items()}
            for i, c in enumerate(product(*options.values())):
                chosen = dict(zip(options, c))
                place = f"own/resources/[local]/{name.replace('-', '_')}_{i}" if chosen.get("framework") == "own" else f"{name}-{i}/my-demo"
                self.write(f"{place}/fxmanifest.lua", EMPTY)
                jobs.append((self.dir / place, name, chosen))
            # and in a resource whose framework has a character screen that moves the player
            choices = (r.get("vars") or {}).get("framework", {}).get("choices")
            for core, place in (("qbx_core", f"{name}-q/my_demo"), ("core", f"own/resources/[local]/{name.replace('-', '_')}_q")):
                if core != "core" or not choices or "own" in choices:
                    self.write(f"{place}/fxmanifest.lua", EMPTY + f"dependency '{core}'\n")
                    jobs.append((self.dir / place, name, {}))
        with ProcessPoolExecutor(max(4, (os.cpu_count() or 4) // 2)) as pool:
            wrong = [x for x in pool.map(prove, *zip(*jobs)) if x]
        self.assertEqual("\n".join(wrong), "", f"{len(wrong)} of {len(jobs)}")

    def test_descriptions_are_complete(self):
        for name, r in recipes().items():
            with self.subTest(name):
                self.assertEqual({"title", "group", "summary", "words", "use"} - set(r), set())
                self.assertTrue(list((r["dir"] / "files/tests").glob("*_spec.lua")), "no spec")

    @needs("sim", "libs")
    def test_all_recipes_live_together_in_one_resource(self):
        folder, inside = self.resource("all", {}), set()
        for name, r in recipes().items():
            if name in merge.record(folder).get("modules", {}) or inside & set(r.get("provides", [])):
                continue  # two recipes for the same thing: one of them is enough
            run("recipe", name, "--into", folder, code=0)
            for one in merge.record(folder)["modules"]:
                inside |= set(recipes()[one].get("provides", []))
        self.assertEqual(run("check", folder, code=None)["findings"], [])
        r = run("boot", folder, "--players", 2, "--seconds", 3, "--framework", "qbox", code=0)
        self.assertFalse(r.get("errors"))


class Command(Temp):
    def setUp(self):
        super().setUp()
        self.folder = self.dir / "town"
        self.write("town/fxmanifest.lua", EMPTY)

    def manifest(self) -> str:
        return (self.folder / "fxmanifest.lua").read_text(encoding="utf-8")

    def test_list_names_all(self):
        groups = run("recipe", code=0)["recipes"]
        self.assertEqual({k for g in groups.values() for k in g}, set(recipes()))

    def test_show_has_code_and_the_call(self):
        r = run("recipe", "instance", code=0)
        self.assertIn("SetPlayerRoutingBucket", str(r))
        self.assertTrue(r["use"])

    def test_an_inventory_the_code_calls_is_a_dependency(self):
        r = run("recipe", "inventory-guard", "--into", self.folder, "--set", "framework=esx", code=0)
        self.assertIn("dependency 'ox_inventory'", r["manifest_added"])
        self.assertNotIn("dependency", str(run("recipe", "instance", "--into", self.folder, code=0)["manifest_added"]))

    def test_insert_adds_only_what_the_manifest_lacks(self):
        r = run("recipe", "instance", "--into", self.folder, code=0)
        for line in r["manifest_added"]:
            self.assertEqual(self.manifest().count(line), 1)
        lines = ["shared_scripts { '@ox_lib/init.lua', 'shared/*.lua' }", "client_script 'client/*.lua'", "server_script 'server/*.lua'", ""]
        self.write("wide/fxmanifest.lua", EMPTY + "\n".join(lines))
        r = run("recipe", "instance", "--into", self.dir / "wide", code=0)
        self.assertTrue(r["manifest_had"])
        self.assertFalse([x for x in r.get("manifest_added", []) if "instance" in x])

    def test_a_second_insert_changes_nothing(self):
        run("recipe", "instance", "--into", self.folder, code=0)
        mine = self.folder / "server/instance.lua"
        mine.write_text("-- changed by hand\n", encoding="utf-8")
        before = self.manifest()
        r = run("recipe", "instance", "--into", self.folder, code=2)
        self.assertIn(mine.name, r["error"])
        self.assertEqual((mine.read_text(encoding="utf-8"), self.manifest()), ("-- changed by hand\n", before))
        run("recipe", "instance", "--into", self.folder, "--force", code=0)
        self.assertNotIn("changed by hand", mine.read_text(encoding="utf-8"))
        self.assertEqual(self.manifest(), before)

    def test_the_framework_of_the_resource_is_taken(self):
        self.write("town/fxmanifest.lua", EMPTY + "\ndependency 'qbx_core'\n")
        self.write("town/server/a.lua", "print(exports.qbx_core:GetPlayer(1))\n")
        self.assertEqual(run("recipe", "doorlock", "--into", self.folder, code=0)["options"]["framework"], "qbox")

    def test_the_framework_layer_loads_before_the_scripts_that_use_it(self):
        self.write("town/fxmanifest.lua", EMPTY + "\nserver_script 'server/main.lua'\n")
        self.write("town/server/main.lua", "Framework.onUse('radio', print)\n")
        run("recipe", "framework-layer", "--into", self.folder, code=0)
        text = self.manifest()
        self.assertLess(text.index("server/framework/qbox.lua"), text.index("server/main.lua"))
        layer = self.folder / "server/framework/qbox.lua"
        layer.write_text(layer.read_text(encoding="utf-8") + "-- mine\n", encoding="utf-8")
        r = run("recipe", "usable-item", "--into", self.folder, "--set", "framework=auto", code=0)
        self.assertIn("server/framework/qbox.lua", r["kept"])
        self.assertIn("-- mine", layer.read_text(encoding="utf-8"))
        text = self.manifest()  # it went above the layer it calls while it loads: `Framework` was nil there and nothing ran
        self.assertLess(text.index("server/framework/qbox.lua"), text.index("server/usable_item.lua"))
        self.assertLess(text.index("server/usable_item.lua"), text.index("server/main.lua"))
        layer.write_text("function Framework.addMoney() end\n", encoding="utf-8")
        (self.folder / "server/usable_item.lua").unlink()
        (self.folder / "tests/usable_item_spec.lua").unlink()
        self.assertIn("framework-layer", run("recipe", "usable-item", "--into", self.folder, "--set", "framework=auto", code=2)["next"])

    def test_wrong_input_names_the_way_out(self):
        self.assertIn("doorlock", run("recipe", "lock doors", code=2)["next"])
        self.assertEqual(run("recipe", "zzz", code=2)["next"], "fivemforge recipe")
        self.assertIn("not a resource", run("recipe", "instance", "--into", self.dir / "nowhere", code=2)["error"])
        self.assertIn("qbcore", str(run("recipe", "doorlock", "--into", self.folder, "--set", "framework=vrp", code=2)))
        self.assertIn("key=value", run("recipe", "doorlock", "--set", "framework", code=2)["error"])
        self.assertFalse((self.folder / "server").exists())


if __name__ == "__main__":
    unittest.main()
