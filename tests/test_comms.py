"""Discord, voice and logs: the voice natives and channels of Enhanced in the simulator, stand-ins for pma-voice, errors, secrets."""
import json
import random
import string
import unittest
from pathlib import Path

from support import ROOT, Temp, needs, run

from fivemforge import leaks

KNOWLEDGE = ROOT / "src/fivemforge/knowledge"
VOICE_NATIVES = ("CreateVoiceChannel", "DeleteVoiceChannel", "AddPlayerToVoiceChannel", "RemovePlayerFromVoiceChannel", "SetPlayerMutedInVoiceChannel",
                 "SetPlayerDeafInVoiceChannel")

EDITION_SPEC = """
local NATIVES <const> = { %s }

local function edition(sim)
  local p = sim:join()
  local server = sim:eval('case', ("local n = 0 for _, name in ipairs(json.decode('%%s')) do if _G[name] then n = n + 1 end end return n"):format(json.encode(NATIVES)))
  return server, p:eval('case', 'return IsGameEnhancedVersion()')
end

it('has no voice natives on Legacy', function()
  local natives, enhanced = edition(Sim.new())
  expect(natives):is(0)
  expect(enhanced and enhanced ~= 0 or false):is(false)
end)

it('has all of them on Enhanced', function()
  local natives, enhanced = edition(Sim.new{ convars = { gamename = 'gta5enhanced' } })
  expect(natives):is(#NATIVES)
  expect(enhanced and enhanced ~= 0 or false):is(true)
end)
""" % ", ".join(f"'{n}'" for n in VOICE_NATIVES)

CHANNEL_SPEC = """
local function world()
  local sim = Sim.new{ convars = { gamename = 'gta5enhanced' } }
  return sim, sim:join{ coords = vector3(0.0, 0.0, 70.0) }, sim:join{ coords = vector3(10.0, 0.0, 70.0) }
end
local function run(sim, code) return sim:eval('case', code) end

it('carries a voice as far as the channel and the range of the speaker', function()
  local sim, a, b = world()
  local id = run(sim, 'return CreateVoiceChannel(1, 20.0)')
  expect(id):is(0)
  expect(a:hears(b)):is(false)
  run(sim, ('AddPlayerToVoiceChannel(0, %d) AddPlayerToVoiceChannel(0, %d)'):format(a.id, b.id))
  expect(a:hears(b)):is(true)
  run(sim, ('SetPlayerVoiceProximityRange(%d, 5.0)'):format(b.id))
  expect(a:hears(b)):is(false)
  expect(b:hears(a)):is(true)
end)

it('mutes and deafens in one direction, and joining again clears both', function()
  local sim, a, b = world()
  run(sim, ('CreateVoiceChannel(0, 0.0) AddPlayerToVoiceChannel(0, %d) AddPlayerToVoiceChannel(0, %d)'):format(a.id, b.id))
  run(sim, ('SetPlayerMutedInVoiceChannel(0, %d, true)'):format(b.id))
  expect(a:hears(b)):is(false)
  expect(b:hears(a)):is(true)
  run(sim, ('AddPlayerToVoiceChannel(0, %d) SetPlayerDeafInVoiceChannel(0, %d, true)'):format(b.id, a.id))
  expect(a:hears(b)):is(false)
  run(sim, ('AddPlayerToVoiceChannel(0, %d)'):format(a.id))
  expect(a:hears(b)):is(true)
end)

it('forgets who left, deletes an empty temporary channel and keeps the others', function()
  local sim, a = world()
  run(sim, ('CreateVoiceChannel(0, 0.0) CreateVoiceChannel(3, 10.0) AddPlayerToVoiceChannel(0, %d) AddPlayerToVoiceChannel(1, %d)'):format(a.id, a.id))
  expect(#sim:voiceChannels()):is(2)
  a:drop()
  local left = sim:voiceChannels()
  expect(#left):is(1)
  expect(next(left[1].members)):is(nil)
end)

it('refuses a distance for a channel that is heard everywhere', function()
  local sim = world()
  expect(run(sim, 'return select(2, pcall(CreateVoiceChannel, 0, 20.0))')):matches('max distance must be 0')
end)
"""

BUCKET_SERVER = """
Seen = {}
AddEventHandler('onPlayerBucketChange', function(player, new, old) Seen[#Seen + 1] = { type(player), tonumber(player), new, old } end)
"""

