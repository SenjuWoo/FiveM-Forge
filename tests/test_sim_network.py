"""Entities in the simulator behave as on a server: who creates, who owns, what lockdown and the control filter refuse.
fixtures/network proves each rule in Lua; here is the list of rules that have to be there, and the table behind them."""
import json
import unittest

from support import FIXTURES, ROOT, Temp, needs, run

from fivemforge import natives, simnatives

RPC = ROOT / ".forge/tools/fxserver/38435/citizen/scripting/rpc_natives.json"


@needs("sim")
class Network(Temp):
    def test_every_rule(self):
        folder = FIXTURES / "network"
        text = (folder / "tests/network_spec.lua").read_text(encoding="utf-8")
        for area in ("creating on the server", "population type", "entity lockdown", "a native the server sends to the owner", "ownership",
                     "sv_protectServerEntities", "sv_filterRequestControl"):
            self.assertIn(f"describe('{area}'", text)
        r = run("test", folder, code=0)
        self.assertGreaterEqual(r["passed"], 31)
        self.assertFalse(r.get("defaulted"))

    def test_boot_names_what_lockdown_deleted(self):
        client = """CreateThread(function()
    RequestModel(`sultan`)
    while not HasModelLoaded(`sultan`) do Wait(0) end
    CreateVehicle(`sultan`, 0.0, 0.0, 70.0, 0.0, true, false)
end)
"""
        for server, told in (("", False), ("SetRoutingBucketEntityLockdownMode(0, 'relaxed')\n", True)):
            folder = self.resource(f"cars{int(told)}", {"client.lua": client, "server.lua": server})
            r = run("boot", folder, "--seconds", 2)
            self.assertEqual(told, "the server deleted the vehicle this client created: entity lockdown is relaxed" in str(r.get("warnings")), r)


class Table(unittest.TestCase):
    def test_natives_that_run_on_the_owner(self):
        table = simnatives.sim_table()["natives"]
        self.assertEqual(("E", "EE-", "P-"), (table["ClearPedTasks"]["q"], table["SetPedIntoVehicle"]["q"], table["SetPlayerModel"]["q"]))
        for own in ("CreatePed", "CreateObjectNoOffset", "CreateVehicleServerSetter", "DeleteEntity", "SetEntityRoutingBucket", "GetEntityCoords", "SetBlipSprite"):
            self.assertNotIn("q", table[own], own)

    @unittest.skipUnless(RPC.is_file(), "fivemforge setup fxserver")
    def test_the_list_is_the_one_of_the_server(self):
        server = {natives.lua_name(x["name"]) for x in json.loads(RPC.read_text(encoding="utf-8")) if (x.get("ctx") or {}).get("type") in ("Entity", "Player")}
        ours = {name for name, n in simnatives.sim_table()["natives"].items() if "q" in n}
        self.assertEqual(set(), server - ours)
        self.assertLessEqual(ours - server, {"SetVehicleFixed", "SetVehicleDeformationFixed"})  # newer than build 38435


if __name__ == "__main__":
    unittest.main()
