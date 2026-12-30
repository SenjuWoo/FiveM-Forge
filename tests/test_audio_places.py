"""Sounds of places: rooms and doors of an interior, zones and points, sirens, the lines for a script, sounds out of banks."""
import json
import math
import shutil
import struct
from pathlib import Path

from support import Temp, needs, run

from fivemforge import rage
from fivemforge.audio import extract, occlusion, places, rel, rooms, sirens
from fivemforge.audio.base import key
from fivemforge.maps import meta
from fivemforge.resources import Resource
from fivemforge.util import joaat
from fivemforge.vehicles import metas


def tone(path, seconds=0.5, hz=440, level=0.4, rate=32000):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = b"".join(struct.pack("<h", int(32000 * level * math.sin(6.2832 * hz * i / rate))) for i in range(int(seconds * rate)))
    path.write_bytes(b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) + b"data" + struct.pack("<I", len(data)) + data)
    return path


def mlo(names, links, doors=(), size=(6.0, 5.0, 3.0)):
    """Rooms by name, the first is the world outside; links are (from, to[, flags]); doors: numbers of links with a door in them."""
    made = [meta.new("CMloRoomDef", name=n, bbMin=(0.0, 0.0, 0.0), bbMax=size) for n in names]
    things = [meta.new("CEntityDef", archetypeName="abc_door", position=(1.0, 0.0, 0.0), lodDist=30.0) for _ in doors]
    portals = [meta.new("CMloPortalDef", roomFrom=a, roomTo=b, flags=(flags or [0])[0], corners=[(0.0, 0.0, 0.0), (0.0, 0.0, 2.0), (1.0, 0.0, 2.0), (1.0, 0.0, 0.0)],
                        attachedObjects=[list(doors).index(i)] if i in doors else []) for i, (a, b, *flags) in enumerate(links)]
    return meta.new("CMloArchetypeDef", name="abc_bar", assetName="abc_bar", textureDictionary="abc_bar", bbMin=(0.0, 0.0, 0.0), bbMax=size, rooms=made, portals=portals, entities=things)


class Occlusion(Temp):
    def test_the_number_of_a_shop_of_the_game(self):
        self.assertEqual(occlusion.number("v_shop_247", (27.248524, -1343.679, 28.49696)), 1690616543)
        self.assertNotEqual(occlusion.number("v_shop_247", (27.26, -1343.679, 28.49696)), 1690616543)

    def test_ways_through_doors(self):
        a = mlo(["limbo", "bar", "store", "alone"], [(0, 1), (1, 2), (1, 2, 4)], doors=(1,))
        made = occlusion.build(a, (10.0, 20.0, 30.0))
        self.assertEqual(made["portals"], 4, "each doorway from both sides; a mirror is no doorway")
        self.assertEqual(made["doors"], 2)
        found = occlusion.paths(occlusion.links(a["portals"], 4), 4)
        self.assertIn((0, 1, 1), found)
        self.assertNotIn((0, 2, 1), found)
        self.assertEqual(found[0, 2, 2], [((1, 2, 1), 0)], "from the street into the store only through the bar")
        self.assertFalse([k for k in found if 3 in k[:2]], "nobody hears a room without a doorway")


