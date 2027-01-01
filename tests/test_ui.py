"""The ui command: bad input, scenarios, the browser, what it finds, and the simulator behind a live page."""

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import FIXTURES, ROOT, Temp, needs, one_browser, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import uicontrast, uiplay, uireport, uishot, uisteps  # noqa: E402
from fivemforge.resources import Resource  # noqa: E402
from fivemforge.util import ForgeError  # noqa: E402

setUpModule = one_browser
COUNTER, BROKEN = FIXTURES / "ui/counter", FIXTURES / "ui/broken"
SMALL = ("--size", "1280x720")


def rules(r):
    return {f["rule"] for f in r["findings"]}


class WeakTwice(unittest.TestCase):
    """A picture that still loads between the two shots looks like a letter nobody can read."""

    def found(self, *ratios):
        p = uiplay.Play.__new__(uiplay.Play)
        p.scene, p.frame, p.corner, p.size, p.tick, p.findings = "street-night.webp", "f", (0, 0), (1920, 1080), None, []
        run_ = {"el": "p", "text": "Hi", "x": 0, "y": 0, "w": 9, "h": 9, "size": 14, "bold": False, "disabled": False}
        answers = iter(ratios)
        p.ask = lambda what, *a: [run_] if what == "runs" else None
        p.tab = mock.Mock(shot=lambda: b"")
        p.tab.eval = lambda code, *a, **k: [{"ratio": next(answers, 9.0), "ink": 50}] if code.startswith("contrast(") else None
        uicontrast.measure(p, "a.png")
        return [f["ratio"] for f in p.findings]

    def test_only_what_is_weak_twice_is_said(self):
        self.assertEqual(self.found(1.14, 9.0), [])
        self.assertEqual(self.found(2.0, 2.1), [2.1])
        self.assertEqual(self.found(9.0), [])


