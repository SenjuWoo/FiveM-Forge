"""No false alarms: correct code of the kinds that rules used to misread, and equal findings told once. The one-file cases are in fixtures/noise."""

import unittest

from support import Temp, needs, run

from fivemforge import lint
from fivemforge.flow import Code
from fivemforge.resources import locate
from fivemforge.stakes import at_stake

WEAPON = """<?xml version="1.0" encoding="UTF-8"?>
<CWeaponInfoBlob>
  <Infos><Item><Infos /></Item><Item><Infos>
    <Item type="CWeaponInfo"><Name>WEAPON_%s</Name><Audio /><Slot>SLOT_%s</Slot>%s</Item>
  </Infos></Item></Infos>
  <Name>%s</Name>
</CWeaponInfoBlob>
"""


def weapon(name: str, more: str = "") -> str:
    return WEAPON % (name, name, more, name)


class Noise(Temp):
    def found(self, path, rule, *more) -> list[dict]:
        out = run("check", path, *more)
        self.assertIn("findings", out, out)
        return [f for f in out["findings"] if f["rule"] == rule]


class WeaponFiles(Noise):
    FILES = {f"base/weapon_toy_{n}.meta": weapon(f"TOY{n}") for n in ("a", "b", "c")}

    def with_script(self, name, script, more=None):
        return self.found(self.resource(f"{name}/toys", {"server.lua": script, **self.FILES, **(more or {})}), "WEAPON-FILE")

    def test_a_folder_a_script_reads_is_silent(self):
        load = "local function load(id) return LoadResourceFile(GetCurrentResourceName(), %s) end\nprint(load('x'))"
        ways = {
            "by name": "for _, f in ipairs({ 'base/weapon_toy_a.meta', 'base/weapon_toy_b.meta', 'base/weapon_toy_c.meta' }) do print(LoadResourceFile(GetCurrentResourceName(), f)) end",
            "by prefix": load % "'base/' .. id .. '.meta'",
            "by pattern": load % "('base/%s.meta'):format(id)",
            "by setting": "local Config = { folder = 'base' }\n" + load % "Config.folder .. '/' .. id",
        }
        for i, (what, script) in enumerate(ways.items()):
            with self.subTest(what):
                self.assertEqual([], self.with_script(f"s{i}", script))
        index = "local RES = GetCurrentResourceName()\nfor line in LoadResourceFile(RES, 'index.txt'):gmatch('[^\\n]+') do print(LoadResourceFile(RES, line)) end"
        self.assertEqual(
            [], self.with_script("index", index, {"index.txt": "base/weapon_toy_a.meta\nbase/weapon_toy_b.meta\nbase/weapon_toy_c.meta\n"})
        )

    def test_a_forgotten_folder_is_one_finding(self):
        ways = {
            "no reader": "print(1)",
            "reads one other file": "print(LoadResourceFile(GetCurrentResourceName(), 'base/names.json'))",
            "reads other endings": "local function load(id) return LoadResourceFile(GetCurrentResourceName(), 'base/' .. id .. '.json') end\nprint(load('x'))",
        }
        for i, (what, script) in enumerate(ways.items()):
            with self.subTest(what):
                found = self.with_script(f"n{i}", script)
                self.assertEqual(1, len(found), found)
                self.assertIn("3 files in base", found[0]["message"])
                self.assertIn("data_file 'WEAPONINFO_FILE' 'base/*.meta'", found[0]["fix"])

    def test_declared_but_not_sent_is_one_finding(self):
        res = self.resource("toys", dict(self.FILES), "data_file 'WEAPONINFO_FILE' 'base/*.meta'")
        found = self.found(res, "WEAPON-FILE")
        self.assertEqual(1, len(found), found)
        self.assertIn("files { 'base/*.meta' }", found[0]["fix"])
        self.assertIn("3 files", found[0]["message"])

    def test_leftovers_of_the_game_are_no_mistake(self):
        more = (
            '<Fx><FlashFxAltFP /></Fx><RunAndGunAccuracyMaxModifier value="1.000000" /><WeaponFlags>CarriedInHand UseRevolverBehaviour</WeaponFlags>'
        )
        manifest = "files { 'toy.meta' }\ndata_file 'WEAPONINFO_FILE' 'toy.meta'"
        self.assertEqual([], self.found(self.resource("a/toys", {"toy.meta": weapon("TOY", more)}, manifest), "WEAPON-META"))
        found = self.found(
            self.resource("b/toys", {"toy.meta": weapon("TOY", more.replace("FlashFxAltFP", "FlashFxAltFQ"))}, manifest), "WEAPON-META"
        )
        self.assertEqual(1, len(found), found)
        self.assertIn("FlashFxAltFQ", found[0]["message"])


