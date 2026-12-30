"""Frameworks: the api answers, port, the bridge and framework templates, the rules, and what the simulator does for them."""

import json
import re
import shutil
import unittest

from support import FIXTURES, ROOT, Temp, needs, one_browser, run

from fivemforge import fwapi, fwport, luaparse
from fivemforge.resources import Resource

setUpModule = one_browser
FW = FIXTURES / "fw"
LUA = re.compile(r"\{(\w+)(?:\?[^{}]*)?\}|<<|>>")


class Api(unittest.TestCase):
    def first(self, words, *more):
        return run("api", words, *more, code=0)

    def test_a_question_names_the_call_of_that_framework(self):
        text = json.dumps(self.first("how do I remove money on qbox"))
        self.assertIn("exports.qbx_core:RemoveMoney(src", text)
        self.assertNotIn("removeAccountMoney('bank'", text)

    def test_a_name_gives_the_signature_and_its_place(self):
        hit = self.first("ox_inventory AddItem")["found"][0]
        self.assertIn("exports.ox_inventory:AddItem(inv", hit["call"])
        self.assertRegex(hit["at"], r"^ox_inventory/.+\.lua:\d+$")

    def test_what_replaces_a_call(self):
        for words, want in {
            "what replaces QBCore.Functions.GetPlayer on qbox": "exports.qbx_core:GetPlayer",
            "ESX.GetPlayerFromId on qbcore": "QBCore.Functions.GetPlayer",
            "qbox version of QBCore.Functions.CreateCallback": "lib.callback.register",
        }.items():
            with self.subTest(words):
                self.assertIn(want, json.dumps(self.first(words)))

    def test_the_loaded_event_of_every_framework(self):
        text = json.dumps(self.first("which event means the player is loaded"))
        for event in ("esx:playerLoaded", "QBCore:Server:PlayerLoaded", "ox:playerLoaded"):
            self.assertIn(event, text)

    def test_answers_stay_small_and_unknown_words_are_said_to_be_unknown(self):
        for words in ("money", "ox_lib", "event", "give item"):
            self.assertLess(len(json.dumps(self.first(words), separators=(",", ":"))), 8000, words)
        self.assertIn("next", run("api", "ox_inventory MakeCoffeeNow"))
        self.assertFalse(run("api", "qwertzuiop asdfgh")["ok"])

    def test_no_answer_about_something_else(self):
        """A script nobody here has read gets no answer that is about a different thing."""
        for words in ("qb-banktruck time", "qs-invoices AddItem", "my_core AddMoney"):
            got = run("api", words)
            self.assertFalse(got["ok"], words)
            self.assertIn(words.split()[0], json.dumps(got["missing"]))
        self.assertIn("answer", self.first("give an item on the server-side"))

    def test_events_of_fivem_itself_are_known(self):
        for name in ("weaponDamageEvent", "entityCreating"):
            self.assertEqual(name, self.first(name)["answer"][0]["name"])

    def test_the_operations_table_names_only_what_the_sources_have(self):
        """Every export and event in ops.json and port.json is a row of the generated index."""
        index = fwapi.index()
        names = {r[1].split(" ")[0] for res in index.values() for r in res["rows"]}
        short = {n.split(".")[-1].split(":")[-1] for n in names}
        texts = [(o["id"], o[f]) for o in fwapi.ops()["ops"] for f in fwapi.FW if isinstance(o.get(f), str)]
        for op in fwport.data()["ops"]:
            outs = [v for out in op["out"].values() for v in (out.values() if isinstance(out, dict) else [out])]
            texts += [
                (op["id"], LUA.sub(lambda m: m[1] or "", t))
                for t in outs + [c if isinstance(c, str) else c[0] for cell in op["in"].values() for c in cell]
            ]
        for row in fwport.data()["events"]:
            texts += [(row["id"], f"AddEventHandler('{row[f][0]}')") for f in ("esx", "qb", "qbx", "ox") if f in row]
        unknown = []
        for id_, text in texts:
            for resource, name in re.findall(r"exports(?:\.|\[')([\w-]+)(?:'\])?:(\w+)", text):
                if resource in index and not any(r[1] == name for r in index[resource]["rows"]):
                    unknown.append(f"{id_}: exports {resource}:{name}")
            for event in re.findall(r"'((?:esx|QBCore|ox|qbx_core)(?::\w+)+)'", text):
                if event not in names:
                    unknown.append(f"{id_}: event {event}")
            for name in re.findall(r"\b(?:lib|ESX|QBCore)((?:\.\w+)+)\(", text):
                if name.split(".")[-1] not in short:
                    unknown.append(f"{id_}: {name}")
        self.assertEqual(sorted(set(unknown)), [])


