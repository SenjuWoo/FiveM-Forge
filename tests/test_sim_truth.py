"""Where the real server says no, the simulator says no: what passed here and failed in the city."""
import unittest

from support import Temp, needs, run


@needs("sim")
class ServerNatives(Temp):
    def spec(self, body: str, server: str = "", client: str = "", manifest: str = "", **more) -> dict:
        res = self.resource("case", {"server.lua": server, "client.lua": client}, manifest)
        self.write("case/tests/case_spec.lua", body)
        return run("test", res, "--full", **more)

    def test_an_entity_that_is_gone_raises(self):
        self.spec("""
it('the script stops where the entity is asked', function()
  local sim = Sim.new{ players = 1 }
  sim:console('late')
  sim:advance(500)
  expect(sim:errors('Tried to access invalid entity: ')):count(1)
  expect(sim:log('after the error')):count(0)
end)
it('0 is nobody, and to ask whether it is there is allowed', function()
  local sim = Sim.new{}
  expect(sim:eval('case', 'return GetEntityHealth(0)')):is(0)
  expect(sim:eval('case', 'return DoesEntityExist(4711)')):is(false)
end)
""", """
RegisterCommand('late', function()
  local car = CreateVehicleServerSetter(`sultan`, 'automobile', 1.0, 2.0, 3.0, 0.0)
  Wait(100)
  DeleteEntity(car)
  Wait(0)
  print(GetEntityCoords(car))
  print('after the error')
end, true)
""", code=0)

    def test_a_forgotten_player_is_nobody(self):
        out = run("boot", self.resource("case", {
            "server.lua": "RegisterCommand('a', function() TriggerClientEvent('case:note', 'Saved') end, true)\n"
                          "RegisterCommand('b', function() TriggerClientEvent('case:note', nil, 'Saved') end, true)",
            "client.lua": "RegisterNetEvent('case:note', function() print('got it') end)"}), "--run", "a", "--run", "b", code=1)
        self.assertNotIn("got it", str(out.get("log")))
        self.assertEqual(1, len(out["errors"]), out["errors"])
        self.assertIn("Argument at index 1 was null", out["errors"][0]["message"])
        self.assertIn("Saved", str(out["warnings"]))

    def test_a_filter_for_state_bags_is_exact(self):
        self.spec("""
it('entity:* is the name of a bag that nobody has', function()
  local sim = Sim.new{}
  sim:console('fuel')
  sim:advance(500)
  expect(sim:log('star')):count(0)
  expect(sim:log('all')):count(1)
end)
""", """
AddStateBagChangeHandler('fuel', 'entity:*', function() print('star') end)
AddStateBagChangeHandler('fuel', '', function() print('all') end)
RegisterCommand('fuel', function()
  Entity(CreateVehicleServerSetter(`sultan`, 'automobile', 1.0, 2.0, 3.0, 0.0)).state.fuel = 5
end, true)
""", code=0)


@needs("sim", "libs", "qbox", "esx", "qbcore")
class Frameworks(Temp):
    def test_qbox_starts_with_its_inventory_without_a_dependency_line(self):
        for i, (what, manifest, code) in enumerate((
                ("an import", "shared_scripts { '@ox_lib/init.lua', '@qbx_core/modules/lib.lua' }", "print('up')"),
                ("a call", "", "CreateThread(function() print(exports.qbx_core:GetQBPlayers() ~= nil) end)"),
                ("a call of a bridge", "", "CreateThread(function() print(exports['qbx_vehicles']:DoesPlayerVehiclePlateExist('A1')) end)"))):
            with self.subTest(what):
                out = run("boot", self.resource(f"{i}/garden", {"server.lua": code}, manifest), "--login")
                self.assertEqual([], out.get("errors", []))
                self.assertEqual(("qbox", 1), (out["framework"], out["players"]["with_a_character"]))
                self.assertIn("ox_inventory", {r["resource"] for r in out["resources"]})

    def test_login_without_a_framework_keeps_the_result(self):
        out = run("boot", self.resource("plain", {"server.lua": "print('up')"}), "--login", code=0)
        self.assertIn("nobody got a character", out["note"])
        self.assertIn("plain@server: up", out["log"])

    def test_login_names_every_framework_the_code_works_with(self):
        code = ("if GetResourceState('es_extended') == 'started' then ESX = exports.es_extended:getSharedObject() "
                "elseif GetResourceState('qb-core') == 'started' then QBCore = exports['qb-core']:GetCoreObject() end")
        res = self.resource("both", {"server.lua": code})
        out = run("boot", res, "--login", code=0)
        self.assertEqual(2, len(out["with_a_framework"]))
        self.assertIn("--framework esx --login", out["next"])
        again = run("boot", res, "--framework", "qbcore", "--login", code=0)
        self.assertEqual(1, again["players"]["with_a_character"])


if __name__ == "__main__":
    unittest.main()
