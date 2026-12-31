"""asset, texture, the converter behind them, and the STREAM-* rules. Every game file here is made from the XML in fixtures/assets."""

import json
import re
import shutil
import sys
import unittest
import zlib
from pathlib import Path

from support import FIXTURES, ROOT, Temp, needs, run
from test_weapons import glb

sys.path.insert(0, str(FIXTURES / "assets"))
import files  # noqa: E402

from fivemforge import rage  # noqa: E402
from fivemforge.assets import images, show  # noqa: E402
from fivemforge.clothing import images as pixels, rsc  # noqa: E402
from fivemforge.lint import streams  # noqa: E402
from fivemforge.util import ForgeError, joaat  # noqa: E402

HERE = FIXTURES / "assets"
MANIFEST = "fx_version 'cerulean'\ngame 'gta5'\nversion '1.0.0'\n"


def size(answer) -> int:
    return len(json.dumps(answer, separators=(",", ":")))


class Built(Temp):
    """Builds game files from the fixtures, with small textures made here."""

    def crate(self, out, name="abc_crate", change=lambda text: text, gen9=False, picture=(64, 64)):
        source = self.dir / "source" / out.parent.name
        source.mkdir(parents=True, exist_ok=True)
        text = (HERE / "abc_crate.ydr.xml").read_text(encoding="utf-8").replace("abc_crate", name)
        (source / f"{name}.ydr.xml").write_text(change(text), encoding="utf-8")
        files.dds(source / name / f"{name}_d.dds", *picture)
        out.parent.mkdir(parents=True, exist_ok=True)
        rage.to_bin(source / f"{name}.ydr.xml", out, gen9=gen9)
        return out

    def room(self, name="abc_room"):
        """A small interior: shell, crate, collision, types and map."""
        home = self.dir / name
        stream = home / "stream"
        self.crate(stream / "abc_crate.ydr")
        self.crate(stream / "abc_shell.ydr", "abc_shell")
        for f in ("abc_room.ybn", "abc_room.ytyp", "abc_room_map.ymap"):
            rage.to_bin(HERE / f"{f}.xml", stream / f)
        self.write(f"{name}/fxmanifest.lua", MANIFEST + "this_is_a_map 'yes'\ndata_file 'DLC_ITYP_REQUEST' 'stream/abc_room.ytyp'\n")
        return home

    def ytd(self, out, *textures, gen9=False):
        """textures: (name, width, height, mips, format)"""
        folder = self.dir / "dds" / out.name
        shutil.rmtree(folder, ignore_errors=True)
        for name, w, h, mips, fmt in textures:
            files.dds(folder / f"{name}.dds", w, h, mips, fmt)
        out.parent.mkdir(parents=True, exist_ok=True)
        rage.set_textures(None, out, folder, gen9=gen9)
        return out


class Frame(unittest.TestCase):
    def test_the_frame_of_models_agrees_with_the_games_own_cars(self):
        bones = json.loads((ROOT / "src/fivemforge/knowledge/data/vehicle_skeleton.json").read_text(encoding="utf-8"))["kinds"]["car"]["bones"]
        said = show.axes(([-1.0, -2.4, -0.5], [1.0, 2.4, 0.9]))
        self.assertLess(bones["wheel_lf"][1], 0, "left is -X")
        self.assertGreater(bones["wheel_rf"][1], 0, "right is +X")
        self.assertGreater(bones["wheel_lf"][3], bones["wheel_lr"][3], "the front is where Y grows")
        self.assertEqual(said["wheel_sides"], "-X (left) and +X (right)")
        self.assertIn("+Y front", said["frame"])
        self.assertEqual(said["longest_axis"], "Y")
        guide = (ROOT / "src/fivemforge/knowledge/guides/assets.md").read_text(encoding="utf-8")
        self.assertIn("`+Y` front and length", guide)