class PortText(Temp):
    """What port writes, without starting anything."""

    def port(self, source, target, files, manifest="shared_script 'config.lua'"):
        path = self.resource("demo", files, manifest)
        self.old = files
        return fwport.port(Resource(path), source, target)

    def lua(self, result, name="server.lua"):
        text = result.files.get(name, self.old.get(name, "").encode()).decode()
        luaparse.parse(text)
        return text

    def test_the_argument_of_the_lookup_is_used_while_it_still_holds(self):
        out = self.lua(
            self.port(
                "qb",
                "qbx",
                {
                    "server.lua": """local QBCore = exports['qb-core']:GetCoreObject()
RegisterCommand('a', function(source)
    local src = source
    local Player = QBCore.Functions.GetPlayer(src)
    Player.Functions.AddMoney('cash', 5)
    local other = QBCore.Functions.GetPlayer(src)
    for src = 1, 3 do other.Functions.AddMoney('cash', src) end
end)
"""
                },
            )
        )
        self.assertIn("exports.qbx_core:AddMoney(src, 'cash', 5)", out)
        self.assertIn("exports.qbx_core:AddMoney(other.PlayerData.source, 'cash', src)", out)  # `src` means something else there
        self.assertNotIn("QBCore", out)

    def test_accounts_and_notification_types_get_the_names_of_the_target(self):
        res = self.port(
            "qb",
            "esx",
            {
                "server.lua": """local QBCore = exports['qb-core']:GetCoreObject()
local function pay(src, account, kind)
    local Player = QBCore.Functions.GetPlayer(src)
    Player.Functions.AddMoney('cash', 5)
    Player.Functions.AddMoney(account, 5)
    Player.Functions.AddMoney('crypto', 5)
    TriggerClientEvent('QBCore:Notify', src, 'x', kind)
    TriggerClientEvent('QBCore:Notify', src, 'x', 'primary', 1000)
    TriggerClientEvent('QBCore:Notify', src, 'x', src > 1 and 'success' or 'primary')
end
"""
            },
        )
        out = self.lua(res)
        self.assertIn("Player.addMoney(5)", out)
        self.assertIn("Player.addAccountMoney((account == 'cash' and 'money' or account), 5)", out)
        self.assertIn("(kind == 'primary' and 'info' or kind)", out)
        self.assertIn("TriggerClientEvent('esx:showNotification', src, 'x', 'info', 1000)", out)
        self.assertIn("src > 1 and 'success' or 'info')", out)
        self.assertEqual([(h["at"], "crypto" in h["do"]) for h in res.by_hand], [("server.lua:6", True)])

    def test_what_cannot_be_ported_stays_and_is_listed_with_its_new_line(self):
        res = self.port(
            "qb",
            "esx",
            {
                "client.lua": """local QBCore = exports['qb-core']:GetCoreObject()
-- progress
QBCore.Functions.Progressbar('x', 'Digging', 5000, false, true, {}, {}, {}, {}, function() end)
exports['qb-menu']:openMenu({})
"""
            },
        )
        out = self.lua(res, "client.lua")
        self.assertIn("exports['qb-menu']:openMenu({})", out)
        lines = out.splitlines()
        self.assertEqual(len(res.by_hand), 2)
        for row, word in zip(res.by_hand, ("Progressbar", "openMenu")):
            self.assertIn(word, lines[int(row["at"].split(":")[1]) - 1])
            self.assertIn("lib.", row["do"])

    def test_qbox_keeps_what_its_bridge_answers(self):
        res = self.port(
            "qb",
            "qbx",
            {
                "client.lua": "local QBCore = exports['qb-core']:GetCoreObject()\nlocal n = QBCore.Functions.GetClosestObject()\n",
                "server.lua": "local QBCore = exports['qb-core']:GetCoreObject()\nprint(QBCore.Functions.GetPlayer(1).PlayerData.citizenid)\n",
            },
        )
        self.assertIn("GetCoreObject", self.lua(res, "client.lua"))
        self.assertNotIn("GetCoreObject", self.lua(res))
        self.assertEqual(dict(res.kept), {"QBCore.Functions.GetClosestObject": 1})
        self.assertEqual(res.by_hand, [])

    def test_the_old_ways_to_get_esx_are_replaced(self):
        res = self.port(
            "esx",
            "qb",
            {
                "client.lua": """ESX = nil
local ready = false

Citizen.CreateThread(function()
    while ESX == nil do
        TriggerEvent('esx:getSharedObject', function(obj) ESX = obj end)
        Citizen.Wait(0)
    end
end)

RegisterNetEvent('esx:playerLoaded')
AddEventHandler('esx:playerLoaded', function(xPlayer)
    ESX.PlayerData = xPlayer
    ready = true
end)

RegisterNetEvent('esx:setJob', function(job)
    ESX.PlayerData.job = job
end)

RegisterCommand('job', function() ESX.ShowNotification(ESX.PlayerData.job.grade_label, 'info') end)
""",
                "server.lua": """ESX = nil
TriggerEvent('esx:getSharedObject', function(obj) ESX = obj end)
ESX.RegisterServerCallback('demo:rich', function(source, cb) cb(ESX.GetPlayerFromId(source).getMoney() > 10) end)
""",
            },
        )
        client, server = self.lua(res, "client.lua"), self.lua(res)
        self.assertEqual(client.count("GetCoreObject"), 1)
        self.assertNotRegex(client + server, r"\bESX\b|getSharedObject|CreateThread")
        self.assertNotIn("OnJobUpdate", client)  # its handler only kept a copy QBCore does not need
        self.assertIn("QBCore.Functions.Notify(QBCore.Functions.GetPlayerData().job.grade.name, 'primary')", client)
        self.assertIn("ready = true", client)
        self.assertIn("QBCore.Functions.GetPlayer(source).Functions.GetMoney('cash') > 10", server)
        self.assertEqual(res.by_hand, [])

    def test_event_handlers_get_the_parameters_the_target_passes(self):
        res = self.port(
            "esx",
            "qbx",
            {
                "server.lua": """local ESX = exports.es_extended:getSharedObject()
AddEventHandler('esx:playerLoaded', function(playerId, xPlayer)
    print(playerId, xPlayer.getName())
end)
local function onJob(id, job, old) print(id, job.name, old.name) end
AddEventHandler('esx:setJob', onJob)
"""
            },
        )
        out = self.lua(res)
        self.assertIn("AddEventHandler('QBCore:Server:PlayerLoaded', function(xPlayer)\n    local playerId = xPlayer.PlayerData.source\n", out)
        self.assertIn("AddEventHandler('QBCore:Server:OnJobUpdate', function(src, job) local lastJob; onJob(src, job, lastJob) end)", out)
        self.assertEqual([h["what"] for h in res.by_hand], ["parameter lastJob of esx:setJob"])

    def test_a_server_event_of_the_framework_is_not_opened_to_clients(self):
        out = self.lua(
            self.port(
                "qb",
                "esx",
                {
                    "server.lua": """RegisterNetEvent('QBCore:Server:OnPlayerLoaded', function()
    local src = source
    print(src)
end)
"""
                },
            )
        )
        self.assertIn("AddEventHandler('esx:playerLoaded', function(source)", out)
        self.assertNotIn("RegisterNetEvent", out)

    def test_callbacks_that_answer_later_keep_doing_so(self):
        out = self.lua(
            self.port(
                "esx",
                "qbx",
                {
                    "server.lua": """local ESX = exports.es_extended:getSharedObject()
ESX.RegisterServerCallback('demo:now', function(source, cb, n)
    if n < 1 then
        cb(false)
        return
    end
    cb(true, n)
end)
ESX.RegisterServerCallback('demo:later', function(source, cb)
    MySQL.query('SELECT 1', {}, function(rows) cb(rows) end)
end)
ESX.RegisterServerCallback('demo:twice', function(source, cb)
    for i = 1, 2 do cb(i) end
end)
"""
                },
            )
        )
        self.assertIn(
            "lib.callback.register('demo:now', function(source, n)\n    if n < 1 then\n        return false\n    end\n    return true, n\nend)", out
        )
        self.assertEqual(out.count("answering(function(source, cb)"), 2)
        self.assertEqual(out.count("local function answering"), 1)

    def test_a_callback_of_another_resource_is_not_converted(self):
        res = self.port(
            "qb",
            "qbx",
            {
                "client.lua": "local QBCore = exports['qb-core']:GetCoreObject()\n"
                "local a = QBCore.Functions.TriggerCallback('qb-garages:server:GetVehicles')\n"
            },
        )
        self.assertIn("QBCore.Functions.TriggerCallback('qb-garages:server:GetVehicles')", self.lua(res, "client.lua"))

    def test_item_fields_and_lost_metadata(self):
        files = {
            "server.lua": """local QBCore = exports['qb-core']:GetCoreObject()
QBCore.Functions.CreateUseableItem('radio', function(source, item)
    local Player = QBCore.Functions.GetPlayer(source)
    Player.Functions.RemoveItem(item.name, 1, item.slot)
    Player.Functions.AddItem('radio', 1, false, { channel = item.info.channel })
end)
"""
        }
        out = self.lua(self.port("qb", "qbx", files))
        self.assertIn("exports.ox_inventory:RemoveItem(source, item.name, 1, nil, item.slot)", out)
        self.assertIn("exports.ox_inventory:AddItem(source, 'radio', 1, { channel = item.metadata.channel })", out)
        res = self.port("qb", "esx", files)
        self.assertTrue(any("CreateUseableItem" in h["what"] for h in res.by_hand))
        self.assertTrue(any(h["what"].startswith("metadata") for h in res.by_hand))

    def test_sql_is_listed_and_never_rewritten(self):
        res = self.port(
            "esx",
            "qbx",
            {
                "server.lua": "MySQL.query('SELECT plate FROM owned_vehicles WHERE owner = ?', { exports.es_extended:getSharedObject() })\n",
                "data.sql": "ALTER TABLE `users`\n  ADD COLUMN `x` INT;\n",
            },
        )
        self.assertIn("SELECT plate FROM owned_vehicles", self.lua(res))
        self.assertEqual([h["at"] for h in res.by_hand if "tables" in h["do"]], ["server.lua:1", "data.sql:1"])

    def test_the_manifest_names_what_the_new_code_needs(self):
        res = self.port(
            "esx",
            "qbx",
            {"client.lua": "ESX.TextUI('x')\n", "server.lua": "ESX.GetPlayerFromId(1).addInventoryItem('a', 1)\n"},
            "shared_scripts {\n    '@es_extended/imports.lua', -- ESX\n    '@es_extended/locale.lua'\n}\ndependency 'es_extended'\n"
            "dependency 'oxmysql'",
        )
        text = self.lua(res, "fxmanifest.lua")
        self.assertNotIn("imports.lua", text)
        self.assertLess(text.index("@ox_lib/init.lua"), text.index("client_script"))
        self.assertIn("dependencies {\n    'qbx_core',\n    'oxmysql',\n    'ox_inventory',\n    'ox_lib',\n}", text)
        self.assertNotIn("dependency 'es_extended'", text)
        self.assertTrue(any("locale.lua" in h["what"] for h in res.by_hand))

    def test_windows_line_ends_and_comments_survive(self):
        path = self.resource("demo", {"server.lua": ""})
        (path / "server.lua").write_bytes(
            "-- größe\r\nlocal QBCore = exports['qb-core']:GetCoreObject()\r\n\r\nprint(QBCore.Functions.GetPlayer(1)) -- one\r\n".encode()
        )
        out = fwport.port(Resource(path), "qb", "qbx").files["server.lua"].decode()
        self.assertEqual(out, "-- größe\r\n\r\nprint(exports.qbx_core:GetPlayer(1)) -- one\r\n")

    def test_an_encrypted_script_is_copied_and_named(self):
        path = self.resource("demo", {"server.lua": "local QBCore = exports['qb-core']:GetCoreObject()\n", "client.lua": ""})
        (path / "client.lua").write_bytes(b"FXAP\x00\x01\x02garbage\xff")
        res = fwport.port(Resource(path), "qb", "qbx")
        self.assertNotIn("client.lua", res.files)
        self.assertTrue(res.by_hand[0]["at"].startswith("client.lua"))