@needs("rage")
class Rooms(Temp):
    def setUp(self):
        super().setUp()
        self.res = self.resource("abc_bar", {}, "this_is_a_map 'yes'\nfile 'stream/abc_bar.ytyp'\ndata_file 'DLC_ITYP_REQUEST' 'stream/abc_bar.ytyp'")
        (self.res / "stream").mkdir()
        self.place((100.0, 200.0, 30.0), ["limbo", "abc_bar", "abc_hall", "Back Office"])

    def binary(self, m, name):
        rage.to_bin(self.write(f"xml/{name}.xml", meta.to_xml(m)), self.res / "stream" / name)

    def place(self, at, names):
        self.binary(meta.new("CMapTypes", name="abc_bar", archetypes=[mlo(names, [(0, 1), (1, 2), (2, 3)], doors=(0,))]), "abc_bar.ytyp")
        one = meta.new("CMloInstanceDef", archetypeName="abc_bar", position=at, lodDist=100.0, lodLevel="LODTYPES_DEPTH_ORPHANHD")
        self.binary(meta.new("CMapData", name="abc_bar_milo_", entities=[one]), "abc_bar_milo_.ymap")

    def test_echo_and_doors_and_a_move(self):
        got = run("audio", "room", self.res, "--set", "Back Office=dry", code=0)
        self.assertEqual({r["room"]: r["sounds_like"] for r in got["rooms"]["items"]}, {"abc_bar": "office", "abc_hall": "hall", "Back Office": "dry"})
        number = occlusion.number("abc_bar", (100.0, 200.0, 30.0))
        self.assertTrue((self.res / f"stream/{number}.ymt").is_file())
        self.assertEqual(got["sound_ways"][0]["doorways"], 3)
        have = {n: (k, b) for n, k, b in rel.items(self.res / "data/abc_bar_rooms.dat151.rel")}
        settings = have[joaat("abc_bar")]
        self.assertEqual((settings[0], len(rel.hashes(settings[1], 12))), (rel.INTERIOR, 3))
        self.assertEqual([f for f in run("check", self.res, code=None)["findings"] if f["rule"].startswith("AUDIO")], [])
        self.assertEqual(run("audio", "check", self.res, code=0)["findings"], [])
        # the interior moves and gets another room: both files are out of date, and one command repairs them
        self.place((100.0, 200.0, 31.0), ["limbo", "abc_bar", "abc_hall", "cellar"])
        rules = {f[0] for f in rooms.findings(Resource(self.res))}
        self.assertEqual(rules, {"AUDIO-ROOM", "AUDIO-OCCLUSION"})
        run("audio", "room", self.res, "--set", "cellar=garage", code=0)
        self.assertEqual(json.loads((self.res / ".fivemforge.json").read_text("utf-8"))["rooms"]["each"], {"cellar": "garage"})
        self.assertFalse((self.res / f"stream/{number}.ymt").exists())
        self.assertEqual(rooms.findings(Resource(self.res)), [])

    def test_refusals_change_nothing(self):
        for more, word in ((["--like", "cathedral"], "cathedral"), (["--set", "kitchen=shop"], "kitchen"), (["--set", "kitchen"], "room=kind")):
            with self.subTest(more):
                got = run("audio", "room", self.res, *more, code=2)
                self.assertIn(word, got["error"] + got["fix"])
        self.assertFalse((self.res / "data").exists())
        plain = self.resource("plain", {"client.lua": "print(1)"})
        self.assertIn("interior", run("audio", "room", plain, code=2)["error"])


