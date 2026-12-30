"""From a wish to finished work: the job file, `next`, and the memory of what a template looked like."""
import json
import os
import unittest

from support import Temp, run

from fivemforge.util import dumps
from fivemforge.work import job, made


class Work(Temp):
    def setUp(self):
        super().setUp()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.dir)

    def begin(self, wish: str = "a shop where players buy fishing gear, for qbox") -> dict:
        return run("plan", wish, "--start", ".", code=0)

    def jobs(self) -> dict:
        return json.loads((self.dir / job.FILE).read_text(encoding="utf-8"))


class Jobs(Work):
    def test_from_the_wish_to_the_end(self):
        r = self.begin()
        self.assertEqual((r["job"], r["started"]), (1, "a shop where players buy fishing gear, for qbox"))
        self.assertTrue(r["next"].startswith("fivemforge "))

        run("new", "shop", "tackle", "--set", "framework=qbox", code=0)
        r = run("next", code=0)
        self.assertTrue(any("[done] fivemforge new shop tackle" in s for s in r["done"]))
        self.assertIn("nothing of yours", r["still_the_template"])
        self.assertTrue(r["make_it_yours"])
        self.assertNotIn("<resource>", dumps([r["next"], r.get("later")]), "the folder is known now")

        run("check", "tackle", code=0)
        self.assertIn("passed", run("next", code=0)["checked"]["check"])

        self.write("tackle/shared/mine.lua", "Mine = true\n")
        r = run("next", code=0)
        self.assertIn("files changed since", r["checked"]["check"])
        self.assertEqual(r["next"], "fivemforge check tackle")
        self.assertNotIn("still_the_template", r)
        self.assertEqual(r["yours"], ["shared/mine.lua"])

        run("next", "--finish", code=0)
        self.assertTrue(run("next", code=0)["finished"])

    def test_another_one_goes_on_somewhere_below(self):
        """The next model starts in the resource, not in the folder of the job."""
        self.begin()
        run("new", "shop", "tackle", code=0)
        run("next", "--note", "the owner wants blue vans", code=0)
        os.chdir(self.dir / "tackle")
        r = run("next", code=0)
        self.assertIn("the owner wants blue vans", r["notes"][0])
        self.assertTrue(r["next"].startswith("fivemforge "))

    def test_steps_by_hand(self):
        self.begin()
        first = run("next", code=0)["now"]["step"]
        self.assertIn("left out", run("next", "--skip", code=0)["changed"])
        r = run("next", "--done", code=0)
        self.assertEqual(r["now"]["step"], first + 2)
        while "now" in r and isinstance(r["now"], dict):
            r = run("next", "--done", code=0)
        self.assertIn("next", run("next", "--done", code=2))

    def test_another_way_to_the_same_thing_is_no_step(self):
        """`new script --with fishing`, or `instead` `add fishing` to a script that is there."""
        run("plan", "--route", "module-fishing", "esx", "--start", ".", code=0)
        run("new", "script", "pier", "--with", "fishing", code=0)
        steps = self.jobs()["jobs"][0]["steps"]
        self.assertEqual([s.get("state") for s in steps[:3]], ["done", "left out", None])

    def test_several_jobs(self):
        self.begin()
        self.assertEqual(run("plan", "--route", "vehicle-new", "--start", ".", code=0)["job"], 2)
        self.assertTrue(self.begin()["already_there"], "the same wish twice is one job")
        self.assertEqual(len(run("next", "--all", code=0)["jobs"]), 2)
        self.assertEqual(run("next", "--job", "2", code=0)["job"], 2)
        self.assertEqual(run("next", code=0)["job"], 2)
        r = run("next", "--finish", code=0)
        self.assertIn("job 1 comes next", r["changed"])
        self.assertIn("next", run("next", "--job", "9", code=2))

    def test_a_choice_keeps_the_wish(self):
        r = run("plan", "a big party", "--start", ".", code=0)
        self.assertFalse((self.dir / job.FILE).exists())
        self.assertIn("no job was started", r["note"])
        self.assertIn('plan "a big party" --route', r["next"])
        self.assertIn("--start .", r["next"])

    def test_wrong_calls(self):
        self.assertIn("plan", run("next", "--done", code=2)["next"])
        self.assertIn("next", run("next", "nowhere", code=2))
        self.assertIn("next", run("plan", "a shop script", "--route", "shop-script", "--start", "nowhere", code=2))
        self.write(job.FILE, "{broken")
        self.assertIn("damaged", run("next", code=2)["fix"])
        run("new", "shop", "tackle", code=0)        # a damaged job file stops no command
        self.assertEqual((self.dir / job.FILE).read_text(encoding="utf-8"), "{broken")

    def test_without_a_job(self):
        self.assertIn("no job", run("next", code=0)["note"])
        run("new", "shop", "tackle", code=0)
        self.assertFalse((self.dir / job.FILE).exists(), "nobody asked for a job file")
        self.assertEqual(run("next", code=0)["made_here"], {"tackle": "still the template"})
        self.assertIn("still_the_template", run("next", "tackle", code=0))

    def test_a_skipped_command_is_passed_over(self):
        self.begin()
        run("new", "shop", "tackle", code=0)
        run("test", "tackle", code=None)
        steps = self.jobs()["jobs"][0]["steps"]
        n = next(n for n, s in enumerate(steps) if s.get("ran", "").startswith("fivemforge test"))
        self.assertEqual([], [s["run"] for s in steps[:n] if s.get("run") and not s.get("state")])

    def test_which_call_is_which_step(self):
        for line, argv, want in (
            ("fivemforge new shop <name> --set framework=qbox", ["new", "shop", "tackle"], {"<name>": "tackle"}),
            ("fivemforge new shop <name>", ["new", "job", "tackle"], None),
            ("fivemforge check <resource>", ["check", "tackle"], {"<resource>": "tackle"}),
            ("fivemforge asset view <file.ydr>", ["asset", "optimize", "a.ydr"], None),
            ("fivemforge asset view <file.ydr>", ["asset", "view", "a.ydr"], {"<file.ydr>": "a.ydr"}),
            ("fivemforge survey <server>", ["surface", "x"], None),
        ):
            with self.subTest(line=line, argv=argv):
                self.assertEqual(job.matches(line, argv), want)


