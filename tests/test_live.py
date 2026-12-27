"""live: the resource in the simulator, and the commands against a stand-in server that answers like the resource."""
import base64
import json
import os
import re
import shutil
import sys
import time
import unittest
import zlib
from pathlib import Path
from unittest import mock

from support import FIXTURES, Temp, needs, run
from test_server import FAKE, free_port

from fivemforge import uishot
from fivemforge.server import artifacts, live, process
from fivemforge.util import ForgeError

TOKEN = "ab12" * 16


@needs("sim")
class Resource(Temp):
    def test_specs(self):
        copy = self.dir / live.NAME
        shutil.copytree(live.SOURCE, copy)
        self.write(f"{live.NAME}/token.txt", TOKEN + "\n")
        (copy / "tests").mkdir()
        shutil.copy(FIXTURES / "live" / "live_spec.lua", copy / "tests")
        d = run("test", copy, code=0)
        self.assertGreater(d["passed"], 17)

    def test_without_a_token_it_does_nothing(self):
        shutil.copytree(live.SOURCE, self.dir / live.NAME)
        self.write(
            f"{live.NAME}/tests/x_spec.lua",
            """
            it('stays shut', function()
              local sim = Sim.new { resources = { 'forge-live' }, convars = { sv_maxClients = '8', sv_master1 = '' } }
              expect(sim:request('forge-live', { path = '/status', method = 'POST', headers = { ['X-Forge-Token'] = '' }, body = '{}' }).status):is(404)
            end)""",
        )
        run("test", self.dir / live.NAME, code=0)

    def test_it_passes_the_check(self):
        for edition in ("legacy", "enhanced"):
            d = run("check", live.SOURCE, "--edition", edition)
            self.assertEqual((0, 0), (d["errors"], d["warnings"]), d["findings"])


class Pins(Temp):
    def test_cleared_only_after_saving_and_never_written_over(self):
        rows = [{"id": 1, "time": 1700000000 + i, "note": f"n{i}", "image": "data:image/jpeg;base64,AAAA"} for i in (0, 60)]
        asked = []

        def call(server, op, args, **kw):
            asked.append(args)
            return {"pins": [rows[len([a for a in asked if "drop" in a])]]} if "drop" not in args else {"left": 0}

        self.write("a file", "x")
        with mock.patch.object(live, "call", call):
            with self.assertRaises(ForgeError):
                live.pins(self.dir, clear=True, out_dir=self.dir / "a file")
            self.assertFalse([a for a in asked if "drop" in a])
            for _ in rows:
                live.pins(self.dir, clear=True, out_dir=self.dir / "pins")
        self.assertEqual(len(list((self.dir / "pins").glob("*.jpg"))), 2)

    @needs("gamedata")
    def test_a_scenario_the_game_does_not_have(self):
        with self.assertRaises(ForgeError) as e:
            live.preview_ped(self.dir, "s_m_y_cop_01", scenario="WORLD_HUMAN_COP_IDLE")
        self.assertIn("WORLD_HUMAN_COP_IDLES", e.exception.fix)