@needs("rage")
class Places(Temp):
    def setUp(self):
        super().setUp()
        for n, hz in (("waves_loop", 200), ("gull_1", 900), ("gull_2", 1000), ("hum_loop", 120)):
            tone(self.dir / f"wav/{n}.wav", hz=hz)
        self.res = self.dir / "harbour"

    def wav(self, *names):
        return [self.dir / f"wav/{n}.wav" for n in names]

    def test_a_zone_and_a_point_and_away_again(self):
        got = run("audio", "zone", self.res, *self.wav("waves_loop", "gull_1", "gull_2"), "--name", "pier", "--at", "vector3(-1850.25, -1248.5, 8.6)", "--size", "80x60x20", "--every", "10-30",
                  "--hours", "21-5", "--turn", "-30", code=0)
        self.assertEqual({n: r["plays"] for n, r in got["sounds"].items()}, {"waves": "always", "gull": "every 10 to 30 s"})
        run("audio", "emitter", self.res, *self.wav("hum_loop"), "--at", "10,20,30", "--distance", "8", code=0)
        have = {n: (k, b) for n, k, b in rel.items(self.res / "data/harbour_places.dat151.rel")}
        self.assertEqual(len(rel.hashes(have[joaat("ambient_zone_list")][1], 0)), 2)
        rule = have[joaat("harbour_pier_gull_rule")][1]
        self.assertEqual(rel.rule_sound(rule), joaat("harbour_pier_gull"))
        self.assertEqual([r["name"] for r in run("audio", "zone", self.res, code=0)["places"]["items"]], ["pier", "hum"])
        self.assertEqual(run("check", self.res, code=0)["findings"], [])
        checked = run("audio", "check", self.res, code=0)
        self.assertEqual((checked["findings"], checked["samples"]), ([], 4))
        run("audio", "zone", self.res, "--name", "pier", "--remove", code=0)
        self.assertEqual(sorted(p.stem for p in self.res.rglob("*.awc")), ["harbour_hum"])
        self.assertEqual(run("audio", "check", self.res, code=0)["findings"], [])
        run("audio", "emitter", self.res, "hum", "--remove", code=0)
        self.assertEqual([p.name for p in self.res.rglob("*") if p.suffix in (".awc", ".rel", ".lua") and p.name != "fxmanifest.lua"], [])
        self.assertNotRegex((self.res / "fxmanifest.lua").read_text("utf-8"), r"data_file|client_script|\.rel")

    def test_a_broken_link_is_found(self):
        run("audio", "emitter", self.res, *self.wav("hum_loop"), "--at", "10,20,30", code=0)
        self.assertEqual(places.follow(Resource(self.res), {joaat("harbour_hum_hum")}), [])
        self.assertEqual([f[0] for f in places.follow(Resource(self.res), set())], ["AUDIO-PLACE"])

    def test_wrong_input(self):
        hum = self.wav("hum_loop")
        for argv, word in ((["zone", self.res, *hum, "--at", "1,2,3"], "--size"), (["emitter", self.res, *hum], "--at"), (["emitter", self.res, *hum, "--at", "1,2"], "3 numbers"),
                           (["emitter", self.res, *self.wav("gull_1"), "--at", "1,2,3"], "--every"), (["emitter", self.res, *hum, "--at", "1,2,99999"], "outside the world"),
                           (["zone", self.res, *hum, "--at", "1,2,3", "--size", "0,5,5"], "1 to 2000"), (["emitter", self.res, *hum, "--at", "1,2,3", "--hours", "21-40"], "0 to 24"),
                           (["emitter", self.res, *self.wav("gull_1"), "--at", "1,2,3", "--every", "30-10"], "shorter"), (["zone", self.res, "--name", "x", "--remove"], "no place")):
            with self.subTest(argv[3:]):
                got = run("audio", *argv, code=2)
                self.assertIn(word, got["error"] + got["fix"])
        self.assertFalse(self.res.exists(), "a refused call leaves nothing behind")
        self.assertIn("new speakers", run("audio", "emitter", self.res, "RADIO_02_POP", "--at", "1,2,3", code=2)["next"])


