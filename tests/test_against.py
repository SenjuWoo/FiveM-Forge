"""test --against, and what a server's .fivemforge.json says to test and boot."""
import json
import shutil
import subprocess
import unittest

from support import Temp, needs, run

SPEC = "it('doubles', function() local s = Sim.new({ resources = { '%s' } }) expect(s:export('%s', 'double', 3)):is(6) end)\n"
CODE = "exports('double', function(n) return n * %d end)\n"


@needs("sim")
class Against(Temp):
    def git(self, at, *args):
        subprocess.run([shutil.which("git"), "-C", str(at), *args], capture_output=True, check=True)

    def commit(self, at):
        if not (at / ".git").exists():
            self.git(at, "init")
            for k, v in (("user.email", "t@example.invalid"), ("user.name", "Test"), ("core.autocrlf", "false")):
                self.git(at, "config", k, v)
        self.git(at, "add", "-A")
        self.git(at, "commit", "-m", "x")

    def test_same_name_in_two_resources_and_streams_left_out(self):
        for name, factor in (("bank", 2), ("shop", 3)):
            self.resource(f"srv/resources/[x]/{name}", {"server.lua": CODE % factor, "tests/a_spec.lua": SPEC % (name, name), "stream/big.ytd": "x"})
        self.write("srv/server.cfg", "ensure bank\nensure shop\n")
        self.commit(self.dir / "srv")
        for name, factor in (("bank", 3), ("shop", 2)):
            self.write(f"srv/resources/[x]/{name}/server.lua", CODE % factor)
        r = run("test", self.dir / "srv/resources", "--against", "HEAD", code=1)
        self.assertEqual((len(r["fixed"]), len(r["regressed"])), (1, 1), r)
        self.assertIn("shop", r["fixed"][0])
        self.assertIn("bank", r["regressed"][0])

    def test_resource_with_its_own_repository_keeps_the_server_around_it(self):
        self.resource("srv/resources/base", {"server.lua": CODE % 2})
        shop = self.resource("srv/resources/shop", {
            "server.lua": "exports('double', function(n) return exports.base:double(n) end)\n", "tests/a_spec.lua": SPEC % ("base', 'shop", "shop")},
            manifest="fx_version 'cerulean'\ngame 'gta5'\ndependency 'base'\nserver_script 'server.lua'\n")
        self.write("srv/server.cfg", "ensure base\nensure shop\n")
        self.commit(shop)
        self.write("srv/resources/shop/server.lua", "-- a note\nexports('double', function(n) return exports.base:double(n) end)\n")
        r = run("test", shop, "--against", "HEAD", code=0)
        self.assertEqual((r["fixed"], r["unchanged_pass"]), ([], ["doubles"]), r)

    def test_a_resource_that_is_new(self):
        self.resource("srv/resources/base", {"server.lua": CODE % 2})
        self.commit(self.dir / "srv")
        new = self.resource("srv/resources/shop", {"server.lua": CODE % 2, "tests/a_spec.lua": SPEC % ("shop", "shop")})
        self.assertIn("did not exist", run("test", new, "--against", "HEAD", code=2)["error"])


@needs("sim")
class Profile(Temp):
    def boot(self, code=0, **profile):
        for name in ("[maps]/hall", "[local]/shop"):
            self.resource(f"srv/resources/{name}", {"server.lua": "print('up')\n"})
        self.write("srv/server.cfg", "ensure hall\nensure shop\n")
        self.write("srv/.fivemforge.json", json.dumps(profile))
        return run("boot", self.dir / "srv", code=code)

    def test_skip_takes_the_folder_as_it_is_written(self):
        for skip in (["[maps]/*"], "[maps]", ["resources/[maps]/*"], ["hall"]):
            self.assertEqual(self.boot(skip=skip)["skipped_resources"]["sample"], ["hall"], skip)

    def test_a_profile_that_cannot_be_meant(self):
        for bad in ({"skip": ["[map]/*"]}, {"skip": 5}, {"setup": 5}, {"setup": "tests/none.lua"}):
            self.assertFalse(self.boot(code=2, **bad)["ok"], bad)


if __name__ == "__main__":
    unittest.main()
