"""The way of a player into the server: the connecting screen of the simulator, the templates `connection` and `characters`, their guides."""
import json
import shutil
import unittest

from support import Temp, needs, run

GATE = """
AddEventHandler('playerConnecting', function(name, _, deferrals)
    local src = source
    deferrals.defer()
    Wait(0)
    deferrals.update('%s looks at ' .. name)
    deferrals.handover({ %s = name })
    Wait(%d)
    Left = GetPlayerName(src) == nil
    %s
end)
AddEventHandler('playerJoining', function(old) Joined = (Joined or 0) + 1 Old = old end)
AddEventHandler('playerDropped', function() Dropped = true end)
"""

SPEC = """
local sim
before_each(function() sim = Sim.new() end)

it('waits for every resource that asked for time', function()
    local ann = sim:connect('Ann')
    expect(ann:connection().state):is('deferred')
    expect(ann:connected()):is(false)
    sim:advance(600) -- quick is done, slow is not
    expect(ann:connection().state):is('deferred')
    sim:advance(1000)
    expect(ann:connected()):is(true)
    expect(ann:connection().handover):equals({ quick = 'Ann', slow = 'Ann' })
    expect(sim:eval('slow', 'return Joined')):is(1)
    expect(sim:eval('slow', 'return Old')):is(tostring(65535 + ann.id))
end)

it('ends for all with the first refusal', function()
    sim:eval('quick', "Refuse = 'not today'")
    local ann = sim:join('Ann')
    expect(ann.refused):is('not today')
    sim:advance(5000)
    expect(ann:connection().state):is('refused')
    expect(sim:eval('slow', 'return Joined')):is(nil)
end)

it('refuses for done(nil), as the server does', function()
    sim:eval('quick', 'Nil = true')
    expect(sim:join('Ann').refused):is('Unknown error')
end)

it('lets a player leave while connecting without playerDropped', function()
    local ann = sim:connect('Ann')
    ann:drop()
    sim:advance(5000)
    expect(ann:connection().state):is('left')
    expect(ann.refused):is(nil)
    expect(sim:eval('slow', 'return Left')):is(true)
    expect(sim:eval('slow', 'return Dropped')):is(nil)
end)

it('counts a player who downloads as connecting', function()
    local ann = sim:connect({ name = 'Ann', download = 20000 })
    sim:advance(3000)
    expect(ann:connection().state):is('accepted')
    expect(sim:eval('slow', 'return GetNumPlayerIndices()')):is(0)
    sim:advance(20000)
    expect(ann:connected()):is(true)
    expect(sim:eval('slow', 'return GetNumPlayerIndices()')):is(1)
end)

it('shows a card and passes on what was typed', function()
    sim:eval('quick', 'Ask = true')
    local ann = sim:connect('Ann')
    expect(function() ann:submit({}) end):fails('no card')
    sim:advance(500)
    expect(ann:connection().card.body[1].text):is('Name?')
    ann:submit({ name = 'Lee' })
    sim:advance(2000)
    expect(ann:connected()):is(true)
    expect(sim:eval('quick', 'return Said.name')):is('Lee')
    expect(sim:eval('quick', 'return Raw')):is('{"name":"Lee"}')
end)

it('gives up on a check that never ends', function()
    sim:eval('quick', 'Hang = true')
    expect(sim:join('Ann').refused):has('never finished')
end)

it('runs what was planned with sim:after while a player waits', function()
    local seen
    sim:after(200, function() seen = sim.players[1]:connection().state end)
    sim:join('Ann')
    expect(seen):is('deferred')
end)
"""


@needs("sim")
class ConnectingScreen(Temp):
    def test_deferrals_behave_as_on_the_server(self):
        quick = """
    if Hang then return end
    if Ask then
        local answered = promise.new()
        deferrals.presentCard({ body = { { text = 'Name?' } } }, function(data, raw) Said, Raw = data, raw answered:resolve() end)
        Citizen.Await(answered)
    end
    if Nil then return deferrals.done(nil) end
    if Refuse then return deferrals.done(Refuse) end
    deferrals.done()"""
        self.resource("quick", {"server.lua": GATE % ("quick", "quick", 100, quick)})
        folder = self.resource("slow", {"server.lua": GATE % ("slow", "slow", 1000, "deferrals.done()"), "tests/connecting_spec.lua": SPEC}, "dependency 'quick'")
        r = run("test", folder, "--lib", self.dir, code=0)
        self.assertEqual(r["passed"], SPEC.count("\nit("), json.dumps(r)[:3000])


FRAMEWORKS = {"esx": ("es_extended",), "qbcore": ("qb-core",), "qbox": ("qbx_core",), "ox": ("ox_core",)}

BESIDE = """
local sim

---@param convars table?
local function start(convars)
    convars = convars or {}
    convars.sv_maxClients = '1'
    sim = Sim.new({ convars = convars, settle = 1500, files = {
        ['gate/config/server.lua'] = function(text) return text .. '\\nConfig.Queue.Reserved = 0' end,
    } })
end

local function ids(n) return { ('license:%040x'):format(n), ('license2:%040x'):format(n), 'discord:' .. n } end

it('works beside the core of the framework', function()
    start()
    local ann = sim:join({ name = 'Ann', identifiers = ids(1) })
    expect(ann.refused):is(nil)
    expect(sim:export('gate', 'getAccount', ann.id)):is(1)
    sim:console(('ban %d perm Cheating'):format(ann.id))
    sim:advance(1000)
    expect(ann:connected()):is(false)
    expect(sim:join({ name = 'Ann', identifiers = ids(1) }).refused):has('Cheating')
end)

it('is the only queue', function()
    start({ ['qbx:enablequeue'] = 'false' })
    sim:join({ name = 'Ann', identifiers = ids(1) })
    local bob = sim:connect({ name = 'Bob', identifiers = ids(2) })
    sim:advance(5000)
    expect(bob:connection().text):has('number 1 of 1')
    sim:advance(10000)
    expect(sim:log('stays off')):count(0)
end)

it('leaves the queue to Qbox when that one is on', function()
    start()
    sim:advance(16000)
    expect(sim:log('stays off')):count(sim:framework() == 'qbox' and 1 or 0)
end)
"""