@needs("rage")
class Info(Built):
    def test_model(self):
        r = run("asset", "info", self.crate(self.dir / "abc_crate.ydr"), code=0)
        self.assertEqual((r["type"], r["edition"]), ("ydr", "legacy"))
        text = json.dumps(r)
        for fact in ("abc_crate_d 64x64 BC1", "default", "12"):
            self.assertIn(fact, text)
        self.assertLess(size(r), 3000)

    def test_bounds_centre_and_axis_meanings_for_placement(self):
        crate = self.crate(self.dir / "abc_crate.ydr")
        r = run("asset", "info", crate, code=0)
        m = r["models"]["items"][0]
        self.assertEqual(m["bounds_m"], {
            "min": [-0.4, -0.4, 0.0], "max": [0.4, 0.4, 0.8],
            "centre": [0.0, 0.0, 0.4], "size_m": [0.8, 0.8, 0.8],
        })
        self.assertEqual(m["axes"]["extent_m"], {"X": 0.8, "Y": 0.8, "Z": 0.8})
        self.assertEqual((m["axes"]["top_face"], m["axes"]["wheel_sides"]), ("+Z", "-X (left) and +X (right)"))
        self.assertIn("model origin", m["axes"]["frame"])
        home = self.room()
        ybn = run("asset", "info", home / "stream" / "abc_room.ybn", code=0)
        c = ybn["collision"]
        self.assertEqual(c["bounds_m"]["centre"], [0.0, 0.0, 1.5])
        self.assertEqual(c["bounds_m"]["max"], [4.24, 3.24, 3.24])
        self.assertEqual(c["axes"]["longest_axis"], "X")
        self.assertEqual(c["axes"]["shortest_axis"], "Z")
        part = c["part_boxes"]["items"][0]
        self.assertEqual((part["type"], part["centre"], part["size_m"]), ("GeometryBVH", [0.0, 0.0, 1.5], [8.4, 6.4, 3.4]))
        self.assertEqual(c["part_boxes"]["total"], 1)

    def test_repack_several_files_flat_but_a_folder_keeps_its_tree(self):
        home = self.room()
        stream = home / "stream"
        ybn, ytyp = stream / "abc_room.ybn", stream / "abc_room.ytyp"
        ybn.write_bytes(zlib.decompress(ybn.read_bytes()[16:], -15))
        ytyp.write_bytes(ytyp.read_bytes()[16:])
        flat = self.dir / "flat"
        r = run("asset", "repack", ybn, ytyp, "--out", flat, code=0)
        self.assertEqual(r["written"]["total"], 2)
        self.assertTrue((flat / "abc_room.ybn").is_file() and (flat / "abc_room.ytyp").is_file())
        self.assertFalse((flat / "stream").exists())
        tree = self.dir / "tree"
        run("asset", "repack", home, "--out", tree, code=0)
        self.assertTrue((tree / "stream" / "abc_room.ybn").is_file())
        self.assertTrue((tree / "stream" / "abc_room.ytyp").is_file())

    def test_folder_counts_one_edition(self):
        home = self.room()
        alone = run("asset", "info", home, code=0)
        run("asset", "convert", home, "--to", "enhanced", code=0)
        both = run("asset", "info", home, code=0)
        self.assertEqual(both["memory_mib"], alone["memory_mib"])
        self.assertEqual(both["stream_enhanced"]["files"], 5)
        self.assertLess(size(both), 8000)

    def test_names_come_from_the_files_around(self):
        r = run("asset", "info", self.room(), "--limit", 30, code=0)
        self.assertNotIn("hash_", json.dumps(r))

    def test_wrong_input(self):
        text = self.write("notes.txt", "hello")
        broken = self.dir / "broken.ydr"
        broken.write_bytes(files.rsc7(165))
        redm = self.dir / "redm.ydr"
        redm.write_bytes(b"RSC8" + bytes(64))
        empty = self.dir / "empty"
        empty.mkdir()
        for args, words in (
            (("asset", "view", redm), "RSC8"),
            (("asset", "convert", redm, "--to", "enhanced"), "redm.ydr"),
            (("asset", "info", self.dir / "nothing.ydr"), "nothing.ydr"),
            (("asset", "info", empty), "no game files"),
            (("asset", "info", text), "notes.txt"),
            (("asset", "info", broken), "broken.ydr"),
            (("asset", "convert", broken), "edition"),
            (("asset", "convert", broken, text, "--to", "enhanced"), "one path"),
            (("asset", "bin", text), "name"),
            (("asset", "bin", self.dir / "a.ydr.xml"), "no such file"),
            (("asset", "rpf", "open", broken), "verb"),
            (("asset", "rpf", "list", self.dir / "a.rpf"), "no such archive"),
            (("asset", "rpf", "list", broken), "broken.ydr"),
            (("asset", "optimize", empty), "empty"),
            (("asset", "optimize", empty, "--max", 0), "--max 0"),
            (("asset", "view", broken, "--size", 5), "--size 5"),
            (("texture", "info", self.dir / "x.png"), "no such file"),
            (("texture", "info", broken), "broken.ydr"),
            (("texture", "make", text, "--out", self.dir / "x.ytd"), "notes.txt"),
            (("texture", "remove", broken), "changed"),
            (("texture", "set", text, text, "--force"), "notes.txt"),
        ):
            with self.subTest(args=[str(a) for a in args]):
                r = run(*args, code=2)
                self.assertIn(words, r["error"])
                self.assertTrue(r["fix"])
                self.assertNotRegex(r["next"], r"<file>|<resource>")
        self.assertIn(redm.name, r_next := run("asset", "view", redm, code=2)["next"])
        self.assertIn(redm.parent.name, r_next)

    def test_a_file_that_lost_its_header(self):
        """Some tools write the inside of a resource without its container. The client refuses such a file, and the way back is short."""
        home = self.room()
        for name, pack in (("abc_room.ybn", False), ("abc_room.ytyp", True), ("abc_room_map.ymap", False)):
            f = home / "stream" / name
            whole = f.read_bytes()
            f.write_bytes(whole[16:] if pack else zlib.decompress(whole[16:], -15))
            r = run("asset", "info", f, code=1)
            self.assertRegex(r["kind"] + r["next"], "RSC7.*asset repack")
            self.assertIn("RSC7", run("asset", "check", f, code=1)["findings"][0]["message"])
        found = [x for x in run("check", home)["findings"] if x["rule"] == "STREAM-FILE"]
        self.assertEqual({"repack" in x["fix"] for x in found}, {True})
        self.assertIn("replaced", run("asset", "repack", home, code=2)["error"])
        self.assertEqual(run("asset", "repack", home, "--force", code=0)["written"]["total"], 3)
        self.assertEqual(run("asset", "info", home, "--limit", 30, code=0)["memory_mib"]["virtual"] > 0, True)
        self.assertFalse([x for x in run("check", home)["findings"] if x["rule"] == "STREAM-FILE"])
        self.assertIn("nothing", run("asset", "repack", home, "--force", code=2)["fix"])
        model = home / "stream" / "abc_crate.ydr"
        model.write_bytes(zlib.decompress(model.read_bytes()[16:], -15))
        self.assertIn("export it again", run("asset", "info", model, code=1)["fix"])
        self.assertIn("two parts", run("asset", "repack", model, "--force", code=1)["left"]["items"][0]["error"])

    def test_a_damaged_file_does_not_stop_the_others(self):
        good = self.crate(self.dir / "a" / "abc_crate.ydr")
        for i in range(3):
            (good.parent / f"bad{i}.ydr").write_bytes(files.rsc7(165, body=bytes(range(256)) * 40))
        rows = rage.inspect(sorted(good.parent.iterdir()))
        self.assertEqual([r["ok"] for r in rows], [True, False, False, False])
        self.assertTrue(all(r["error"] for r in rows[1:]))
        r = run("asset", "check", good.parent, code=1)
        self.assertEqual(r["errors"], 3)