class PortCommand(Temp):
    def go(self, fixture, to, code=0, *more):
        return run("port", FW / fixture, "--to", to, "--out", self.dir / to, *more, code=code)

    @needs("sim", "libs", "qbcore", "qbox")
    def test_qbcore_to_qbox(self):
        self.assertEqual(run("test", FW / "qb-bakery", "--framework", "qbcore", code=0)["passed"], 6)
        out = self.go("qb-bakery", "qbox")
        self.assertEqual((out["from"], out["left"], out["check"]["ok"], out["boot"]["ok"], out["test"]["passed"]), ("qbcore", 0, True, True, 6))
        self.assertNotIn("kept", out)
        self.assertLess(len(json.dumps(out)), 8000)

    @needs("sim", "libs", "esx", "qbox")
    def test_esx_to_qbox(self):
        self.assertEqual(run("test", FW / "esx_fishing", "--framework", "esx", code=0)["passed"], 6)
        out = self.go("esx_fishing", "qbox")
        self.assertEqual((out["from"], out["left"], out["check"]["ok"], out["test"]["passed"]), ("esx", 0, True, 6))

    @needs("sim", "libs", "qbcore", "esx")
    def test_qbcore_to_esx(self):
        out = self.go("qb-bakery", "esx", 1)  # the metadata of the bread is the one thing ESX cannot keep
        self.assertEqual([h["what"].split(" ")[0] for h in out["by_hand"]], ["metadata"])
        self.assertEqual((out["check"]["ok"], out["boot"]["ok"], out["test"]["passed"]), (True, True, 6))

    @needs("sim", "libs", "qbcore", "esx")
    def test_esx_to_qbcore(self):
        out = self.go("esx_fishing", "qbcore")
        self.assertEqual((out["left"], out["check"]["ok"], out["test"]["passed"]), (0, True, 6))

    @needs("sim", "libs", "qbcore", "esx")
    def test_what_the_copy_does_wrong_is_in_the_answer(self):
        """port boots its copy itself: errors, and nothing cut or missing because of how it asks."""
        shutil.copytree(FW / "esx_fishing", self.dir / "esx_fishing")
        with open(self.dir / "esx_fishing/server/main.lua", "a", encoding="utf-8") as f:
            f.write("\nCreateThread(function() error('the copy stops here') end)\n")
        out = run("port", self.dir / "esx_fishing", "--to", "qbcore", "--out", self.dir / "qb", code=1)
        self.assertFalse(out["ok"] or out["boot"]["ok"])
        self.assertIn("the copy stops here", out["boot"]["errors"][0])
        self.assertEqual("tests/fishing_spec.lua", out["test"]["failures"][0]["at"], "an error outside a test has no line of its own")

    def test_a_core_made_with_the_forge(self):
        """The calls of its public API; ox_core's rows (ox_inventory, ox_lib) for the rest; grades keep the numbers of the script."""
        out = self.go("esx_fishing", "own", 0, "--core", "nx")
        text = (self.dir / "own/esx_fishing/server/main.lua").read_text("utf-8")
        for part in (
            "exports['nx']:addMoney(xPlayer.source, 'cash', price, 'fish')",
            "AddEventHandler('nx:characterLoaded', function(playerId)",
            "for _, xPlayer in pairs(loadedCharacters()) do",
            "_G.Player(xPlayer.source).state.job",
        ):
            self.assertIn(part, text)
        self.assertNotIn("<core>", text + json.dumps(out))
        self.assertIn("activeJob(groups)", (self.dir / "own/esx_fishing/client/main.lua").read_text("utf-8"))
        self.assertIn("'nx',", (self.dir / "own/esx_fishing/fxmanifest.lua").read_text("utf-8"))
        self.assertEqual((out["left"], out["check"]["ok"]), (0, True))
        self.assertIn("the port takes 1 off", json.dumps(out["read"]))
        left = self.go("qb-bakery", "own", 1)["by_hand"]
        self.assertIn("exports('use'", next(h["do"] for h in left if "CreateUseableItem" in h["what"]))

    def test_a_core_the_forge_does_not_know(self):
        """--map: first written with everything the script uses, then followed; what it lacks is listed with file and line."""
        path = self.dir / "calls.json"
        out = self.go("esx_fishing", "own", 0, "--map", path)
        self.assertIn("run the same command again", out["next"])
        self.assertFalse((self.dir / "own").exists(), "the first call only writes the map")
        calls = json.loads(path.read_text("utf-8"))
        self.assertLessEqual({"money.add", "player.get", "item.add", "event.loaded.server"}, set(calls))
        calls |= {"money.add": "exports.nx:Pay({src}, {n}, {account})", "player.all": None, "event.loaded.server": ["nx:ready", ["player"]]}
        path.write_text(json.dumps(calls), "utf-8")
        out = self.go("esx_fishing", "own", 1, "--core", "nx", "--map", path)
        text = (self.dir / "own/esx_fishing/server/main.lua").read_text("utf-8")
        self.assertIn("exports.nx:Pay(xPlayer.source, price, 'cash')", text)
        self.assertIn("AddEventHandler('nx:ready', function(xPlayer)", text)
        self.assertEqual([h["what"] for h in out["by_hand"]], ["ESX.GetExtendedPlayers()"])
        path.write_text('{"money.ad": "x"}', "utf-8")
        self.assertIn("money.add", self.go("esx_fishing", "own", 2, "--force", "--map", path)["fix"])
        self.assertIn("belongs to --to own", self.go("esx_fishing", "ox", 2, "--map", path)["error"])

    def test_bad_input_is_named(self):
        plain = self.resource("plain", {"server.lua": "print(1)\n"})
        self.assertIn("no call of", run("port", plain, "--to", "esx", code=2)["error"])
        self.assertIn("already written for", run("port", FW / "esx_fishing", "--to", "esx", code=2)["error"])
        both = self.resource("both", {"server.lua": "print(ESX, QBCore)\n"})
        self.assertIn("several frameworks", run("port", both, "--to", "ox", code=2)["error"])
        self.assertIn("inside the resource", run("port", both, "--to", "ox", "--from", "esx", "--out", both, code=2)["error"])
        self.write("here/both/x.lua", "")
        self.assertIn("--force", run("port", both, "--to", "ox", "--from", "esx", "--out", self.dir / "here", code=2)["fix"])
        self.assertEqual(run("port", self.dir / "nothing", "--to", "ox")["_exit"], 2)


