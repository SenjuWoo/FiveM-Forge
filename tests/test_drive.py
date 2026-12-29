"""boot --drive and check --run: everything a resource offers is used once by a player and once by a cheater, and what goes wrong is told with its call."""
import unittest

from support import FIXTURES, Temp, needs, run

from fivemforge import drive, lint, observed
from fivemforge.flow import Code
from fivemforge.resources import locate

CROOK, HONEST = FIXTURES / "drive/crook", FIXTURES / "drive/honest"


class Words(Temp):
    """What is sent: read from the resource, or guessed and said so."""

    def ways(self, files: dict, manifest: str = "") -> dict:
        self.resource("some", files, manifest)
        _, found = locate(str(self.dir / "some"))
        return {f"{w['kind']} {w['name']}": w for w in drive.ways(Code(found, found), found)}

    def test_arguments(self):
        rows = self.ways({
            "client.lua": "TriggerServerEvent('some:buy', 'bread', 3)\nRegisterNUICallback('order', function(data, cb) print(data.plate, data.count) cb({}) end)\n"
                          "RegisterNetEvent('some:show', function(title) print(title) end)\n",
            "server.lua": "RegisterNetEvent('some:buy', function(item, count) print(item, count) end)\n"
                          "RegisterNetEvent('some:give', function(target, amount) print(target, amount) end)\n"
                          "RegisterCommand('pay', function(source, args) local target, amount = tonumber(args[1]), tonumber(args[2]) print(target, amount, args[3]) end, true)\n"
                          "TriggerClientEvent('some:show', -1, 'Hello')\n"})
        self.assertEqual((rows["event some:buy"]["good"], rows["event some:buy"]["guessed"]), ("'bread', 3", []))
        self.assertEqual((rows["event some:give"]["good"], rows["event some:give"]["guessed"]), ("other.id, 1", ["target", "amount"]))
        self.assertEqual((rows["received some:show"]["good"], rows["received some:show"]["guessed"]), ("'Hello'", []))
        self.assertIn("plate = 'FORGE 01'", rows["nui order"]["good"])
        self.assertIn("count = 1", rows["nui order"]["good"])
        self.assertTrue(rows["command pay"]["closed"])
        self.assertEqual(rows["command pay"]["good"], "other.id, 1, 'test'")

    def test_a_guess_has_the_form_the_script_reads(self):
        rows = self.ways({
            "client.lua": "local function each(list) for k in pairs(list) do print(k) end end\nRegisterNetEvent('some:cast', function(cast, title) each(cast) print(title) end)\n"
                          "AddStateBagChangeHandler('open', 'global', function(_, _, doors) print(doors[1]) end)\n"
                          "RegisterNetEvent('QBCore:Client:OnPlayerLoaded', function() print('in') end)\n",
            "server.lua": "RegisterNetEvent('some:span', function(data) SetResourceKvpInt('a', data['end']) print(data['to-day']) end)\n"
                          "RegisterNetEvent('some:spot', function(at) print(at.x + at.y + at.z) end)\n"
                          "TriggerClientEvent('QBCore:Client:OnPlayerLoaded', -1)\n"})
        self.assertEqual("{}, 'test'", rows["received some:cast"]["good"])
        self.assertEqual("{}", rows["statebag open"]["good"])
        self.assertIn("['end'] = ", rows["event some:span"]["good"])
        self.assertEqual("HERE", rows["event some:spot"]["good"])
        self.assertNotIn("received QBCore:Client:OnPlayerLoaded", rows)

    def test_every_observation_has_a_rule(self):
        lint.load()
        for rule in {*observed.RULE.values(), *observed.PROVES, *observed.FIX, *(x for names in observed.PROVES.values() for x in names.split())}:
            self.assertIn(rule, lint.RULES)


@needs("sim", "qbcore", "libs")
class Driven(unittest.TestCase):
    def test_everything_that_is_wrong_is_seen(self):
        out = run("boot", CROOK, "--drive", "--full", code=1)
        rows = {(f["rule"], f["at"]) for f in out["findings"]}
        for wanted in (("RUN-ERROR", "client.lua:25"), ("RUN-MONEY", "server.lua:3"), ("RUN-FREE", "server.lua:3"), ("RUN-FREE", "server.lua:7"), ("RUN-THEIRS", "server.lua:7"),
                       ("RUN-ENDLESS", "server.lua:13"), ("RUN-BROKE", "server.lua:3"), ("RUN-FOCUS", "client.lua:3"), ("RUN-STUCK", "crook"), ("RUN-SILENT", "client.lua:7"),
                       ("RUN-ERROR", "server.lua:20"), ("RUN-LOOPS", "client.lua:11")):
            self.assertIn(wanted, rows)
        called = out["called"]
        self.assertEqual([called[k] for k in ("server events", "server callbacks", "commands", "page callbacks", "places")], ["3 of 3", "1 of 1", "3 of 3", "1 of 1", "1 of 1"])
        self.assertNotIn("not_called", called)
        self.assertIn("--run", out["next"])

    def test_the_honest_twin_has_nothing(self):
        out = run("check", HONEST, "--run", "--level", "info")
        self.assertEqual([(f["rule"], f["at"], f["message"]) for f in out["findings"]], [])
        self.assertEqual(out["ran"]["server events"], "1 of 1")

    def test_check_says_a_thing_once_and_that_it_happened(self):
        out = run("check", CROOK, "--run", "--full", code=1)
        rows = {f["rule"]: f for f in out["findings"]}
        self.assertNotIn("RUN-THEIRS", rows)
        self.assertEqual(rows["CLIENT-TARGET"]["sure"], "seen")
        self.assertIn("crook:rob", rows["CLIENT-TARGET"]["ran"])
        self.assertEqual(out["findings"][0]["why"], "stops")


