"""dev: what a change means, one round, and the watcher in the background, against a stand-in server with real files."""
import json
import statistics
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from support import Temp, run
from test_server import FAKE, free_port

from fivemforge.dev import cycle, doors, files as fs, session, watcher
from fivemforge.resources import Resource
from fivemforge.server import artifacts, live, process
from fivemforge.util import ForgeError

HEAD = "fx_version 'cerulean'\ngame 'gta5'\n"
SHOP = HEAD + "server_script 'server.lua'\nfiles { 'data/prices.json' }\n"


class Meaning(Temp):
    """files.py: from a file to what has to happen."""

    def res(self, manifest: str = SHOP, **files) -> Resource:
        self.write("shop/fxmanifest.lua", manifest)
        self.write("shop/server.lua", "print('a')\n")
        for name, text in files.items():
            self.write(f"shop/{name.replace('__', '/').replace('_dot_', '.')}", text)
        return Resource(self.dir / "shop")

    def test_scripts_papers_and_tests(self):
        res = self.res()
        self.assertEqual(("ensure", False), (fs.plan(res, {"server.lua": "changed"}).act, fs.plan(res, {"server.lua": "changed"}).refresh))
        self.assertTrue(fs.plan(res, {"fxmanifest.lua": "changed"}).refresh)
        self.assertTrue(fs.plan(res, {"new.lua": "new"}).refresh)
        for paper in ("README.md", "tests/shop_spec.lua", "LICENSE", ".fivemforge.json", "web/app.js.map", "docs/plan.lua"):
            self.assertEqual("", fs.plan(res, {paper: "changed"}).act, paper)
        self.assertIn("db import", fs.plan(res, {"shop.sql": "changed"}).notes[0])
        self.assertEqual("stop", fs.plan(None, {"fxmanifest.lua": "gone"}).act)

    def test_a_file_the_resource_saves_itself_restarts_nothing(self):
        res = self.res(server_dot_lua="SaveResourceFile('shop', 'state.json', '{}', -1)\n")
        self.assertEqual("", fs.plan(res, {"state.json": "changed"}).act)
        self.write("shop/data/prices.json", "{}")
        self.assertEqual("ensure", fs.plan(Resource(self.dir / "shop"), {"data/prices.json": "changed"}).act, "the manifest names it: players load it")

    def test_assets_say_what_players_have_to_do(self):
        res = self.res(HEAD + "data_file 'WEAPONINFO_FILE' 'data/w.meta'\nfiles { 'data/*.meta' }\n", data__w_dot_meta="<x/>", stream__a_dot_ymap="x")
        weapon = fs.plan(res, {"data/w.meta": "changed"})
        self.assertEqual(("ensure", "reconnect"), (weapon.act, weapon.needs))
        self.assertEqual("leave", fs.plan(res, {"stream/a.ymap": "changed"}).needs)
        self.assertEqual("reconnect", fs.plan(res, {"stream/a.ymap": "changed"}, "enhanced").needs)

    def test_the_source_of_a_built_page(self):
        res = self.res(HEAD + "ui_page 'web/dist/index.html'\nfiles { 'web/dist/**' }\n", web__package_dot_json='{"scripts": {"build": "x"}}',
                       web__src__app_dot_ts="let a = 1", web__dist__index_dot_html="<p>")
        self.assertEqual(("web", ""), (fs.plan(res, {"web/src/app.ts": "changed"}).build, fs.plan(res, {"web/src/app.ts": "changed"}).act))
        self.assertEqual(("", "ensure"), (fs.plan(res, {"web/dist/index.html": "changed"}).build, fs.plan(res, {"web/dist/index.html": "changed"}).act))

    def test_which_resource_a_file_belongs_to(self):
        now = {"resources/[local]/shop/fxmanifest.lua": 1, "resources/[local]/[more]/bank/fxmanifest.lua": 1, "resources/pack/car/fxmanifest.lua": 1}
        for path, home in (("resources/[local]/shop/client/a.lua", "resources/[local]/shop"), ("resources/[local]/[more]/bank/x", "resources/[local]/[more]/bank"),
                           ("resources/pack/car/stream/a.yft", "resources/pack/car"), ("resources/[local]/readme", ""), ("resources/loose/a.lua", "")):
            self.assertEqual(home, fs.home_of(path, now), path)

    def test_files_of_editors_and_tools_do_not_count(self):
        self.write("server.cfg", "")
        for name in ("a.lua", "a.lua~", ".a.lua.swp", "4913", "#a.lua#", "x.tmp"):
            self.write(f"resources/shop/{name}", "")
        self.write("resources/shop/node_modules/x/a.js", "")
        self.write("resources/[old]/b/b.lua", "")
        self.assertEqual({"server.cfg", "resources/shop/a.lua"}, set(fs.snapshot(self.dir, ("resources/[old]",))))