BAD = {
    "FW-MISSING": [
        (
            "server.lua",
            "local QBCore = exports['qb-core']:GetCoreObject()\n"
            "RegisterCommand('a', function(source) QBCore.Functions.GetPlayerFromSource(source) end, true)\n",
            2,
        ),
        ("server.lua", "CreateThread(function() exports.ox_inventory:AddItems(1, 'x', 1) end)\n", 1),
        ("server.lua", "CreateThread(function() print(exports.qbx_core:GetCoreObject()) end)\n", 1),
    ],
    "FW-SIDE": [
        (
            "client.lua",
            "local QBCore = exports['qb-core']:GetCoreObject()\nRegisterCommand('a', function() print(QBCore.Functions.GetPlayer(1)) end)\n",
            2,
        ),
        ("client.lua", "RegisterCommand('a', function() exports.ox_inventory:AddItem(1, 'x', 1) end)\n", 1),
        (
            "server.lua",
            "local ESX = exports.es_extended:getSharedObject()\nRegisterCommand('a', function() ESX.ShowNotification('x') end, true)\n",
            2,
        ),
    ],
    "FW-FOREIGN": [
        (
            "server.lua",
            "local QBCore = exports['qb-core']:GetCoreObject()\nRegisterCommand('a', function(source)\n"
            "  local Player = QBCore.Functions.GetPlayer(source)\n"
            "  if Player.PlayerData.job.grade >= 2 then print('boss') end\nend, true)\n",
            4,
        ),
        (
            "server.lua",
            "local QBCore = exports['qb-core']:GetCoreObject()\nRegisterCommand('a', function(source)\n"
            "  local Player = QBCore.Functions.GetPlayer(source)\n"
            "  Player.addMoney(5)\nend, true)\n",
            4,
        ),
        (
            "server.lua",
            "local ESX = exports.es_extended:getSharedObject()\nRegisterCommand('a', function(source)\n  local p = ESX.GetPlayerFromId(source)\n"
            "  print(p.PlayerData.citizenid)\nend, true)\n",
            4,
        ),
        (
            "server.lua",
            "local ESX = exports.es_extended:getSharedObject()\nRegisterCommand('a', function(source)\n  local p = ESX.GetPlayerFromId(source)\n"
            "  print(p.job.grade.level)\nend, true)\n",
            4,
        ),
    ],
    "FW-COLON": [
        (
            "server.lua",
            "local ESX = exports.es_extended:getSharedObject()\nRegisterCommand('a', function(source)\n"
            "  local p = ESX.GetPlayerFromId(source)\n  p:addMoney(5)\nend, true)\n",
            4,
        ),
        (
            "server.lua",
            "local QBCore = exports['qb-core']:GetCoreObject()\nRegisterCommand('a', function(source)\n"
            "  local p = QBCore.Functions.GetPlayer(source)\n"
            "  p.Functions:AddMoney('cash', 5)\nend, true)\n",
            4,
        ),
    ],
    "FW-OLD": [
        ("server.lua", "local QBCore\nTriggerEvent('QBCore:GetObject', function(o) QBCore = o end)\nprint(QBCore)\n", 2),
        ("server.lua", "local ESX\nTriggerEvent('esx:getSharedObject', function(o) ESX = o end)\nprint(ESX)\n", 2),
    ],
    "FW-STALE-DATA": [
        (
            "client.lua",
            "local PlayerData = exports['qb-core']:GetCoreObject().Functions.GetPlayerData()\n"
            "RegisterNetEvent('QBCore:Player:SetPlayerData', function(data) PlayerData = data end)\nprint(PlayerData)\n",
            2,
        )
    ],
    "FW-RESTART": [("client.lua", "RegisterNetEvent('QBCore:Client:OnPlayerLoaded', function() print('start') end)\n", 1)],
    "FW-ORDER": [
        (
            "server.lua",
            "if GetResourceState('qb-core') == 'started' then print('qb') elseif GetResourceState('qbx_core') == 'started' then print('qbx') end\n",
            1,
        )
    ],
}
GOOD = {
    "qb": (
        "server.lua",
        """local QBCore = exports['qb-core']:GetCoreObject()
RegisterCommand('a', function(source)
    local Player = QBCore.Functions.GetPlayer(source)
    if not Player then return end
    local job = Player.PlayerData.job
    if job.grade.level >= 2 and job.onduty then Player.Functions.AddMoney('cash', 5, 'test') end
    if QBCore.Functions.SomethingNew then QBCore.Functions.SomethingNew() end
    exports['qb-inventory']:AddItem(source, 'water', 1)
end, true)
""",
    ),
    "esx": (
        "server.lua",
        """local ESX = exports.es_extended:getSharedObject()
RegisterCommand('a', function(source)
    local p = ESX.GetPlayerFromId(source)
    if p and p.job.grade >= 2 and p.job.grade_name == 'boss' then p.addAccountMoney('bank', 5, 'test') end
    print(ESX.Math.Round(1.234, 2), ESX.Table.SizeOf({ 1 }))
end, true)
""",
    ),
    "client": (
        "client.lua",
        """local QBCore = exports['qb-core']:GetCoreObject()
local PlayerData = QBCore.Functions.GetPlayerData()
RegisterNetEvent('QBCore:Client:OnPlayerLoaded', function() PlayerData = QBCore.Functions.GetPlayerData() end)
RegisterNetEvent('QBCore:Player:SetPlayerData', function(data) PlayerData = data end)
RegisterNetEvent('QBCore:Client:OnPlayerUpdated', function(key, value) PlayerData[key] = value end)
RegisterCommand('job', function() print(PlayerData.job.name, PlayerData.job.grade.level) end)
""",
    ),
    "probe": (
        "server.lua",
        """CreateThread(function()
    local ok = pcall(function() return exports.ox_inventory:NotThereYet(1) end)
    print(ok, GetResourceState('qbx_core') == 'started' and 'qbx' or GetResourceState('qb-core') == 'started' and 'qb')
end)
""",
    ),
}


