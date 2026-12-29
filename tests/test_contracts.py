"""Other people's scripts: the data, what `api`, `survey`, `check` and `plan` say about them, the recipe `bridge` and the vRP adapter.

The recipe runs against genuine Qbox and ESX resources and against stand-ins made here; no paid script and no real vRP base was run.
"""
import json
import re
import sys
import unittest

from support import ROOT, Temp, needs, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import contracts, fwapi, luaparse as lp, scaffold, survey as sv  # noqa: E402
from fivemforge.lint import Report  # noqa: E402
from fivemforge.resources import find_resources  # noqa: E402

FW = ROOT / ".forge" / "frameworks"
RECIPE = ROOT / "src/fivemforge/knowledge/recipes/bridge"
JOBS = "dispatch,phone,banking,fuel,keys,clothing,notify"


class Data(unittest.TestCase):
    d = contracts.data()

    def test_every_entry_is_complete(self):
        self.assertGreaterEqual(len(self.d["resources"]), 30)
        for job in self.d["jobs"]:
            self.assertIn(job.split(".")[0], self.d["kinds"], job)
        for name, r in self.d["resources"].items():
            with self.subTest(name):
                self.assertIn(r["kind"], self.d["kinds"])
                self.assertIn(r["trust"], ("sure", "ask"))
                self.assertRegex(r["date"], r"^202\d-\d\d-\d\d$")
                self.assertGreater(len(r["source"]), 10)
                self.assertTrue(r["calls"])
                for c in r["calls"]:
                    self.assertIn(c["job"], self.d["jobs"])
                    self.assertIn(c["side"], ("client", "server", "client or server"))
                    self.assertIn(c.get("trust", "ask"), ("sure", "ask"))
        self.assertEqual({j for j in self.d["jobs"]} - {c["job"] for r in self.d["resources"].values() for c in r["calls"]}, set(), "a job nobody does")
        self.assertFalse({n for names in self.d["not_read"].values() for n in names} & set(self.d["resources"]))

    def test_the_recipe_calls_only_what_is_written_down(self):
        calls = "\n".join(c["call"] for r in self.d["resources"].values() for c in r["calls"])
        calls += "\n".join(json.dumps(c.get("fields", {})) + c.get("note", "") for r in self.d["resources"].values() for c in r["calls"])
        known, wrong = {**fwapi.index()}, []
        ours = {"skinchanger:loadSkin", "ox_lib:notify", "QBCore:Notify"}  # of frameworks and libraries: the index has them, and tests below run two
        for f in RECIPE.glob("files/*/bridge_*.lua"):
            if f.parent.name == "tests":
                continue
            text = f.read_text(encoding="utf-8")
            for name in re.findall(r"\{ '([\w-]+)',", text):
                if name not in self.d["resources"] and name not in known:
                    wrong.append(f"{f.name}: {name}")
            for a, b, fn in re.findall(r"exports(?:\.(\w+)|\['([^']+)'\])[:.](\w+)", text):
                if not re.search(rf"exports(\.{re.escape(a or b)}|\['{re.escape(a or b)}'\]):{fn}\b", calls) and (a or b) not in known:
                    wrong.append(f"{f.name}: {a or b}:{fn}")
            for event in re.findall(r"Trigger\w*Event\('([^'{]+)'", text):
                if event not in calls and event not in ours:
                    wrong.append(f"{f.name}: {event}")
        self.assertEqual(wrong, [])