@needs("rage")
class Xml(Built):
    def test_there_and_back(self):
        src = self.crate(self.dir / "abc_crate.ydr")
        out = self.dir / "xml"
        r = run("asset", "xml", src, "--out", out, code=0)
        self.assertEqual(r["written"], 1)
        self.assertTrue((out / "abc_crate" / "abc_crate_d.dds").is_file())
        run("asset", "bin", out / "abc_crate.ydr.xml", "--out", self.dir / "again.ydr", code=0)
        a, b = rage.inspect([src, self.dir / "again.ydr"])
        for key in ("textures", "virtual_bytes", "physical_bytes"):
            self.assertEqual(a[key], b[key])
        self.assertEqual(a["models"][0]["lods"], b["models"][0]["lods"])

    def test_a_misspelt_field_is_an_error(self):
        source = self.write(
            "abc_room.ytyp.xml", (HERE / "abc_room.ytyp.xml").read_text(encoding="utf-8").replace("hdTextureDist ", "hdTextureDistance ")
        )
        r = run("asset", "bin", source, code=1)
        self.assertIn("hdTextureDistance", json.dumps(r["not_written"]))
        self.assertFalse((self.dir / "abc_room.ytyp").exists())
        run("asset", "bin", source, "--allow", "hdTextureDistance", code=0)
        self.assertTrue((self.dir / "abc_room.ytyp").is_file())
        self.assertIn("exists already", run("asset", "bin", source, "--allow", "hdTextureDistance", code=2)["error"])

    def test_names_are_hashed_in_lower_case(self):
        """The game looks for the lower-case hash. The converter hashes what stands in the XML, so My_Crate would never be found."""
        text = (HERE / "abc_room.ytyp.xml").read_text(encoding="utf-8").replace("abc_crate", "My_Crate").replace("abc_room", "My_Room")
        source = self.write("types.ytyp.xml", text)
        rage.to_bin(source, self.dir / "types.ytyp")
        rage.to_xml(self.dir / "types.ytyp", self.dir / "back.xml")
        back = (self.dir / "back.xml").read_text(encoding="utf-8")
        for name in ("my_crate", "my_room"):
            self.assertRegex(back, rf"<name>({name}|hash_{joaat(name):08X})</name>")
        self.assertNotIn(f"hash_{joaat('My_Crate', lower=False):08X}", back)
        self.assertNotIn("My_", back)
        self.assertEqual(source.read_text(encoding="utf-8"), text)

    def test_which_names_turn_lower(self):
        room = "<CMapTypes><archetypes><Item type='CMloArchetypeDef'><name>A_B</name><rooms><Item><name>Back Office</name><timecycleName>V_Dark" \
               "</timecycleName></Item></rooms></Item></archetypes></CMapTypes>"
        self.assertRegex(rage.lower_names(room, ".ytyp"), "<name>a_b</name>.*<name>Back Office</name><timecycleName>v_dark<")
        cloth = "<DrawableDictionary><Item><Name>Jbib_000_U</Name><Skeleton><Bones><Item><Name>SKEL_ROOT</Name></Item></Bones></Skeleton></Item></DrawableDictionary>"
        self.assertRegex(rage.lower_names(cloth, ".ydd"), "<Name>jbib_000_u</Name>.*<Name>SKEL_ROOT</Name>")
        clip = "<ClipDictionary><Clips><Item><Hash>Wave_A</Hash><Name>pack:/Wave_A.clip</Name></Item></Clips></ClipDictionary>"
        self.assertRegex(rage.lower_names(clip, ".ycd"), "<Hash>wave_a</Hash><Name>pack:/Wave_A.clip</Name>")
        sounds = "<Dat54><ContainerPaths><Item>DLC_A</Item></ContainerPaths><Items><Item type=\"SimpleSound\"><Name>My_Hit</Name></Item></Items></Dat54>"
        self.assertEqual(rage.lower_names(sounds, ".rel"), sounds.replace("My_Hit", "my_hit"))
        station = "<Dat151><Items><Item type=\"RadioStationSettings\"><Name>My_Fm</Name><RadioName>RADIO_90_MY_FM</RadioName></Item></Items></Dat151>"
        self.assertEqual(rage.lower_names(station, ".rel"), station.replace("My_Fm", "my_fm"))  # the wheel looks for this text, it is no hash
        same = "<CMapTypes><archetypes><Item><name>hash_00AB12CD</name></Item></archetypes></CMapTypes>"
        self.assertIs(rage.lower_names(same, ".ytyp"), same)

    def test_an_empty_path_is_not_this_folder(self):
        for args in (("asset", "bin", ""), ("asset", "info", ""), ("texture", "make", ""), ("check", ""), ("asset", "bin", "a.ydr.xml", "--out", "")):
            with self.subTest(args=args):
                self.assertIn("empty", run(*args, code=2)["error"])

    def test_missing_picture_is_named(self):
        source = self.write("abc_crate.ydr.xml", (HERE / "abc_crate.ydr.xml").read_text(encoding="utf-8"))
        r = run("asset", "bin", source, code=2)
        self.assertIn("abc_crate_d.dds", r["error"])