class Input(Temp):
    def fails(self, *argv, says):
        r = run("ui", *argv, code=2)
        self.assertIn(says, r["error"])
        self.assertTrue(r["fix"])
        return r

    def test_wrong_input_is_named(self):
        self.fails(self.dir / "nope", says="no such folder")
        self.assertIn("broken, counter", self.fails(FIXTURES / "ui", says="2 with a page")["fix"])
        self.fails(COUNTER, "nothere", says="no scenario 'nothere'")
        self.fails(COUNTER, "--size", "big", says="not a screen size")
        self.fails(COUNTER, "--size", "99999x300", says="not a screen size")
        self.fails(COUNTER, "--send", "{bad", says="not JSON")
        self.fails(COUNTER, "live", "--send", "{}", says="without scenario files")
        self.fails(COUNTER, "--browser", self.dir / "chrome.exe", says="no browser at")
        self.assertIn("loading-screen", self.fails(COUNTER, "--loadscreen", says="no loadscreen")["fix"])
        self.fails(self.resource("plain", {"client.lua": ""}), says="no ui_page")
        self.fails(self.resource("two", {"client.lua": ""}, "ui_page 'a.html'\nui_page 'b.html'"), says="2 ui_page entries")

    def test_scenarios_are_checked_before_anything_runs(self):
        for steps, says in [([{"clik": "#a"}], "clik"), ([{"click": "#a", "press": "b"}], "click"), ([{"command": "x"}], "live"), ("no", "steps")]:
            with self.subTest(steps), self.assertRaises(ForgeError) as e:
                uisteps.checked({"steps": steps}, "x")
            self.assertIn(says, str(e.exception) + str(e.exception.fix))
        for step, says in [({"text": ["#a", "words"]}, "an object"), ({"text": {"#a": ["b"]}}, "an object"), ({"see": {"#a": 1}}, "a list of targets"),
                           ({"wait": "500"}, "a number"), ({"click": 5}, "a text"), ({"drag": "#a"}, "needs `by`"), ({"drag": "#a", "by": 5}, "two numbers"),
                           ({"press": "Tab", "times": "2"}, "a number"), ({"type": ["a"]}, "a text"), ({"called": ["buy"]}, "a text")]:
            with self.subTest(step), self.assertRaises(ForgeError) as e:
                uisteps.checked({"steps": [step]}, "x")
            self.assertIn("step 1", str(e.exception))
            self.assertIn(says, str(e.exception))
        page = self.resource("one", {"client.lua": "", "web/index.html": "x", "tests/ui/a.json": "{,"}, "ui_page 'web/index.html'")
        self.fails(page, says="a.json is not valid JSON")

    def test_a_drag_goes_somewhere(self):
        for step in ({"drag": "#a", "to": "#b"}, {"drag": "#a", "by": [5, 0]}, {"swipe": "#a", "by": [5, 0]}, {"pad": "accept"}, {"play": 500}):
            self.assertEqual(uisteps.checked({"steps": [step]}, "x")["steps"], [step])
        for step in ({"swipe": "#a", "to": "#b"}, {"pad": "x"}, {"play": "long"}):
            with self.subTest(step), self.assertRaises(ForgeError):
                uisteps.checked({"steps": [step]}, "x")

    def test_new_writes_what_the_script_offers(self):
        shutil.copytree(COUNTER, self.dir / "c")
        r = run("ui", self.dir / "c", "--new", code=0)
        self.assertEqual((r["callbacks_the_script_registers"], r["messages_it_sends"], r["commands"]), (["add", "close"], ["count"], ["counter"]))
        self.assertEqual(json.loads((self.dir / "c/tests/ui/counter.json").read_text(encoding="utf-8")), r["scenario"])
        self.fails(self.dir / "c", "--new", says="exists")

    def test_a_first_look_prefers_the_message_that_opens(self):
        page = self.resource(
            "p", {"client.lua": "SendNUIMessage({ action = 'bought' })\nSendNUIMessage({ action = 'openShop' })", "i.html": ""}, "ui_page 'i.html'"
        )
        self.assertEqual(run("ui", page, "--new", code=0)["scenario"]["steps"][0], {"send": {"action": "openShop"}})

    def test_scenarios_are_written_for_people(self):
        v = {"title": "x", "callbacks": {}, "steps": [{"send": {"list": [{"n": i, "label": "A label"} for i in range(9)]}}, {"shot": "é"}]}
        text = uireport.written(v)
        self.assertEqual(json.loads(text), v)
        self.assertIn('\n    {"shot": "é"}\n', text)
        self.assertLessEqual(max(map(len, text.splitlines())), 150)


