"""The index of the installed game: where the game is, what is read, which file wins, and who uses the answers.

The game here is a folder of empty archives, and the rows a scan would write are made up, so nothing depends on a real GTA V. The scan itself
runs on an archive built by the test and is skipped while the installed converter is older than the checkout.
"""

import gzip
import json
import os
import struct
import sys
import unittest
from pathlib import Path
from unittest import mock

from support import Temp, needs, run

sys.path.insert(0, str(Path(__file__).parent / "fixtures" / "assets"))
import files as made  # noqa: E402

from fivemforge import place, rage, util, vanilla  # noqa: E402
from fivemforge.assets.check import Checker  # noqa: E402
from fivemforge.clothing import numbers  # noqa: E402
from fivemforge.maps import models  # noqa: E402
from fivemforge.util import ForgeError, joaat  # noqa: E402

DLC = "update/x64/dlcpacks"
BOX = [-1.0, -0.5, 0.0, 1.0, 0.5, 2.0]
SCANS = {
    "common.rpf": [["m", "data/handling.meta", "<handlingName>ZZOLD</handlingName>"]],
    "x64a.rpf": [
        ["f", "models/props.rpf/zz_bench.ydr", "ydr", 100],
        ["f", "models/props.rpf/zz_bench_txd.ytd", "ytd", 200],
        ["t", "models/props.rpf/zz_bench_txd.ytd", "zz_wood", 256, 128, "DXT1", 6],
        ["a", "models/props.rpf/zz_props.ytyp", joaat("zz_bench"), "base", 32, 60.0, joaat("zz_bench_txd"), 0, 0, BOX],
        ["a", "models/props.rpf/zz_props.ytyp", joaat("zz_nobody_knows"), "time", 0, 60.0, 0, 0, 0, BOX],
        ["n", "ZZ_DOOR_BELL"],
        ["e", "models/broken.ytd", "not readable"],
    ],
    "update/update.rpf": [
        ["m", "common/data/dlclist.xml", "<Paths><Item>dlcpacks:/zznew/</Item><Item>dlcpacks:/zzlast/</Item></Paths>"],
        ["f", "x64/patch/zz_bench_txd.ytd", "ytd", 300],
        ["t", "x64/patch/zz_bench_txd.ytd", "zz_wood", 512, 256, "DXT5", 7],
    ],
    f"{DLC}/zznew/dlc.rpf": [
        ["a", "x64/zz.ytyp", joaat("zz_bench"), "base", 32, 90.0, joaat("zz_bench_txd"), 0, 0, BOX],
        ["m", "common/data/vehicles.meta", "<modelName>zzcar</modelName><modelName>hash_1234</modelName>"],
        ["m", "common/data/peds.meta", "<Name>zz_ped</Name>\n<PropsName>null</PropsName>"],
        ["m", "common/data/ai/weaponzz.meta", "<Name>WEAPON_ZZGUN</Name><Name>COMPONENT_ZZ_CLIP</Name><Name>AMMO_ZZ</Name>"],
        ["f", "x64/models/ped.rpf/mp_m_freemode_01_mp_m_zznew/jbib_000_u.ydd", "ydd", 50],
    ],
    f"{DLC}/zzlast/dlc.rpf": [["f", "x64/a.rpf/zzcar.yft", "yft", 1048576]],
    f"{DLC}/zzaddon/dlc.rpf": [["m", "common/data/vehicles.meta", "<modelName>zzaddoncar</modelName>"], ["f", "x64/zz_bench_txd.ytd", "ytd", 9]],
}


def exe(build: int) -> bytes:
    return b"MZ" + bytes(98) + b"\xbd\x04\xef\xfe\x00\x00\x01\x00" + struct.pack("<HHHH", 0, 1, 0, build) + bytes(40)