@needs("rage")
class Siren(Temp):
    def setUp(self):
        super().setUp()
        row = {"modelName": "patrol", "txdName": "patrol", "handlingId": "PATROL", "gameName": "PATROL", "audioNameHash": "police3", "flags": "FLAG_LAW_ENFORCEMENT"}
        self.res = self.resource("patrol", {"vehicles.meta": metas.document("CVehicleModelInfo__InitDataList", {"residentTxd": "vehshare", "InitDatas": [row]})},
                                 "files { 'vehicles.meta' }\ndata_file 'VEHICLE_METADATA_FILE' 'vehicles.meta'")
        self.slow, self.yelp = tone(self.dir / "wav/slow.wav"), tone(self.dir / "wav/yelp.wav", hz=700)

    def test_two_tones_the_rest_of_the_game(self):
        got = run("audio", "siren", self.res, self.slow, self.yelp, code=0)
        self.assertEqual((sorted(got["tones"]), got["engine_doors_and_rest_from"]), (["fast", "slow"], "police3"))
        self.assertIn("<audioNameHash>patrol_siren</audioNameHash>", (self.res / "vehicles.meta").read_text("utf-8"))
        d = extract.Definitions(self.res / "data/patrol_siren_sounds.dat54.rel")
        tones = d.set_of(joaat("patrol_siren_set"))
        self.assertEqual((tones[joaat("slow")], tones[joaat("fast")], tones[joaat("horn")]), (joaat("patrol_siren_slow"), joaat("patrol_siren_fast"), key(sirens.SHARED["horn"])))
        car = next(b for _, k, b in rel.items(self.res / "data/patrol_siren_game.dat151.rel") if k == rel.CAR)
        self.assertEqual(rel.siren_set(car), joaat("patrol_siren_set"))
        self.assertEqual(run("audio", "check", self.res, code=0)["findings"], [])
        again = run("audio", "siren", self.res, self.slow, code=0)  # the engine it had is remembered
        self.assertEqual((again["engine_doors_and_rest_from"], again["changed"]), ("police3", []))
        (self.res / "data/patrol_siren_sounds.dat54.rel").unlink()
        self.assertIn("AUDIO-SIREN", {f["rule"] for f in run("check", self.res, "--full", code=1)["findings"]})

    def test_wrong_input(self):
        got = run("audio", "siren", self.res, tone(self.dir / "wav/melody.wav"), code=2)
        self.assertIn("slow.wav", got["fix"])
        self.assertIn("slow.wav", run("audio", "siren", self.res, code=2)["fix"])
        self.assertIn("patrol", run("audio", "siren", self.res, self.slow, "--car", "patroll", code=2)["fix"])
        text = (self.res / "vehicles.meta").read_text("utf-8")
        (self.res / "vehicles.meta").write_text(text.replace("police3", "own_v8"), "utf-8", newline="\n")
        self.assertIn("--like", run("audio", "siren", self.res, self.slow, code=2)["fix"])
        self.assertFalse(list(self.res.rglob("*.awc")))


class Lines(Temp):
    def test_what_to_write_into_a_script(self):
        for thing, word in ((["RADIO_02_POP"], "exports['my_speakers']:play('RADIO_02_POP'"), ([tone(self.dir / "ding.wav")], "playAt('ding'"), (["https://example.com/a.mp3"], "setSpeaker")):
            with self.subTest(thing):
                self.assertIn(word, "\n".join(run("audio", "play", *thing, code=0)["lines"]))

    @needs("gamedata")
    def test_a_sound_that_does_not_exist(self):
        self.assertIn("nothing called", run("audio", "play", "no_such_thing_here", code=2)["error"])

    @needs("rage")
    def test_a_resource_and_its_sounds_as_files(self):
        res = self.dir / "shop_sounds"
        run("audio", "sounds", tone(self.dir / "bell.wav"), tone(self.dir / "hum_loop.wav"), "--out", res, code=0)
        self.assertIn("exports['shop_sounds']:playAt('bell'", run("audio", "play", res, code=0)["lines"][0])
        self.assertIn("loopAt('hum'", run("audio", "play", res, "hum", code=0)["lines"][0])
        got = run("audio", "extract", res, "--out", self.dir / "wav", code=0)
        self.assertEqual(sorted(p.name for p in (self.dir / "wav").iterdir()), ["bell.wav", "hum_loop.wav"], got)
        shutil.copy(self.dir / "bell.wav", self.dir / "wav/own.wav")
        self.assertIn("--out", run("audio", "extract", res, code=2)["fix"])
        self.assertIn("no .awc", run("audio", "extract", Path(self.dir / "wav"), "--out", self.dir / "x", code=2)["error"])