class Lint(Temp):
    def found(self, path) -> list:
        return [f for f in run("check", path, "--full")["findings"] if f["rule"].startswith("FW-")]

    def test_each_rule_hits_its_line_and_nothing_else(self):
        n = 0
        for rule, cases in BAD.items():
            for file, text, line in cases:
                n += 1
                with self.subTest(rule, text=text):
                    got = self.found(self.resource(f"bad{n}", {file: text}))
                    self.assertEqual([(f["rule"], f["at"]) for f in got], [(rule, f"{file}:{line}")], got)
                    self.assertTrue(got[0].get("fix"))

    def test_every_rule_has_a_case(self):
        from fivemforge import lint

        lint.load()
        mine = {r for r in lint.RULES if r.startswith("FW-")}
        self.assertEqual(mine, {*BAD, "FW-IMPORT-LATE"})

    def test_correct_code_is_left_alone(self):
        for name, (file, text) in GOOD.items():
            with self.subTest(name):
                self.assertEqual(self.found(self.resource(name, {file: text})), [])

    def test_the_fix_is_the_call_to_write(self):
        cases = {
            "local ESX = exports.es_extended:getSharedObject()\n"
            "RegisterCommand('a', function(source) local p = ESX.GetPlayerFromId(source) p:addMoney(5) end, true)\n": "p.addMoney(...)",
            "local QBCore = exports['qb-core']:GetCoreObject()\n"
            "RegisterCommand('a', function(source) local P = QBCore.Functions.GetPlayer(source) "
            "print(P.PlayerData.job.grade_name) end, true)\n": "P.PlayerData.job.grade.name",
        }
        for i, (text, fix) in enumerate(cases.items()):
            self.assertEqual(self.found(self.resource(f"fix{i}", {"server.lua": text}))[0]["fix"], fix)

    def test_a_library_that_is_missing_or_listed_too_late(self):
        path = self.resource(
            "late",
            {"config.lua": "Config = { step = lib.math.round(1.2) }\nprint(Config.step)\n", "sv.lua": "print(MySQL.scalar.await('SELECT 1'))\n"},
            "dependencies { 'ox_lib', 'oxmysql' }\nshared_scripts { 'config.lua', '@ox_lib/init.lua' }\n"
            "server_scripts { 'sv.lua', '@oxmysql/lib/MySQL.lua' }",
        )
        self.assertEqual([(f["rule"], f["at"]) for f in self.found(path)], [("FW-IMPORT-LATE", "config.lua:1"), ("FW-IMPORT-LATE", "sv.lua:1")])
        path = self.resource("without", {"server.lua": "CreateThread(function() print(MySQL.scalar.await('SELECT 1'), lib.math.round(1.2)) end)\n"})
        fixes = {f["fix"].split("  --")[0] for f in run("check", path)["findings"] if f["rule"] == "UNKNOWN-GLOBAL"}
        self.assertEqual(fixes, {"server_script '@oxmysql/lib/MySQL.lua'", "shared_script '@ox_lib/init.lua'"})

    def test_the_fixtures_are_clean(self):
        for name in ("qb-bakery", "esx_fishing"):
            self.assertEqual(self.found(FW / name), [], name)

    @needs("libs", "esx", "qbcore", "qbox", "ox", "nd")
    def test_the_frameworks_and_their_own_scripts_are_clean(self):
        from fivemforge import frameworks, lint
        from fivemforge.lint import frameworks as rules
        from fivemforge.resources import find_resources

        lint.load()
        every = find_resources(frameworks.root())
        self.assertGreater(len(every), 40)
        saved, lint.CHECKERS[:] = lint.CHECKERS[:], [c for c in lint.CHECKERS if c[1].__module__ == rules.__name__]
        try:
            self.assertEqual([f for f in lint.run(every, every).findings if f["rule"].startswith("FW-")], [])
        finally:
            lint.CHECKERS[:] = saved