BUCKET_SPEC = """
it('tells the server about a new routing bucket', function()
  local sim = Sim.new()
  local p = sim:join()
  sim:eval('case', ('SetPlayerRoutingBucket(%d, 7) SetPlayerRoutingBucket(%d, -1)'):format(p.id, p.id))
  expect(sim:eval('case', 'return json.encode(Seen)')):is(('[["string",%d,7,0]]'):format(p.id))
  expect(sim:eval('case', ('return GetPlayerRoutingBucket(%d)'):format(p.id))):is(7)
end)
"""

STUB_SPEC = """
it('runs a stand-in for a resource that is not here, on both sides', function()
  local sim = Sim.new{ stubs = { ['pma-voice'] = {
    server = "exports('setPlayerRadio', function(src, n) Player(src).state:set('radioChannel', n, true) end)",
    client = "exports('setRadioVolume', function(n) Volume = n end) exports('volume', function() return Volume end)",
  } } }
  local p = sim:join()
  sim:eval('case', ("exports['pma-voice']:setPlayerRadio(%d, 4)"):format(p.id))
  sim:advance(100)
  expect(p:eval('case', 'return LocalPlayer.state.radioChannel')):is(4)
  expect(p:eval('case', "exports['pma-voice']:setRadioVolume(40) return exports['pma-voice']:volume()")):is(40)
end)
"""


def secrets(r: random.Random) -> dict:
    """A webhook and a bot token of the real shape, made here so that no file holds one."""
    some = lambda n, extra="_-": "".join(r.choice(string.ascii_letters + string.digits + extra) for _ in range(n))  # noqa: E731
    return {"webhook": f"https://discord.com/api/webhooks/{r.randrange(10 ** 18, 10 ** 19)}/{some(68)}",
            "bot token": "M" + some(25, "") + "." + some(6, "") + "." + some(38)}


@needs("sim")
class Simulator(Temp):
    def spec(self, text: str, server: str = "print('ready')\n") -> dict:
        case = self.resource("case", {"server.lua": server, "client.lua": "print('ready')\n"})
        self.write("case/tests/a_spec.lua", text)
        return run("test", case, code=0)

    def test_natives_of_the_other_edition_are_nil(self):
        self.assertEqual(2, self.spec(EDITION_SPEC)["passed"])

    def test_voice_channels_follow_the_documented_rules(self):
        self.assertEqual(4, self.spec(CHANNEL_SPEC)["passed"])

    def test_a_bucket_change_is_an_event(self):
        self.assertEqual(1, self.spec(BUCKET_SPEC, BUCKET_SERVER)["passed"])

    def test_stand_ins(self):
        self.assertEqual(1, self.spec(STUB_SPEC)["passed"])


class Knowledge(Temp):
    def test_native_knows_the_voice_natives(self):
        for name in VOICE_NATIVES:
            with self.subTest(name):
                r = run("native", name, code=0)
                self.assertEqual(name, r["name"])
                self.assertIn("server", r)
                self.assertNotIn("client", r)
                self.assertIn("enhanced", json.dumps(r).lower())

    def test_a_native_that_needs_no_loop_says_so(self):
        for name, once in {"SetPlayerTalkingOverride": True, "SetWeaponDamageModifier": True, "SetPlayerMayNotEnterAnyVehicle": False, "DisableControlAction": False}.items():
            with self.subTest(name):
                watch = " ".join(run("native", name, code=0)["client"]["watch"])
                self.assertEqual((once, not once), ("no loop" in watch, "lasts one frame" in watch))

    def test_server_cfg_knows_the_voice_settings(self):
        self.resource("srv/resources/hello", {"server.lua": "print('hello')\n"})
        self.write("srv/server.cfg", "set sv_voiceChat true\nvoice_internal\nensure hello\n")
        self.assertEqual([], [f for f in run("check", self.dir / "srv", "--edition", "enhanced")["findings"] if f["rule"].startswith("CFG") and f["at"][-2:] in (":1", ":2")])
        legacy = [f["at"] for f in run("check", self.dir / "srv", "--edition", "legacy")["findings"] if f["rule"] == "CFG-EDITION"]
        self.assertEqual(["server.cfg:1", "server.cfg:2"], legacy)

    def test_errors_are_explained(self):
        discord = 'myscript: Discord refuses a log message: HTTP %d: {"message": "%s", "code": %d}'
        for line, guide in {
            discord % (401, "401: Unauthorized", 0): "discord#", discord % (404, "Unknown Webhook", 10015): "discord#", discord % (404, "Unknown Guild", 10004): "discord#",
            discord % (404, "Unknown Member", 10007): "discord#", discord % (403, "Missing Access", 50001): "discord#",
            'HTTP 429: {"message": "You are being rate limited.", "retry_after": 0.7, "global": false}': "discord#limits",
            "No voice mod detected, defaulting to 'setr voice_useNativeAudio true'": "voice#setup-on-legacy",
            "It's recommended to have 'voice_useSendingRangeOnly' set to false": "voice#setup-on-legacy",
            "`voice_defaultRadioVolume` or `voice_defaultCallVolume` have their value set as a float": "voice#setup-on-legacy",
            "SCRIPT ERROR: @radio/server/voice.lua:4: max distance must be 0 for non-spatial channels": "voice#setup-on-enhanced",
        }.items():
            with self.subTest(line):
                r = run("explain", line, code=0)
                self.assertTrue(r["items"][0]["guide"].startswith(guide), r["items"][0])

    def test_talking_and_music_are_different_radios(self):
        for text, route in {"police radio script with frequencies": "radio-voice", "a radio station in my club": "radio-speaker", "music from my own files in the club": "music-radio", "nobody hears me in voice chat": "voice-setup"}.items():
            with self.subTest(text):
                self.assertEqual(route, run("plan", text, code=0)["route"])


