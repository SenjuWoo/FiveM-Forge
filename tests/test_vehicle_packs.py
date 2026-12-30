"""Vehicles that somebody else made: single-player packs with their sounds, folders with many cars, both editions."""

import json
import shutil
import struct
import sys
import unittest
from pathlib import Path

from support import FIXTURES, needs, run
from test_vehicle_models import OneCar
from test_vehicles import kit

from fivemforge.resources import Resource
from fivemforge.util import dumps, joaat
from fivemforge.vehicles import data, metas, siren
from fivemforge.vehicles.fleet import Fleet


def single_player(folder: Path, source: Path, sounds: dict | None = None) -> Path:
    """The files of a car as a mod site ships them for single player: dlc.rpf with archives inside it."""
    sys.path.insert(0, str(FIXTURES / "assets"))
    from files import rpf

    init = {
        **{k: v for k, v in data.model("adder").items() if k not in data.EXTRA},
        "modelName": "viper",
        "txdName": "viper",
        "handlingId": "viper",
        "gameName": "VIPERSP",
        "vehicleMakeName": "ACME",
    }
    own = {"!": "CHandlingData", **{k: v for k, v in data.handling("ADDER").items() if k != "!"}, "handlingName": "viper", "fMass=": "1500.0"}
    look = {
        "modelName": "viper",
        "colors": [{"indices#char": "27 27 0 156", "liveries": []}],
        "kits": ["187_viper_modkit"],
        "windowsWithExposedEdges": "",
        "plateProbabilities": {"Probabilities": []},
        "lightSettings=": "1",
        "sirenSettings=": "1",
    }
    lights = siren.settings("viper sirens", {1: (-0.5, 0, 1)}, "steady", ["red"], 1)
    texts = {"VIPERSP": "Viper SRT", "ACME": "Acme", "VIPER_WING": "Big Wing"}
    pairs, body, head = b"", b"", 16 + 8 * len(texts)
    for key in sorted(texts, key=joaat):
        pairs += struct.pack("<II", joaat(key), head + len(body))
        body += texts[key].encode() + b"\0"
    gxt = b"2TXG" + struct.pack("<I", len(texts)) + pairs + b"2TXG" + struct.pack("<I", head + len(body)) + body
    model = {f.name.replace(source.name, "viper"): f.read_bytes() for f in (source / "stream").iterdir()}
    common = {
        "handling.meta": metas.document("CHandlingDataMgr", {"HandlingData": [own]}),
        "vehicles.meta": metas.document(
            "CVehicleModelInfo__InitDataList",
            {"residentTxd": "vehshare", "residentAnims": [], "InitDatas": [init], "txdRelationships": [{"parent": "vehshare", "child": "viper"}]},
        ),
        "carcols.meta": metas.document("CVehicleModelInfoVarGlobal", {"Kits": [kit("187_viper_modkit", 187, "viper_wing")], "Sirens": [lights]}),
        "carvariations.meta": metas.document("CVehicleModelInfoVariation", {"variationData": [look]}),
    }
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "dlc.rpf").write_bytes(
        rpf(
            {
                "content.xml": b"<x/>",
                "common": {"data": {k: v.encode() for k, v in common.items()}},
                "x64": {
                    "audio": sounds or {},
                    "vehicles.rpf": rpf(model),
                    "mods.rpf": rpf({"viper_wing.yft": model["viper.yft"]}),
                    "data": {"lang": {"americandlc.rpf": rpf({"global.gxt2": gxt})}},
                },
            }
        )
    )
    return folder / "dlc.rpf"


