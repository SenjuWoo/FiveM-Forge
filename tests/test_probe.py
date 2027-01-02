"""probe: the scripts in the simulator, the list made from files, results explained, the golden samples built and started offline.

Nothing here runs in the game. What the simulator answers for the game's natives is written in fixtures/probe/probe_spec.lua.
"""
import json
import re
import shutil
import unittest
from pathlib import Path
from unittest import mock

from support import FIXTURES, Temp, needs, run

from fivemforge import golden, probe, probe_reading
from fivemforge.maps import meta
from fivemforge.resources import Resource
from fivemforge.server import live, process
from fivemforge.util import ForgeError

LIST = [
    {"kind": "placed", "name": "their_prop", "coords": [100.0, 200.0, 30.0], "look": "?"},
    {"kind": "prop", "name": "my_prop", "collision": True, "moves": True, "look": "?"},
    {"kind": "interior", "name": "my_room", "coords": [-1300.0, -3000.0, 15.0], "rooms": 3, "portals": 1, "room": "main", "look": "?",
     "through": [[-1310.0, -3000.0, 15.0], [-1300.0, -3000.0, 15.0]]},
    {"kind": "car", "name": "mycar", "mass": 1500.0, "seats": 4, "mods": {"0": 2}, "look": "?"},
    {"kind": "ped", "name": "myped", "look": "?"},
    {"kind": "clothing", "name": "my_pack_m", "model": "mp_m_freemode_01", "component": 11, "count": 2, "look": "?"},
    {"kind": "tattoo", "name": "my_ink_M", "collection": "my_ink", "picture": "my_ink_a", "model": "mp_m_freemode_01", "look": "?"},
    {"kind": "weapon", "name": "WEAPON_MINE", "damage": 30.0, "components": ["COMPONENT_X"], "look": "?"},
    {"kind": "sound", "name": "ding", "set": "my_set", "bank": "audiodirectory/my_bank", "look": "?"},
    {"kind": "anim", "name": "my@dict", "clip": "wave", "look": "?"},
    {"kind": "radio", "name": "RADIO_MINE", "look": "?"},
    {"kind": "page", "name": "probed", "look": "?"},
    {"kind": "effect", "name": "my_fx", "effect": "spark", "look": "?"},
    {"kind": "texture", "name": "my_signs", "pictures": ["sign"]},
]
MANIFEST = "description 'x'\n"


@needs("sim")
class InTheSimulator(Temp):
    def test_specs(self):
        res = self.resource("probed", {"tests/probe_spec.lua": (FIXTURES / "probe" / "probe_spec.lua").read_text(encoding="utf-8")}, MANIFEST)
        probe.add(res, LIST, {"what": "golden", "forge": "1.0.0", "edition": "legacy"})
        for edition in ("legacy", "enhanced"):
            d = run("check", res, "--edition", edition)
            self.assertEqual((d["errors"], d["warnings"]), (0, 0), d["findings"])
        d = run("test", res)
        self.assertEqual((d["failed"], d["passed"]), (0, 8), d)

    def test_through_forge_live(self):
        copy = self.dir / live.NAME
        shutil.copytree(live.SOURCE, copy)
        self.write(f"{live.NAME}/token.txt", "ab12" * 16 + "\n")
        self.write(f"{live.NAME}/tests/probe_spec.lua", """
            local HEADERS = { ['X-Forge-Token'] = ('ab12'):rep(16) }
            local function start(setup)
                return Sim.new({ convars = { sv_maxClients = '8', sv_master1 = '' }, setup = setup })
            end
            local function ask(sim, op, args)
                return json.decode(sim:request('forge-live', { path = '/' .. op, method = 'POST', headers = HEADERS, body = json.encode(args) }).body)
            end

            it('measures one asset and brings the player back', function()
                local sim = start(function(sim)
                    sim:mock('DoesAnimDictExist', 1)
                    sim:mock('HasAnimDictLoaded', 1)
                    sim:mock('GetAnimDuration', 1.5)
                    sim:mock('IsEntityPlayingAnim', 1)
                end)
                local p = sim:join({ name = 'Ann', coords = vector3(5.0, 6.0, 7.0) })
                local r = ask(sim, 'probe', { entry = { kind = 'anim', name = 'my@dict', clip = 'wave' }, seconds = 30 })
                expect(r.ok):is(true)
                expect(#r.result.steps):is(4)
                for _, step in ipairs(r.result.steps) do expect(step.ok, step.step):is(true) end
                expect(ask(sim, 'show', { entry = { kind = 'anim', name = 'my@dict', clip = 'wave' }, seconds = 30 }).result.shown):is(true)
                expect(ask(sim, 'probe', { leave = true, seconds = 30 }).result.back):is(true)
                expect(#(p:coords() - vector3(5.0, 6.0, 7.0))):below(2.0)
            end)

            it('says at once when the player is gone', function()
                local sim = start()
                local p = sim:join('Ann')
                sim:mock('IsModelInCdimage', 1)
                sim:mock('HasModelLoaded', false)
                sim:after(2000, function() p:drop('Game crashed') end)
                local before = sim:time()
                local r = ask(sim, 'probe', { entry = { kind = 'prop', name = 'broken' }, seconds = 90 })
                expect(r.ok):is(false)
                expect(r.error):has('left the game: Game crashed')
                expect(sim:time() - before):below(20000)
            end)""")
        run("test", copy, code=0)