@needs("rage")
class Convert(Built):
    def test_whole_resource(self):
        home = self.room()
        r = run("asset", "convert", home, "--to", "enhanced", code=0)
        self.assertEqual((r["converted"], r["copied"]), (2, 3))
        twin = home / "stream_enhanced"
        self.assertEqual({p.name for p in twin.iterdir() if p.name[0] != "."}, {p.name for p in (home / "stream").iterdir()})
        self.assertEqual(rage.header(twin / "abc_crate.ydr")["edition"], "enhanced")
        self.assertEqual((twin / "abc_room.ytyp").read_bytes(), (home / "stream" / "abc_room.ytyp").read_bytes())
        self.assertEqual(run("asset", "convert", home, "--to", "enhanced", code=0)["unchanged"], 5)

        self.crate(home / "stream" / "abc_crate.ydr", picture=(128, 128))  # a changed source, a lost one, a file of somebody else
        (home / "stream" / "abc_room_map.ymap").unlink()
        shutil.copy(twin / "abc_shell.ydr", home / "stream" / "by_hand.ydr")
        (twin / "by_hand.ydr").write_bytes(b"mine")
        r = run("asset", "convert", home, "--to", "enhanced", code=0)
        self.assertEqual((r["converted"], r["removed"], r["kept"]["items"]), (1, 1, ["by_hand.ydr"]))
        self.assertEqual((twin / "by_hand.ydr").read_bytes(), b"mine")

    def test_both_ways_keep_the_model(self):
        src = self.crate(self.dir / "abc_crate.ydr")
        run("asset", "convert", src, "--to", "enhanced", "--out", self.dir / "new.ydr", code=0)
        run("asset", "convert", self.dir / "new.ydr", "--to", "legacy", "--out", self.dir / "old.ydr", code=0)
        a, b, c = rage.inspect([src, self.dir / "new.ydr", self.dir / "old.ydr"])
        self.assertEqual([x["edition"] for x in (a, b, c)], ["legacy", "enhanced", "legacy"])
        self.assertEqual(a["models"][0]["lods"], b["models"][0]["lods"])
        self.assertEqual(a["models"][0]["lods"], c["models"][0]["lods"])
        self.assertEqual(b["models"][0]["second_stream_only"], False)

    def test_packed_cloth_vertices_and_the_morph_flag(self):
        """GTAV2 holds normals as signed bytes and tangents as half floats; Enhanced knows neither. Flag 1024 marks face morph targets."""

        def packed(text):
            head, rest = text.split("<Data>", 1)
            rows, tail = rest.split("</Data>", 1)
            rows = [r.split() for r in rows.strip().splitlines()]
            rows = "\n".join(" ".join([*r[:6], "0", *r[6:], "0", "0", "1", "1"]) for r in rows)
            head = (
                head.replace('type="GTAV1"', 'type="GTAV2"')
                .replace("<TexCoord0 />", "<TexCoord0 /><Tangent />")
                .replace('<VertexBuffer>\n            <Flags value="0" />', '<VertexBuffer><Flags value="1024" />')
            )
            return head + "<Data>" + rows + "</Data>" + tail

        src = self.crate(self.dir / "abc_crate.ydr", change=packed)
        rage.regen(src, self.dir / "new.ydr", "gen9")
        rage.regen(self.dir / "new.ydr", self.dir / "old.ydr", "gen8")
        texts = []
        for name in ("abc_crate", "new", "old"):
            rage.to_xml(self.dir / f"{name}.ydr", self.dir / f"{name}.xml")
            texts.append((self.dir / f"{name}.xml").read_text(encoding="utf-8"))
        self.assertEqual([re.search(r'<Layout type="(\w+)"', t)[1] for t in texts], ["GTAV2", "GTAV1", "GTAV1"])
        self.assertEqual([re.search(r'<VertexBuffer>\s*<Flags value="(\d+)"', t)[1] for t in texts], ["1024"] * 3)
        a, b = rage.inspect([src, self.dir / "new.ydr"])
        self.assertEqual(a["models"][0]["vertex_box"], b["models"][0]["vertex_box"])
        self.assertEqual(b["models"][0]["triangles_against_normals"], 0)

    def test_what_cannot_be_converted_is_a_named_hole(self):
        home = self.room()
        (home / "stream" / "locked.ydr").write_bytes(b"FXAP" + bytes(200))
        (home / "stream" / "pointer.ytd").write_bytes(b"version https://git-lfs.github.com/spec/v1\noid sha256:00\nsize 5\n")
        r = run("asset", "convert", home, "--to", "enhanced", code=1)
        self.assertEqual({f["file"] for f in r["failed"]["items"]}, {"locked.ydr", "pointer.ytd"})
        self.assertFalse((home / "stream_enhanced" / "locked.ydr").exists())
        self.assertEqual(r["converted"], 2)


@needs("rage")
class Check(Built):
    def messages(self, path, code=0):
        return " / ".join(f"{f['level']}: {f['message']}" for f in run("asset", "check", path, code=code)["findings"])

    def test_good_interior_is_quiet(self):
        r = run("asset", "check", self.room(), code=0)
        self.assertEqual((r["errors"], r["warnings"]), (0, 0), r["findings"])

    def test_model_faults(self):
        def flip(text):
            head, rest = text.split("<IndexBuffer>", 1)
            data, tail = rest.split("</IndexBuffer>", 1)
            n = re.findall(r"\d+", data)
            return (
                head
                + "<IndexBuffer><Data>"
                + " ".join(x for i in range(0, len(n), 3) for x in (n[i], n[i + 2], n[i + 1]))
                + "</Data></IndexBuffer>"
                + tail
            )

        self.assertIn("12 of 12 triangles face away", self.messages(self.crate(self.dir / "a" / "abc_crate.ydr", change=flip)))

        def bald(text):
            return re.sub(r"(\s)255 255 255 255(\s)", r"\1\2", text.replace("<Colour0 />", ""))

        self.assertIn("without vertex colours", self.messages(self.crate(self.dir / "b" / "abc_crate.ydr", change=bald)))

    def test_what_an_archetype_needs(self):
        home = self.room()
        (home / "stream" / "abc_shell.ydr").unlink()
        self.assertIn("needs a model with the name hash 0x33BDE98D", self.messages(home, 1))

    def test_many_missing_models_are_one_line(self):
        from fivemforge.assets import check

        def rows(n):
            c = check.Checker(self.dir, [], [])
            c.archetypes(self.dir / "p.ytyp", {"archetypes": [{"name": f"abc_gone{i}", "asset_type": "drawable", "drawable_dictionary": "",
                                                               "lod_distance": 60, "kind": "base", "rooms": None} for i in range(n)]})
            return [f["message"] for f in c.found]

        self.assertEqual(3, len(rows(3)))
        self.assertEqual(1, len(rows(80)))
        self.assertIn("80 archetypes", rows(80)[0])
        self.assertIn("abc_gone0", rows(80)[0])
        self.assertIn("abc_gone0.ydr", rows(80)[0])  # the file to add, not only who asks for it

    def test_textures(self):
        y = self.ytd(self.dir / "t.ytd", ("raw", 256, 256, None, "RGBA"), ("script_rt_tv", 256, 256, 1, "DXT1"), ("fine", 256, 256, None, "DXT1"))
        text = self.messages(y, 1)
        self.assertIn("uncompressed", text)
        self.assertIn("script_rt_tv", text)
        self.assertNotIn("fine", text)


