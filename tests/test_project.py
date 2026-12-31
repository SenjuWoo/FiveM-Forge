"""project: FORGE.md made, read, added to and checked; and nothing of it lost or leaked."""
import shutil
import subprocess
import unittest
from types import SimpleNamespace

from support import Temp, run

from fivemforge.project import paper
from fivemforge.server import connections, looked, deploys
from fivemforge.util import dumps

HEAD = "fx_version 'cerulean'\ngame 'gta5'\n"


class Project(Temp):
    def setUp(self):
        super().setUp()
        self.root = self.dir / "town"
        self.write("town/server.cfg", "ensure es_extended\nensure shop\nsv_enforceGameBuild 3570\n")
        self.write("town/resources/[core]/es_extended/fxmanifest.lua", HEAD + "version '1.13.0'\n")
        self.write("town/resources/[local]/shop/fxmanifest.lua", HEAD + "server_script 'server.lua'\n")
        self.write("town/resources/[local]/shop/server.lua", "print(1)\n")
        self.write("town/resources/[local]/shop/tests/shop_spec.lua", "")
        self.write("town/resources/[bought]/heist/fxmanifest.lua", HEAD)
        self.write("town/resources/[bought]/heist/.fxap", "x")

    def do(self, *args, code=0):
        return run("project", *args, "--in", self.root, code=code)

    @property
    def file(self) -> str:
        return (self.root / "FORGE.md").read_text(encoding="utf-8")

    def test_a_first_day(self):
        self.assertIn("project init", self.do(code=2)["next"])
        out = self.do("init", "--what", "A small town")
        self.assertIn("made", out["agents_md"])
        for line in ("es_extended", "(ESX)", "origin: `shop`", "encrypted, only their settings can be changed: `heist`", "game build 3570", 'fivemforge test "resources/[local]/shop"'):
            self.assertIn(line, self.file)
        self.assertEqual(1, self.do("decide", "Prices come from the editor | not from files", "--why", "the owner changes them", "--about", "shop")["decision"])
        self.assertEqual(2, self.do("decide", "Prices come from the database", "--replaces", "1")["decision"])
        self.do("open", "Test the shop with two players")
        self.do("open", "Ask for a new logo")
        self.do("rule", "Nobody touches the maps")
        self.assertEqual(1, self.do("done", "1")["still_open"])
        told = self.do()
        self.assertEqual(("town", "A small town"), (told["project"], told["what"]))
        self.assertEqual(["2. Prices come from the database"], told["last_decisions"])
        self.assertEqual(["2. Ask for a new logo"], told["open"]["items"])
        self.assertIn("Nobody touches the maps", told["rules"]["items"])
        self.assertLess(len(dumps(told).encode()), 2048)
        self.assertEqual("replaced by 2", paper.Paper(self.root / "FORGE.md").decisions()[0].state)
        self.assertEqual("Prices come from the editor | not from files", paper.Paper(self.root / "FORGE.md").decisions()[0].text)
        self.assertTrue(self.do("check")["ok"])

    def test_init_again_keeps_what_people_wrote(self):
        self.do("init", "--rule", "Speak German in the game")
        self.do("decide", "No drugs")
        with open(self.root / "FORGE.md", "a", encoding="utf-8") as f:
            f.write("\nThe owner is asked on Sundays.\n")
        self.write("town/resources/[local]/bank/fxmanifest.lua", HEAD)
        old = self.do("check")
        self.assertIn("older than the project", str(old["found"]))
        self.do("init")
        for text in ("The owner is asked on Sundays.", "Speak German in the game", "No drugs", "`bank`, `shop`"):
            self.assertIn(text, self.file)
        self.assertNotIn("The server decides", self.file, "rules somebody gave replace the default ones")

    def test_a_file_of_somebody_else(self):
        self.write("town/FORGE.md", "# Our town\n\nWritten by hand.\n")
        self.write("town/AGENTS.md", "Mine.\n")
        for args in (("init",), ("decide", "x"), ()):
            self.assertIn("--force", self.do(*args, code=2)["next"])
        self.assertEqual("# Our town\n\nWritten by hand.\n", self.file)
        self.do("init", "--force")
        self.assertIn("Written by hand.", self.file)
        self.do("decide", "Keep it")
        self.do("rule", "Be kind")
        self.assertIn("Be kind", self.do()["rules"]["items"])
        self.assertEqual("Mine.\n", (self.root / "AGENTS.md").read_text())

    def test_no_key_gets_in_and_one_that_is_in_is_found(self):
        key = "https://discord.com/api/webhooks/" + "123456789012345678/" + "aB3" * 22
        self.do("init")
        for args in (("decide", key), ("decide", "ok", "--why", key), ("open", key), ("rule", key)):
            self.assertIn("looks like a key", self.do(*args, code=2)["error"])
        with open(self.root / "FORGE.md", "a", encoding="utf-8") as f:
            f.write(f"\n{key}\nLogin: owner@play.town-example.net, 93.184.216.34:30120\n")
        found = self.do("check", code=1)["found"]
        self.assertEqual("error", found[0]["level"])
        self.assertNotIn(key, dumps(found))
        self.assertEqual(2, sum("address" in f["what"] for f in found))

    def test_names_that_are_gone(self):
        self.do("init")
        self.do("decide", "Doors open by job", "--about", "old_doors")
        self.do("rule", "Prices stand in `shop/config.lua` and `shop/server.lua`; run `fivemforge polish shop`")
        found = str(self.do("check", code=1)["found"])
        for text in ("old_doors", "shop/config.lua", "fivemforge polish"):
            self.assertIn(text, found)
        self.assertNotIn("shop/server.lua", found)

    def test_wrong_words(self):
        self.do("init")
        self.assertIn("no decision 7", self.do("decide", "x", "--replaces", "7", code=2)["error"])
        self.assertIn("no point 3", self.do("done", "3", code=2)["error"])
        self.assertIn("number", self.do("done", "logo", code=2)["error"])
        self.assertIn("empty", self.do("decide", " ", code=2)["error"])
        self.assertIn("characters", self.do("open", "x" * 401, code=2)["error"])
        run("project", self.root / "nothing", code=2)

    @unittest.skipUnless(shutil.which("git"), "git is needed")
    def test_what_waits_for_an_upload(self):
        def git(*args):
            subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)
        for args in (("init", "-q"), ("config", "user.email", "t@example.invalid"), ("config", "user.name", "Test"), ("add", "-A"), ("commit", "-qm", "a"), ("tag", "live")):
            git(*args)
        connections.remember(self.root, {"target": "me@secret.example", "user": "me", "host": "secret.example", "base": "/resources", "port": 22})
        self.do("init")
        name = connections.read(self.root)["active"]
        self.assertIn("Server `", self.file)
        self.assertNotIn("secret.example", self.file)
        self.write("town/resources/[local]/shop/server.lua", "print(2)\n")
        git("commit", "-qam", "b")
        told = self.do()
        self.assertEqual({"files": 1, "resources": ["shop"]}, told["waits_for_upload"])
        self.assertIn("host sync --all", told["next"], "nobody has looked at the server yet")
        look = SimpleNamespace(names=[], under_root=[], there={}, mode="full", known=True, list_error="")
        looked.record(self.root, name, look, whole=True, waiting=[], undecided=[])
        self.assertIn("host plan", self.do()["next"])
        deploys.write(self.root, deploys.Record(1, name, "live", "HEAD", files=["resources/[local]/shop/server.lua"], resources=["shop"], time="2026-05-01 20:00"))
        self.assertEqual("untested", self.do()["last_upload"]["state"])