class Lists(Temp):
    """What is read from the files of a resource. The models are empty files: only the names count here."""

    def entries(self, res) -> tuple[dict, list]:
        entries, notes = probe.assets(Resource(res))
        return {f"{e['kind']} {e['name']}": e for e in entries}, notes

    def test_a_map(self):
        props = [
            meta.new("CBaseArchetypeDef", name=n, assetName=n, physicsDictionary=p, bbMin=[0, 0, 0], bbMax=[1, 1, 1])
            for n, p in (("a_solid", "a_solid"), ("a_thin", ""), ("a_wall", ""))
        ]
        rooms = [
            meta.new("CMloRoomDef", name=n, bbMin=lo, bbMax=hi) for n, lo, hi in (("limbo", [0, 0, 0], [0, 0, 0]), ("main", [0, 0, 0], [4, 6, 3]))
        ]
        house = meta.new(
            "CMloArchetypeDef",
            name="a_house",
            assetName="a_house",
            rooms=rooms,
            portals=[],
            entities=[meta.new("CEntityDef", archetypeName="a_wall")],
        )
        lost = meta.new("CMloArchetypeDef", name="a_lost", assetName="a_lost", rooms=rooms, portals=[], entities=[])
        there = meta.new("CMapData", name="a_there", entities=[meta.new("CEntityDef", archetypeName="prop_bench_01a", position=[1, 2, 3]),
                                                             meta.new("CEntityDef", archetypeName="a_solid", position=[4, 5, 6])])
        milo = meta.new("CMapData", name="a_milo_", entities=[meta.new("CMloInstanceDef", archetypeName="a_house", position=[100, 200, 30])])
        asked = meta.new("CMapData", name="a_asked", flags=1, entities=[meta.new("CEntityDef", archetypeName="a_solid")])
        res = self.resource(
            "maps",
            {
                "stream/a.ytyp": meta.to_xml(meta.new("CMapTypes", name="a", archetypes=[*props, house, lost])),
                "stream/a_there.ymap": meta.to_xml(there),
                "stream/a_milo_.ymap": meta.to_xml(milo),
                "stream/a_asked.ymap": meta.to_xml(asked),
                "stream/a_solid.ydr": "",
                "stream/a_thin.ydr": "",
                "stream/a_wall.ydr": "",
            },
            MANIFEST,
        )
        got, notes = self.entries(res)
        self.assertEqual(set(got), {"placed a_solid", "placed prop_bench_01a", "prop a_solid", "prop a_thin", "prop a_wall", "interior a_house"})
        self.assertEqual((got["prop a_solid"].get("collision"), got["prop a_thin"].get("collision")), (True, None))
        self.assertNotIn("look", got["prop a_wall"])  # it is seen with its interior
        self.assertEqual(
            {k: got["interior a_house"][k] for k in ("coords", "rooms", "portals", "room")},
            {"coords": [102.0, 203.0, 31.0], "rooms": 2, "portals": 0, "room": "main"},
        )
        self.assertEqual([("a_asked" in n, "a_lost" in n) for n in notes], [(True, False), (False, True)])

    def test_a_car_and_its_parts(self):
        res = self.resource(
            "cars",
            {"vehicles.meta": VEHICLE, "handling.meta": HANDLING, "stream/abccar.yft": "", "stream/abccar.ytd": ""},
            MANIFEST + "files { '*.meta' }\ndata_file 'VEHICLE_METADATA_FILE' 'vehicles.meta'\ndata_file 'HANDLING_FILE' 'handling.meta'\n",
        )
        got, _ = self.entries(res)
        self.assertEqual(set(got), {"car abccar"})  # the texture dictionary belongs to the car
        self.assertEqual(got["car abccar"]["mass"], 1450.0)

    def test_a_weapon(self):
        run("weapon", "new", "WEAPON_ABC", "--like", "pistol", "--name", "abc", "--out", self.dir, code=0)
        got, _ = self.entries(self.dir / "abc")
        self.assertEqual((got["weapon WEAPON_ABC"]["damage"], "COMPONENT_AT_PI_FLSH" in got["weapon WEAPON_ABC"]["components"]), (26.0, True))

    def test_many_assets_ask_few_questions(self):
        names = [f"a_{i}" for i in range(60)]
        types = meta.new("CMapTypes", name="a", archetypes=[meta.new("CBaseArchetypeDef", name=n, assetName=n) for n in names])
        got, _ = self.entries(self.resource("many", {"stream/a.ytyp": meta.to_xml(types), **{f"stream/{n}.ydr": "" for n in names}}, MANIFEST))
        self.assertEqual((len(got), sum("look" in e for e in got.values())), (60, 1))

    def test_a_broken_file_is_named_and_the_rest_goes_on(self):
        types = meta.new("CMapTypes", name="a", archetypes=[meta.new("CBaseArchetypeDef", name="a_x", assetName="a_x")])
        got, notes = self.entries(
            self.resource(
                "part", {"stream/a.ytyp": meta.to_xml(types), "stream/a_x.ydr": "", "stream/b.ytd": "nonsense", "stream/c.ymap": "nonsense"}, MANIFEST
            )
        )
        self.assertEqual(set(got), {"prop a_x"})
        self.assertTrue(any("c.ymap" in n for n in notes) and any(n.startswith("textures") for n in notes), notes)