class Game(Temp):
    """An empty forge home and a pretended game; `self.read` lists the archives that were scanned."""

    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"FIVEM_FORGE_HOME": str(self.dir / "home")})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(vanilla.close)
        self.places = []
        for patch in (mock.patch.object(vanilla, "_places", lambda: iter(self.places)), mock.patch.object(rage, "batch", self.scan)):
            patch.start()
            self.addCleanup(patch.stop)
        self.game, self.read, self.broken = self.dir / "Grand Theft Auto V", [], {}

    def install(self, folder=None, executable="GTA5.exe"):
        folder = folder or self.game
        for name in SCANS:
            p = folder / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"RPF7" + name.encode())
        (folder / executable).write_bytes(exe(3889))
        return folder

    def scan(self, calls, **_):
        out = []
        for verb, archive, target, flag, game in calls:
            self.assertEqual((verb, flag), ("game-scan", "--game"))
            name = Path(archive).relative_to(game).as_posix()
            self.read.append(name)
            if name in self.broken:
                out.append({"ok": False, "error": self.broken[name]})
                continue
            Path(target).parent.mkdir(parents=True, exist_ok=True)
            with gzip.open(target, "wt", encoding="utf-8") as f:
                f.writelines(json.dumps(row) + "\n" for row in SCANS[name])
            out.append({"ok": True})
        return out

    def indexed(self):
        self.places.append(self.install())
        return run("vanilla", "index", code=0)


class Folder(Game):
    def test_no_game(self):
        r = run("vanilla", code=2)
        self.assertIn("fivemforge config gta=", r["next"])
        self.assertIsNone(vanilla.found())
        self.assertEqual(run("vanilla", "index", code=2)["next"], r["next"])

    def test_enhanced_is_not_legacy(self):
        folder = self.install(executable="GTA5_Enhanced.exe")
        self.places.append(folder)
        self.assertIsNone(vanilla.found())
        util.set_config(gta=str(folder))
        self.assertIn("Enhanced", run("vanilla", code=2)["error"])

    def test_a_wrong_setting_is_named_and_not_replaced(self):
        self.places.append(self.install())
        util.set_config(gta=str(self.dir / "nowhere"))
        r = run("vanilla", code=2)
        self.assertIn("`gta`", r["error"])
        self.assertIn("config gta=", r["fix"])

    def test_the_setting_wins_over_the_launchers(self):
        self.places.append(self.install())
        util.set_config(gta=str(self.install(self.dir / "second")))
        self.assertEqual(vanilla.folder().name, "second")

    def test_steam_libraries(self):
        library = self.dir / "library"
        self.install(library / "steamapps" / "common" / "Grand Theft Auto V")
        steam = self.dir / "steam"
        path = str(library).replace("\\", "\\\\")
        self.write("steam/steamapps/libraryfolders.vdf", f'"libraryfolders"\n{{\n "1"\n {{\n  "path"  "{path}"\n }}\n}}\n')
        mock.patch.stopall()
        with (
            mock.patch.dict(os.environ, {"FIVEM_FORGE_HOME": str(self.dir / "home"), "ProgramData": str(self.dir)}),
            mock.patch.object(vanilla, "_registry", lambda root, key, value: str(steam) if value == "SteamPath" else ""),
        ):
            self.assertEqual(vanilla.folder(), (library / "steamapps" / "common" / "Grand Theft Auto V").resolve())

    def test_epic_manifest(self):
        folder = self.install()
        self.write("Epic/EpicGamesLauncher/Data/Manifests/a.item", "not json")
        self.write("Epic/EpicGamesLauncher/Data/Manifests/b.item", json.dumps({"InstallLocation": str(folder)}))
        mock.patch.stopall()
        with (
            mock.patch.dict(os.environ, {"FIVEM_FORGE_HOME": str(self.dir / "home"), "ProgramData": str(self.dir)}),
            mock.patch.object(vanilla, "_registry", lambda *_: ""),
        ):
            self.assertIn(folder, list(vanilla._places()))

    def test_status_before_the_index(self):
        self.places.append(self.install())
        r = run("vanilla", code=0)
        self.assertEqual((r["indexed"], r["build"], r["next"]), (False, 3889, "fivemforge vanilla index"))