class Api(unittest.TestCase):
    def test_questions(self):
        for text, resource, part in (
            ("send a police alert", "ps-dispatch", "ps-dispatch:server:notify"), ("lb-phone notification", "lb-phone", "SendNotification"),
            ("fuel of a vehicle", "ox_fuel", "state.fuel"), ("open the clothing menu", "illenium-appearance", "illenium-appearance"),
        ):
            with self.subTest(text):
                rows = run("api", text, code=0)["answer"]
                self.assertIn(resource, [r["resource"] for r in rows])
                self.assertIn(part, json.dumps(rows))

    def test_answers_are_short_and_say_what_is_not_sure(self):
        for name in self_names():
            r = run("api", name, code=0)
            self.assertLess(len(json.dumps(r)), 8000, name)
        self.assertIn("ask the owner", json.dumps(run("api", "has a key for a house", code=0)))
        r = run("api", "gksphone")
        self.assertFalse(r["ok"])
        self.assertIn("documentation", json.dumps(r))

    def test_an_app_for_a_phone_leads_to_the_finished_module(self):
        r = run("api", "add an app of my own to the phone", code=0)
        self.assertIn("AddCustomApp", json.dumps(r["answer"]))
        self.assertEqual(r["next"], "fivemforge add phone-app <resource>")

    def test_frameworks_answer_as_before(self):
        self.assertIn("qbx_core", json.dumps(run("api", "remove money on qbox", code=0)["answer"]))
        self.assertIn("other_scripts", run("api", "give vehicle keys", code=0))

    def test_vrp_and_redm(self):
        r = run("api", "take money on vrp", code=0)
        self.assertIn("tryPayment", r["text"])
        self.assertIn("PaymentBank", r["text"])
        self.assertIn("FiveM only", run("api", "vorp_core getUser")["note"])


def self_names() -> list[str]:
    return [n for n in contracts.data()["resources"] if n not in fwapi.index()]


class Router(unittest.TestCase):
    def test_redm_is_answered_in_one_line(self):
        for text in ("redm script for vorp", "make a camp for red dead redemption 2", "rsg-core job", "an rdr3 resource"):
            r = run("plan", text, code=0)
            self.assertEqual(r["note"], sv.REDM)
            self.assertNotIn("route", r)
        self.assertIn("route", run("plan", "a red car for my shop", code=0))

    def test_errors_are_explained(self):
        for text, part in (("Illegal mix of collations (utf8mb3_uca1400_ai_ci,IMPLICIT) and (utf8mb3_general_ci,IMPLICIT)", "COLLATE"),
                           ("No such export SetFuel in resource ox_fuel", "state bag"), ("attempt to index a nil value (global 'vRP')", "family")):
            self.assertIn(part, json.dumps(run("explain", text, code=0)))