VEHICLE = """<?xml version="1.0" encoding="UTF-8"?>
<CVehicleModelInfo__InitDataList><InitDatas><Item><modelName>abccar</modelName><txdName>abccar</txdName>
<handlingId>ABCCAR</handlingId><gameName>ABCCAR</gameName></Item></InitDatas></CVehicleModelInfo__InitDataList>
"""
HANDLING = """<?xml version="1.0" encoding="UTF-8"?>
<CHandlingDataMgr><HandlingData><Item type="CHandlingData"><handlingName>ABCCAR</handlingName>
<fMass value="1450.0"/></Item></HandlingData></CHandlingDataMgr>
"""


class Make(Temp):
    def source(self) -> Path:
        types = meta.new("CMapTypes", name="a", archetypes=[meta.new("CBaseArchetypeDef", name="a_x", assetName="a_x")])
        return self.resource("props", {"stream/deep/a_x.ydr": "", "stream/a.ytyp": meta.to_xml(types), "server.lua": "print(1)"}, MANIFEST)

    def test_a_copy_with_the_probe(self):
        res, out = self.source(), self.dir / "props_probe"
        d = run("probe", "make", res, "--out", out, code=0)
        self.assertEqual(d["assets"], {"prop": 1})
        self.assertTrue(any("stream/deep" in n for n in d["left_out"]), d)
        self.assertIn("test server", d["do"][0])
        self.assertIn("+set moo 31337", d["do"][1])
        self.assertIn("localGame props_probe", d["do"][1])
        self.assertIn("not_tested", d)
        m = Resource(out).manifest.meta
        self.assertEqual([e.value for e in m["server_script"]], ["server.lua", "probe/server.lua"])
        self.assertFalse((res / "probe").exists())
        self.assertIn("--force", run("probe", "make", res, "--out", out, code=2)["fix"])
        run("probe", "make", res, "--out", out, "--force", code=0)
        self.assertIn("already", run("probe", "make", out, "--out", self.dir / "again", code=2)["error"])

    def test_bad_input_is_explained(self):
        res = self.source()
        self.write("full/x.txt", "mine")
        for argv, text in (
            (("make",), "needs a resource"), (("make", res), "needs --out"), (("golden",), "needs --out"), (("run",), "needs a resource"),
            (("make", res, "--out", res / "in"), "inside the resource"), (("make", res, "--out", self.dir / "full", "--force"), "not empty"),
            (("make", self.dir / "none", "--out", self.dir / "x"), "none"),
            (("make", self.resource("code", {"a.lua": "print(1)"}, MANIFEST + "client_script 'a.lua'\n"), "--out", self.dir / "x"), "no asset"),
            (("golden", "--out", self.dir / "full"), "not empty"), (("golden", "--out", self.dir / "9 lives"), "cannot be the name"),
            (("golden", "--out", self.dir / "gold", "--only", "boat"), "no sample boat"), (("read", self.dir / "none.json"), "no result"),
            (("read", self.write("a.json", "{")), "not readable"), (("read", self.write("b.json", "[1]")), "no result of the probe"),
            (("read", self.write("c.json", '{"steps": [1]}')), "no result of the probe"), (("read", self.write("d.log", "hello")), "no probe ran"),
        ):
            with self.subTest(argv):
                d = run("probe", *argv, code=2)
                self.assertIn(text, d["error"])
                self.assertTrue(d["next"].startswith("fivemforge "), d)
        self.assertFalse((self.dir / "x").exists())