class Memory(Work):
    def test_check_and_package_say_that_it_is_still_the_template(self):
        run("new", "job", "vans", code=0)
        r = run("check", "vans", code=0)
        self.assertIn("nothing of yours", r["still_the_template"])
        self.assertTrue(all(":" in line for line in r["make_it_yours"]))
        self.assertIn("still_the_template", run("package", "vans", code=None))
        config = next(p for p in (self.dir / "vans").rglob("*.lua") if "config" in p.as_posix())
        config.write_text(config.read_text(encoding="utf-8") + "\n-- mine\n", encoding="utf-8")
        self.assertNotIn("still_the_template", run("check", "vans", code=0))

    def test_line_endings_and_own_folders_are_no_change(self):
        run("new", "shop", "tackle", code=0)
        for p in (self.dir / "tackle").rglob("*.lua"):
            p.write_bytes(p.read_bytes().replace(b"\n", b"\r\n"))
        self.write("tackle/.git/HEAD", "ref: refs/heads/main\n")
        self.assertEqual(made.state(self.dir / "tackle")["own"], [])

    def test_a_framework_is_two_resources(self):
        r = run("new", "framework", "mycore", code=0)
        self.assertEqual({p.name for p in (self.dir / "[mycore]").iterdir()}, {"mycore", "mycore_miner"})
        self.assertRegex(r["make_it_yours"][0], r"^mycore\w*/")
        self.assertIn("still_the_template", run("check", "[mycore]/mycore_miner", code=0))

    def test_parts_put_in_at_once_belong_to_the_template(self):
        run("new", "script", "town", "--with", "cooldown", code=0)
        self.assertEqual(made.state(self.dir / "town")["own"], [])

    def test_the_records_are_not_shipped(self):
        run("new", "shop", "tackle", code=0)
        self.write(f"tackle/{job.FILE}", "{}")
        self.assertNotIn(".fivemforge", dumps(run("package", "tackle", "--list", code=None)["ships"]))

    def test_what_the_forge_did_not_make_is_left_alone(self):
        folder = self.resource("mine", {"server.lua": "print('hi')\n"})
        self.assertNotIn("still_the_template", run("check", str(folder), code=None))
        self.assertFalse((folder / made.FILE).exists())
        self.write(f"mine/{made.FILE}", "[]")
        self.assertEqual(made.state(folder), {})


if __name__ == "__main__":
    unittest.main()