class Recipe(Temp):
    """`recipe bridge` in a server folder."""

    def server(self, *names: str, cfg: list[str] | None = None):
        for n in names:
            self.resource(f"resources/{n}", {})
        if cfg:
            self.write("server.cfg", "".join(f"ensure {n}\n" for n in cfg))
        return self.resource("resources/shop", {})

    def test_two_candidates_are_a_question(self):
        shop = self.server("ps-dispatch", "rcore_dispatch", "cd_dispatch", "lb-phone", "gksphone", "ox_lib")
        r = run("recipe", "bridge", "--into", shop, "--set", "contracts=dispatch,phone,notify,fuel", code=0)
        self.assertEqual(r["found"]["dispatch"], ["cd_dispatch", "ps-dispatch", "rcore_dispatch"])
        self.assertEqual(r["found"]["notify"], ["ox_lib"])
        self.assertIn("fallback", r["found"]["fuel"])
        ask = "\n".join(r["ask"])
        self.assertIn('setr shop:dispatch "ps-dispatch"', ask)
        self.assertIn("cd_dispatch is installed and this recipe does not call it", ask)
        self.assertIn("gksphone", ask)
        self.assertEqual(run("check", shop, code=0)["findings"], [])

    def test_only_what_the_server_starts_counts(self):
        shop = self.server("ps-dispatch", "rcore_dispatch", cfg=["ps-dispatch", "shop"])
        r = run("recipe", "bridge", "--into", shop, code=0)
        self.assertEqual(r["found"], {"dispatch": ["ps-dispatch"]})
        self.assertNotIn("ask", r)

    def test_outside_of_a_server(self):
        r = run("recipe", "bridge", "--into", self.resource("shop", {}), code=0)
        self.assertIn("not inside a server", r["found"])

    def test_only_the_wanted_files(self):
        shop = self.server()
        run("recipe", "bridge", "--into", shop, "--set", "contracts=fuel,keys,fuel", code=0)
        made = {f.relative_to(shop).as_posix() for f in shop.rglob("*.lua")} - {"fxmanifest.lua"}
        self.assertEqual(made, {"client/bridge_fuel.lua", "server/bridge_fuel.lua", "server/bridge_keys.lua", "shared/bridge.lua", "tests/bridge_scripts_spec.lua"})
        self.assertNotRegex((shop / "tests/bridge_scripts_spec.lua").read_text(encoding="utf-8"), r"Bridge\.alert|phoneMail|@if")

    def test_one_more_job_later(self):
        shop = self.server()
        run("recipe", "bridge", "--into", shop, "--set", "contracts=fuel", code=0)
        self.assertIn("--force", run("recipe", "bridge", "--into", shop, "--set", "contracts=fuel,keys", code=2)["fix"])
        r = run("recipe", "bridge", "--into", shop, "--set", "contracts=fuel,keys", "--force", code=0)
        self.assertEqual(r["manifest_added"], ["server_script 'server/bridge_keys.lua'"])
        self.assertEqual(run("check", shop, code=0)["findings"], [])

    def test_wrong_input(self):
        shop = self.server()
        for value in ("police", "fuel,police", "", ","):
            r = run("recipe", "bridge", "--into", shop, "--set", f"contracts={value}", code=2)
            self.assertIn("dispatch, phone, banking", r["fix"])
            self.assertEqual(r["next"], "fivemforge recipe bridge")
        self.assertEqual(run("recipe", "bridge", "--into", shop, "--set", "nothing=1", code=2)["next"], "fivemforge recipe bridge")
        self.assertEqual([f.name for f in shop.rglob("*.lua")], ["fxmanifest.lua"])

    @needs("sim")
    def test_two_scripts_that_really_run(self):
        """Resources of their own, so that provide, exports and the start order are the server's and not a mock."""
        self.resource("lib/ps-dispatch", {"server.lua": "AddEventHandler('ps-dispatch:server:notify', function(data) GlobalState.ps = data.message end)\n"})
        self.resource("lib/rcore_dispatch", {"server.lua": "AddEventHandler('rcore_dispatch:server:sendAlert', function(data) GlobalState.rcore = data.text end)\n"})
        self.resource("lib/new-fuel", {"client.lua": "for _, name in ipairs({ 'LegacyFuel', 'cdn-fuel' }) do\n"
                                       "    AddEventHandler('__cfx_export_' .. name .. '_GetFuel', function(give) give(function() return 33.0 end) end)\nend\n"},
                      "provide 'LegacyFuel'\nprovide 'cdn-fuel'")
        shop = self.resource("lib/shop", {}, "dependencies { 'ps-dispatch', 'rcore_dispatch', 'new-fuel' }")
        run("recipe", "bridge", "--into", shop, "--set", "contracts=dispatch,fuel", code=0)
        self.write("lib/shop/tests/bridge_scripts_spec.lua", """
            local ALERT <const> = "Bridge.alert({ title = 'Fight', coords = vec3(1.0, 2.0, 3.0) })"
            it('takes the first one and says so', function()
                local sim = Sim.new()
                expect(sim:eval('shop', 'return ' .. ALERT)):is(true)
                expect({ sim:global('ps'), sim:global('rcore') }):equals({ 'Fight' })
                expect(sim:log('both do')):count(1)
            end)
            it('obeys server.cfg', function()
                local sim = Sim.new({ convars = { ['shop:dispatch'] = 'rcore_dispatch' } })
                expect(sim:eval('shop', 'return ' .. ALERT)):is(true)
                expect(sim:global('ps')):is(nil)
                expect(sim:global('rcore')):is('Fight')
                expect(sim:log('both do')):count(0)
            end)
            it('goes on when the script stops', function()
                local sim = Sim.new()
                sim:stop('ps-dispatch')
                expect(sim:eval('shop', 'return ' .. ALERT)):is(true)
                sim:stop('rcore_dispatch')
                expect(sim:eval('shop', 'return ' .. ALERT)):is(false)
            end)
            it('sees that two names are one resource', function()
                local sim = Sim.new()
                local p = sim:join('Ann')
                local car = sim:spawn('vehicle', 'sultan', p:coords())
                sim:advance(500)
                expect(p:eval('shop', 'return Bridge.getFuel(NetworkGetEntityFromNetworkId(...))', car.net)):is(33.0)
                expect(p:notifications()):count(0)
                expect(sim:log('both do')):count(0)
            end)
        """)
        self.assertEqual(run("test", shop, "--lib", self.dir / "lib", code=0)["passed"], 4)

    @needs("sim", "libs", "qbox")
    def test_genuine_qbox_keys(self):
        shop = self.resource("shop", {}, "dependency 'qbx_vehiclekeys'")
        run("recipe", "bridge", "--into", shop, "--set", "contracts=keys", code=0)
        self.write("shop/tests/bridge_scripts_spec.lua", """
            it('gives and takes real keys', function()
                local sim = Sim.new()
                local p = sim:join('Ann'):login()
                local car = sim:spawn('vehicle', 'sultan', p:coords())
                p:eval('shop', "SetVehicleNumberPlateText(NetworkGetEntityFromNetworkId(...), 'AB 1')", car.net)
                sim:advance(1000)
                local function call(code)
                    local got = sim:eval('shop', ('local car, src = NetworkGetEntityFromNetworkId((...)), select(2, ...) return %s'):format(code), car.net, p.id)
                    sim:advance(200)
                    return got
                end
                expect(call('exports.qbx_vehiclekeys:HasKeys(src, car)')):falsy()
                expect(call('Bridge.giveKeys(src, car)')):is(true)
                expect(call('exports.qbx_vehiclekeys:HasKeys(src, car)')):is(true)
                expect(call('Bridge.removeKeys(src, car)')):is(true)
                expect(call('exports.qbx_vehiclekeys:HasKeys(src, car)')):falsy()
                expect(sim:log('both do')):count(0)
            end)
        """)
        self.assertEqual(run("test", shop, "--framework", "qbox", code=0)["passed"], 1)

    @needs("sim", "libs", "esx")
    def test_genuine_esx_skin_and_notification(self):
        shop = self.resource("shop", {}, "dependencies { 'esx_skin', 'skinchanger', 'esx_notify' }")
        run("recipe", "bridge", "--into", shop, "--set", "contracts=clothing,notify", code=0)
        self.write("shop/tests/bridge_scripts_spec.lua", """
            it('loads the saved look and shows a message', function()
                local sim = Sim.new()
                local p = sim:join('Ann'):login()
                sim:advance(120000) -- until esx_skin asks the database again
                sim:sql([[UPDATE users SET skin = '{"sex":0,"torso_1":15}']])
                p:eval('shop', "AddEventHandler('skinchanger:loadSkin', function(skin) Loaded = skin end)")
                expect(p:eval('shop', 'return Bridge.reloadSkin()')):is(true)
                sim:advance(1000)
                expect(p:eval('shop', 'return Loaded')):has({ torso_1 = 15 })
                sim:eval('shop', "Bridge.notify(..., 'Saved', 'success')", p.id)
                sim:advance(500)
                expect(p:nuiMessages()):has({ message = 'Saved', type = 'success' })
            end)
        """)
        self.assertEqual(run("test", shop, "--framework", "esx", code=0)["passed"], 1)