class Picture(unittest.TestCase):
    """The page of forge-live in the browsers the game has. FiveM's view of the game is replaced by an orange one with the same settings."""

    VIEW = """window.CfxGameViewRenderer = class {
        constructor(canvas) {
            this.gl = canvas.getContext('webgl2', { alpha: false, antialias: false, desynchronized: true });
            this.canvas = canvas;
            this.draw = this.draw.bind(this);
            this.draw();
        }
        draw() { if (!this.gl) return; this.gl.clearColor(1, 0.5, 0, 1); this.gl.clear(this.gl.COLOR_BUFFER_BIT); requestAnimationFrame(this.draw); }
        resize(w, h) { this.canvas.width = w; this.canvas.height = h; }
        destroy() { this.gl = null; }
    }"""

    def shoot(self, edition: str, view: str) -> dict:
        answers = []

        def answer(request):
            name = request["url"].rsplit("/", 1)[1]
            if request["url"].startswith("https://cfx-nui-forge-live/ui/"):
                return uishot.Reply(200, (live.SOURCE / "ui" / name).read_bytes(), "text/html" if name.endswith(".html") else "text/javascript")
            if request["method"] != "POST":  # a full Chrome asks for a favicon
                return uishot.Reply(404, b"", "text/html")
            answers.append((request["url"], json.loads(request["postData"])))
            return uishot.Reply(200, b'"ok"', "application/json")

        with uishot.Browser(edition=edition) as browser:
            tab = browser.tab(1920, 1080, answer)
            tab.before(view)
            tab.goto("https://cfx-nui-forge-live/ui/index.html")
            tab.eval("window.postMessage({ shot: 7, width: 800, png: true, quality: 0.85, page: 'forge-live' })")
            tab.until(lambda: answers, 15)
        self.assertEqual("https://forge-live/shot", answers[0][0])
        return answers[0][1]

    def takes_a_picture(self, edition: str) -> None:
        a = self.shoot(edition, self.VIEW)
        self.assertEqual((7, 800, 450), (a["id"], a["width"], a["height"]), a)
        head, _, data = a["image"].partition(",")
        raw = base64.b64decode(data)
        self.assertEqual(("data:image/png;base64", b"\x89PNG"), (head, raw[:4]))
        pixels, at = b"", 8
        while at < len(raw):
            size = int.from_bytes(raw[at : at + 4], "big")
            pixels += raw[at + 8 : at + 8 + size] if raw[at + 4 : at + 8] == b"IDAT" else b""
            at += size + 12
        self.assertEqual((255, 0), (zlib.decompress(pixels)[1], zlib.decompress(pixels)[3]))  # orange, not an empty picture

    @needs("browser")
    @unittest.skipUnless(os.name == "nt", "the game and its browser run on Windows only")
    def test_legacy(self):
        self.takes_a_picture("legacy")
        self.assertIn("no view of the game", self.shoot("legacy", "")["error"])

    @needs("browser-enhanced")
    def test_enhanced(self):
        self.takes_a_picture("enhanced")


class Request(Temp):
    """The simulator's sim:request, which calls a resource's SetHttpHandler as a browser would."""

    @needs("sim")
    def test_handler_gets_what_the_server_gives(self):
        self.resource(
            "web",
            {
                "server.lua": """
            SetHttpHandler(function(req, res)
                if req.path == '/late' then
                    req.setDataHandler(function(body)
                        Wait(200)
                        res.writeHead(201, { ['Content-Type'] = 'text/plain' })
                        res.write(body)
                        res.send('!')
                    end)
                    return
                end
                res.send(json.encode({ method = req.method, address = req.address, path = req.path, agent = req.headers['User-Agent'] }))
            end)""",
                "client.lua": "print('x')\n",
            },
        )
        self.resource("plain", {"server.lua": "print('no handler')\n"})
        self.write(
            "web/tests/a_spec.lua",
            """
            it('answers', function()
              local sim = Sim.new()
              local a = sim:request('web', { path = '/a?b=1', headers = { ['User-Agent'] = 'x' } })
              expect(a.status):is(200)
              expect(a.json):equals({ method = 'GET', address = '127.0.0.1:50000', path = '/a?b=1', agent = 'x' })
              local b = sim:request('web', { path = '/late', method = 'POST', body = 'hello' })
              expect(b.status):is(201)
              expect(b.body):is('hello!')
              expect(b.headers['Content-Type']):is('text/plain')
              expect(sim:request('plain', { path = '/' }).status):is(404)
            end)""",
        )
        d = run("test", self.dir)
        self.assertTrue(d["ok"], d)