SHOP = """RegisterNetEvent('consumer:buy', function()
    local src = source
    if not Bridge.isLoaded(src) then return end
    if not Bridge.canCarry(src, 'bandage', 2) then return end
    if not Bridge.removeMoney(src, 'cash', 30, 'bandages') then return end
    Bridge.addItem(src, 'bandage', 2)
    Bridge.notify(src, 'Two bandages', 'success')
end)
"""
SHOP_SPEC = """describe('a script on the bridge', function()
    it('sells for cash and refuses a player without it', function()
        local sim = Sim.new{ items = { { name = 'bandage', weight = 1 } } }
        local p = sim:join('Ann'):login{ first = 'Ann', last = 'Lee' }
        sim:advance(500)
        local function call(name, ...) return sim:export('mybridge', name, ...) end
        call('removeMoney', p.id, 'cash', call('getMoney', p.id, 'cash'), 'reset')
        call('addMoney', p.id, 'cash', 50, 'test')
        p:emit('consumer:buy')
        sim:advance(200)
        expect(call('itemCount', p.id, 'bandage')):is(2)
        expect(call('getMoney', p.id, 'cash')):is(20)
        p:emit('consumer:buy')
        sim:advance(200)
        expect(call('itemCount', p.id, 'bandage')):is(2)
        expect(call('getMoney', p.id, 'cash')):is(20)
    end)
end)
"""


class Bridge(Temp):
    def new(self, *sets):
        run("new", "bridge", "mybridge", "--in", self.dir, *[x for s in sets for x in ("--set", s)], code=0)
        return self.dir / "mybridge"

    @needs("sim", "libs", "esx", "qbcore", "qbox", "ox", "nd")
    def test_everything_on_every_framework(self):
        path = self.new("licences=yes", "vehicles=yes")
        report = run("check", path, code=0)
        self.assertEqual((report["errors"], report["warnings"]), (0, 0), report["findings"])
        for fw in ("", "esx", "qbcore", "qbox", "ox", "nd"):
            with self.subTest(fw or "no framework"):
                got = run("test", path, *(["--framework", fw] if fw else []), code=0)
                self.assertGreaterEqual(got["passed"], 13)

    @needs("sim", "libs", "esx")
    def test_esx_with_ox_inventory(self):
        from fivemforge import frameworks

        self.new()
        ignore = shutil.ignore_patterns("images", "node_modules")
        shutil.copytree(frameworks.root() / "libs" / "ox_inventory", self.dir / "lib/ox_inventory", ignore=ignore)
        shutil.move(self.dir / "mybridge", self.dir / "lib/mybridge")
        spec = (FW / "esx_ox_inventory_spec.lua").read_text(encoding="utf-8")
        user = self.resource("user", {"tests/a_spec.lua": spec}, "dependencies { 'es_extended', 'ox_inventory', 'mybridge' }")
        self.assertEqual(run("test", user, "--framework", "esx", "--lib", self.dir / "lib", code=0)["passed"], 1)

    @needs("sim", "libs", "qbox")
    def test_only_what_was_asked_for_is_written(self):
        for sets, there, gone in (
            (("items=no", "job=no", "notify=no"), "removeMoney", ("addItem", "setJob", "notify")),
            (("money=no", "items=no"), "setJob", ("removeMoney", "addItem")),
        ):
            shutil.rmtree(self.dir / "mybridge", ignore_errors=True)
            path = self.new(*sets)
            text = "\n".join(p.read_text(encoding="utf-8") for p in path.rglob("*.lua"))
            self.assertIn(there, text)
            for word in gone:
                self.assertNotRegex(text, rf"\b{word}\b")
            self.assertEqual(run("check", path, code=0)["findings"], [])
            self.assertGreater(run("test", path, "--framework", "qbox", code=0)["passed"], 3)

    @needs("sim", "libs", "esx", "qbcore", "qbox", "ox", "nd")
    def test_a_script_that_uses_it(self):
        self.new()
        shop = self.resource(
            "consumer", {"server.lua": SHOP, "tests/shop_spec.lua": SHOP_SPEC}, "shared_script '@mybridge/init.lua'\ndependency 'mybridge'"
        )
        self.assertEqual([f for f in run("check", shop)["findings"] if f["level"] == "error"], [])
        for fw in ("esx", "qbcore", "qbox", "ox", "nd"):
            with self.subTest(fw):
                self.assertEqual(run("test", shop, "--framework", fw, "--lib", self.dir, code=0)["passed"], 1)


class Core(Temp):
    def setUp(self):
        super().setUp()
        self.made = run("new", "framework", "mycore", "--in", self.dir, code=0)
        self.path = self.dir / "[mycore]"

    def test_the_folder_and_its_two_resources(self):
        self.assertEqual({p.name for p in self.path.iterdir()}, {"mycore", "mycore_miner"})
        self.assertIn("[mycore]", self.made["next"][0])
        report = run("check", self.path, code=0)
        self.assertEqual((report["errors"], report["warnings"]), (0, 0), report["findings"])
        self.assertNotRegex("".join(p.read_text(encoding="utf-8") for p in self.path.rglob("*") if p.is_file() and p.suffix not in (".woff2", ".webp", ".png")), r"\{\{|TO" "DO")

    @needs("sim", "libs")
    def test_its_own_specs(self):
        self.assertGreaterEqual(run("test", self.path, code=0)["passed"], 50)

    @needs("sim", "libs", "browser")
    def test_the_character_selection_in_a_browser(self):
        got = run("ui", self.path / "mycore", "--size", "1920x1080", "--size", "1280x720", "--out", self.dir / "shots", code=0)
        self.assertEqual([f for f in got.get("findings", []) if f["level"] != "info"], [])

    @needs("sim", "libs")
    def test_the_folder_for_ox_inventory(self):
        from fivemforge import frameworks

        lib, res = self.dir / "lib", self.dir / "res"
        shutil.copytree(frameworks.root() / "libs" / "ox_inventory", lib / "ox_inventory", ignore=shutil.ignore_patterns("images", "node_modules"))
        shutil.copytree(self.path / "mycore" / "ox_inventory", lib / "ox_inventory/modules/bridge/mycore")
        spec = (FW / "ox_inventory_spec.lua").read_text(encoding="utf-8")
        self.resource("res/invcheck", {"tests/inv_spec.lua": spec}, "dependencies { 'mycore', 'ox_inventory' }")
        self.assertEqual(run("test", res / "invcheck", "--lib", lib, "--lib", self.path, code=0)["passed"], 7)