class Conditions(unittest.TestCase):
    def test_or_in_a_template_condition(self):
        text = "a\n--@if x=1|y=1\nb\n--@end"
        for values, there in (({"x": "1", "y": "0"}, True), ({"x": "0", "y": "1"}, True), ({"x": "0", "y": "0"}, False)):
            self.assertEqual("b" in scaffold.render(text, values), there)


VRP = {
    "classic": "local cash = 100\nvRP.getUserId = function(src) if GetPlayerName(src) then return 7 end end\nvRP.getMoney = function() return cash end\n"
               "vRP.giveMoney = function(_, n) cash = cash + n end\n"
               "vRP.tryPayment = function(_, n) if cash < n then return false end cash = cash - n return true end\n",
    "creative": "local items = { dollars = 100 }\nvRP.Passport = function(src) return GetPlayerName(src) and 7 or false end\nvRP.ItemAmount = function(_, item) return items[item] or 0 end\n"
                "vRP.GenerateItem = function(_, item, n) items[item] = (items[item] or 0) + n end\nvRP.CheckWeight = function() return true end\n"
                "vRP.TakeItem = function(_, item, n) if (items[item] or 0) < n then return false end items[item] = items[item] - n return true end\n",
}
PROXY = {
    "callback": "local function proxy_resolve() end\nAddEventHandler('vRP:proxy', function(name, args, answer)\n"
                "  if vRP[name] then answer({ vRP[name](table.unpack(args)) }) end\nend)\n",
    "event": "AddEventHandler('vRP:proxy', function(name, args, from, id)\n  local values = vRP[name] and { vRP[name](table.unpack(args)) } or {}\n"
             "  TriggerEvent('vRP:' .. from .. ':proxy_res', id, values)\nend)\n",
}