class Index(Game):
    def test_only_the_cache_is_written(self):
        folder = self.install()
        before = {p: (p.stat().st_size, p.stat().st_mtime_ns) for p in folder.rglob("*")}
        self.places.append(folder)
        r = run("vanilla", "index", code=0)
        self.assertEqual({p: (p.stat().st_size, p.stat().st_mtime_ns) for p in folder.rglob("*")}, before)
        self.assertEqual((r["build"], r["read_now"], r["unreadable_files"]), (3889, len(SCANS), 1))

    def test_a_second_run_reads_nothing_and_an_update_only_what_changed(self):
        self.indexed()
        self.read.clear()
        self.assertFalse(run("vanilla", "index", code=0)["changed"])
        self.assertEqual(self.read, [])
        (self.game / "update/update.rpf").write_bytes(b"RPF7 another version")
        self.assertIn("outdated", run("vanilla", code=0))
        self.assertTrue(run("vanilla", "index", code=0)["changed"])
        self.assertEqual(self.read, ["update/update.rpf"])
        self.assertEqual(len(list((self.dir / "home/cache/vanilla/scans").iterdir())), len(SCANS), "the scan of the old archive is gone")
        self.read.clear()
        run("vanilla", "index", "--rebuild", code=0)
        self.assertEqual(len(self.read), len(SCANS))

    def test_an_interrupted_run_goes_on(self):
        self.places.append(self.install())
        whole = self.scan

        def half(calls, **k):
            whole(calls[:3], **k)
            raise KeyboardInterrupt

        with mock.patch.object(rage, "batch", half), self.assertRaises(KeyboardInterrupt):
            vanilla.build_index()
        self.assertFalse(vanilla.ready())
        self.read.clear()
        run("vanilla", "index", code=0)
        self.assertEqual(len(self.read), len(SCANS) - 3)

    def test_mods_folder_is_not_the_game(self):
        folder = self.install()
        (folder / "mods/update").mkdir(parents=True)
        (folder / "mods/update/update.rpf").write_bytes(b"RPF7")
        self.assertEqual(sorted(p.relative_to(folder).as_posix() for p in vanilla.archives(folder)), sorted(SCANS))

    def test_one_broken_archive_is_named_all_broken_is_an_error(self):
        self.broken = {"x64a.rpf": "damaged"}
        self.assertEqual(self.indexed()["failed"], {"x64a.rpf": "damaged"})
        self.assertFalse(vanilla.has("ydr", "zz_bench"))
        self.broken = {name: "damaged" for name in SCANS}
        self.assertIn("damaged", run("vanilla", "index", "--rebuild", code=2)["error"])

    def test_an_old_converter_is_named(self):
        self.broken = {name: "usage: rage <verb>" for name in SCANS}
        self.places.append(self.install())
        self.assertEqual(run("vanilla", "index", code=2)["next"], "fivemforge setup rage")

    def test_an_index_in_use_is_an_error_with_a_way_out(self):
        self.places.append(self.install())
        with mock.patch.object(os, "replace", side_effect=PermissionError("in use")):
            self.assertIn("in use", run("vanilla", "index", code=2)["error"])


