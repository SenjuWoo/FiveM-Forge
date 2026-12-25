"""Keys that reach the players: in files they download, and in values the server sends. Every key here is made at run time."""

import json
import random
import string
import unittest
import uuid

from fivemforge import leaks
from support import Temp, run

RULES = ("SECRET", "SECRET-SENT", "SECRET-IN-SOURCE")


def made(seed: int, n: int = 32) -> str:
    r = random.Random(seed)
    while True:
        value = "".join(r.choice(string.ascii_letters + string.digits) for _ in range(n))
        if leaks.looks_random(value):
            return value


class Exposed(Temp):
    def found(self, name: str, files: dict[str, str], manifest: str = "") -> list[tuple[str, str, str]]:
        """[(rule, level, file:line)] of the three rules; the key itself must not be in the answer."""
        out = run("check", self.resource(name, files, manifest), "--limit", "200")
        self.assertIn("findings", out, out)
        self.assertNotIn(KEY, json.dumps(out), "a finding must not repeat the key")
        return [(f["rule"], f["level"], f["at"].split(f"{name}/")[-1]) for f in out["findings"] if f["rule"] in RULES]

    def test_what_looks_like_a_key(self):
        r = random.Random(5)
        for value in (made(1), made(2, 20), made(3, 64), f"{r.getrandbits(128):032x}", "Bearer " + made(4), str(uuid.UUID(int=r.getrandbits(128)))):
            with self.subTest(len(value)):
                self.assertTrue(leaks.is_key("Authorization", value))
                self.assertTrue(leaks.is_key("mapKey", value))
                self.assertFalse(leaks.is_key("model", value), "the name has to say it")
                self.assertFalse(leaks.is_key("publicKey", value))
        for value in (
            "weapon_pistol_mk2_2024_variant",
            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/",
            "your_api_key_1234567890",
            "hunter2",
            "xxxxxxxxxxxxxxxxxxxxxxxx",
            "https://example.org/a1b2c3d4e5f6g7h8",
            "mp_f_freemode_01_mp_f_beach_01",
            "123456789012345678",
            "INPUT_FRONTEND_ACCEPT_2_3_4",
            "GetPlayerByCitizenIdOnDuty",
            "updateNameOfTheJobAndGrade12",
            "ambientOcclusionTexture2048",
            "anim@heists@ornate_bank@hack",
        ):
            with self.subTest(value):
                self.assertFalse(leaks.is_key("key", value))

    def test_hardly_a_generated_key_is_missed(self):
        r = random.Random(11)
        for what, letters, n in (
            ("letters and digits", string.ascii_letters + string.digits, 32),
            ("hexadecimal", "0123456789abcdef", 32),
            ("small letters and digits", string.ascii_lowercase + string.digits, 40),
        ):
            with self.subTest(what):
                seen = sum(leaks.looks_random("".join(r.choice(letters) for _ in range(n))) for _ in range(2000))
                self.assertGreater(seen, 1940)

    def test_files_that_players_get(self):
        shared = f"Config = {{}}\nConfig.Upload = {{\n    Url = 'https://upload.example.org/v1',\n    Headers = {{ Authorization = '{KEY}' }},\n}}\n"
        self.assertEqual([("SECRET", "error", "shared.lua:4")], self.found("a1", {"shared.lua": shared, "client.lua": "print(Config)\n"}))
        self.assertEqual([("SECRET", "error", "client.lua:1")], self.found("a2", {"client.lua": f'-- local uploadKey = "{KEY}"\nprint(1)\n'}))
        self.assertEqual(
            [("SECRET", "error", "app.js:2")],
            self.found(
                "a3",
                {"client.lua": "print(1)\n", "app.js": f"const base = 'https://upload.example.org'\nfetch(`${{base}}/v1?apiKey={KEY}`)\n"},
                "files { 'app.js' }",
            ),
        )
        self.assertEqual(
            [("SECRET", "error", "data/map.json:1")],
            self.found("a4", {"client.lua": "print(1)\n", "data/map.json": json.dumps({"mapKey": KEY}) + "\n"}, "files { 'data/*.json' }"),
        )

    def test_one_finding_for_a_file_with_the_other_lines_in_it(self):
        text = "".join(f"Config.Key{i} = {{ token = '{made(20 + i)}' }}\n" for i in range(4))
        out = run("check", self.resource("many", {"shared.lua": "Config = {}\n" + text}), code=None)
        rows = [f for f in out["findings"] if f["rule"] == "SECRET"]
        self.assertEqual(1, len(rows))
        self.assertIn("3 more in this file: line 3, 4, 5", rows[0]["message"])

    def test_values_the_server_sends(self):
        config = f"Config = Config or {{}}\nConfig.Secret = {{ ApiKey = '{KEY}', Region = 'eu' }}\n"
        source = ("SECRET-IN-SOURCE", "info", "server_config.lua:2")
        ways = {
            "a field": "RegisterNetEvent('cam:ask', function()\n    TriggerClientEvent('cam:shoot', source, Config.Secret.ApiKey)\nend)\n",
            "a table around it": "RegisterNetEvent('cam:ask', function()\n    TriggerClientEvent('cam:shoot', source, { url = 'x', secret = Config.Secret })\nend)\n",
            "the whole config": "RegisterNetEvent('cam:ask', function()\n    TriggerClientEvent('cam:shoot', source, Config)\nend)\n",
            "a local copy": "local cfg = Config.Secret\nRegisterNetEvent('cam:ask', function() TriggerClientEvent('cam:shoot', source, 'Bearer ' .. cfg.ApiKey) end)\n",
            "a callback": "lib.callback.register('cam:key', function(source)\n    return Config.Secret.ApiKey\nend)\n",
            "a callback with cb": "local QBCore = exports['qb-core']:GetCoreObject()\nQBCore.Functions.CreateCallback('cam:key', function(source, cb) cb(Config.Secret.ApiKey) end)\n",
            "a global state": "CreateThread(function()\n    GlobalState.upload = Config.Secret.ApiKey\nend)\n",
            "a player state": "AddEventHandler('cam:ready', function(id)\n    Player(id).state:set('upload', Config.Secret.ApiKey, true)\nend)\n",
        }
        for i, (what, text) in enumerate(ways.items()):
            line = next(
                n for n, x in enumerate(text.splitlines(), 1) if "Secret" in x and "local cfg" not in x or ", Config)" in x or "cfg.ApiKey" in x
            )
            with self.subTest(what):
                rows = self.found(f"b{i}", {"server_config.lua": config, "server.lua": text})
                self.assertEqual(sorted([source, ("SECRET-SENT", "error", f"server.lua:{line}")]), sorted(rows))

    def test_a_key_from_a_convar_or_a_function_is_the_same_key(self):
        text = """local uploadKey = GetConvar('cam_upload_key', '')
local function headers() return { Authorization = uploadKey } end
RegisterNetEvent('cam:ask', function()
    TriggerClientEvent('cam:shoot', source, headers())
end)
"""
        self.assertEqual([("SECRET-SENT", "error", "server.lua:4")], self.found("c1", {"server.lua": text}))
        js = "const uploadKey = GetConvar('cam_upload_key', '');\nonNet('cam:ask', () => {\n  emitNet('cam:shoot', source, uploadKey);\n});\n"
        self.assertEqual([("SECRET-SENT", "error", "main.js:3")], self.found("c2", {"main.js": js}, "server_script 'main.js'"))

    def test_an_empty_place_for_a_key_is_a_warning(self):
        text = "local webhook = ''\nRegisterNetEvent('cam:ask', function()\n    TriggerClientEvent('cam:shoot', source, webhook)\nend)\n"
        self.assertEqual([("SECRET-SENT", "warning", "server.lua:3")], self.found("d1", {"server.lua": text}))
        config = "Config = { Camera = { Url = 'https://upload.example.org/v1', Key = '' }, Menu = { Label = 'Menu', Key = '' } }\n"
        text = "RegisterNetEvent('cam:ask', function()\n    TriggerClientEvent('cam:menu', source, Config.Menu.Key)\n    TriggerClientEvent('cam:shoot', source, Config.Camera)\nend)\n"
        self.assertEqual([("SECRET-SENT", "warning", "server.lua:3")], self.found("d2", {"server_config.lua": config, "server.lua": text}))
        config, text = (
            "Config = { Shots = { Key = '', Quality = 0.8 } }\n",
            "RegisterNetEvent('cam:ask', function()\n    TriggerClientEvent('cam:shoot', source, Config.Shots.Key)\nend)\n",
        )
        client = "RegisterNetEvent('cam:shoot', function(key)\n    print(key)\nend)\n"
        self.assertEqual(
            [],
            self.found("d3", {"server_config.lua": config, "server.lua": text, "client.lua": client}),
            "a key of the keyboard, as far as anybody can see",
        )
        client = client.replace(
            "print(key)",
            "exports['screenshot-basic']:requestScreenshotUpload('https://upload.example.org', 'file', { headers = { Authorization = key } }, print)",
        )
        self.assertEqual(
            [("SECRET-SENT", "warning", "server.lua:2")], self.found("d4", {"server_config.lua": config, "server.lua": text, "client.lua": client})
        )

    def test_correct_code_stays_silent(self):
        use = """local uploadKey = GetConvar('cam_upload_key', '')
local links = {}

local function newToken()
    local out = {}
    for i = 1, 24 do out[i] = string.char(math.random(97, 122)) end
    return table.concat(out)
end

RegisterNetEvent('cam:ask', function()
    local source = source
    if uploadKey == '' then return TriggerClientEvent('cam:off', source, 'no key') end
    PerformHttpRequest('https://upload.example.org/link', function(status, body)
        local answer = status == 200 and json.decode(body)
        local token = newToken()
        links[source] = token
        TriggerClientEvent('cam:shoot', source, answer and answer.url, token, { token = token, keys = { 'E', 'G' } })
    end, 'POST', '', { Authorization = uploadKey })
end)

local Settings = { Region = 'eu', Password = '' }
lib.callback.register('cam:settings', function() return Settings, uploadKey ~= '' end)
AddEventHandler('playerDropped', function() links[source] = nil end)
"""
        ui = """const ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
const labels = { key: 'menu_title_long_label_2024', token: 'prop_poker_chip_01_2x_blue', password: '' }
fetch(`https://${GetParentResourceName()}/send`, { method: 'POST', headers: { 'X-Token': window.token } })
console.log(ALPHABET, labels)
"""
        self.assertEqual([], self.found("e1", {"server.lua": use, "client.lua": "print(1)\n", "app.js": ui}, "files { 'app.js' }"))

    def test_a_key_that_stays_on_the_server_is_only_worth_a_word(self):
        text = f"local uploadKey = '{KEY}'\nPerformHttpRequest('https://upload.example.org', function() end, 'POST', '', {{ Authorization = uploadKey }})\n"
        self.assertEqual([("SECRET-IN-SOURCE", "info", "server.lua:1")], self.found("f1", {"server.lua": text}))

    def test_a_package_says_that_a_key_goes_with_it(self):
        res = self.resource(
            "ship",
            {
                "server.lua": f"local uploadKey = '{KEY}'\nPerformHttpRequest('https://upload.example.org', print, 'GET', '', {{ Authorization = uploadKey }})\n"
            },
        )
        out = run("package", res, "--out", self.dir / "out", code=0)
        self.assertTrue(any(n.startswith("ship/server.lua:1: `uploadKey` holds a key in the source") for n in out["notes"]), out["notes"])
        self.assertNotIn(KEY, json.dumps(out))

    def test_a_key_in_a_shared_file_is_reported_once(self):
        shared = f"Config = {{ UploadKey = '{KEY}' }}\n"
        server = "RegisterNetEvent('cam:ask', function()\n    TriggerClientEvent('cam:shoot', source, Config.UploadKey)\nend)\n"
        self.assertEqual([("SECRET", "error", "shared.lua:1")], self.found("g1", {"shared.lua": shared, "server.lua": server}))


KEY = made(99)

if __name__ == "__main__":
    unittest.main()