@needs("sim", "libs")
class Alone(Temp):
    def test_menus_and_dialogs_are_answered(self):
        res = self.resource("menus", {"client.lua": """
RegisterCommand('open', function()
    lib.registerContext({ id = 'm', title = 'M', options = {
        { title = 'First', onSelect = function() print('one') end },
        { title = 'Second', onSelect = function()
            local answer = lib.inputDialog('How many', { { type = 'number', label = 'n' } })
            print(answer[1])
        end },
    } })
    lib.showContext('m')
end, false)
"""}, "shared_script '@ox_lib/init.lua'\ndependency 'ox_lib'\n")
        out = run("boot", res, "--drive", "--full", code=0)
        # who cancels the form gets nil: print(answer[1]) needs a check first
        self.assertEqual([(f["rule"], f["at"], f["why"]) for f in out["findings"]], [])

    def test_list_menus_and_states(self):
        res = self.resource("lists", {"client.lua": """
RegisterCommand('cars', function()
    FreezeEntityPosition(PlayerPedId(), true)
    lib.registerMenu({ id = 'cars', title = 'Cars', options = { { label = 'Sultan' }, { label = 'Adder' } }, onClose = function() FreezeEntityPosition(PlayerPedId(), false) end },
        function(choice) print('took ' .. choice) end)
    lib.showMenu('cars')
end, false)
AddStateBagChangeHandler('hidden', 'global', function(_, _, value) print(value.x) end)
""", "server.lua": "GlobalState:set('hidden', 5, true)"}, "shared_script '@ox_lib/init.lua'\ndependency 'ox_lib'\n")
        out = run("boot", res, "--drive", "--full", code=1)
        rows = {f["rule"]: f for f in out["findings"]}
        self.assertEqual(set(rows), {"RUN-STUCK", "RUN-ERROR"}, "who chose a car stays frozen, and the state is no table")
        self.assertIn("command cars", rows["RUN-STUCK"]["message"])
        self.assertIn("state hidden", rows["RUN-ERROR"]["message"])

    def test_what_is_not_on_this_pc_is_no_mistake(self):
        res = self.resource("radio", {"client.lua": "RegisterCommand('radio', function() exports['some-voice']:setChannel(5) end, false)"})
        out = run("boot", res, "--drive", code=0)
        self.assertEqual(out["findings"], [])
        self.assertIn("some-voice is not on this PC", out["not_checked"][0])

    def test_the_second_start_with_players_in_the_game(self):
        res = self.resource("again", {"server.lua": "local seen = {}\nAddEventHandler('playerJoining', function() seen[source] = { n = 1 } end)\n"
                                                    "AddEventHandler('onResourceStart', function(name)\n    if name ~= GetCurrentResourceName() then return end\n"
                                                    "    for _, id in ipairs(GetPlayers()) do print(seen[tonumber(id)].n) end\nend)\n"})
        out = run("boot", res, "--drive", "--full", code=1)
        self.assertTrue([f for f in out["findings"] if f["rule"] == "RUN-ERROR" and "start again" in f["message"] and f["at"] == "server.lua:5"], out["findings"])


NEUTRAL = {"server.lua": """local core = GetResourceState('qb-core') == 'started' and exports['qb-core']:GetCoreObject() or nil
RegisterNetEvent('till:open', function()
    local player = core and core.Functions.GetPlayer(source)
    if player then print(player.PlayerData.citizenid) end
end)
"""}


class Choices(Temp):
    """With which framework, through which door, and what a wrong call answers."""

    @needs("sim")
    def test_without_a_framework_nothing_else_is_started(self):
        out = run("boot", self.resource("till", NEUTRAL), "--drive", code=0)
        self.assertEqual(out["called"]["server events"], "1 of 1")

    @needs("sim", "qbcore")
    def test_the_framework_that_is_asked_for(self):
        out = run("boot", self.resource("till", NEUTRAL), "--drive", "--framework", "qbcore", code=0)
        self.assertEqual((out["framework"], out["called"]["server events"]), ("qbcore", "1 of 1"))

    @needs("sim", "libs")
    def test_a_target_option_is_clicked(self):
        res = self.resource("stall", {
            "client.lua": """exports.ox_target:addBoxZone({ coords = vec3(100.0, 200.0, 30.0), size = vec3(1, 1, 1), options = {
    { name = 'stall:buy', label = 'Buy an apple', onSelect = function() local apple TriggerServerEvent('stall:buy', apple.id) end } } })
""", "server.lua": "RegisterNetEvent('stall:buy', function(id) if id ~= 1 then return end end)\n"}, "dependency 'ox_target'")
        out = run("boot", res, "--drive", code=1)
        self.assertIn(("RUN-ERROR", "client.lua:2"), {(f["rule"], f["at"]) for f in out["findings"]})

    def test_wrong_calls_say_what_to_do(self):
        self.assertIn("no such folder", run("boot", self.dir / "nowhere", "--drive", code=2)["error"])
        self.assertIn("--framework", str(run("boot", self.resource("till", NEUTRAL), "--drive", "--framework", "nonsense", code=2)))

    @needs("sim")
    def test_nothing_to_use_is_said(self):
        out = run("boot", self.resource("quiet", {"server.lua": "print('ready')\n"}), "--drive", code=0)
        self.assertIn("nothing", out["says"] + str(out["called"]))


if __name__ == "__main__":
    unittest.main()