class Content(Game):
    def setUp(self):
        super().setUp()
        self.indexed()

    def test_the_last_one_loaded_wins(self):
        self.assertEqual(vanilla.archetype("zz_bench")["lod"], 90.0)  # pack after base
        self.assertEqual([(t["width"], t["format"]) for t in vanilla.textures("zz_bench_txd")], [(512, "DXT5")])
        self.assertEqual(vanilla.file("zz_bench_txd", "ytd")["memory"], 300)  # not the pack nobody lists

    def test_a_pack_the_game_does_not_list_is_left_out(self):
        self.assertTrue(vanilla.has("vehicle", "ZZCAR"))
        self.assertFalse(vanilla.has("vehicle", "zzaddoncar"))

    def test_names(self):
        self.assertEqual(vanilla.names(joaat("zz_bench")), [{"name": "zz_bench", "in": ["archetype", "ydr file"]}])
        for kind, name in (
            ("handling", "zzold"),
            ("ped", "zz_ped"),
            ("weapon", "weapon_zzgun"),
            ("weapon component", "component_zz_clip"),
            ("ammo", "ammo_zz"),
            ("sound", "zz_door_bell"),
        ):
            self.assertTrue(vanilla.has(kind, name), kind)
        self.assertFalse(vanilla.has("vehicle", "hash_1234"))

    def test_clothes_carry_their_folder(self):
        self.assertTrue(vanilla.has("ydd", "mp_m_freemode_01_mp_m_zznew^jbib_000_u"))
        self.assertFalse(vanilla.has("ydd", "jbib_000_u"))
        self.assertTrue(vanilla.folder_of_clothes("mp_m_freemode_01_mp_m_zznew"))
        self.assertFalse(vanilla.folder_of_clothes("mp_m_freemode_01_mp_m_zz"))

    def test_find(self):
        r = run("vanilla", "find", "zz_bench", code=0)
        self.assertEqual(r["archetype"]["size_m"], [2.0, 1.0, 2.0])
        self.assertEqual(r["archetype"]["txd"], "zz_bench_txd")
        self.assertIn("--match models/props.rpf/zz_bench.ydr", r["next"])
        self.assertEqual(run("vanilla", "find", f"0x{joaat('zz_bench'):08X}", code=0)["name"], "zz_bench")
        self.assertEqual(run("vanilla", "find", str(joaat("zz_nobody_knows")), code=0)["names"], "an archetype without a known name")
        self.assertEqual(run("vanilla", "find", "bench", "zz", "--kind", "ytd", code=0)["names"], ["zz_bench_txd: ytd"])
        self.assertEqual(run("vanilla", "find", "zz_wood", code=0)["texture_in"], ["zz_bench_txd"])
        self.assertEqual(run("vanilla", "find", "zz*car", code=0)["names"], ["zzcar: vehicle, yft"])
        self.assertIn('"', run("vanilla", "find", "jbib_000", code=0)["next"], "cmd eats a ^ outside of quotes")

    def test_find_with_wrong_input(self):
        self.assertIn("zz_bench", run("vanilla", "find", "zz_bensh", code=1)["close"])
        self.assertIn("ytd", run("vanilla", "find", "zz", "--kind", "texturedict", code=2)["fix"])
        run("vanilla", "find", code=2)
        run("vanilla", "index", "zz_bench", code=2)
        self.assertIn("data hash", run("vanilla", "find", "0x00000001", code=1)["next"])
        run("vanilla", "find", "%", code=2)

    def test_a_damaged_index_does_not_stop_other_commands(self):
        vanilla.close()
        vanilla._database().write_bytes(b"no database")
        self.assertFalse(vanilla.has("ydr", "zz_bench"))
        self.assertIsNone(models.find("zz_bench"))
        self.assertTrue(run("vanilla", "index", code=0)["changed"], "and the next run makes it again")


class Users(Game):
    def test_hash(self):
        h = f"0x{joaat('zz_bench'):08X}"
        with mock.patch("fivemforge.commands.looking.install_gamedata", side_effect=ForgeError("offline", "")):
            self.places.append(self.install())
            before = run("data", "hash", h, code=1)
            self.assertEqual(before["next"], "fivemforge vanilla index")
            run("vanilla", "index", code=0)
            self.assertEqual(run("data", "hash", h, code=0)["names"], [{"name": "zz_bench", "in": ["archetype", "ydr file"]}])
            self.assertIn("your game: vehicle", run("data", "hash", "zzcar", code=0)["known_in"])

    def test_models_of_a_map(self):
        self.assertFalse(models.known("zz_bench"))
        self.indexed()
        self.assertTrue(models.known("zz_bench") and models.known(joaat("zz_nobody_knows")))
        self.assertEqual({k: models.find("zz_bench")[k] for k in ("name", "lod", "hi")}, {"name": "zz_bench", "lod": 90, "hi": (1.0, 0.5, 2.0)})

    def test_clothes_of_a_newer_game(self):
        self.assertFalse(numbers.official("mp_m_freemode_01", "mp_m_zznew"))
        self.indexed()
        self.assertTrue(numbers.official("mp_m_freemode_01", "mp_m_zznew"))
        self.assertFalse(numbers.official("mp_m_freemode_01", ""))

    def test_asset_check_knows_what_a_name_replaces(self):
        self.indexed()
        c = Checker(Path("stream"), [Path("stream/zz_bench.ydr"), Path("stream/abc_own.ydr")], [{"type": "ydr"}] * 2)
        c.replaced()
        self.assertEqual(len(c.found), 1)
        self.assertIn("zz_bench.ydr", str(c.found[0]))

    def test_archives_of_the_game_open_without_the_setting(self):
        """Files in the game's own archives need the key of the game; where the game is, the forge finds out itself."""
        self.places.append(self.install())
        with mock.patch.object(rage, "call", return_value={}) as call:
            rage.list_archive(self.game / "common.rpf")
        self.assertEqual(call.call_args.args[-2:], ("--game", self.game.resolve()))