class Vrp(Temp):
    def base(self, family: str, proxy: str):
        return self.resource("resources/vrp", {"lib/Proxy.lua": PROXY[proxy], "server.lua": "vRP = {}\n" + VRP[family]}, "server_script 'lib/Proxy.lua'")

    def test_survey_names_family_and_proxy(self):
        for family in VRP:
            for proxy, words in (("callback", "through a callback"), ("event", "proxy_res")):
                self.base(family, proxy)
                self.resource("resources/shop", {"server.lua": "local Proxy = module('vrp', 'lib/Proxy')\nlocal vRP = Proxy.getInterface('vRP')\n"})
                r = run("survey", self.dir, code=0)["vrp"]
                self.assertTrue(r["family"].startswith(family), r)
                self.assertIn(words, r["proxy"])
                self.assertEqual(r["used_by"], 1)

    @needs("sim")
    def test_adapter_behind_a_vrp_resource(self):
        run("new", "bridge", "br", "--in", self.dir / "resources", "--set", "vrp=yes", code=0)
        self.write("resources/br/tests/bridge_spec.lua", """
            it('moves cash of vRP', function()
                local sim = Sim.new({ resources = { 'vrp', 'br' } })
                local p = sim:join('Ann')
                local function call(name, ...) return sim:export('br', name, ...) end
                expect(call('getFramework')):is('vrp')
                expect(call('charId', p.id)):is('7')
                expect(call('charId', 99)):is(nil)
                expect(call('addMoney', p.id, 'cash', 50, 'test')):is(true)
                expect(call('removeMoney', p.id, 'cash', 151, 'test')):is(false)
                expect(call('removeMoney', p.id, 'cash', 150, 'test')):is(true)
                expect(call('getMoney', p.id, 'cash')):is(0)
                sim:stop('vrp')
                expect(call('getMoney', p.id, 'cash')):is(0)
                expect(call('removeMoney', p.id, 'cash', 1, 'test')):is(false)
            end)
        """)
        (self.dir / "resources/br/tests/vrp_spec.lua").unlink()
        manifest = self.dir / "resources/br/fxmanifest.lua"
        manifest.write_text(manifest.read_text(encoding="utf-8").replace("    '/onesync',", "    '/onesync',\n    'vrp',"), encoding="utf-8")
        for family in VRP:
            for proxy in PROXY:
                with self.subTest(f"{family}, {proxy}"):
                    self.base(family, proxy)
                    self.assertEqual(run("test", self.dir / "resources/br", code=0)["passed"], 1)

    def test_without_the_option_there_is_no_trace(self):
        run("new", "bridge", "br", "--in", self.dir, code=0)
        self.assertNotRegex("".join(f.read_text(encoding="utf-8") for f in (self.dir / "br").rglob("*.lua")), r"(?i)vrp")