class Vehicles(Noise):
    def test_a_meta_a_script_reads_is_silent(self):
        meta = '<?xml version="1.0" encoding="UTF-8"?>\n<CHandlingDataMgr><HandlingData /></CHandlingDataMgr>\n'
        reads = "local function load(id) return LoadResourceFile(GetCurrentResourceName(), 'base/' .. id .. '.meta') end\nprint(load('x'))"
        self.assertEqual([], self.found(self.resource("a/cars", {"server.lua": reads, "base/handling.meta": meta}), "VEHICLE-NOT-LOADED"))
        self.assertEqual(1, len(self.found(self.resource("b/cars", {"server.lua": "print(1)", "base/handling.meta": meta}), "VEHICLE-NOT-LOADED")))

    def test_names_a_script_works_out_are_no_crash(self):
        meta = "<CVehicleModelInfo__InitDataList><InitDatas><Item><modelName>toycar</modelName><gameName>toycar</gameName></Item></InitDatas></CVehicleModelInfo__InitDataList>"
        script = "for key, text in pairs({ TOYCAR = 'Toy car' }) do AddTextEntry(key, text) end\nAddTextEntry('TOYBUS', ('Bus %d'):format(2))\n"
        manifest = "files { 'vehicles.meta' }\ndata_file 'VEHICLE_METADATA_FILE' 'vehicles.meta'"
        self.assertIn("findings", run("check", self.resource("cars", {"client.lua": script, "vehicles.meta": meta}, manifest)))


class Together(Noise):
    """Equal findings of a folder are one line with a count."""

    def test_a_server_gets_one_line_per_cause(self):
        for i in range(5):
            page = f'<link href="https://cdn.example.org/{i}/all.css" rel="stylesheet"><p>shop</p>'
            self.resource(
                f"many/shop{i}",
                {"client.lua": "print(1)", "web/index.html": page},
                "lua54 'yes'\nui_page 'web/index.html'\nfiles { 'web/index.html' }",
            )
        out = run("check", self.dir / "many", code=0)
        rows = {f["rule"]: f for f in out["findings"]}
        self.assertEqual(len(rows), len(out["findings"]), out["findings"])
        self.assertEqual((10, 5, 5), (out["infos"], rows["MANIFEST-STALE"]["count"], rows["NUI-REMOTE"]["resources"]))
        self.assertEqual("loads cdn.example.org", rows["NUI-REMOTE"]["message"])
        self.assertEqual(["shop1/web/index.html:1", "shop2/web/index.html:1", "shop3/web/index.html:1", "1 more"], rows["NUI-REMOTE"]["also"])
        single = run("check", self.dir / "many", "--full")["findings"]
        self.assertEqual(10, len(single))
        self.assertFalse([f for f in single if "count" in f])
        cut = run("check", self.dir / "many", "--limit", 1)
        self.assertEqual(({"MANIFEST-STALE": 5, "NUI-REMOTE": 5}), {**cut["not_shown"], cut["findings"][0]["rule"]: cut["findings"][0]["count"]})

    def test_two_of_a_kind_stay_apart(self):
        for i in range(2):
            self.resource(f"two/shop{i}", {"client.lua": "print(1)"}, "lua54 'yes'")
        self.assertEqual(2, len(run("check", self.dir / "two")["findings"]))

    def test_one_file_shows_its_own_findings(self):
        res = self.resource("one", {"client.lua": "print(('%s %s'):format(1))", "server.lua": "prnt(1)"})
        out = run("check", res / "client.lua", code=1)
        self.assertEqual(("client.lua", ["client.lua:1"]), (out["file"], [f["at"] for f in out["findings"]]))
        self.assertIn("no fxmanifest.lua above it", run("check", self.write("loose/a.lua", "print(1)"), code=2)["error"])

    def test_a_limit_is_a_number_of_lines(self):
        res = self.resource("one", {"server.lua": "prnt(1)"})
        self.assertIn("--limit -1", run("check", res, "--limit", -1, code=2)["error"])
        none = run("check", res, "--limit", 0, code=1)
        self.assertEqual((1, [], {"UNKNOWN-GLOBAL": 1}), (none["errors"], none["findings"], none["not_shown"]))