@needs("rage")
class Rpf(Built):
    def test_list_extract_nested(self):
        crate = self.crate(self.dir / "abc_crate.ydr").read_bytes()
        inner = files.rpf({"abc_crate.ydr": crate, "notes.txt": b"inside"})
        rpf = self.dir / "dlc.rpf"
        rpf.write_bytes(files.rpf({"content.xml": b"<x/>" * 50, "x64": {"levels": {"props.rpf": inner}}, "data": {"handling.meta": b"<y/>"}}))
        r = run("asset", "rpf", "list", rpf, code=0)
        self.assertEqual((r["files"], r["encryption"]), (5, "open"))
        r = run("asset", "rpf", "extract", rpf, "--out", self.dir / "out", "--xml", code=0)
        self.assertEqual(r["written"], 4)
        out = self.dir / "out"
        self.assertEqual((out / "x64/levels/props.rpf/abc_crate.ydr").read_bytes(), crate)
        self.assertEqual((out / "content.xml").read_bytes(), b"<x/>" * 50)
        self.assertTrue((out / "x64/levels/props.rpf/abc_crate.ydr.xml").is_file())
        r = run("asset", "rpf", "extract", rpf, "--match", "*.meta", "--out", self.dir / "metas", code=0)
        self.assertEqual(r["files"]["items"], ["data/handling.meta"])
        self.assertIn("nothing", run("asset", "rpf", "extract", rpf, "--match", "*.yft", "--out", self.dir / "none", code=2)["error"])
        for verb in (("list", rpf), ("extract", rpf, "--out", self.dir / "near")):
            r = run("asset", "rpf", *verb, "--match", "handlin.meta", code=2)
            self.assertIn("data/handling.meta", r["fix"])
        self.assertIn("x64/levels/props.rpf/abc_crate.ydr", run("asset", "rpf", "list", rpf, "--match", "levels/abc_crate.ydr", code=2)["fix"])
        self.assertIn("not empty", run("asset", "rpf", "extract", rpf, "--out", out, code=2)["error"])

    def test_names_cannot_leave_the_folder(self):
        rpf = self.dir / "evil.rpf"
        rpf.write_bytes(files.rpf({"..": {"..": {"out.txt": b"x"}}, "ok.txt": b"y"}))
        run("asset", "rpf", "extract", rpf, "--out", self.dir / "a" / "b" / "c")
        self.assertFalse((self.dir / "a" / "out.txt").exists() or (self.dir / "out.txt").exists() or (self.dir / "a" / "b" / "out.txt").exists())
        self.assertEqual((self.dir / "a" / "b" / "c" / "ok.txt").read_bytes(), b"y")

    def test_encrypted_and_cut(self):
        good = files.rpf({"a.txt": b"hello" * 400, "b.txt": bytes(range(256)) * 9})
        locked, cut = self.dir / "locked.rpf", self.dir / "cut.rpf"
        locked.write_bytes(files.rpf({"a.txt": b"hello"}, encryption=0x0FFFFFF9))
        cut.write_bytes(good[:700])
        r = run("asset", "rpf", "list", locked)
        self.assertNotEqual(r["_exit"], 3)
        self.assertFalse(r["ok"])
        r = run("asset", "rpf", "extract", cut, "--out", self.dir / "cut")
        self.assertIn(r["_exit"], (1, 2))