class Dev(Temp):
    def setUp(self):
        super().setUp()
        self.port = free_port()
        self.s = self.dir / "dev"
        self.write("dev/server.cfg", f'endpoint_add_tcp "127.0.0.1:{self.port}"\nendpoint_add_udp "127.0.0.1:{self.port}"\nsv_maxClients 8\nsv_master1 ""\n'
                                     "exec secrets.cfg\nensure shop\nensure till\nensure oxmysql\n")
        self.write("dev/secrets.cfg", 'sv_licenseKey "not-a-real-key"\n')
        self.write("dev/players.json", "0")
        self.resource("shop", SHOP, "print('one')\n")
        self.write("dev/resources/[local]/shop/data/prices.json", "{}")
        self.resource("till", HEAD + "server_script 'server.lua'\ndependency 'shop'\n", "print('till')\n")
        self.resource("oxmysql", HEAD + "server_script 'server.lua'\n", "print('db')\n")
        for p in (mock.patch.object(artifacts, "require", return_value=(1, Path(sys.executable))), mock.patch.object(process, "set_config"),
                  mock.patch.object(process, "argv_for", return_value=[sys.executable, str(FAKE), "+exec", "server.cfg"]),
                  mock.patch.object(live, "client_log", return_value=None)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(process.stop, self.s, 0)
        self.addCleanup(session.stop, self.s)

    def resource(self, name: str, manifest: str, code: str) -> None:
        self.write(f"dev/resources/[local]/{name}/fxmanifest.lua", manifest)
        self.write(f"dev/resources/[local]/{name}/server.lua", code)

    def script(self, code: str, name: str = "shop") -> None:
        self.write(f"dev/resources/[local]/{name}/server.lua", code)

    def ready(self) -> cycle.Scene:
        live.install(self.s)
        self.assertEqual("ready", process.start(self.s, 30)["phase"])
        return cycle.Scene.of(self.s, doors.Local(self.s))

    def round(self, scene, *files, folder="resources/[local]/shop", how="changed"):
        return cycle.rounds(scene, {folder: dict.fromkeys(files, how)})[0]


class Rounds(Dev):
    """One round each, without the watcher."""

    def test_what_comes_back_after_a_change(self):
        scene = self.ready()
        r = self.round(scene, "server.lua")
        self.assertEqual((True, "restarted", ["till"], []), (r["ok"], r["action"], r["restarted_too"], r["errors"]), r)

        self.script("local a = 1\n-- fake: SCRIPT ERROR: @shop/server.lua:$LINE: attempt to index a nil value (global 'ESX')\nprint(a)\n")
        r = self.round(scene, "server.lua")
        e = r["errors"][0]
        self.assertEqual((False, "server", "shop/server.lua:2", 3), (r["ok"], e["side"], e["at"], len(e["source"])), r)
        self.assertIn("means", e)
        self.assertNotIn("still", r)
        self.assertIn("still", self.round(scene, "server.lua"), "the same error again is named as such")

        self.script("local a = \nprint(a\n")
        r = self.round(scene, "server.lua")
        self.assertEqual((False, "none", "check"), (r["ok"], r["action"], r["errors"][0]["side"]), r)
        self.assertIn("the old version still runs", r["note"])

        self.script("print(shpo)\nprint(GetPlayerNam(1))\n")
        r = self.round(scene, "server.lua")
        self.assertEqual("restarted", r["action"], "a name that looks wrong is told, and does not keep it from running")
        self.assertTrue(r.get("check"), r)

        r = self.round(scene, "server.lua", folder="resources/[local]/oxmysql")
        self.assertEqual(("none", "restart"), (r["action"], r["needs"]))
        self.assertIn("server restart", r["next"])

        self.write("dev/resources/[local]/bank/fxmanifest.lua", HEAD)
        r = self.round(scene, "fxmanifest.lua", folder="resources/[local]/bank", how="new")
        self.assertEqual("started", r["action"])
        self.assertIn("ensure bank", r["note"])
        r = cycle.rounds(scene, {"": {"server.cfg": "changed"}})[0]
        self.assertEqual("restart", r["needs"])

    def test_assets_wait_while_somebody_plays(self):
        scene = self.ready()
        self.write("dev/resources/[local]/shop/stream/a.ymap", "x")
        self.write("dev/players.json", "1")
        r = self.round(scene, "stream/a.ymap")
        self.assertEqual(("none", "leave"), (r["action"], r["needs"]), r)
        self.assertIn("dev once shop", r["next"])
        self.write("dev/players.json", "0")
        self.assertEqual("restarted", self.round(scene, "stream/a.ymap")["action"])

    def test_a_script_others_load_restarts_them_too(self):
        self.resource("bank", HEAD + "server_script '@shop/shared.lua'\n", "")
        self.write("dev/resources/[local]/shop/shared.lua", "Shared = {}\n")
        self.write("dev/server.cfg", (self.s / "server.cfg").read_text() + "ensure bank\n")
        self.assertEqual({"bank", "till"}, set(self.round(self.ready(), "shared.lua")["restarted_too"]))


class Watching(Dev):
    """The process in the background, asked the way a person or an AI does."""

    def dev(self, *args, code=0):
        return run("dev", *args, "--server", self.s, code=code)

    def test_from_a_folder_to_answers(self):
        with mock.patch.object(process, "need_key", side_effect=ForgeError("the server has no licence key", "a person creates one", file="secrets.cfg")):
            d = run("dev", self.s, code=1)
        self.assertEqual("person", d["waiting_for"])
        self.assertIn("fivemforge dev ", self.dev("wait", code=2)["next"])

        d = run("dev", self.s, code=0)
        self.assertTrue(d["watching"] and live.installed(self.s), d)
        self.assertTrue(any("started on port" in x for x in d["done"]), d)
        took = []
        for i in range(3):
            self.script(f"print({i})\n")
            t = time.monotonic()
            r = self.dev("wait", "--seconds", "20")
            took.append(time.monotonic() - t)
            self.assertEqual(("shop", "restarted", ["server.lua"]), (r["resource"], r["action"], r["changed"]), r)
        self.assertLess(statistics.median(took), 15, "2 to 3 seconds on a PC that has nothing else to do")

        self.script("print('two')\n")           # two quick saves are one round
        time.sleep(0.15)
        self.script("print('three')\n")
        self.assertNotIn("also", self.dev("wait"))
        self.assertIn("nothing changed", self.dev("wait", "--seconds", "1")["note"])

        self.script("print('x'\n")
        r = self.dev("wait", code=1)
        self.assertEqual(("none", "check"), (r["action"], r["errors"][0]["side"]))
        self.script("print('x')\n")
        self.assertTrue(self.dev("wait")["ok"])

        r = self.dev("once", "till")
        self.assertEqual(("till", "restarted"), (r["resource"], r["action"]))
        self.assertIn("till", self.dev("once", "tlil", code=1)["errors"][0]["fix"])

        process.run(self.s, "say SCRIPT ERROR: @shop/server.lua:1: a click in the game", 1)     # between two saves
        r = self.dev("wait", code=1)
        self.assertEqual(("shop", "while it ran"), (r["resource"], r["note"]))

        d = self.dev("status")
        self.assertTrue(d["watching"] and any("ERROR" in x for x in d["last"]), d)
        self.assertFalse(self.dev("stop")["watching"])
        self.assertFalse(self.dev("status")["watching"])
        self.assertTrue(process.state(self.s)["running"], "the server goes on")

    def test_a_resource_of_its_own_and_wrong_words(self):
        d = run("dev", self.s / "resources/[local]/shop", code=0)
        self.assertEqual("shop", d["watches"])
        self.script("print('other')\n", "till")
        self.script("print('mine')\n")
        r = self.dev("wait")
        self.assertEqual(("shop", None), (r["resource"], r.get("also")))
        self.assertIn("shop", run("dev", self.s, "shpo", code=2)["fix"])
        self.assertIn("resource", run("dev", "once", code=2)["error"])


class Own(unittest.TestCase):
    def test_a_file_the_resource_writes_at_every_start_ends_the_loop(self):
        w = watcher.Watcher.__new__(watcher.Watcher)
        w.own, w.restarted, w.only, w.seen, said = {}, {"shop": time.time()}, "", {}, []
        w.tell = said.append
        now = {"resources/shop/fxmanifest.lua": 1}
        seen = [w._mine({"resources/shop/a.json": "changed"}, now) for _ in range(4)]
        self.assertEqual([1, 1, 0, 0], [len(x) for x in seen])
        self.assertEqual(1, len(said))
        w.restarted["shop"] = 0
        self.assertEqual({}, w._mine({"resources/shop/a.json": "changed"}, now))
        self.assertEqual(1, len(w._mine({"resources/shop/a.lua": "changed"}, now)), "code always counts")

    def test_lines_for_people(self):
        event = {"time": "12:00:00", "resource": "shop", "action": "restarted", "changed": ["server.lua"], "errors": []}
        self.assertEqual("12:00:00  shop  restarted  [server.lua]  no errors", watcher.line(event))
        self.assertIn("ERROR shop/a.lua:3 x", watcher.line({**event, "errors": [{"at": "shop/a.lua:3", "text": "x"}]}))
        json.dumps(event)


if __name__ == "__main__":
    unittest.main()