def step(kind: str, name: str, what: str, ok: bool = True, value: str | None = None) -> dict:
    return {"kind": kind, "name": name, "step": what, "ok": ok, **({"value": value} if value else {})}


class Read(Temp):
    def result(self, *steps, **more) -> dict:
        return run(
            "probe",
            "read",
            self.write(
                "result.json", json.dumps({"resource": "gold", "game": "gta5", "build": 3889, "finished": True, "steps": list(steps), **more})
            ),
        )

    def test_all_well(self):
        d = self.result(step("car", "a", "handling", value="mass 1500"), step("car", "a", "person: Does it drive?"))
        self.assertEqual((d["ok"], d["_exit"], d["game"], d["person"]), (True, 0, "gta5 build 3889", {"yes": 1, "no": 0}))
        self.assertEqual(d["measured"], {"car a": "handling mass 1500"})

    def test_every_failure_of_the_scripts_has_a_reason(self):
        """Each step name in probe.lua, with ok = false, gets a sentence and something to do."""
        kinds = {
            "car": [
                "model known",
                "model loaded",
                "is a vehicle",
                "spawns",
                "handling",
                "seats",
                "has a name",
                "tuning parts of type 0",
                "stands on its wheels",
                "rolls",
            ],
            "prop": ["model known", "model loaded", "has a size", "spawns", "is solid", "comes to rest on the ground", "moves when it is pushed"],
            "placed": ["model known", "the map loads it"],
            "interior": ["interior exists", "interior ready", "rooms", "portals", "floor", "player is in the room", "did not fall", "outside is no room",
                         "walked through the door", "is inside"],
            "radio": ["a car to listen in", "the station plays", "has a name on the wheel", "it is still on after 3 seconds"],
            "page": ["the page answers", "browser", "covers the screen", "loads its picture", "sees the game"],
            "clothing": ["ped loaded", "pieces of component 11", "piece 0 of component 11", "the other pieces"],
            "weapon": ["weapon known", "weapon loaded", "ped has it", "visible in the hand", "damage", "takes X"],
            "sound": ["bank loaded", "plays"],
            "anim": ["dictionary known", "dictionary loaded", "clip wave", "plays wave"],
            "effect": ["asset loaded", "spark burns", "spark starts"],
            "texture": ["dictionary loaded", "picture sign"],
            "ped": ["model known", "model loaded", "is a ped", "spawns", "stands"],
            "tattoo": ["picture loaded"],
        }
        lua = "".join(f.read_text(encoding="utf-8") for f in (live.SOURCE / "probe.lua", probe.STARTER / "page.lua")).replace("ForgeProbe.probes", "probes")
        for kind, names in kinds.items():
            self.assertIn(f"function probes.{kind}(", lua)
            for n in names:
                with self.subTest(f"{kind}: {n}"):
                    self.assertTrue(all(probe_reading.why(step(kind, "x", n, False, "0")).get(k) for k in ("means", "fix")))
        self.assertEqual(lua.count("function probes."), len(kinds))
        self.assertTrue(probe_reading.why(step("car", "x", "script", False, "boom")))

    def test_failures_come_with_the_reason(self):
        d = self.result(step("car", "a", "handling", False, "mass 1800"), step("car", "b", "spawns"))
        self.assertEqual((d["ok"], d["_exit"], d["assets"]), (False, 1, {"tested": 2, "failed": 1, "steps": 2}))
        self.assertIn("handlingId", d["failed"][0]["fix"])

    def test_a_crash_names_the_asset(self):
        d = self.result(step("car", "a", "spawns"), finished=False, during={"kind": "prop", "name": "bad"}, reason="Game crashed")
        self.assertEqual((d["ok"], d["stopped_at"]["asset"], d["stopped_at"]["reason"]), (False, "prop bad", "Game crashed"))

    def test_an_answer_stays_short(self):
        rows = [step("prop", f"prop_with_a_long_name_{i}", "model loaded", i % 2 == 0, f"{i} ms") for i in range(800)]
        d = self.result(*rows)
        self.assertLess(len(json.dumps(d)), 8000)
        self.assertEqual(len(run("probe", "read", self.dir / "result.json", "--full")["failed"]), 400)

    LOG = """[    1000] [b3889_GTAProce]             MainThrd/ hello
[    2000] [b3889_GTAProce]             MainThrd/ PROBE|-|-|started|ok|old gta5 3258
[    2100] [b3889_GTAProce]             MainThrd/ PROBE|car|gone|spawns|FAIL|
[    3000] [b3889_GTAProce]             MainThrd/ PROBE|-|-|started|ok|gold gta5 3889
[    3100] [b3889_GTAProce]             MainThrd/ PROBE|prop|crate|begin|ok|
[    3200] [b3889_GTAProce]             MainThrd/ PROBE|prop|crate|model loaded|ok|12 ms
[    3250] [b3889_GTAProce]             MainThrd/ PROBE|prop|crate|end|ok|
[    3300] [b3889_GTAProce]             MainThrd/ PROBE|car|bad|begin|ok|
[    3350] [b3889_GTAProce]             MainThrd/ Couldn't find handling for hash 1234abcd - returning ADDER instead!
"""

    def test_the_log_of_a_client(self):
        d = run("probe", "read", self.write("CitizenFX_log_x.log", self.LOG), code=1)
        self.assertEqual((d["resource"], d["game"], d["stopped_at"]["asset"], d["assets"]["steps"]), ("gold", "gta5 build 3889", "car bad", 1))
        self.assertIn("handling", d["log"][0]["text"])
        whole = self.LOG + "x/ PROBE|car|bad|end|ok|\nx/ PROBE|-|-|measured|ok|1 steps, 0 failed\n"
        self.assertNotIn("stopped_at", run("probe", "read", self.write("b.log", whole), code=0))

    def test_without_a_path_it_takes_the_newest_log(self):
        with mock.patch.object(live, "client_log", return_value=self.write("c.log", self.LOG)):
            self.assertEqual(run("probe", "read", code=1)["resource"], "gold")
        with mock.patch.object(live, "client_log", return_value=None):
            self.assertIn("no log", run("probe", "read", code=2)["error"])