@needs("browser", "sim")
class Page(Temp):
    def ui(self, path, *argv, code=0):
        return run("ui", path, "--out", self.dir / "out", *argv, code=code)

    def page(self, body: str, steps: list, client: str = "", **top):
        shutil.rmtree(self.dir / "page", ignore_errors=True)
        head = "<!doctype html><title>t</title><style>html, body { overflow: hidden; margin: 0 } main { width: 60vw; padding: 1rem; background: #111; color: #eee; font: 18px sans-serif }</style>"
        return self.resource(
            "page",
            {"client.lua": client, "web/index.html": head + body, "tests/ui/a.json": json.dumps({"steps": steps, **top})},
            "ui_page 'web/index.html'\nfiles { 'web/index.html' }",
        )

    def test_script_and_page_together(self):
        r = self.ui(COUNTER)
        s = r["scenarios"][0]
        self.assertEqual(
            (s["ok"], s["callbacks"], s["escape"], r["findings"], r["pictures"]), (True, {"add": 1, "close": 1}, "closes, focus released", [], 4)
        )
        self.assertEqual({p.name for p in (self.dir / "out").glob("sheet-*.png")}, {"sheet-live.png"})

    def test_a_live_scenario_sets_up_its_world(self):
        """What Sim.new takes, a live scenario takes too; an unknown word is refused instead of ignored."""
        copy = self.dir / "counter"
        shutil.copytree(COUNTER, copy)
        text = (COUNTER / "client.lua").read_text(encoding="utf-8").replace("false, 0", "false, 7")
        (copy / "tests" / "ui" / "live.json").write_text(json.dumps(
            {"live": {"files": {"counter/client.lua": text}}, "steps": [{"command": "counter"}, {"click": "text=Add two"}, {"text": {"#count": "9"}}]}), encoding="utf-8")
        self.assertTrue(self.ui(copy, *SMALL)["scenarios"][0]["ok"])
        with self.assertRaises(ForgeError) as e:
            uisteps.checked({"live": {"itmes": ["bread"]}, "steps": []}, "x")
        self.assertIn("itmes", str(e.exception))
        self.assertIn("items", e.exception.fix)

    def test_an_answer_during_a_lua_step_reaches_the_page(self):
        body = """<main id="m">waiting</main><script>fetch('https://page/late', { method: 'POST', body: '{}' }).then((r) => r.json()).then((v) => { document.querySelector('#m').textContent = v })</script>"""
        client = "RegisterNUICallback('late', function(_, cb) Wait(5000) cb('it came') end)"
        page = self.page(body, [{"lua": "sim:advance(6000)"}, {"see": "text=it came", "within": 1500}], client, live=True)
        self.assertTrue(self.ui(page, *SMALL)["scenarios"][0]["ok"])

    def test_scripts_of_another_resource_answer_their_own_callbacks(self):
        body = """<main id="m">waiting</main><script>fetch('https://other/who', { method: 'POST', body: '{}' }).then((r) => r.json()).then((v) => { document.querySelector('#m').textContent = v.name || 'nobody' })</script>"""
        self.resource("other", {"client.lua": "RegisterNUICallback('who', function(_, cb) cb({ name = 'the other one' }) end)"})
        for more, want in (({}, "the other one"), ({"callbacks": {"who": {"reply": {"name": "of the scenario"}}}}, "of the scenario")):
            with self.subTest(want):
                page = self.page(body, [{"see": f"text={want}", "within": 1500}], live=True, **more)
                manifest = page / "fxmanifest.lua"
                manifest.write_text(manifest.read_text(encoding="utf-8") + "\ndependency 'other'\n", encoding="utf-8")
                self.assertTrue(self.ui(page, *SMALL)["scenarios"][0]["ok"])

    @needs("libs")
    def test_menus_of_ox_lib_that_a_script_opens(self):
        """The page belongs to ox_lib: its real menu and dialog, driven by the script of a resource that has no page."""
        steps = [{"command": "garage"}, {"click": "text=Sultan"}, {"see": "text=Name the car"}, {"type": "Red", "into": "input"}, {"shot": "dialog"},
                 {"click": "text=Confirm"}, {"see": "text=Called Red"}]
        res = self.resource("garage", {
            "client.lua": """
                RegisterCommand('garage', function()
                    lib.registerContext({ id = 'garage', title = 'Garage', options = { { title = 'Sultan', onSelect = function()
                        local input = lib.inputDialog('Name the car', { 'Name' })
                        lib.notify({ description = ('Called %s'):format(input and input[1]) })
                    end } } })
                    lib.showContext('garage')
                end, false)""",
            "tests/ui/menu.json": json.dumps({"page": "ox_lib", "live": True, "steps": steps})}, "shared_script '@ox_lib/init.lua'\ndependency 'ox_lib'")
        out = run("ui", res, "--size", "1280x720", "--out", self.dir / "shots", code=0)
        self.assertEqual(([], 1), (out["findings"], out["pictures"]))
        self.assertTrue(run("ui", res, "--command", "garage", "--size", "1280x720", "--out", self.dir / "shots", code=0)["look_at"])
        got = run("ui", res, "--command", "garge", "--size", "1280x720", "--out", self.dir / "shots", code=1)["scenarios"][0]["failed"]["why"]
        self.assertIn("garage has garage", got)
        self.write("garage/tests/ui/menu.json", json.dumps({"page": "ox_target", "live": True, "steps": steps}))
        self.assertIn("no resource ox_target", run("ui", res, code=2)["error"])

    def test_a_browser_that_goes_silent_is_replaced_once(self):
        scenario = uisteps.scenario(COUNTER / "tests/ui/live.json")
        shot, calls = uishot.Tab.shot, []

        def play():
            return uireport.play(Resource(COUNTER), [], [scenario], [(1280, 720)], self.dir / "out")

        def once(tab, *args):
            calls.append(tab)
            if len(calls) == 1:
                raise uishot.Silent("the page did not answer")
            return shot(tab, *args)

        with mock.patch.object(uishot.Tab, "shot", once):
            r = play()
        self.assertTrue(r["ok"])
        self.assertIn("a new browser did it", r["browser_restarted"])
        with mock.patch.object(uishot.Tab, "shot", side_effect=uishot.Silent("the page did not answer")), self.assertRaises(ForgeError) as e:
            play()
        self.assertIn("twice in scenario live", str(e.exception))
        self.assertIn("--size", e.exception.next)

    def test_everything_wrong_is_found(self):
        r = self.ui(BROKEN, "--limit", 60, code=1)
        want = {
            "blur",
            "callback",
            "console",
            "contrast",
            "covered",
            "cut",
            "early",
            "escape",
            "font",
            "idle",
            "image",
            "mouse-only",
            "offscreen",
            "radar",
            "remote",
            "request",
            "sideways",
            "spill",
            "tiny",
            "unnamed",
        }
        self.assertEqual(want - rules(r), set())
        told = " | ".join(f["message"] for f in r["findings"])
        for text in (
            "no client script registers the callback 'nobody'",
            "'silent': cb() without a value",
            "'forgets' was never answered",
            "web/extra.css: not in files{}",
            "web/missing.png: missing",
            "undefinedFunction is not defined",
        ):
            self.assertIn(text, told)
        self.assertLess(len(json.dumps(run("ui", BROKEN, "--out", self.dir / "out", *SMALL, code=1))), 8000)

    def test_without_a_scenario_file(self):
        self.assertEqual(self.ui(COUNTER, "--command", "counter", *SMALL)["findings"], [])
        self.assertEqual(self.ui(COUNTER, "--send", '{"action":"open"}', *SMALL)["findings"], [])
        self.assertEqual(rules(self.ui(COUNTER, "--send", '{"action":"opn"}', *SMALL, code=1)), {"blank"})
        self.assertIn(
            'no script registers the command "nope"; counter has counter',
            self.ui(COUNTER, "--command", "nope", *SMALL, code=1)["scenarios"][0]["failed"]["why"],
        )

    def test_files_of_another_resource_that_runs(self):
        """In the game every resource that runs hands out its files, whether the manifest of the page names it or not"""
        self.resource("[kit]/Pagekit", {"kit.css": "main { color: rgb(1, 2, 3) }"}, "files { 'kit.css' }")
        page = self.page('<link rel="stylesheet" href="https://cfx-nui-pagekit/kit.css"><main>Hello there</main>', [{"see": "text=Hello"}, {"shot": "x"}])
        self.assertNotIn("missing-file", {f["rule"] for f in self.ui(page, *SMALL, code=None)["findings"]})
        told = json.dumps(self.ui(self.page('<link rel="stylesheet" href="https://cfx-nui-nokit/kit.css"><main>Hello there</main>', [{"shot": "x"}]), *SMALL, code=None))
        self.assertIn("resource nokit is not here", told)

    def test_a_loading_screen_with_a_scenario_file(self):
        """The file does not say that it is about the loading screen: a resource with nothing else can mean nothing else"""
        res = self.resource("load", {"web/index.html": "<!doctype html><style>body { background: #111; color: #eee; font: 24px sans-serif }</style><main>Welcome</main>",
                                     "tests/ui/later.json": json.dumps({"steps": [{"wait": 100}, {"shot": "later"}]})},
                            "loadscreen 'web/index.html'\nfiles { 'web/index.html' }")
        for more in ((), ("--loadscreen",), (res / "tests/ui/later.json",)):
            self.assertTrue(self.ui(res, *more, *SMALL, code=None)["scenarios"][0]["ok"])

    def test_a_recording_plays_without_the_script(self):
        shutil.copytree(COUNTER, self.dir / "c")
        file = self.dir / "c/tests/ui/recorded.json"
        r = self.ui(self.dir / "c", "live", "--record", file, *SMALL)
        self.assertEqual(r["recorded"], str(file))
        s = json.loads(file.read_text(encoding="utf-8"))
        self.assertNotIn("live", s)
        self.assertEqual(s["callbacks"]["add"]["reply"], {"count": 2})
        self.assertIn('{"action": "count", "count": 2}', json.dumps(s, sort_keys=True))  # Lua tables have no order
        self.assertIn({"send": {"action": "open", "count": 0}}, s["steps"])
        self.assertTrue(self.ui(self.dir / "c", "recorded", *SMALL)["scenarios"][0]["ok"])

    def test_a_window_that_fades_in_is_not_clicked_in_the_middle_of_the_page(self):
        body = """<main><section id="w" style="animation: in 900ms linear 300ms both"><button style="position: absolute; left: 20px; top: 20px" onclick="this.textContent = 'gone'">Go in</button></section></main>
            <style>@keyframes in { from { opacity: 0 } }</style>"""
        self.assertEqual(self.ui(self.page(body, [{"click": "text=Go in"}, {"see": "text=gone"}]), "--size", "1280x720", code=None)["scenarios"][0].get("failed"), None)

    def test_hands_of_every_kind(self):
        """Mouse, finger, held keys and the controller arrive as a player's would."""
        body = """<main tabindex="0" id="m" style="user-select: none"><p id="a" draggable="false">box</p><p id="b">shelf</p><p id="log">.</p></main><script>
            const log = (t) => { document.getElementById('log').textContent += ' ' + t; };
            const on = (id, name, fn) => document.getElementById(id).addEventListener(name, fn);
            on('a', 'contextmenu', () => log('menu')); on('b', 'pointerup', (e) => log(e.pointerType + '-up'));
            let from = 0; on('a', 'pointerdown', (e) => { from = e.clientX; }); addEventListener('pointerup', (e) => { if (e.clientX - from > 60) log('right'); });
            let at = 0; addEventListener('keydown', (e) => { if (e.key === 'd' && !e.repeat) at = performance.now(); });
            addEventListener('keyup', (e) => { if (e.key === 'd') log(performance.now() - at > 250 ? 'held' : 'short'); });
            addEventListener('message', (e) => { if (e.data.action === 'pad') log('pad-' + e.data.data); });
            document.getElementById('m').focus();</script>"""
        steps = [{"rightclick": "#a"}, {"text": {"#log": "menu"}}, {"drag": "#a", "to": "#b"}, {"text": {"#log": "mouse-up"}}, {"touch": "#b"}, {"text": {"#log": "touch-up"}},
                 {"swipe": "#a", "by": [120, 0]}, {"text": {"#log": "right"}}, {"hold": "d", "over": 400}, {"text": {"#log": "held"}},
                 {"down": "d"}, {"up": "d"}, {"text": {"#log": "short"}}, {"pad": "accept"}, {"text": {"#log": "pad-accept"}}]
        self.assertEqual(self.ui(self.page(body, steps), "--size", "1280x720", code=None)["scenarios"][0].get("failed"), None)

    def test_a_failed_step_says_what_is_on_screen(self):
        page = self.page("<main><button>Sell</button></main>", [{"click": "text=Buy", "within": 200}])
        s = self.ui(page, *SMALL, code=1)["scenarios"][0]
        self.assertEqual((s["failed"]["step"], s["failed"]["why"]), (1, "text=Buy is not in the page; controls on screen: Sell"))

    def test_decoration_is_not_text(self):
        strip = "<div aria-hidden='true' style='position:relative;width:200px;overflow:hidden;white-space:nowrap'>N NE E SE S SW W NW N NE E SE S SW W NW N NE E</div>"
        curtain = "<div style='position:fixed;inset:0;opacity:0;background:#000;pointer-events:none'></div>"
        tight = "<p style='line-height:.7;margin:0'>First line</p><p style='line-height:.7;margin:0'>Second line</p>"
        r = self.ui(self.page(f"<main>{strip}{tight}<button>Press me</button></main>{curtain}", [{"shot": "a"}]), *SMALL)
        self.assertEqual(r["findings"], [])

    def test_text_over_text(self):
        r = self.ui(
            self.page(
                "<main style='position:relative;height:200px'><p style='position:absolute;top:0'>One text</p><p style='position:absolute;top:4px'>Another</p></main>",
                [{"shot": "a"}],
            ),
            *SMALL,
            code=1,
        )
        self.assertIn("overlap", rules(r))

    def test_the_step_after_a_call_finds_the_answer_in_the_page(self):
        """On a slow PC the browser hands over the answer late: the next message must not overtake it."""
        slow = uishot.Tab._fulfil

        def later(tab, rid, r):
            tab.wire.later(0.25, lambda: slow(tab, rid, r)) if b'"late"' in r.body else slow(tab, rid, r)
        with mock.patch.object(uishot.Tab, "_fulfil", later):
            self.test_escape_may_leave_a_hud({"late": 1})

    def test_escape_may_leave_a_hud(self, answer=None):
        body = """<main><p>Speed 80</p></main><dialog style="border:0"><button id="x">Close settings</button></dialog><script>
            const dialog = document.querySelector('dialog'), close = () => fetch(`https://${GetParentResourceName()}/close`, { method: 'POST', body: '{}' }).then(() => dialog.close());
            addEventListener('message', ({ data }) => data.action === 'settings' && dialog.showModal());
            dialog.oncancel = (e) => { e.preventDefault(); close(); }; document.getElementById('x').onclick = close;</script>"""
        r = self.ui(
            self.page(
                body,
                [
                    {"send": {"action": "settings"}},
                    {"click": "text=Close settings"},
                    {"called": "close"},
                    {"send": {"action": "settings"}},
                    {"shot": "open"},
                ],
                client="RegisterNUICallback('close', function(_, cb) cb({}) end)",
                callbacks={"close": {"reply": answer or {}}},
            ),
            *SMALL,
        )
        self.assertEqual(r["scenarios"][0]["escape"], "closes")

    def test_an_old_profile_is_swept(self):
        old, new = (Path(tempfile.mkdtemp(prefix="forge-ui-")) for _ in range(2))
        self.addCleanup(shutil.rmtree, new, ignore_errors=True)
        os.utime(old, (0, 0))
        uishot.Browser().close()
        self.assertEqual((old.exists(), new.exists()), (False, True))

    @needs("browser-enhanced")
    def test_the_browser_of_enhanced_is_older(self):
        page = self.page(
            "<main id='a'>Text</main><script>document.getElementById('a').textContent = [3, 1].toSorted().join()</script>", [{"shot": "a"}]
        )
        self.assertEqual(self.ui(page, *SMALL)["findings"], [])
        self.assertIn("toSorted is not a function", self.ui(page, "--edition", "enhanced", *SMALL, code=1)["findings"][0]["message"])