@needs("rage", "blender", "texconv")
class Packs(OneCar):
    def test_force_leaves_nothing_of_the_earlier_version(self):
        car = self.copy()
        self.assertTrue((car / "data/carcols.meta").is_file())
        shutil.copytree(self.car / "stream", self.dir / "source")
        r = run("vehicle", "new", "abc_cop", self.dir / "source/abc_cop.yft", "--like", "sultan", "--out", car.parent, "--force", code=0)
        self.assertIn("data/carcols.meta", str(r["notes"]))
        self.assertFalse((car / "data/carcols.meta").exists())
        self.assertEqual(run("vehicle", "check", car, code=0)["findings"], [])

    def test_a_single_player_pack_becomes_a_resource(self):
        r = run("vehicle", "new", "srt", single_player(self.dir / "mod", self.car), "--out", self.dir / "resources", code=0)
        car = self.dir / "resources/srt"
        self.assertEqual(r["vehicle"]["label"], "Viper SRT")
        self.assertEqual({p.name for p in (car / "stream").iterdir()}, {"srt.yft", "srt_hi.yft", "srt.ytd", "srt_wing.yft"})
        fleet = Fleet([Resource(car)])
        self.assertGreater(fleet.kits[0].id, 999)
        self.assertIn("Big Wing", (car / "client/names.lua").read_text("utf-8"))
        self.assertIn("sounds like bullet", dumps(r["notes"]))
        self.assertEqual(run("vehicle", "check", car, code=0)["findings"], [])
        self.assertEqual(json.loads(dumps(run("vehicle", "handling", car, "mass", code=0)))["fields"]["fMass"]["value"], "1500.0")

    def test_its_own_engine_sound_comes_along(self):
        sys.path.insert(0, str(FIXTURES / "assets"))
        from files import rpf

        sounds = {
            "viper_game.dat151.rel": b"rel" + struct.pack("<I", joaat("viper")),
            "viper_sounds.dat54.rel": b"rel",
            "sfx": {"dlc_viper.rpf": rpf({"viper.awc": b"ADAT", "viper_npc.awc": b"ADAT"})},
        }
        r = run("vehicle", "new", "srt", single_player(self.dir / "mod", self.car, sounds), "--out", self.dir / "resources", code=0)
        car = self.dir / "resources/srt"
        self.assertEqual(r["vehicle"]["sound"], "viper")
        self.assertEqual(
            {p.relative_to(car / "audio").as_posix() for p in (car / "audio").rglob("*") if p.is_file()},
            {"viper_game.dat151.rel", "viper_sounds.dat54.rel", "sfx/dlc_viper/viper.awc", "sfx/dlc_viper/viper_npc.awc"},
        )
        text = (car / "fxmanifest.lua").read_text("utf-8")
        for line in (
            "data_file 'AUDIO_GAMEDATA' 'audio/viper_game.dat'",
            "data_file 'AUDIO_SOUNDDATA' 'audio/viper_sounds.dat'",
            "data_file 'AUDIO_WAVEPACK' 'audio/sfx/dlc_viper'",
        ):
            self.assertEqual(text.count(line), 1, text)
        self.assertNotIn("VEHICLE-AUDIO", {f["rule"] for f in run("vehicle", "check", car, code=0)["findings"]})

    def test_both_editions(self):
        r = run(
            "vehicle",
            "new",
            "abc_both",
            self.car / "stream/abc_cop.yft",
            "--like",
            "police3",
            "--edition",
            "both",
            "--out",
            self.dir / "resources",
            code=0,
        )
        car = self.dir / "resources/abc_both"
        self.assertEqual(
            {p.name for p in (car / "stream").iterdir()}, {p.name for p in (car / "stream_enhanced").iterdir() if p.suffix != ".json"}, r
        )
        self.assertEqual([f for f in run("check", car, "--edition", "both", code=0)["findings"] if f["level"] != "info"], [])

    def test_enhanced_files_become_legacy(self):
        run(
            "vehicle", "new", "abc_both", self.car / "stream/abc_cop.yft", "--like", "police3", "--edition", "both", "--out", self.dir / "one", code=0
        )
        shutil.copytree(self.dir / "one/abc_both/stream_enhanced", self.dir / "files")
        run("vehicle", "new", "abc_back", self.dir / "files", "--like", "police3", "--out", self.dir / "two", code=0)
        self.assertEqual(run("vehicle", "check", self.dir / "two/abc_back", code=0)["findings"], [])

    def test_neighbours_of_a_model_file_stay_where_they_are(self):
        """A .yft out of a folder with many cars took every file of that folder along."""
        folder = self.dir / "game"
        shutil.copytree(self.car / "stream", folder)
        for name in ("abc_cop_wing.yft", "abc_cop2.yft", "other.yft", "other.ytd", "vehshare.ytd"):
            shutil.copy(folder / "abc_cop.yft", folder / name)
        r = run("vehicle", "new", "abc_mine", folder / "abc_cop.yft", "--like", "police3", "--out", self.dir / "resources", code=0)
        self.assertEqual(
            {p.name for p in (self.dir / "resources/abc_mine/stream").rglob("*.y*")},
            {"abc_mine.yft", "abc_mine_hi.yft", "abc_mine.ytd", "abc_cop_wing.yft"},
        )
        self.assertIn("4 other files", dumps(r["notes"]))

    def test_only_the_sounds_of_the_car_come_along(self):
        sys.path.insert(0, str(FIXTURES / "assets"))
        from files import rpf

        sounds = {
            "viper_game.dat151.rel": b"rel" + struct.pack("<I", joaat("viper")),
            "viper_sounds.dat54.rel": b"rel" + struct.pack("<I", joaat("dlc_street/v10")),
            "truck_game.dat151.rel": b"rel" + struct.pack("<I", joaat("truck")),
            "truck_sounds.dat54.rel": b"rel",
            "sfx": {"dlc_street.rpf": rpf({"v10.awc": b"ADAT", "horn.awc": b"ADAT"})},
        }
        source = single_player(self.dir / "mod", self.car, sounds)
        r = run("vehicle", "new", "srt", source, "--out", self.dir / "resources", code=0)
        audio = self.dir / "resources/srt/audio"
        self.assertEqual(
            {p.relative_to(audio).as_posix() for p in audio.rglob("*") if p.is_file()},
            {"viper_game.dat151.rel", "viper_sounds.dat54.rel", "sfx/dlc_street/v10.awc"},
        )
        self.assertIn("3 sound files", dumps(r["notes"]))
        self.assertIn("'audio/sfx/dlc_street'", (self.dir / "resources/srt/fxmanifest.lua").read_text("utf-8"))
        run("vehicle", "new", "srt", source, "--out", self.dir / "resources", "--all-audio", "--force", code=0)
        self.assertEqual(sum(p.is_file() for p in audio.rglob("*")), 6)

    def test_an_existing_folder_is_kept(self):
        car = self.copy()
        run("vehicle", "new", "abc_cop", self.car / "stream/abc_cop.yft", "--like", "police3", "--out", self.dir / "resources", code=2)
        self.assertTrue((car / "stream/abc_cop.yft").is_file())


if __name__ == "__main__":
    unittest.main()