class OneCause(Noise):
    def test_a_missing_script_takes_its_names_along(self):
        res = self.resource(
            "case", {"server.lua": "print(Shop.price)\nprint(Shop.name)\nprint(Shp)\n"}, "shared_script 'config.lua'\nserver_script 'server.lua'"
        )
        found = run("check", res, "--full", code=1)["findings"]
        missing = [f for f in found if f["rule"] == "MANIFEST-FILE"]
        self.assertEqual(1, len(missing), found)
        self.assertIn("Shop", missing[0]["message"])
        self.assertEqual([], [f for f in found if f["rule"] == "UNKNOWN-GLOBAL" and "Shop" in f["message"]])

    def test_folders_that_wait_for_files_are_one_note(self):
        patterns = "files { 'web/img/*.png', 'web/img/*.webp', 'web/img/*.jpg' }"
        found = self.found(self.resource("a/case", {"client.lua": "print(1)", "web/img/put your pictures here.txt": "\n"}, patterns), "MANIFEST-GLOB")
        self.assertEqual(["info"], [f["level"] for f in found], found)
        found = self.found(self.resource("b/case", {"client.lua": "print(1)"}, patterns), "MANIFEST-GLOB")
        self.assertEqual(["file 'web/img/*.png' and 2 more match no file: there is no folder web/img"], [f["message"] for f in found])

    def test_a_dependency_of_a_dependency_counts(self):
        uses = "exports.base:Add(1)\n"
        self.resource("chain/base", {"server.lua": "exports('Add', function(n) return n end)\n"})
        self.resource("chain/middle", {"server.lua": "print(1)\n"}, "dependency 'base'")
        self.resource("chain/top", {"server.lua": uses}, "dependency 'middle'")
        self.assertEqual([], self.found(self.dir / "chain", "DEPENDENCY"))
        self.resource("chain/loose", {"server.lua": uses})
        self.assertEqual(["loose/server.lua:1"], [f["at"] for f in self.found(self.dir / "chain", "DEPENDENCY")])

    def test_a_lost_answer_is_an_error_only_when_somebody_reads_it(self):
        gives = "exports('Buy', function(id)\n    if not id then return nil, 'no item' end\n    return true\nend)\n"
        for reader, level in (
            ("local ok, why = exports.shop:Buy(1)\nprint(ok, why)\n", "error"),
            ("if exports.shop:Buy(1) then print('bought') end\n", "info"),
        ):
            with self.subTest(level):
                self.resource(f"{level}/shop", {"server.lua": gives})
                self.resource(f"{level}/bank", {"server.lua": reader}, "dependency 'shop'")
                self.assertEqual([level], [f["level"] for f in self.found(self.dir / level, "EXPORT-NIL")])

    @needs("libs")
    def test_the_exports_of_oxmysql_are_known(self):
        code = "CreateThread(function()\n    print(exports.oxmysql:single_async('SELECT 1'), exports.oxmysql:%s('SELECT 1'))\nend)\n"
        self.assertEqual([], self.found(self.resource("a/case", {"server.lua": code % "scalar_async"}, "dependency 'oxmysql'"), "FW-MISSING"))
        found = self.found(self.resource("b/case", {"server.lua": code % "scaler_async"}, "dependency 'oxmysql'"), "FW-MISSING")
        self.assertEqual(1, len(found), found)
        self.assertIn("scaler_async", found[0]["message"])


class Stakes(Temp):
    """A state the client writes: who gets something out of a lie?"""

    def stake(self, name: str, body: str, more: str = "") -> str:
        text = f"{more}\nRegisterNetEvent('case:go', function(target)\n    local src = source\n{body}\nend)\n"
        root, found = locate(str(self.resource(f"{name}/case", {"server.lua": text})))
        side = Code.of(lint.Report(found, [], "legacy", root)).side(found[0], "server")
        for s in side.scripts:
            for n in s.nodes:
                if n.k == "Index" and n.key.k == "Str" and n.key.value == "flag":
                    return at_stake(side, s, n)
        self.fail("no read of the state")

    def test_what_the_player_gains(self):
        pay = "local function pay(who)\n    exports.ox_inventory:AddItem(who, 'money', 10)\nend"
        for i, (body, want) in enumerate(
            (
                ("if Player(src).state.flag then exports.ox_inventory:AddItem(src, 'gold', 1) end", "AddItem"),
                ("if not Player(src).state.flag then return end\nexports.qbx_core:SetJob(src, 'police', 1)", "SetJob"),
                ("local state = Player(src).state\nif state.flag then pay(src) end", "AddItem"),
                ("if Player(src).state.flag then TriggerClientEvent('case:cuff', target) end", "TriggerClientEvent to target"),
                ("if Player(src).state.flag then DropPlayer(target, 'bye') end", "DropPlayer"),
            )
        ):
            with self.subTest(body):
                self.assertEqual(want, self.stake(f"gain{i}", body, pay))

    def test_what_only_costs_him_something(self):
        for i, body in enumerate(
            (
                "if Player(target).state.flag ~= true then return end\nexports.ox_inventory:RemoveItem(src, 'ziptie', 1)\nTriggerClientEvent('case:cuffed', target)",
                "for id in pairs(GetPlayers()) do if Player(id).state.flag then print(GetPedArmour(GetPlayerPed(id))) end end",
                "if Player(src).state.flag then TriggerClientEvent('case:note', src, 'you are cuffed') return end",
            )
        ):
            with self.subTest(body):
                self.assertEqual("", self.stake(f"cost{i}", body))


if __name__ == "__main__":
    unittest.main()