@needs("sim")
class Simulator(Temp):
    """What the client does with messages, focus and the loading screen."""

    def spec(
        self, client: str, spec: str, manifest: str = "ui_page 'web/index.html'\nfiles { 'web/index.html' }", code: int = 0, more: dict | None = None
    ):
        res = self.resource(
            "resources/page", {"client.lua": client, "web/index.html": "<p>x</p>", "tests/page_spec.lua": spec, **(more or {})}, manifest
        )
        r = run("test", res, code=None)
        self.assertEqual(r["_exit"], code, json.dumps(r)[:3000])
        return r

    def test_a_message_that_is_not_json_never_arrives(self):
        self.spec(
            "RegisterCommand('m', function(_, args) SendNUIMessage({ action = 'speed', value = tonumber(args[1]) / tonumber(args[2]) }) end, false)",
            """
            test('a division by zero', function()
              local sim = Sim.new()
              local ann = sim:join()
              ann:command('m 1 2')
              expect(#ann:nuiMessages()):is(1)
              ann:command('m 0 0')
              expect(#ann:nuiMessages()):is(1)
              expect(#sim:errors('JSON') + #sim:errors('NaN')):is(1)
            end)""",
        )

    def test_focus_is_a_vote_of_each_resource(self):
        other = self.dir / "resources/other"
        self.resource(
            "resources/other",
            {
                "client.lua": "RegisterCommand('other', function(_, a) SetNuiFocus(a[1] == 'on', a[1] == 'on') end, false)",
                "web/index.html": "<p>y</p>",
            },
            "ui_page 'web/index.html'\nfiles { 'web/index.html' }",
        )
        self.assertTrue(other.is_dir())
        self.spec(
            "RegisterCommand('mine', function(_, a) SetNuiFocus(a[1] == 'on', a[1] == 'on') end, false)",
            """
            test('two pages', function()
              local sim = Sim.new()
              local ann = sim:join()
              ann:command('mine on')
              ann:command('other on')
              ann:command('mine off')
              expect(ann:nuiFocus()):is(true)
              sim:stop('other')
              expect(ann:nuiFocus()):is(false)
            end)""",
            "ui_page 'web/index.html'\nfiles { 'web/index.html' }\ndependency 'other'",
        )

    def test_a_callback_without_a_value(self):
        r = self.spec(
            "RegisterNUICallback('a', function(_, cb) cb() end)",
            """
            test('answers nothing', function()
              local sim = Sim.new()
              sim:join():nui('a', {})
            end)""",
            code=1,
        )
        self.assertIn("cb", json.dumps(r))

    def test_the_loading_screen_ends_when_it_is_told_to(self):
        self.spec(
            """
            RegisterCommand('talk', function() SendLoadingScreenMessage(json.encode({ eventName = 'x' })) end, false)
            RegisterCommand('half', function() ShutdownLoadingScreen() end, false)
            RegisterCommand('whole', function() ShutdownLoadingScreenNui() end, false)""",
            """
            test('manual shutdown', function()
              local sim = Sim.new()
              local ann = sim:join()
              ann:command('talk')
              expect(#ann.realm.loadingMessages):is(1)
              ann:command('half')
              expect(ann.realm.loadingDone or false):is(false)
              ann:command('whole')
              expect(ann.realm.loadingDone):is(true)
            end)""",
            "loadscreen 'web/index.html'\nloadscreen_manual_shutdown 'yes'\nfiles { 'web/index.html' }",
        )

    @needs("libs", "qbox")
    def test_the_character_screen_of_qbox_opens(self):
        res = self.resource(
            "resources/page",
            {
                "client.lua": "",
                "tests/page_spec.lua": """
            test('waits for a session of its own', function()
              local sim = Sim.new()
              local ann = sim:join()
              sim:advance(5000)
              expect(ann:menu()):exists()
            end)""",
            },
        )
        run("test", res, "--framework", "qbox", code=0)


class Amounts(Temp):
    """A basket is a list of wishes: its sum is safe when each amount was checked."""

    def found(self, check: str):
        code = f"""
            local PRICE = 5
            RegisterNetEvent('page:buy', function(lines)
              local src = source
              local player = exports.qbx_core:GetPlayer(src)
              if not player or type(lines) ~= 'table' or #lines > 20 then return end
              local total = 0
              for i = 1, #lines do
                {check}
                total = total + lines[i].count * PRICE
              end
              if player.Functions.RemoveMoney('cash', total) then print(total) end
            end)"""
        r = run("check", self.resource("basket", {"server.lua": code}), code=None)
        return [f["rule"] for f in r["findings"] if "AMOUNT" in f["rule"]]

    def test_checked_and_unchecked(self):
        self.assertEqual(self.found("if math.type(lines[i].count) ~= 'integer' or lines[i].count < 1 or lines[i].count > 50 then return end"), [])
        self.assertEqual(len(self.found("")), 1)


if __name__ == "__main__":
    unittest.main()