class Drive(Temp):
    """`probe run` against a stand-in for the calls to forge-live."""

    def setUp(self):
        super().setUp()
        types = meta.new("CMapTypes", name="a", archetypes=[meta.new("CBaseArchetypeDef", name=n, assetName=n) for n in ("a_x", "a_y")])
        self.res = self.resource("srv/resources/props", {"stream/a_x.ydr": "", "stream/a_y.ydr": "", "stream/a.ytyp": meta.to_xml(types)}, MANIFEST)
        self.server = self.dir / "srv"
        self.write("srv/server.cfg", "sv_maxClients 8\n")

    def go(self, answer, *argv, code: int = 0, phase: str = "ready") -> tuple[dict, list]:
        asked = []

        def call(server, op, args=None, timeout=0):
            asked.append((op, args))
            return answer(op, args)

        with mock.patch.object(live, "call", call), mock.patch.object(process, "state", return_value={"phase": phase}), \
                mock.patch.object(live, "shot", side_effect=lambda server, player, out, width: {"file": str(out)}), \
                mock.patch.object(live, "restart", return_value={"state": "started"}) as again:
            d = run("probe", "run", self.res, "--server", self.server, *argv, code=code)
        self.restarted = again.called
        return d, asked

    @staticmethod
    def well(op, args):
        return {
            "lua": {"values": ["started"]},
            "where": {"build": 3889},
            "show": {"shown": True},
            "probe": {"back": True}
            if args and args.get("leave")
            else {"steps": [step("prop", (args or {}).get("entry", {}).get("name", ""), "model loaded", value="5 ms")]},
        }[op]

    def test_every_asset_and_its_picture(self):
        d, asked = self.go(self.well, "--pictures", self.dir / "shots")
        self.assertEqual((d["assets"]["tested"], len(d["look_at"]), self.restarted), (2, 2, False))
        self.assertEqual([op for op, _ in asked], ["lua", "where", "probe", "show", "probe", "show", "probe"])
        self.assertEqual(run("probe", "read", d["result"], code=0)["resource"], "props")

    def test_the_game_goes_away(self):
        def answer(op, args):
            if op == "probe" and args.get("entry", {}).get("name") == "a_y":
                raise ForgeError("player 1 left the game: Game crashed")
            return self.well(op, args)
        d, _ = self.go(answer, code=1)
        self.assertEqual((d["stopped_at"]["asset"], d["assets"]["tested"]), ("prop a_y", 1))

    def test_a_resource_that_was_not_started(self):
        d, _ = self.go(lambda op, args: {"values": ["stopped"]} if op == "lua" else self.well(op, args))
        self.assertTrue(self.restarted)
        self.assertIn("reconnect", " ".join(d["left_out"]))

    def test_where_it_cannot_run(self):
        self.assertIn("not running", self.go(self.well, code=2, phase="stopped")[0]["error"])
        self.res = self.resource(
            "elsewhere",
            {
                "stream/a_x.ydr": "",
                "stream/a.ytyp": meta.to_xml(
                    meta.new("CMapTypes", name="a", archetypes=[meta.new("CBaseArchetypeDef", name="a_x", assetName="a_x")])
                ),
            },
            MANIFEST,
        )
        self.assertIn("probe make", self.go(self.well, code=2)[0]["next"])