class Simulator(Temp):
    """What the frameworks needed from the engine."""

    def passed(self, name, specs, manifest="", files=None, *more):
        files = {"server.lua": "-- nothing\n", **(files or {}), **{f"tests/{k}_spec.lua": v for k, v in specs.items()}}
        return run("test", self.resource(name, files, manifest), *more, code=0)["passed"]

    def test_the_parser_knows_where_each_expression_stands(self):
        text = "local x = QBCore.Functions.GetPlayer(src).PlayerData.money['bank'] + 1\nif not (a and b) then f{ 1 } end\n"
        got = {n.k: text[n.a : n.b] for n in reversed(list(luaparse.walk(luaparse.parse(text)))) if n.k in ("Call", "Index", "Bin", "Un")}
        self.assertEqual(got["Call"], "QBCore.Functions.GetPlayer(src)")
        self.assertEqual(got["Index"], "QBCore.Functions.GetPlayer(src).PlayerData.money['bank']")
        self.assertEqual(got["Bin"], "QBCore.Functions.GetPlayer(src).PlayerData.money['bank'] + 1")
        self.assertEqual(got["Un"], "not (a and b)")

    @needs("sim", "libs")
    def test_a_database_that_is_offline_or_slow(self):
        spec = """describe('database', function()
    it('fails, comes back, and can be slow', function()
        local sim = Sim.new()
        local function ask() return sim:eval('dbres', "return (pcall(MySQL.scalar.await, 'SELECT 1'))") end
        expect(ask()):is(true)
        sim:database(false)
        expect(ask()):is(false)
        sim:database(true, 500)
        sim:eval('dbres', "Late = nil CreateThread(function() Late = MySQL.scalar.await('SELECT 7') end)")
        sim:advance(300)
        expect(sim:eval('dbres', 'return Late')):is(nil)
        sim:advance(400)
        expect(sim:eval('dbres', 'return Late')):is(7)
        sim:errors('.')
    end)
end)
"""
        self.assertEqual(self.passed("dbres", {"db": spec}, "server_script '@oxmysql/lib/MySQL.lua'\ndependency 'oxmysql'"), 1)

    @needs("sim", "libs")
    def test_a_generated_column_that_joins_text(self):
        spec = """it('CONCAT', function()
    local sim = Sim.new()
    sim:sql("CREATE TABLE people (first VARCHAR(20), last VARCHAR(20), full VARCHAR(41) GENERATED ALWAYS AS (CONCAT(first, ' ', last)) STORED)")
    sim:sql("INSERT INTO people (first, last) VALUES ('Ann', 'Lee')")
    expect(sim:sql('SELECT full FROM people')[1].full):is('Ann Lee')
end)
"""
        self.assertEqual(self.passed("gen", {"gen": spec}, "server_script '@oxmysql/lib/MySQL.lua'\ndependency 'oxmysql'"), 1)

    @needs("sim")
    def test_before_each_belongs_to_its_file(self):
        first = "local n = 0\nbefore_each(function() n = n + 1 error('only for this file', 0) end)\n"
        one = "before_each(function() Marked = true end)\nit('one', function() expect(Marked):is(true) end)\n"
        two = "it('two', function() expect(Count):is(nil) end)\n"
        self.assertEqual(self.passed("files", {"a": one, "b": two}), 2)
        got = run(
            "test",
            self.resource(
                "files2",
                {
                    "server.lua": "-- nothing\n",
                    "tests/a_spec.lua": first + "it('a', function() end)\n",
                    "tests/b_spec.lua": "it('b', function() end)\n",
                },
            ),
            code=1,
        )
        self.assertEqual((got["passed"], got["failed"]), (1, 1))

    @needs("sim", "libs")
    def test_two_worlds_in_one_test(self):
        """A callback of the first world still answers after a second one was made."""
        files = {
            "server.lua": "lib.callback.register('twice:id', function(src) return src end)\nexports('add', function(a, b) return a + b end)\n",
            "client.lua": "RegisterCommand('ask', function() Answer = lib.callback.await('twice:id', false) end)\n",
        }
        spec = """it('two worlds', function()
    local a, b = Sim.new(), Sim.new()
    local p, q = a:join('Ann'), b:join('Bob')
    expect(a:export('twice', 'add', 1, 2)):is(3)
    expect(b:export('twice', 'add', 2, 2)):is(4)
    p:command('ask')
    a:advance(500)
    expect(p:eval('twice', 'return Answer')):is(p.id)
    q:command('ask')
    b:advance(500)
    expect(q:eval('twice', 'return Answer')):is(q.id)
end)
"""
        self.assertEqual(self.passed("twice", {"two": spec}, "shared_script '@ox_lib/init.lua'\ndependency 'ox_lib'", files), 1)

    @needs("sim", "browser")
    def test_controls_behind_a_modal_dialog_are_not_reported_as_covered(self):
        page = (
            "<!doctype html><html lang='en'><head><title>t</title><style>body{margin:0;color:#fff;font:16px sans-serif}"
            "main{position:absolute;inset:200px;background:#111}"
            "button{padding:12px;background:#222;color:#fff}dialog{width:900px;height:500px;background:#111;color:#fff}</style></head>"
            "<body><main><button id='open'>Open</button></main>"
            "<dialog id='d'><button id='no'>No</button></dialog><script>document.getElementById('open').addEventListener('click', () => "
            "document.getElementById('d').showModal())</script></body></html>"
        )
        scenario = json.dumps({"steps": [{"wait": 100}, {"click": "#open"}, {"wait": 100}, {"shot": "dialog"}]})
        path = self.resource(
            "modal",
            {"client.lua": "-- nothing\n", "web/index.html": page, "tests/ui/open.json": scenario},
            "ui_page 'web/index.html'\nfiles { 'web/index.html' }",
        )
        got = run("ui", path, "--size", "1920x1080", "--out", self.dir / "shots")
        self.assertNotIn("covered", json.dumps(got.get("findings", [])))


