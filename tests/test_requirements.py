"""Manifest runtime requirements against explicit evidence and server.cfg."""
import json
from unittest import mock

from support import Temp, run


class Requirements(Temp):
    def setUp(self):
        super().setUp()
        none = mock.patch("fivemforge.requirements.artifacts.installed", return_value=[])  # what is on this PC is no fact of the test
        none.start()
        self.addCleanup(none.stop)

    def test_the_build_the_server_folder_starts(self):
        self.resource("resources/demo", {}, "dependency '/server:4500'")
        self.write("server.cfg", "ensure demo\n")
        self.assertEqual(1, run("requirements", self.dir, code=0)["counts"]["unknown"])
        self.write(".fivemforge.json", '{"server": {"build": 4400}}')
        r = run("requirements", self.dir, code=1)
        self.assertEqual(("fail", "the build this server folder starts = 4400, minimum 4500"), (r["items"][0]["status"], r["items"][0]["evidence"]))
        with mock.patch("fivemforge.requirements.artifacts.installed", return_value=[38435]), mock.patch("fivemforge.requirements.artifacts.require", return_value=(38435, self.dir)):
            self.write(".fivemforge.json", "{}")
            self.assertEqual(1, run("requirements", self.dir, code=0)["counts"]["pass"])

    def test_preflight(self):
        res = self.resource("resources/[work]/demo", {}, """dependency 'library'
dependencies {
    '/server:4500',
    '/gameBuild:h4',
    '/onesync',
    '/native:0xE27C97A0',
    '/policy:subdir_file_mapping'
}""")
        self.write("server.cfg", 'set unrelated PRIVATE\nset onesync on; exec modes.cfg\n')
        self.write("modes.cfg", 'onesync off\nsv_enforceGameBuild 2060\n')
        d = run("requirements", res, code=1)
        self.assertEqual(d["counts"], {"pass": 0, "fail": 2, "unknown": 3})
        self.assertNotIn("PRIVATE", json.dumps(d))
        rows = {x["rule"]: x for x in d["items"]}
        self.assertEqual(rows["/server:4500"]["where"], "fxmanifest.lua:6")
        self.assertIn("modes.cfg:1", rows["/onesync"]["evidence"])
        d = run("requirements", self.dir, "--artifact", "4500", "--game-build", "2189", "--onesync", "legacy",
                "--native", "0xe27c97a0", "--policy", "other", "--policy", "subdir_file_mapping", code=0)
        self.assertEqual(d["counts"]["pass"], 5)
        self.assertTrue(all(x["where"].startswith("resources/[work]/demo/") for x in d["items"]))

    def test_partial_evidence(self):
        self.resource("demo", {}, "dependencies {'/server:4500','/native:0x1234','/policy:x','/gameBuild:2372','/onesync'}")
        d = run("requirements", self.dir, "--artifact", "4499", "--game-build", "mptuner",
                "--native", "0x1000", "--policy", "y", code=1)
        self.assertEqual(d["counts"], {"pass": 1, "fail": 1, "unknown": 3})

    def test_unreadable_facts(self):
        self.resource("resources/demo", {}, "dependencies {'/onesync','/gameBuild:h4'}")
        self.write("server.cfg", "onesync PRIVATE\nset sv_enforceGameBuild PRIVATE\n")
        d = run("requirements", self.dir, code=0)
        self.assertEqual(d["counts"]["unknown"], 2)
        self.assertNotIn("PRIVATE", json.dumps(d))
        self.write("server.cfg", "onesync off\nexec missing.cfg")
        self.assertEqual(run("requirements", self.dir, code=0)["counts"]["unknown"], 2)

    def test_unknown_and_computed(self):
        res = self.resource("demo", {}, """dependencies {'/onesync:on', '/native:0x', '/gameBuild:next', '/policy:', '/server:-3', '/future'}
dependency(computed())""")
        d = run("requirements", res, "--onesync", "off", "--artifact", "1", code=0)
        self.assertEqual(d["counts"]["unknown"], 7)

    def test_bounded(self):
        rules = "".join(f"dependency '/future:{'x' * 9000}'\n" for _ in range(8))
        res = self.resource("demo", {}, rules + "dependency '/server:9999'")
        d = run("requirements", res, "--artifact", "1", code=1)
        self.assertLess(len(json.dumps(d).encode()), 8000)
        self.assertEqual(d["items"][0]["status"], "fail")
        d = run("requirements", res, "--full", code=0)
        self.assertEqual(len(d["items"]), 9)
        self.assertGreater(len(d["items"][0]["rule"]), 9000)

    def test_no_constraints_and_invalid_cli(self):
        res = self.resource("demo", {}, "dependency 'other'")
        self.assertEqual(run("requirements", res, code=0)["total"], 0)
        for option, value in (("--artifact", "-5"), ("--game-build", "next"), ("--native", "nope"), ("--policy", ":")):
            with self.subTest(option=option):
                self.assertIn("fix", run("requirements", res, option, value, code=2))

    def test_large_set(self):
        res = self.resource("demo", {}, "dependency '/onesync'\n" * 75)
        d = run("requirements", res, "--onesync", "on", code=0)
        self.assertEqual(d["counts"]["pass"], 75)
        self.assertEqual(d["total"], 75)
        self.assertIn("--full", d["more"])
        self.assertLess(len(json.dumps(d).encode()), 8000)