class RedM(Temp):
    CLIENT = "local prompt = PromptRegisterBegin()\nCreateThread(function()\n    while true do\n        print(prompt)\n    end\nend)\n"

    def test_check_keeps_what_holds(self):
        path = self.resource("camp", {"client.lua": self.CLIENT}, "rdr3_warning 'text'")
        manifest = path / "fxmanifest.lua"
        manifest.write_text(manifest.read_text(encoding="utf-8").replace("game 'gta5'", "game 'rdr3'"), encoding="utf-8")
        r = run("check", path)
        self.assertEqual(r["redm"], sv.REDM)
        self.assertEqual({f["rule"] for f in r["findings"]}, {"LOOP-NO-WAIT"})
        self.assertEqual(run("survey", self.dir, code=0)["redm"]["names"], ["camp"])

    def test_a_resource_for_both_games_is_checked_as_usual(self):
        path = self.resource("camp", {"client.lua": self.CLIENT})
        manifest = path / "fxmanifest.lua"
        manifest.write_text(manifest.read_text(encoding="utf-8").replace("game 'gta5'", "games { 'gta5', 'rdr3' }"), encoding="utf-8")
        r = run("check", path)
        self.assertNotIn("redm", r)
        self.assertIn("UNKNOWN-GLOBAL", {f["rule"] for f in r["findings"]})

    def test_a_redm_server(self):
        self.resource("resources/shop", {})
        self.write("server.cfg", "set gamename rdr3\nensure shop\n")
        self.assertEqual(run("survey", self.dir, code=0)["redm"]["note"], sv.REDM)


class Survey(Temp):
    def test_what_the_server_brings_and_what_is_gone(self):
        self.resource("resources/shop", {}, "dependency 'chat'")
        self.write("server.cfg", "set resources_useSystemChat true\nensure chat\nensure hardcap\nensure sessionmanager\nensure shop\nensure ghost\n")
        r = run("survey", self.dir, code=0)
        self.assertEqual(r["not_on_disk"], ["ghost"])
        self.assertIn("hardcap, sessionmanager", r["delete_from_cfg"])
        self.assertEqual(r["missing_dependencies"], {})
        self.write("server.cfg", "set resources_useSystemChat false\nensure chat\nensure shop\n")
        self.assertEqual(run("survey", self.dir, code=0)["not_on_disk"], ["chat"])

    def test_names_that_another_resource_provides(self):
        self.resource("resources/qbx_core", {}, "provide 'qb-core'")
        self.resource("resources/shop", {}, "dependency 'qb-core'")
        self.write("server.cfg", "ensure qbx_core\nensure qb-core\nensure shop\n")
        r = run("survey", self.dir, code=0)
        self.assertEqual((r["not_on_disk"], r["missing_dependencies"]), ([], {}))
        self.assertEqual(r["framework"]["title"], sv.fingerprints()["frameworks"]["qbx_core"]["title"])

    def test_two_scripts_of_a_kind_are_a_question(self):
        for n in ("ps-dispatch", "cd_dispatch", "ox_fuel", "LegacyFuel"):
            self.resource(f"resources/{n}", {})
        self.write("server.cfg", "ensure ps-dispatch\nensure cd_dispatch\nensure ox_fuel\n")
        r = run("survey", self.dir, code=0)
        self.assertEqual(len(r["ask"]), 1)
        self.assertIn("cd_dispatch and ps-dispatch", r["ask"][0])
        self.assertEqual(run("survey", self.dir, "--resource", "ox_fuel", code=0)["how_to_call_it"], "fivemforge api ox_fuel")

    def test_a_framework_that_is_not_in_the_folder(self):
        self.resource("resources/shop", {"server.lua": "MySQL.query('SELECT * FROM users WHERE identifier = ?', { 1 })\nMySQL.query('SELECT * FROM owned_vehicles', {})\n"
                                                       "MySQL.query('SELECT * FROM job_grades', {})\n"})
        self.assertTrue(run("survey", self.dir, code=0)["framework_not_here"].startswith("es_extended"))

    def test_collations_in_sql_files(self):
        self.resource("resources/shop", {
            "a.sql": "CREATE TABLE IF NOT EXISTS `one` (id INT, name VARCHAR(5)) ENGINE=InnoDB DEFAULT CHARSET=utf8;\n-- CREATE TABLE no (id INT) COLLATE=latin1_bin;\n",
            "b.sql": "CREATE TABLE two (id INT) DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;\nCREATE TABLE three (id INT);\n"})
        r = run("survey", self.dir, code=0)["collations_in_sql_files"]
        self.assertEqual(set(r) - {"note"}, {"utf8, collation left to the server", "utf8mb4_general_ci", "left to the database"})
        self.assertNotIn("latin1_bin", str(r))