WAY = """
it('leads from Connect into the world', function()
    local sim = Sim.new({ settle = 1500 })
    local ann = sim:join({ name = 'Ann', identifiers = { 'license:' .. ('a'):rep(40), 'fivem:7' } })
    expect(ann:connected()):is(true)
    ann:nui('ready')
    sim:advance(6000)
    ann:nui('create', { firstName = 'Ann', lastName = 'Lee', birthDate = '1990-05-17', gender = 'female' })
    sim:advance(6000)
    ann:nui('place', { key = 'square' })
    sim:advance(6000)
    expect(sim:export('characters', 'getCharacter', ann.id)):has({ firstName = 'Ann' })
    expect(sim:export('connection', 'getAccount', ann.id)):above(0)
end)
"""


class Connection(Temp):
    """The template `connection` beside the genuine cores, whose own checks run at the same time. Its own specs run in test_templates."""

    def setUp(self):
        super().setUp()
        self.gate = self.dir / "resources/gate"
        run("new", "connection", "gate", "--in", self.gate.parent, code=0)

    @needs("sim", "libs", *FRAMEWORKS)
    def test_beside_every_framework(self):
        shutil.rmtree(self.gate / "tests")
        self.write("resources/gate/tests/beside_spec.lua", BESIDE)
        for framework in FRAMEWORKS:
            with self.subTest(framework):
                self.assertEqual(run("test", self.gate, "--framework", framework, code=0)["passed"], 3)

    def test_two_queues_on_one_server_are_found(self):
        def found():
            return [f["message"] for f in run("check", self.dir, "--rule", "CONNECT-TWICE", code=None)["findings"]]

        queue = "AddEventHandler('playerConnecting', function() end)\n-- the queue\nlocal slots = GetConvarInt('sv_maxclients', 48)\n"
        self.resource("resources/[qbx]/qbx_core", {"server.lua": queue})
        self.assertEqual(found(), [])  # no server.cfg: nobody said that they run together
        self.write("server.cfg", "ensure gate\n")
        self.assertEqual(found(), [])
        self.write("server.cfg", "ensure [qbx]\nensure gate\n")
        self.assertEqual(found(), ["qbx_core runs a queue while players connect too"])
        self.write("server.cfg", 'set qbx:enablequeue "false"\nensure [qbx]\nensure gate\nensure other\n')
        self.assertEqual(found(), [])
        self.resource("resources/other", {"server.lua": queue})
        self.assertEqual(found(), ["gate runs a queue while players connect too"])

    def test_two_resources_with_cards_are_found(self):
        card = "AddEventHandler('playerConnecting', function(_, _, deferrals)\n    deferrals.defer()\n    Wait(0)\n    deferrals.presentCard({}, function() end)\nend)\n"
        self.write("server.cfg", "ensure gate\nensure rules\n")
        self.resource("resources/rules", {"server.lua": card})
        self.assertEqual(run("check", self.dir, "--rule", "CONNECT-TWICE", code=None)["findings"], [])
        shutil.rmtree(self.gate)
        run("new", "connection", "gate", "--in", self.gate.parent, "--set", "rules=yes", code=0)
        r = run("check", self.dir, "--rule", "CONNECT-TWICE", code=None)["findings"]
        self.assertEqual([(f["at"].split("/")[-1], f["message"]) for f in r], [("server.lua:4", "gate shows cards while players connect too")])


class Characters(Temp):
    """The template `characters`. Its own specs run in test_templates, on each framework it is made for."""

    def make(self, template, *options):
        run("new", template, template, "--in", self.dir / "resources", *(f"--set={o}" for o in options), code=0)
        return self.dir / "resources" / template

    @needs("browser", "sim", "libs")
    def test_the_page_plays_its_scenarios(self):
        r = run("ui", self.make("characters"), "--size", "1920x1080", "--size", "1280x720", "--out", self.dir / "pictures", code=0)
        self.assertEqual({s["name"]: s["ok"] for s in r["scenarios"]}, {"full": True, "selection": True})
        self.assertEqual([f for f in r["findings"] if f["level"] != "info"], [])

    @needs("sim", "libs")
    def test_a_server_with_connection_and_characters(self):
        for template, *options in (("characters",), ("connection", "access=open")):
            shutil.rmtree(self.make(template, *options) / "tests")
        self.assertEqual(run("check", self.dir / "resources", "--edition", "both", code=0)["findings"], [])
        self.write("resources/characters/tests/way_spec.lua", WAY)
        self.assertEqual(run("test", self.dir / "resources", code=0)["passed"], 1)

    def test_wrong_options_name_the_choices(self):
        for template, option, choices in (
            ("characters", "framework=esx", "standalone, qbcore, qbox"),
            ("connection", "access=maybe", "open, list, discord"),
            ("connection", "acess=list", "access, queue, rules"),
        ):
            with self.subTest(option):
                r = run("new", template, "wrong", "--in", self.dir, "--set", option, code=2)
                self.assertIn(choices, r["fix"])
                self.assertFalse((self.dir / "wrong").exists())


if __name__ == "__main__":
    unittest.main()