class Together(Temp):
    @needs("sim", "libs", "esx")
    def test_logs_and_roles_fit_into_the_radio(self):
        """ox_lib asks GitHub for its version there: a spec that counts every request of the server fails."""
        radio = Path(run("new", "radio-voice", "city_radio", "--in", self.dir, "--set", "framework=esx", code=0)["path"])
        for recipe in ("discord-log", "discord-roles", "logger-database"):
            run("recipe", recipe, "--into", radio, code=0)
        r = run("test", radio, code=0)
        self.assertGreaterEqual(r["passed"], 40)
        self.assertEqual([], run("check", radio, "--edition", "both", code=0)["findings"])


class Secrets(Temp):
    def test_a_real_shaped_value_in_the_wrong_place_is_found_and_hidden(self):
        for seed in range(5):
            for what, value in secrets(random.Random(seed)).items():
                with self.subTest(what, seed=seed):
                    name = f"{seed}/{what.replace(' ', '_')}"
                    res = self.resource(name, {"shared.lua": f"Config = {{ Target = '{value}' }}\n", "client.lua": "print(Config.Target)\n"})
                    run("recipe", "discord-log", "--into", res, code=0)
                    out = run("check", res, code=1)
                    self.assertEqual(["shared.lua:1"], [f["at"].split("/")[-1] for f in out["findings"] if f["rule"] == "SECRET"])
                    self.assertNotIn(value, json.dumps(out))
                    self.assertNotIn(value, leaks.mask(f'set {name}:value "{value}"'))

    def test_what_the_forge_writes_holds_none(self):
        folders = [KNOWLEDGE / "recipes/discord-log", KNOWLEDGE / "recipes/discord-roles", KNOWLEDGE / "recipes/logger-database", ROOT / "src/fivemforge/templates/radio-voice"]
        files = [f for folder in folders for f in folder.rglob("*") if f.is_file()]
        files += [KNOWLEDGE / f for f in ("guides/discord.md", "guides/voice.md", "guides/logging.md", "intents/comms.json", "errors/comms.json")]
        self.assertGreater(len(files), 20)
        for f in files:
            self.assertEqual([], list(leaks.find(f.read_text(encoding="utf-8"))), f.name)

    def test_the_recipes_read_them_from_convars_on_the_server(self):
        for recipe in ("discord-log", "discord-roles"):
            with self.subTest(recipe):
                res = self.resource(recipe, {"client.lua": "print(1)\n"})
                r = run("recipe", recipe, "--into", res, code=0)
                self.assertIn("add_convar_permission", json.dumps(r["setup"]))
                self.assertNotIn("setr", json.dumps(r["setup"]))
                holders = [f.relative_to(res).as_posix() for f in res.rglob("*.lua") if "discord.com" in f.read_text(encoding="utf-8") or "webhook" in f.read_text(encoding="utf-8").lower()]
                self.assertTrue(holders)
                self.assertEqual([], [f for f in holders if not f.startswith(("server/", "tests/"))])


if __name__ == "__main__":
    unittest.main()