@needs("rage", "texconv")
class Texture(Built):
    def setUp(self):
        super().setUp()
        self.art = self.dir / "art"
        self.art.mkdir()

    def paint(self, name, w=128, h=128, pixel=lambda x, y: (x % 256, y % 256, 90), alpha=False):
        return files.png(self.art / f"{name}.png", w, h, pixel, alpha)

    def test_format_follows_the_pixels(self):
        self.paint("wall")
        self.paint("fence", pixel=lambda x, y: (90, 90, 90, 255 if x % 16 < 8 else 0), alpha=True)
        self.paint("bumps", pixel=lambda x, y: (128 + (x % 8 - 4) * 6, 128 + (y % 8 - 4) * 6, 250))
        self.paint("script_rt_tv")
        self.paint("photo", 300, 500)
        r = run("texture", "make", self.art, "--out", self.dir / "abc.ytd", code=0)
        got = {t.name: (t.width, t.height, t.mips, t.format) for t in rsc.textures(self.dir / "abc.ytd")}
        self.assertEqual(
            got,
            {
                "wall": (128, 128, 6, "DXT1"),
                "fence": (128, 128, 6, "DXT5"),
                "bumps": (128, 128, 6, "ATI2"),
                "script_rt_tv": (128, 128, 1, "A8R8G8B8"),
                "photo": (256, 512, 7, "DXT1"),
            },
            r,
        )
        self.assertIn("exists already", run("texture", "make", self.art, "--out", self.dir / "abc.ytd", code=2)["error"])

    def test_replace_add_remove_extract(self):
        y = self.ytd(self.dir / "abc.ytd", ("one", 64, 64, None, "DXT1"), ("two", 64, 64, None, "DXT1"))
        one, three = self.paint("one", pixel=lambda x, y: (200, 20, 20)), self.paint("three")
        before = y.read_bytes()
        self.assertIn("--force", run("texture", "set", y, one, code=2)["fix"])
        self.assertEqual(y.read_bytes(), before)
        r = run("texture", "set", y, one, three, "--force", code=0)
        self.assertEqual((r["replaced"], r["added"]), (["one"], ["three"]))
        self.assertGreater(r["memory_mib"]["after"], 0)
        run("texture", "remove", y, "two", "--force", code=0)
        self.assertEqual({t.name for t in rsc.textures(y)}, {"one", "three"})
        self.assertIn("two", run("texture", "remove", y, "two", "--force", code=2)["error"])
        run("texture", "extract", y, "one", "--png", "--out", self.dir / "png", code=0)
        img = pixels.load(self.dir / "png" / "one.png")
        self.assertEqual((img.width, img.height), (128, 128))
        for got, want in zip(img.data[:3], (200, 20, 20)):
            self.assertAlmostEqual(got, want, delta=8)

    def test_in_a_model(self):
        y = self.crate(self.dir / "abc_crate.ydr")
        run("texture", "set", y, self.paint("abc_crate_d", 256, 256), "--force", code=0)
        self.assertEqual([(t["name"], t["width"]) for t in rage.inspect([y])[0]["textures"]], [("abc_crate_d", 256)])
        r = run("texture", "set", y, self.paint("other"), "--force", code=2)
        self.assertIn("other", r["error"])

    def test_photoshop(self):
        w, h = 200, 40
        red = bytes(x for _ in range(h) for x in range(w))
        green, blue = bytes([60]) * (w * h), bytes(w * h)
        clear = bytes(255 if x < 100 else 128 for _ in range(h) for x in range(w))
        white = [bytes((c * a + 255 * (255 - a)) // 255 for c, a in zip(p, clear)) for p in (red, green, blue)]  # as Photoshop stores it
        for packed in (False, True):
            img = images.load(files.psd(self.dir / "a.psd", w, h, [red, green, blue], packed))
            self.assertEqual((img.channel(0), img.channel(1), img.opaque), (red, green, True))
            img = images.load(files.psd(self.dir / "b.psd", w, h, [*white, clear], packed, transparent=True))
            self.assertEqual(img.channel(3), clear)
            self.assertLessEqual(max(abs(a - b) for a, b in zip(img.channel(0), red)), 2)
            grey = images.load(files.psd(self.dir / "c.psd", w, h, [red], packed, mode=1))
            self.assertEqual(grey.channel(2), red)
        cut = self.dir / "cut.psd"
        cut.write_bytes((self.dir / "a.psd").read_bytes()[:60])
        with self.assertRaises(ForgeError):
            images.load(cut)
        run("texture", "make", self.dir / "a.psd", "--out", self.dir / "psd.ytd", code=0)
        self.assertEqual([(t.width, t.height) for t in rsc.textures(self.dir / "psd.ytd")], [(128, 32)])

    def test_two_pictures_with_one_name(self):
        self.paint("wall")
        other = self.dir / "other"
        other.mkdir()
        files.png(other / "WALL.png", 16, 16, lambda x, y: (0, 0, 0))
        self.assertIn("wall", run("texture", "make", self.art, other, "--out", self.dir / "a.ytd", code=2)["error"])

    def test_a_smaller_picture_is_the_one_that_was_there(self):
        """Drawn anew, a white livery got a tint of green. Its next mip is the same picture, made by whoever painted it."""
        home = self.dir / "pack"
        self.write("pack/fxmanifest.lua", MANIFEST)
        old = self.ytd(home / "stream" / "abc.ytd", ("big", 1024, 1024, None, "DXT1"), ("colour", 1024, 512, None, "DXT1"))
        run("asset", "optimize", home, "--max", 256, code=0)
        before, after = ({t["texture"]["name"]: Path(t["file"]).read_bytes() for t in rage.batch([["tex-get", y, self.dir / f"t{n}"]])[0]["textures"]}
                         for n, y in enumerate((old, self.dir / "pack-optimized/stream/abc.ytd")))
        for name, w, h, block in (("big", 1024, 1024, 8), ("colour", 1024, 512, 8)):
            with self.subTest(name):
                gone, size = 0, w
                while size > 256:
                    gone, size = gone + (max(1, size // 4) * max(1, h * size // w // 4)) * block, size // 2
                self.assertEqual(before[name][128 + gone:], after[name][128:])

    def test_optimize_writes_a_copy(self):
        home = self.dir / "pack"
        self.write("pack/fxmanifest.lua", MANIFEST)
        y = self.ytd(
            home / "stream" / "abc.ytd", ("raw", 512, 512, None, "RGBA"), ("big", 2048, 2048, None, "DXT1"), ("script_rt_tv", 256, 256, 1, "RGBA")
        )
        before = y.read_bytes()
        r = run("asset", "optimize", home, "--max", 1024, code=0)
        copy = self.dir / "pack-optimized"
        self.assertEqual(y.read_bytes(), before)
        self.assertEqual(
            {t.name: (t.width, t.format) for t in rsc.textures(copy / "stream" / "abc.ytd")},
            {"raw": (512, "DXT1"), "big": (1024, "DXT1"), "script_rt_tv": (256, "A8B8G8R8")},
        )
        self.assertLess(r["memory_mib"]["after"], r["memory_mib"]["before"] / 2)
        self.assertIn("nothing to gain", run("asset", "optimize", copy, "--max", 1024, code=0)["note"])
        self.assertIn("exists already", run("asset", "optimize", home, "--max", 1024, code=2)["error"])
        run("asset", "optimize", home, "--max", 512, "--force", code=0)
        self.write("foreign/keep.txt", "mine")
        r = run("asset", "optimize", home, "--max", 512, "--out", self.dir / "foreign", "--force", code=2)
        self.assertIn("not replaced", r["error"])
        self.assertTrue((self.dir / "foreign" / "keep.txt").is_file())


@needs("rage", "blender")
class View(Built):
    def test_interior_and_model(self):
        home = self.room()
        r = run("asset", "view", home / "stream" / "abc_room.ytyp", "--out", self.dir / "v", "--size", 200, code=0)
        self.assertEqual((r["mlo"], r["entities"]), ("abc_room", 3))
        self.assertNotIn("model_missing", r)
        r = run("asset", "view", home / "stream" / "abc_crate.ydr", "--out", self.dir / "v", "--size", 200, code=0)
        self.assertEqual(r["tiles"][:2], ["front (-Y)", "back (+Y)"], "a prop looks to -Y, as guide props says")
        img = pixels.load(r["picture"])
        self.assertEqual(img.width, r["columns"] * 200)
        front = [tuple(img.data[(100 * img.width + x) * 4 :][:3]) for x in range(200)]
        self.assertGreater(len(set(front)), 1, "the first tile is empty")
        green = max(front, key=lambda c: c[1] - c[0])
        self.assertGreater(green[1], green[0] + 30, "the texture is green")

    def test_the_front_of_a_garment_is_its_front(self):
        """Peds look to -Y in their files. The shirt is a box with a button on its chest: only from the back the button is hidden."""
        shirt = glb(self.dir / "shirt.glb", {"shirt": [((-0.2, 1.0, -0.12), (0.2, 1.5, 0.12)), ((-0.05, 1.2, 0.12), (0.05, 1.3, 0.2))]})
        made = run("clothing", "model", shirt, "--slot", "tops", "--ped", "male", "--out", self.dir / "c", "--no-picture", code=0)
        r = run("asset", "view", made["file"], "--out", self.dir / "v", "--size", 200, code=0)
        self.assertEqual(r["tiles"][:4], ["front (-Y)", "back (+Y)", "left", "right"])
        img = pixels.load(r["picture"])
        middle = [[tuple(img.data[(y * img.width + x + tile * 200) * 4 :][:3]) for y in range(60, 140) for x in range(80, 120)] for tile in (0, 1)]
        shades = [len(set(m)) for m in middle]
        self.assertGreater(shades[0], shades[1] + 3, "the button is in the first tile")

    def test_nothing_to_show(self):
        y = self.ytd(self.dir / "abc.ytd", ("one", 64, 64, None, "DXT1"))
        self.assertTrue(run("asset", "view", y, code=2)["fix"])


class Streams(Temp):
    """The rules over a server folder. Headers are enough for most of them."""

    def put(self, rel, data=None):
        p = self.dir / "resources" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(files.rsc7(165) if data is None else data)
        m = self.dir / "resources" / rel.split("/")[0] / "fxmanifest.lua"
        if not m.exists():
            m.write_text(MANIFEST, encoding="utf-8")
        return p

    def found(self, edition="legacy", where="resources"):
        r = run("check", self.dir / where, "--edition", edition, "--limit", 200)
        return [(f["rule"], f["level"], f["at"], f["message"], f.get("fix", "")) for f in r["findings"] if f["rule"].startswith("STREAM")]

    def test_quiet_on_clean_resources(self):
        self.put("a/stream/a_one.ydr")
        self.put("a/stream/sub/a_two.ymap", b"<CMapData/>")
        self.put("a/stream/_manifest.ymf", b"PSIN" + bytes(60))
        self.put("b/stream/b_one.ydr")
        self.put("b/stream/_manifest.ymf", b"PSIN" + bytes(60))
        self.assertEqual(self.found(), [])

    def test_duplicates_across_resources(self):
        self.put("alpha/stream/crate.ydr", files.rsc7(165, body=b"a" * 64))
        self.put("Beta/stream/deep/CRATE.ydr", files.rsc7(165, body=b"b" * 64))
        self.put("alpha/stream/same.ydr")
        self.put("Beta/stream/same.ydr")
        rows = self.found()
        self.assertEqual([r[1] for r in rows], ["error", "info"], rows)
        self.assertIn("gets the one of alpha", rows[0][3])  # by bytes: B before a
        self.put("solo/stream/x/one.ydr")
        self.put("solo/stream/y/one.ydr")
        self.assertIn("folders do not count", self.found(where="resources/solo")[0][3])

    def test_files_the_client_refuses(self):
        for name, data, words in (
            ("noext", b"x" * 40, "no extension"),
            ("a.rpf", b"7FPR" + bytes(40), ".rpf"),
            ("a.meta", b"<a/>", ".meta"),
            ("a.ydr", b"", "empty"),
            ("b.ytd", b"version https://git-lfs.github.com/spec/v1\n", "LFS"),
            ("c.ydr", b"<Drawable/>", "XML text"),
            ("d.ybn", files.rsc7(165), "holds ydr"),
            ("e.yft", b"RSC8" + bytes(60), "Red Dead"),
            ("f.ydr", b"garbage" * 9, "not a compiled ydr"),
        ):
            with self.subTest(name=name):
                shutil.rmtree(self.dir / "resources", ignore_errors=True)
                self.put(f"a/stream/{name}", data)
                rows = self.found()
                self.assertEqual([(r[0], r[1]) for r in rows], [("STREAM-FILE", "error")], rows)
                self.assertIn(words, rows[0][3])
                self.assertTrue(rows[0][4])

    def test_size(self):
        self.put("a/stream/heavy.ydr", files.rsc7(165, 1, 80))
        self.put("a/stream/huge.ydr", files.rsc7(165, 1, 200))
        rows = self.found()
        self.assertEqual([(r[0], r[1]) for r in rows], [("STREAM-SIZE", "error"), ("STREAM-SIZE", "warning")], rows)
        self.assertIn("20 MiB of textures", rows[1][3])

    def test_editions(self):
        self.put("a/stream/one.ydr")
        self.assertEqual(self.found(), [])
        self.assertIn("no stream_enhanced/", self.found("enhanced")[0][3])
        self.put("a/stream_enhanced/one.ydr", files.rsc7(159))
        self.assertEqual(self.found("both"), [])
        self.put("a/stream/two.ybn", files.rsc7(43))
        rows = self.found("both")
        self.assertEqual(len(rows), 1, rows)
        self.assertIn("two.ybn", rows[0][3])
        self.put("b/stream/new.ydr", files.rsc7(159))
        self.assertIn("made for Enhanced", self.found("legacy")[0][3])

    def test_count(self):
        many = streams.LIST
        streams.LIST = 10
        self.addCleanup(setattr, streams, "LIST", many)
        for i in range(9):
            self.put(f"a/stream/a{i}.ydr")
        self.assertEqual([(r[0], r[1]) for r in self.found()], [("STREAM-COUNT", "warning")])
        self.put("a/stream/b1.ydr")
        self.put("a/stream/b2.ydr")
        self.assertEqual([r[1] for r in self.found()], ["error"])

    def test_escrow_size(self):
        self.assertTrue(streams.crashes_when_escrowed("a.ydr", 524288 - 10))
        self.assertFalse(streams.crashes_when_escrowed("a.ydr", 524288 - 400))
        self.assertFalse(streams.crashes_when_escrowed("a.ydr", 1000))
        data = files.rsc7(165)
        self.put("a/stream/one.ydr", data + bytes(524288 - 10 - len(data)))
        self.assertEqual(self.found(), [])
        (self.dir / "resources/a/fxmanifest.lua").write_text(MANIFEST + "escrow_ignore 'config.lua'\n", encoding="utf-8")
        self.write("resources/a/config.lua", "Config = {}\n")
        self.assertEqual([r[0] for r in self.found()], ["STREAM-ESCROW-SIZE"])

    def test_a_map_with_its_own_models_wants_a_manifest(self):
        self.put("a/stream/one.ydr")
        r = run("check", self.dir / "resources/a", "--rule", "STREAM-MANIFEST")
        self.assertEqual(r["findings"], [])
        self.write("resources/a/stream/a.ymap", "<CMapData/>")
        self.write("resources/a/stream/a.ytyp", "<CMapTypes/>")
        r = run("check", self.dir / "resources/a", "--rule", "STREAM-MANIFEST")
        self.assertEqual([(f["level"], f["at"]) for f in r["findings"]], [("info", "stream/a.ymap")])
        self.write("resources/a/stream/_manifest.ymf", "PSIN")
        r = run("check", self.dir / "resources/a", "--rule", "STREAM-MANIFEST")
        self.assertEqual(r["findings"], [])

    def test_escrow_leaves_settings_open(self):
        self.put("a/stream/one.ydr")
        (self.dir / "resources/a/fxmanifest.lua").write_text(
            MANIFEST + "shared_script 'config.lua'\nserver_scripts { 'bridge/esx.lua', 'server/main.lua' }\nescrow_ignore { 'config.lua' }\n",
            encoding="utf-8",
        )
        for f in ("config.lua", "bridge/esx.lua", "server/main.lua"):
            self.write(f"resources/a/{f}", "local x = 1\nprint(x)\n")
        r = run("check", self.dir / "resources/a", "--rule", "ESCROW-OPEN")
        self.assertEqual([f["at"] for f in r["findings"]], ["fxmanifest.lua:6"])
        self.assertIn("bridge/esx.lua", r["findings"][0]["message"])
        self.assertNotIn("main.lua", r["findings"][0]["message"])

    def test_the_cache_sees_a_changed_file(self):
        p = self.put("a/stream/one.ydr")
        self.assertEqual(self.found(), [])
        p.write_bytes(b"")
        self.assertEqual(len(self.found()), 1)


@needs("rage")
class StreamTextures(Built):
    def test_vehicle_and_render_target(self):
        self.write("a/fxmanifest.lua", MANIFEST)
        stream = self.dir / "a" / "stream"
        self.ytd(stream / "abc_car.ytd", *((f"part{i}", 2048, 2048, None, "DXT5") for i in range(3)))
        self.ytd(stream / "abc_ui.ytd", ("script_rt_abc", 256, 256, 1, "DXT1"), ("logo", 256, 256, 1, "DXT5"))
        (stream / "abc_car.yft").write_bytes(files.rsc7(162))
        r = run("check", self.dir / "a", "--rule", "STREAM-TEXTURE", code=1)
        text = " / ".join(f"{f['level']} {f['message']}" for f in r["findings"])
        self.assertIn("script_rt_", text)
        self.assertIn("3 textures of vehicles are shown at 1024", text)
        self.assertNotIn("logo", text)

    def test_reading_stops_before_the_pixels(self):
        y = self.ytd(self.dir / "abc.ytd", ("one", 1024, 1024, None, "DXT1"))
        short = rsc.Resource(y, whole=False)
        self.assertEqual(len(short.data), short.virtual)
        self.assertEqual([(t.name, t.width, t.mips) for t in rsc.textures(y)], [("one", 1024, 9)])


class Knowledge(unittest.TestCase):
    ROUTES = {
        "asset-enhanced": ["convert my car for enhanced", "convert ytd ydr yft to gen9", "car invisible on enhanced"],
        "vehicle-livery": ["change the livery of my police car"],
        "texture-make": ["put my png into a ytd", "extract textures out of ytd as png"],
        "asset-optimize": [
            "texture loss",
            "asset uses 45 MiB of physical memory",
            "my ytd files are oversized",
        ],
        "blurry-world": ["my city wont load buildings are missing"],
        "asset-fix": ["model has holes in it", "black texture on my car"],
        "asset-edit": ["what is inside this ydr", "extract a dlc.rpf", "edit lod distance in a ytyp"],
        "vehicle-new": ["turn a gta5-mods car into a fivem resource"],  # vehicle new takes the folder, the zip and the dlc.rpf
        "asset-conflict": ["two resources have the same ytd", "texture doesnt update after restart", "pgRawStreamer full"],
        "escrow": ["how do i escrow my script", "protect my code from leakers", "buyers cant edit the config"],
    }

    def test_routes(self):
        for want, requests in self.ROUTES.items():
            for text in requests:
                with self.subTest(text):
                    self.assertEqual(run("plan", text)["route"], want)

    def test_errors_and_the_guides_they_name(self):
        for text, guide in (
            ("ignoring cache:/x/a.ydr: it's a file for GTA V build 2372 or above", "streaming#what-the-client-says"),
            ("Texture script_rt_x (in txd a.ytd) was set to a compressed texture format, but", "textures#format-and-size"),
            ("ERR_STR_FAILURE_3: page 2 in paged resource a.ytd is over 100 MB in size", "streaming#size-and-number"),
        ):
            with self.subTest(text):
                row = run("explain", text)["items"][0]
                self.assertEqual(row["guide"], guide)
                self.assertTrue(run("guide", guide)["ok"])


if __name__ == "__main__":
    unittest.main()
