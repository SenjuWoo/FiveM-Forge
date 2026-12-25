"""Protection against cheaters: settings that survey proposes, events that audit finds open, recipes that work together."""
import re
import unittest

from support import FIXTURES, ROOT, Temp, needs, run

from fivemforge import guides
from fivemforge.server import cfg

NOW = {"set sv_filterRequestControl 2", "setr sv_protectServerEntities true"}
LOCK, STRICT = "set sv_entityLockdown relaxed", "setr sv_stateBagStrictMode true"


class Settings(Temp):
    def survey(self, config: str, scripts: dict[str, str], *more) -> dict:
        self.write("server.cfg", config + "".join(f"\nensure {name}" for name in scripts) + "\n")
        for name, client in scripts.items():
            self.resource(f"resources/{name}", {"client.lua": client})
        return run("survey", self.dir, *more, code=0).get("protection", {})

    def test_everything_is_missing_and_nothing_in_the_way(self):
        r = self.survey("", {"quiet": "print(1)\n"})
        self.assertEqual({*NOW, LOCK, STRICT}, set(r["add"]))
        self.assertNotIn("later", r)
        self.assertEqual("fivemforge guide protection", r["guide"])

    def test_nothing_is_said_when_all_is_set(self):
        lines = "set sv_filterRequestControl 4\nsetr sv_protectServerEntities true\nset sv_entityLockdown strict\nsetr sv_stateBagStrictMode true"
        self.assertEqual({}, self.survey(lines, {"cars": "CreateVehicle(1, 0.0, 0.0, 0.0, 0.0, true, false)\n"}))

    def test_a_value_that_switches_off_counts_as_missing(self):
        r = self.survey("set sv_entityLockdown inactive\nset sv_filterRequestControl 0\nsetr sv_stateBagStrictMode false", {"quiet": "print(1)\n"})
        self.assertEqual({*NOW, LOCK, STRICT}, set(r["add"]))

    def test_scripts_in_the_way_are_named(self):
        r = self.survey("", {
            "written": "CreateVehicle(1, 0.0, 0.0, 0.0, 0.0, true, false)\n",
            "vector": "local c = GetEntityCoords(1)\nCreateObject(1, c, true, false, false)\n",
            "setting": "CreatePed(4, 1, 0.0, 0.0, 0.0, 0.0, Config.Shared, true)\n",
            "esx": "ESX.Game.SpawnVehicle('adder', c, 0.0, print)\n",
            "qb": "QBCore.Functions.SpawnVehicle('adder', print, c, true)\n",
            "alone": "CreateVehicle(1, 0.0, 0.0, 0.0, 0.0, false, false)\nCreateObject(1, c, false, true, false)\nESX.Game.SpawnObject('a', c, print, false)\n",
            "state": "LocalPlayer.state:set('busy', true, true)\n", "own_state": "LocalPlayer.state:set('busy', true, false)\n",
            "text": "print('CreateVehicle(1, 0.0, 0.0, 0.0, 0.0, true, false)')\n",
        }, "--full")
        self.assertEqual(NOW, set(r["add"]))
        self.assertEqual({"written (client.lua:1)", "vector (client.lua:2)", "setting (client.lua:1)", "esx (client.lua:1)", "qb (client.lua:1)"}, set(r["later"][LOCK]["items"]))
        self.assertEqual(["state (client.lua:1)"], r["later"][STRICT]["items"])

    def test_a_library_leaves_the_choice_to_its_callers(self):
        code = "function Spawn(net) CreateVehicle(1, 0.0, 0.0, 0.0, 0.0, net, false) end\n"
        self.assertIn(LOCK, self.survey("", {"ox_lib": code})["add"])
        self.assertIn(LOCK, self.survey("", {"garage": code})["later"])

    def test_only_started_resources_count(self):
        self.resource("resources/old", {"client.lua": "CreateVehicle(1, 0.0, 0.0, 0.0, 0.0, true, false)\n"})
        self.assertIn(LOCK, self.survey("", {"quiet": "print(1)\n"})["add"])

    def test_qbox_has_a_convar_of_its_own(self):
        r = self.survey("set sv_entityLockdown strict", {"qbx_core": "print(1)\n"})
        self.assertIn("set qbx:bucketlockdownmode relaxed", r["add"])
        self.assertNotIn(LOCK, r["add"])

    def test_encrypted_scripts_are_unknown_not_fine(self):
        r = self.survey("", {"bought": "FXAP\x01"})
        self.assertEqual(["bought"], r["unknown"]["items"])

    def test_many_resources_stay_short(self):
        r = self.survey("", {f"cars{i:02}": "CreateVehicle(1, 0.0, 0.0, 0.0, 0.0, true, false)\n" for i in range(30)})
        self.assertEqual((8, 30), (len(r["later"][LOCK]["items"]), r["later"][LOCK]["total"]))

    @needs("qbcore")
    def test_real_sources(self):
        self.write("server.cfg", "ensure qb-core\nensure qb-inventory\n")
        r = run("survey", ROOT / ".forge/frameworks/qbcore", "--cfg", self.dir / "server.cfg", code=0)["protection"]
        self.assertEqual(["qb-core (client/events.lua:134)"], r["later"][LOCK]["items"])
        self.assertEqual(["qb-inventory (client/main.lua:8)"], r["later"][STRICT]["items"])