class Golden(Temp):
    def test_a_missing_component_leaves_out_its_samples(self):
        def ready(ok):
            return mock.Mock(probe=lambda: {"ready": ok})
        with mock.patch.dict(golden.COMPONENTS, {"rage": ready(False), "blender": ready(False), "texconv": ready(False), "ffmpeg": ready(False)}):
            d = run("probe", "golden", "--out", self.dir / "gold", code=2)
        self.assertIn("fivemforge setup rage", d["fix"])
        self.assertFalse((self.dir / "gold").exists())

    @needs("rage", "ffmpeg")
    def test_one_sample(self):
        out = self.dir / "gold"
        d = run("probe", "golden", "--out", out, "--only", "sound", code=0)
        self.assertEqual((d["assets"], "left_out" in d), ({"sound": 1}, False))
        entry, = probe.assets(Resource(out))[0]
        self.assertEqual((entry["name"], entry["set"], entry["bank"]), ("bell", "gold_audio_sounds", "audiodirectory/gold_audio_1"))
        self.assertIn("--force", run("probe", "golden", "--out", out, "--only", "sound", code=2)["fix"])

    @needs("rage", "ffmpeg", "blender", "texconv", "sim", "gamedata")
    def test_all_samples(self):
        out = self.dir / "gold"
        d = run("probe", "golden", "--out", out, code=0)
        self.assertEqual(set(d["samples"]), set(golden.PARTS), d)
        self.assertEqual(set(d["left_out"]), set(golden.NOT_MADE))
        self.assertEqual(
            d["assets"], {"placed": 2, "prop": 13, "interior": 3, "car": 1, "clothing": 2, "tattoo": 2, "weapon": 1, "sound": 3, "radio": 1,
                          "anim": 1, "page": 1}
        )
        self.assertEqual(run("check", out)["findings"], [])
        self.assertEqual(run("audio", "check", out)["findings"], [])
        text = (out / "CHECKLIST.md").read_text(encoding="utf-8")
        self.assertIn("localGame gold", text)
        street = re.search(r"through = (.+)", (out / "probe" / "list.lua").read_text(encoding="utf-8"))
        self.assertEqual(len(re.findall(r"-?[\d.]+", street[1])), 6)      # from the street through the opened wall
        for e in probe.assets(Resource(out))[0]:
            if e.get("look"):
                self.assertIn(e["look"], text)
        booted = run("boot", out, "--players", "1", "--seconds", "600", "--full")
        self.assertEqual(booted.get("errors", []), [])
        self.assertTrue(any("PROBE|-|-|measured" in line for line in booted["log"]), booted["log"][-5:])


if __name__ == "__main__":
    unittest.main()