def by_parser(report: Report, res) -> dict:
    """What the scanner of survey has to find, read from the syntax tree."""
    out = {k: set() for k in ("net", "exports", "commands", "callbacks", "listens", "sends", "uses")}

    def text(n):
        return n.value if n.k == "Str" and n.value else None
    for f in report.lua(res):
        if f.escrowed:
            continue
        for n in f.walk("Call", "Method"):
            name = lp.callee(n) or ""
            used = re.match(r"exports\.([^.:]+)[.:]([^.:]+)$", name)
            if used:
                out["uses"].add(used.groups())
            elif n.args:
                first = text(n.args[0])
                if name in sv.COMMANDS:
                    out["commands"].update(filter(None, [first] if first else [text(v) for k, v in n.args[0].items if k is None] if n.args[0].k == "Table" else []))
                elif first and name in ("RegisterNetEvent", "RegisterServerEvent"):
                    out["net"].add(first)
                    if len(n.args) > 1:
                        out["listens"].add(first)
                elif first and name in sv.LISTENERS:
                    out["listens"].add(first)
                elif first and name in sv.SENDERS:
                    out["sends"].add(first)
                elif first and name == "exports":
                    out["exports"].add(first)
                elif first and name in sv.CALLBACKS:
                    out["callbacks"].add(first)
    return out


def by_scanner(report: Report, res) -> dict:
    f = sv.facts(report, res)
    return {"net": f["net"], "exports": f["exports"], "commands": f["commands"], "callbacks": {c.removeprefix("nui:") for c in f["callbacks"]},
            "listens": set(f["listens"]), "sends": set(f["sends"]), "uses": {(a, b) for a, names in f["uses"].items() for b in names}}


class Scanner(Temp):
    AWKWARD = """
        -- RegisterCommand('commented', print)
        --[[ TriggerEvent('commented:too') ]] RegisterCommand([[long]], print)
        local s = "RegisterCommand('in a string')" .. 'it\\'s' RegisterCommand("after", print)
        exports('mine', function() end)
        exports['other-script']:Do(1) exports.third:Call{ 1 } exports.third.Dot('x')
        MyTriggerEvent('no') x.TriggerEvent('no') TriggerEvent (  'spaced' )
        TriggerEvent('put' .. 'together') TriggerEvent(name) TriggerEvent 'bare'
        lib.addCommand({ 'one', "two" }, {}, print)
        MySQL.query([[ SELECT * FROM `cars` JOIN owners ON 1 ]]) local t = 'selected from the list'
    """

    def compare(self, folder) -> int:
        found = find_resources(folder)
        report = Report(found, [])
        for r in found:
            with self.subTest(r.name):
                parsed, scanned = by_parser(report, r), by_scanner(report, r)
                for kind, names in parsed.items():
                    self.assertEqual(sorted(scanned[kind]), sorted(names), kind)
        return len(found)

    def test_awkward_text(self):
        self.resource("odd", {"server.lua": self.AWKWARD})
        f = by_scanner(Report(found := find_resources(self.dir), []), found[0])
        self.assertEqual(f["commands"], {"long", "after", "one", "two"})
        self.assertEqual(f["sends"], {"spaced", "bare"})
        self.assertEqual(f["exports"], {"mine"})
        self.assertEqual(f["uses"], {("other-script", "Do"), ("third", "Call"), ("third", "Dot")})
        self.assertEqual(["cars", "owners"], run("survey", self.dir, "--resource", "odd", code=0)["tables"])

    @needs("esx", "qbcore", "qbox", "nd", "libs")
    def test_it_finds_what_the_parser_finds(self):
        self.assertGreater(sum(self.compare(FW / name) for name in ("esx", "qbcore", "qbox", "nd", "libs")), 30)


if __name__ == "__main__":
    unittest.main()