class OpenEvents(Temp):
    """Shapes found in official repositories (research/v4-followup.md 2.3), written anew."""
    WANT = {"bench": {"CLIENT-ITEM", "REWARD-OPEN"}, "payslip": {"CLIENT-AMOUNT", "REWARD-UNLIMITED"}, "restock": {"REWARD-UNLIMITED"},
            "craft": {"TAKE-HALF"}, "vending": {"CLIENT-PLACE"}}

    def test_check_and_audit_find_each(self):
        for name, want in self.WANT.items():
            with self.subTest(name):
                folder = FIXTURES / "open_events" / name
                self.assertEqual(want, {f["rule"] for f in run("check", folder)["findings"]})
                r = run("audit", folder, code=0)
                self.assertEqual(([], want), (r["findings"], {f["rule"] for f in r["open_events"]["worst"]}))

    def test_audit_is_silent_about_a_closed_event(self):
        folder = self.resource("fine", {"server.lua": "RegisterNetEvent('fine:hello', function() print(GetPlayerName(source)) end)\n"})
        self.assertNotIn("open_events", run("audit", folder, code=0))

    def test_many_stay_short(self):
        pay = "RegisterNetEvent('a:{0}', function(n) exports['qb-core']:AddMoney(source, 'cash', n) end)\n"
        folder = self.resource("open", {"server.lua": "".join(pay.format(i) for i in range(80))})
        r = run("audit", folder, code=0)["open_events"]
        self.assertGreater(r["count"], 80)
        self.assertLessEqual(len(r["worst"]), 12)


@needs("sim")
class Together(Temp):
    def test_an_announced_teleport_is_no_suspect(self):
        folder = self.resource("town", {})
        for name in ("exempt", "sanity-checks", "entity-watch", "spawner"):
            run("recipe", name, "--into", folder, code=0)
        self.write("town/tests/both_spec.lua", """
it('hears of the exemption', function()
    local sim = Sim.new()
    local p = sim:join({ name = 'Ann', coords = vector3(0.0, 0.0, 70.0) })
    sim:advance(124000) -- the time after joining, in which a player may be moved, is over
    sim:eval('town', "Exempt(..., 'teleport', 3000)", p.id)
    p:setCoords(3000.0, 0.0, 70.0)
    sim:advance(4000)
    expect(sim:log('suspect')):count(0)
    sim:advance(4000)
    p:setCoords(0.0, 0.0, 70.0)
    sim:advance(2100)
    expect(sim:log('teleport')):count(1)
end)
""")
        self.assertEqual([], run("check", folder)["findings"])
        self.assertGreater(run("test", folder, code=0)["passed"], 20)


class Texts(unittest.TestCase):
    def test_the_guide_names_real_settings_and_events(self):
        text = guides.guides()["protection"]["body"]
        known = cfg.facts()
        names = {x.lower() for x in (*known["convars"], *known["commands"], "qbx:bucketlockdownmode")}
        for name in re.findall(r"`(?:set|setr) ([\w:]+)", text) + re.findall(r"`(sv_\w+)", text):
            self.assertIn(name.lower(), names)
        self.assertLess(len(text.encode()), 9000)

    def test_messages_are_explained(self):
        for text, word in (
            ("A client (slotID 3) tried to use NetworkRequestControlOfEntity (entity network ID 41), but it was rejected (x).", "keep the filter on"),
            ("client1: the server deleted the vehicle this client created: entity lockdown is relaxed", "spawner"),
            ("SetPedArmour got 4711, which is no entity; the server drops the call without a message", "DoesEntityExist"),
        ):
            self.assertIn(word, str(run("explain", text, code=0)))


if __name__ == "__main__":
    unittest.main()