def box_index(ymaps: dict, ybns: dict) -> bytes:
    """A *_cache_y.dat as the game writes it."""
    rows = b"".join(struct.pack("<I32x6fI", joaat(n), *b, 0) for n, b in ymaps.items())
    solid = b"".join(struct.pack("<I6fI", joaat(n), *b, 0) for n, b in ybns.items())
    modules = b"".join(b"<module>\n" + n + b"\n" + struct.pack("<I", len(d)) + d for n, d in ((b"fwMapDataStore", rows), (b"BoundsStore", solid)))
    return b"[VERSION]\n46\n" + bytes(100) + b"<fileDates>\n1 2\n</fileDates>\n" + modules + b"</module>\n"


class Place(Game):
    def test_the_index_of_the_game(self):
        ymaps, ybns = place.read_cache(box_index({"zz_bar": (1, 2, 3, 4, 5, 6)}, {"zz_floor": (-1, -2, -3, 1, 2, 3), "zz_roof": (0, 0, 9, 1, 1, 10)}))
        self.assertEqual(ymaps, {joaat("zz_bar"): (1, 2, 3, 4, 5, 6)})
        self.assertEqual(ybns[joaat("zz_roof")], (0, 0, 9, 1, 1, 10))
        with self.assertRaises(ForgeError):
            place.read_cache(b"[VERSION]\n47\n")

    def test_free_room_below(self):
        self.assertEqual(place.gaps([(-50, -40), (-45, -30), (-29, -28), (10, 12), (30, 31)], 12), [[-28, 10], [-190.0, -50]])

    def test_what_takes_the_whole_index_is_asked_once(self):
        """Reading all archetypes from a cold hard disk took minutes, at every lookup."""
        asked, data = [], self.write("gta5_cache_y.dat", "")
        data.write_bytes(box_index({"zz_bar": (1, 2, 3, 4, 5, 6)}, {"zz_bar": (0, 0, 0, 1, 1, 1)}))
        rows = {"cache": [("common.rpf/gta5_cache_y.dat",)], "'mlo'": [("zz_bar",), (None,)], "SELECT name, hash": [("zz_bar", joaat("zz_bar"))]}

        def ask(sql, *_):
            asked.append(sql)
            return next((r for part, r in rows.items() if part in sql), [])

        self.addCleanup(place._boxes.cache_clear)
        with mock.patch.object(vanilla, "_ask", ask), mock.patch.object(place, "fetch", lambda ats: dict.fromkeys(ats, data)):
            self.assertEqual(place._boxes(place._home())["interiors"], ["zz_bar"])
            self.assertEqual(len([q for q in asked if "archetypes" in q]), 1)
            asked.clear()
            place._boxes.cache_clear()
            self.assertEqual(place._boxes(place._home())["ybn"], {"zz_bar": [0, 0, 0, 1, 1, 1]})
        self.assertFalse([q for q in asked if "FROM files" in q or "archetypes" in q], "the second lookup reads the small file")

    def test_input(self):
        self.assertIn("which place", run("vanilla", "at", "door", code=2)["error"])
        self.assertIn("where to", run("vanilla", "icons", "prop_a", code=2)["error"])
        self.assertIn("no model", run("vanilla", "icons", "../a=prop_a", "--out", self.dir / "icons", code=2)["error"])
        self.assertIn("no folder", run("vanilla", "icons", "prop_a", "--out", self.dir / "a.png", code=2)["error"])
        self.assertIn("64 at a time", run("vanilla", "icons", *(f"prop_{i}" for i in range(65)), "--out", self.dir / "icons", code=2)["fix"])
        self.assertEqual(run("vanilla", "at", "1", "2", code=2)["next"], "fivemforge vanilla index")
        self.indexed()
        self.assertIn("--rebuild", run("vanilla", "at", "1", "2", code=2)["next"], "this game has no box index")