class Commands(Temp):
    def setUp(self):
        super().setUp()
        self.port = free_port()
        self.s = self.dir / "dev"
        self.config(8)
        self.write("dev/secrets.cfg", 'sv_licenseKey "not-a-real-key"\n')
        for p in (
            mock.patch.object(artifacts, "require", return_value=(1, Path(sys.executable))),
            mock.patch.object(process, "set_config"),
            mock.patch.object(process, "argv_for", return_value=[sys.executable, str(FAKE), "+exec", "server.cfg"]),
            mock.patch.object(live, "client_log", return_value=None),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(process.stop, self.s, 0)

    def config(self, slots: int, host: str = "127.0.0.1", listed: str = 'sv_master1 ""\n') -> None:
        self.write(
            "dev/server.cfg",
            f'endpoint_add_tcp "{host}:{self.port}"\nendpoint_add_udp "{host}:{self.port}"\nsv_maxClients {slots}\n{listed}exec secrets.cfg\nensure shop\n',
        )

    def live(self, *args, code=0):
        return run("live", *args, "--server", self.s, code=code)

    def test_install_and_remove_leave_no_trace(self):
        before = (self.s / "server.cfg").read_text()
        run("live", "install", self.s, code=0)
        first = (live.folder(self.s) / "token.txt").read_text()
        self.assertRegex(first, r"^[0-9a-f]{64}\n$")
        self.assertEqual("*\n", (live.folder(self.s) / ".gitignore").read_text())
        d = run("live", "install", self.s, code=0)
        self.assertNotIn(first.strip(), json.dumps(d))
        self.assertNotEqual(first, (live.folder(self.s) / "token.txt").read_text())
        text = (self.s / "server.cfg").read_text()
        self.assertEqual(1, text.count("ensure forge-live"))
        self.assertTrue(run("live", "remove", self.s, code=0)["removed"])
        self.assertEqual(before, (self.s / "server.cfg").read_text())
        self.assertFalse((self.s / "resources/[dev]").exists())
        self.assertFalse(run("live", "remove", self.s, code=0)["removed"])

    def test_never_on_a_public_server(self):
        for args in ((8, "0.0.0.0"), (32,), (8, "127.0.0.1", "")):
            self.config(*args)
            run("live", "install", self.s, code=2)
            self.assertFalse(live.folder(self.s).exists())
        self.config(8)
        run("live", "install", self.s, code=0)
        text = (self.s / "server.cfg").read_text()
        self.write("dev/server.cfg", text.replace("sv_maxClients 8", "sv_maxClients 48"))
        self.assertIn("48", self.live("status", code=2)["error"])
        self.assertIn("CFG-DEV", [f["rule"] for f in run("check", self.s)["findings"]])

    def test_someone_elses_resource_with_that_name_stays(self):
        self.write("dev/resources/[dev]/forge-live/fxmanifest.lua", "mine")
        run("live", "install", self.s, code=2)
        run("live", "remove", self.s, code=0)
        self.assertTrue((live.folder(self.s) / "fxmanifest.lua").is_file())

    def test_what_is_missing_is_named(self):
        self.assertEqual(f"fivemforge live install {self.s.as_posix()}", self.live("status", code=2)["next"])
        run("live", "install", self.s, code=0)
        self.assertIn("server start", self.live("players", code=2)["next"])

    def test_driving_a_server(self):
        run("live", "install", self.s, code=0)
        run("server", "start", self.s, code=0)
        self.assertEqual("Dev", self.live("players")["players"][0]["name"])
        self.assertEqual("client", self.live("lua", "1 + 1", "--player", 1)["result"]["side"])
        self.assertIn("live:1: bad", self.live("lua", "bad", code=1)["error"])
        self.live("lua", code=2)
        self.write("probe.lua", "1 + 2\n")
        self.assertEqual("1 + 2", self.live("lua", "--file", self.dir / "probe.lua")["result"]["code"])
        self.write("probe.lua", "\n")
        self.assertIn("empty", self.live("lua", "--file", self.dir / "probe.lua", code=2)["error"])
        self.live("lua", "--file", self.dir / "missing.lua", code=2)
        self.live("lua", "1 + 1", "--file", self.dir / "probe.lua", code=2)

        self.assertEqual("started", self.live("restart", "shop", "--seconds", 1)["state"])
        d = self.live("restart", "broken", code=1)
        self.assertEqual("script:broken", d["server"]["items"][0]["source"])
        self.assertIn("knows no resource gone", self.live("restart", "gone", code=2)["error"])

        d = self.live("errors", code=1)
        self.assertEqual(2, d["server"]["errors"], "the script error of broken and the missing resource gone")
        self.assertNotIn("server", self.live("errors"), "each error is told once")

        d = self.live("entities", "--near", 50, "--kind", "vehicle")
        self.assertEqual("sultan", d["entities"][0]["model"])
        self.assertEqual({"near": 1, "radius": 50.0, "kind": "vehicle", "script": False, "limit": 30}, d["entities"][0]["asked"])
        self.live("entity", "abc", code=2)

        d = self.live("tp", "215.8,", "-810.1,", "30.7", code=2)
        self.assertIn(f"connect 127.0.0.1:{self.port}", d["fix"])
        self.assertIn("not coordinates", self.live("tp", "here", code=2)["error"])

        d = self.live("shot", "--out", self.dir / "a.png")
        self.assertTrue(Path(d["file"]).read_bytes().startswith(b"\x89PNG"))
        self.live("shot", "--out", self.dir / "a.gif", code=2)
        self.assertRegex(self.live("shot")["file"], re.escape(str(self.s)) + r".*shots.*\.jpg$")

        self.assertIn("fMass", self.live("handling", "fMas=3", code=2)["fix"])
        self.live("handling", "fMass=heavy", code=2)
        self.live("handling", "vecCentreOfMassOffset=1", code=2)
        self.live("handling", "handlingName", code=2)
        self.live("handling", "fMass=1200", "vecCentreOfMassOffset=0,0,-0.1")
        self.live("handling", "fCamberFront=-0.1", "strAdvancedFlags=0x8000", "CSubmarineHandlingData.vTurnRes=1,1,1")  # not CHandlingData alone
        for no in ("AIHandling=1", "mode=1", "CBoatHandlingData.fMass=1", "NoClass.fMass=1"):
            self.assertIn("cannot be changed", self.live("handling", no, code=2)["error"])

        d = self.live("perf", "--seconds", 2)
        self.assertEqual(("shop", 2.0), (d["server"]["resources"][0]["resource"], d["server"]["resources"][0]["mean_ms"]))
        self.assertEqual(300, d["client"]["frames"])
        self.assertFalse(list(self.s.glob("forge-*.json")), "the recording moves out of the server folder")

        live.write_text(live.folder(self.s) / "token.txt", "0" * 64 + "\n")
        self.assertIn("another token", self.live("status", code=2)["error"])

    def test_install_into_a_running_server(self):
        run("server", "start", self.s, code=0)
        self.assertTrue(run("live", "install", self.s, code=0)["running"])
        self.assertEqual(1, self.live("status")["players"])

    def test_the_client_log_is_read_from_where_it_was(self):
        log = self.write(
            "CitizenFX_log_2026-12-24T100000.log", "[  100] [b3889_GTAProce]             MainThrd/ ^1SCRIPT ERROR: @old/c.lua:1: before^7\n"
        )
        run("live", "install", self.s, code=0)
        run("server", "start", self.s, code=0)
        with mock.patch.object(live, "client_log", return_value=log):
            real = live.call

            def restart_and_fail(*a, **k):
                with open(log, "a", encoding="utf-8") as f:
                    f.write("[  200] [b3889_GTAProce]             MainThrd/ ^1SCRIPT ERROR: @shop/client.lua:9: now^7\n")
                return real(*a, **k)

            with mock.patch.object(live, "call", restart_and_fail):
                d = self.live("restart", "shop", "--seconds", 1, code=1)
        self.assertEqual(["SCRIPT ERROR: @shop/client.lua:9: now"], [x["text"] for x in d["client"]["items"]])

    def test_only_a_fresh_client_log_counts(self):
        mock.patch.stopall()
        p = self.write("FiveM/FiveM.app/logs/CitizenFX_log_2026-12-24T100000.log", "x\n")
        with mock.patch.dict("os.environ", LOCALAPPDATA=str(self.dir)):
            self.assertEqual(p, live.client_log())
            import os

            os.utime(p, (time.time() - 5000, time.time() - 5000))
            self.assertIsNone(live.client_log())