# message as the source prints it -> words of the answer that must come first
MESSAGES = {
    "SCRIPT ERROR: @shop/server.lua:3: No such export GetCoreObject in resource qbx_core": "Qbox has no core object",
    "No such export GetCoreObject in resource qb-core": "qb-core is not started",
    "SCRIPT ERROR: @hud/client.lua:9: attempt to index a nil value (global 'QBX')": "player data",
    "@shop/server.lua:12: attempt to index a nil value (local 'xPlayer')": "no loaded character",
    "@shop/server.lua:12: attempt to compare number with table": "job.grade",
    "@shop/server.lua:5: attempt to index a number value (field 'grade')": "number on ESX",
    "@shop/server.lua:5: attempt to call a nil value (field 'AddItem')": "qb-inventory",
    "@shop/server.lua:5: attempt to call a nil value (field 'addAccountMoney')": "another framework",
    "@es_extended/server/modules/system/resource_guard.lua:55: WE STOPPED A RESOURCE THAT WILL BREAK ^1ESX^1, PLEASE REMOVE ^5qb-core^1": ""
    "second framework",
    "ESX Requires a minimum Artifact version of 10188, Please update your server.": "server build",
    "qb-inventory is not compatible with qbx_core. use ox_inventory instead": "ox_inventory only",
    "cannot set job. Job police does not have grade 9": "grades are numbers",
    "ox_lib must be started before this resource.": "not running yet",
    "Unable to load UI. Build ox_lib or download the latest release.": "checkout",
    "callback 'shop:buy' does not exist": "never registered",
    "callback event 'shop:buy:123' timed out": "five minutes",
    "shop was unable to execute a query!": "the reason is the last line",
    "Expected 1 parameters, but received 2.": "question marks",
    "Transaction has timed out after 30 seconds.": "startTransaction",
    'Can\'t create table `server`.`player_groups` (errno: 150 "Foreign key constraint is incorrectly formed")': "collation",
    "Duplicate entry 'AB12CDEF' for key 'plate'": "unique value",
    "Unknown column 'citizenid' in 'field list'": "no such column",
    "Table 'server.owned_vehicles' doesn't exist": "not imported",
    "file 'modules.bridge.qb.server' not found": "inventory:framework",
    "Failed to set OxPlayer<1> taxi:1 (invalid group)": "ox_core does not know the group",
    "@ND_Core/server/groups.lua:205: json file '_config.groups' not found": "nd_groups",
}


class Knowledge(Temp):
    def test_a_group_or_an_operation_is_an_answer(self):
        methods = run("api", "xPlayer", code=0)["xPlayer (es_extended, server)"]
        self.assertIn("addAccountMoney(accountName, money, reason)", methods)
        self.assertIn("Player.Functions (qb-core, server)", run("api", "Player.Functions", code=0))
        self.assertLess(len(json.dumps(run("api", "QBCore.Functions", code=0))), 8000)
        answer = run("api", "vehicle.give qbox", code=0)["answer"][0]
        self.assertIn("CreatePlayerVehicle", answer["qbx"])
        self.assertNotIn("esx", answer)
        nothing = run("api", "ESX.Nope", code=None)
        self.assertFalse(nothing["ok"])
        self.assertEqual(nothing["next"], 'fivemforge search "Nope"')

    def test_the_names_of_other_commands_work_for_fw(self):
        self.assertEqual(*(run("api", "remove money", "--fw", fw)["answer"] for fw in ("qbox", "qbx")))

    def test_values_after_a_console_command_reach_it(self):
        path = self.resource(
            "say",
            {
                "server.lua": "RegisterCommand('say', function(src, args) Said = src .. ':' .. table.concat(args, '+') end, false)\n",
                "tests/say_spec.lua": """it('works', function()
                local sim = Sim.new()
                sim:join('Ann'):command('say', 'a', 2)
                expect(sim:eval('say', 'Said')):is('1:a+2')
                sim:console('say', 'b', 3)
                expect(sim:eval('say', 'Said')):is('0:b+3')
            end)""",
            },
        )
        self.assertEqual(run("test", str(path), code=0)["passed"], 1)

    def test_messages_of_the_frameworks_are_explained(self):
        for text, words in MESSAGES.items():
            with self.subTest(text):
                answer = run("explain", text, code=0)
                self.assertIn(words, json.dumps(answer, ensure_ascii=False))

    def test_the_guides_print_whole_and_name_only_what_exists(self):
        index = fwapi.index()
        called = re.compile(r"exports(?:\.(\w+)|\['([\w-]+)'\]):(\w+)")
        for topic in ("frameworks", "ox", "esx", "qbcore", "qbox", "inventory", "framework-design", "database"):
            with self.subTest(topic):
                text = run("guide", topic, code=0)["text"]
                self.assertLess(len(text), 9000)
                for a, b, name in called.findall(text):
                    if (a or b) in index and f"{a or b}:{name}" not in (
                        "qbx_core:F",
                        "qbx_core:GetCoreObject",
                    ):  # F is any; the other is named as missing
                        self.assertTrue([r for r in index[a or b]["rows"] if r[0] == "export" and r[1] == name], f"{a or b}:{name}")
                for name in re.findall(r"`(?:ESX|QBCore\.\w+)\.\w+", text):
                    resource = "es_extended" if name.startswith("`ESX") else "qb-core"
                    self.assertTrue([r for r in index[resource]["rows"] if r[1] == name[1:]] or name in ("`ESX.Jobs", "`QBCore.Shared.Jobs"), name)
                events = re.findall(r"`((?:esx|QBCore|qbx_core|ox|ND):[\w:]+)", text)
                known = {r[1] for res in index.values() for r in res["rows"] if r[0] == "event"}
                self.assertEqual([e for e in events if e not in known], [])


class Missing(Temp):
    @needs("sim")
    def test_without_a_framework_every_call_says_what_is_missing(self):
        """A resource cannot stop itself (StopResource gives false), so the part of the templates may not count on it."""
        part = ROOT / "src/fivemforge/templates/_parts/framework/files/shared/framework.lua"
        res = self.resource(
            "lonely",
            {
                "shared.lua": re.sub(r"--@if fallback=yes\n.*?--@end\n", "", part.read_text(encoding="utf-8"), flags=re.S),
                "server.lua": "print('name', Framework.name, StopResource(GetCurrentResourceName()))\nprint(pcall(function() return Framework.getPlayer(1) end))\n",
            },
        )
        log = json.dumps(run("boot", res, "--full"))
        self.assertIn("name\\tnil\\tfalse", log)
        self.assertIn("server.lua:2: lonely needs qbx_core, ox_core, es_extended or qb-core", log)


if __name__ == "__main__":
    unittest.main()