@needs("rage")
class Inside(Temp):
    def test_an_interior_and_what_stands_in_it(self):
        """The collision of an interior has its own zero, so the ground is right only when it is moved and turned with the interior."""
        spec = {"name": "zz_shop", "at": [500, 600, 30], "heading": 90, "outside": {"wall": "brick"}, "rooms": {"shop": {"at": [0, 0], "size": [8, 4]}}}
        self.write("shop.json", json.dumps(spec))
        run("map", "mlo", self.dir / "shop.json", "--out", self.dir / "shop", code=0)
        self.write("map.json", json.dumps({"name": "zz_yard", "objects": [{"model": "prop_table_03", "at": [498, 604, 30], "heading": 45}]}))
        run("map", "build", self.dir / "map.json", "--out", self.dir / "yard", code=0)
        files = {p.name: p for p in self.dir.glob("*/stream/*")}
        far, near = [-1, -1, -1, 9, 5, 5], [480, 580, 20, 520, 620, 40]
        found = {"ymap": {"zz_shop_milo_": near, "zz_yard": near, "hei_zz_yard": near}, "ybn": {"zz_shop": far}, "interiors": ["zz_shop"]}
        files["hei_zz_yard.ymap"] = files["zz_yard.ymap"]
        with (
            mock.patch.object(vanilla, "ready", lambda: True),
            mock.patch.object(vanilla, "_ask", lambda *a: []),
            mock.patch.object(place, "_boxes", lambda _: found),
            mock.patch.object(place, "extract", lambda kind, names: {n: files[f"{n}.{kind}"] for n in names}),
            mock.patch.object(vanilla, "archetype", lambda h: {"name": "zz_shop", "kind": "mlo", "lo": [0] * 3, "hi": [0] * 3, "lod": 1, "flags": 0}),
        ):
            inside = run("vanilla", "at", "498", "604", "31", "--limit", "5", code=0)
            outside = run("vanilla", "at", "502", "604", "31", "table", code=0)
        self.assertEqual(inside["ground"], 30.0)
        rows = [dict(zip(inside["objects"]["columns"], r)) for r in inside["objects"]["rows"]]
        self.assertEqual([r["kind"] for r in rows][:1], ["interior"])
        table = next(r for r in rows if r["model"] == "prop_table_03")
        self.assertEqual((table["heading"], table["at"], table["ymap"]), (45.0, [498, 604, 30], "hei_zz_yard"), "the plain copy is not the one that is loaded")
        self.assertIsNone(outside["ground"], "heading 90 turns the room to the west")
        self.assertEqual(outside["objects"]["total"], 1)


@needs("rage")
class Scan(Temp):
    def test_rows_of_an_archive(self):
        source = self.dir / "game" / "x64a.rpf"
        source.parent.mkdir()
        texts = made.rpf({"handling.meta": b"<handlingName>ZZ</handlingName>"})
        source.write_bytes(
            made.rpf(
                {
                    "data": {"vehicles.meta": b"<modelName>zzcar</modelName>"},
                    "levels": {"inner.rpf": texts},
                    "broken.ytd": made.rsc7(13, body=b"\xff" * 64),
                }
            )
        )
        out = self.dir / "rows.gz"
        try:
            rage.call("game-scan", source, out, "--game", source.parent)
        except ForgeError as e:
            if "usage" in str(e):
                self.skipTest("the installed converter is older than this checkout: fivemforge setup rage")
            raise
        rows = [json.loads(line) for line in gzip.open(out, "rt", encoding="utf-8")]
        self.assertIn(["m", "data/vehicles.meta", "<modelName>zzcar</modelName>"], rows)
        self.assertIn("levels/inner.rpf/handling.meta", [r[1] for r in rows if r[0] == "m"])
        self.assertIn(["f", "broken.ytd", "ytd", 256 * 1024], [r[:4] for r in rows if r[0] == "f"])
        self.assertEqual([r[1] for r in rows if r[0] == "e"], ["broken.ytd"], "named, and the rest is read all the same")
        self.assertFalse(list(self.dir.glob("*.part")))


if __name__ == "__main__":
    unittest.main()
