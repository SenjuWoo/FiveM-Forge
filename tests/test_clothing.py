"""Clothing: names, metadata round trips, packs, merging with moved numbers, checks, models, textures. Every model is made in code."""

import json
import shutil
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

from support import FIXTURES, Temp, needs, run

sys.path.insert(0, str(FIXTURES / "clothing"))
import shapes

from fivemforge import rage
from fivemforge.clothing import body, check, images, look, model, names, numbers, pack, rsc, skeleton, texture, ydd, ymt
from fivemforge.util import ForgeError

M, F = names.PEDS["m"], names.PEDS["f"]


class Names(unittest.TestCase):
    def test_every_name_the_forge_writes_is_read_back(self):
        for slot in names.SLOTS:
            for raced in (False, True):
                n = names.parse(names.owner(M, "pack_m", slot) + "^" + names.model(slot, 7, raced))
                self.assertEqual((n.slot, n.number, n.kind, n.raced), (slot, 7, "model", None if names.is_prop(slot) else raced))
                t = names.parse(names.owner(M, "pack_m", slot) + "^" + names.texture(slot, 7, 25, raced))
                self.assertEqual((t.slot, t.number, t.letter, t.kind), (slot, 7, "z", "texture"))
        self.assertEqual(names.split_owner("mp_f_freemode_01_p_pack_f"), (F, "pack_f", True))
        self.assertEqual(names.split_owner(M), (M, "", False))

    def test_wrong_names_are_not_accepted(self):
        for bad in ("jbib_3_u", "jbib_003_x", "jbib_diff_003_uni", "p_head_diff_003", "jibb_003_u"):
            self.assertIsNone(names.parse(bad), bad)

    def test_plain_words_find_the_slot(self):
        for word, slot in (("Red Hats", "p_head"), ("11_jbib", "jbib"), ("tops", "jbib"), ("Shoes", "feet"), ("watch", "p_lwrist"), ("quux", None)):
            self.assertEqual(names.find_slot(word), slot, word)


class Numbers(unittest.TestCase):
    def test_both_ways_agree_for_every_item(self):
        for ped in (M, F):
            for slot, total in numbers.totals(ped).items():
                for n in (0, total // 2, total - 1):
                    here = numbers.to_local(ped, slot, n)
                    self.assertEqual(numbers.to_global(ped, here["collection"], slot, here["local"])["global"], n)
                with self.assertRaises(ForgeError):
                    numbers.to_local(ped, slot, total)

    def test_older_builds_hold_less(self):
        self.assertLess(numbers.totals(M, build=2802)["jbib"], numbers.totals(M)["jbib"])
        self.assertLess(numbers.totals(M)["p_head"], numbers.totals(M, "enhanced")["p_head"])


class Skeleton(unittest.TestCase):
    def test_prop_space_goes_there_and_back(self):
        p = [(0.05, -0.1, 0.75)]
        for slot in skeleton.PROP_BONE:
            q, _ = skeleton.to_prop(slot, p, [(0, 0, 1)])
            for a, b in zip(skeleton.from_prop(slot, q)[0], p[0]):
                self.assertAlmostEqual(a, b, 5)

    def test_weights_follow_the_right_limb(self):
        for point, bone in (
            ((0.13, 0.02, -0.75), "SKEL_L_Calf"),
            ((-0.13, 0.02, -0.75), "SKEL_R_Calf"),
            ((0.16, -0.15, -0.98), "SKEL_L_Toe0"),
            ((0, -0.1, 0.35), "SKEL_Spine3"),
        ):
            w = skeleton.field_weights(point)
            self.assertAlmostEqual(sum(w.values()), 1, 5)
            self.assertEqual(max(w, key=w.get), bone)
        left = skeleton.weights("feet", [(0.16, -0.1, -0.97), (0.16, -0.1, -0.96), (0.17, -0.1, -0.96)], [0, 1, 2], heels=True)
        self.assertTrue(all(skeleton.name(b).startswith("EO_L_") for row in left for b, _ in row), left)

    def test_a_model_in_the_wrong_place_is_named(self):
        at = [(x / 10, y / 10, z / 10) for x in range(-2, 3) for y in (-1, 1) for z in range(5)]
        self.assertEqual(skeleton.misplaced("jbib", at), "")
        self.assertIn("1 m too high", skeleton.misplaced("jbib", [(x, y, z + 1) for x, y, z in at]))
        self.assertIn("unit", skeleton.misplaced("jbib", [(x * 100, y * 100, z * 100) for x, y, z in at]))
        self.assertIn("ped space", skeleton.misplaced("p_head", [(x, y, z + 0.6) for x, y, z in at]))

    def test_a_pose_keeps_the_length_of_the_limbs(self):
        ix, table = skeleton.index(), skeleton.bones()
        elbow, hand = table[ix["SKEL_L_Forearm"]][3], table[ix["SKEL_L_Hand"]][3]
        a, b = skeleton.skin([elbow, hand], [[(ix["SKEL_L_Forearm"], 1)]] * 2, skeleton.POSES["arms"])
        self.assertAlmostEqual(sum((x - y) ** 2 for x, y in zip(a, b)), sum((x - y) ** 2 for x, y in zip(elbow, hand)), 5)


@needs("texconv")
class Pictures(Temp):
    def test_colours_survive_a_png_that_says_srgb(self):
        """texconv turned pictures with an sRGB tag into linear light: every texture came out dark."""
        img = images.blank(16, 16, (128, 64, 32, 255))
        img.save(self.dir / "plain.png")
        raw = (self.dir / "plain.png").read_bytes()
        chunk = b"sRGB\0"
        (self.dir / "tagged.png").write_bytes(raw[:33] + struct.pack(">I", 1) + chunk + struct.pack(">I", zlib.crc32(chunk)) + raw[33:])
        dds = rage.dds(self.dir / "tagged.png", self.dir / "out", fmt="BC3", name="tagged")
        got = images.load(dds).data[:3]
        self.assertTrue(all(abs(a - b) < 9 for a, b in zip(got, (128, 64, 32))), list(got))

    def test_a_map_is_not_enlarged(self):
        """A 64 pixel normal map beside a large colour picture was written as large as that one."""
        colour = images.blank(256, 256, (90, 90, 90, 255)).save(self.dir / "colour.png")
        bumps = images.blank(64, 64, (128, 128, 255, 255)).save(self.dir / "bumps.png")
        row = {"name": "m", "colour": [1, 1, 1], "alpha": 1.0, "image": str(colour), "normal": str(bumps), "rough": ""}
        diffuse, normal, specular, *_ = model.paint([row], self.dir, 1024)
        self.assertEqual([images.load(f).width for f in (diffuse, normal)], [256, 64])
        self.assertIsNone(specular)
        diffuse, normal, _, places, _ = model.paint([row, {**row, "normal": ""}], self.dir, 1024)
        self.assertEqual([images.load(f).width for f in (diffuse, normal)], [512, 128])
        self.assertEqual(places, [(0.0, 0.0, 0.5), (0.5, 0.0, 0.5)])

    def test_the_same_folder_once_more(self):
        """--force wrote d, e, f beside a, b, c, and the pack got six colours."""
        images.blank(16, 16, (120, 120, 120, 255)).save(self.dir / "shirt.png")
        go = ("clothing", "texture", self.dir / "shirt.png", "--out", self.dir / "c", "--no-picture", "--colour")
        run(*go, "red,green,blue", code=0)
        more = run(*go, "white", code=0)
        self.assertEqual(Path(more["written"][0]).name, "shirt_d.png")
        self.assertIn("--force", more["notes"][0])
        again = run(*go, "black,white", "--force", code=0)
        self.assertEqual([Path(f).name for f in again["written"]], ["shirt_a.png", "shirt_b.png"])
        self.assertIn("shirt_c, d of an earlier run", again["notes"][0])

    def test_recolouring_keeps_the_folds(self):
        img = images.blank(8, 8, (100, 100, 100, 255))
        for x in range(8):
            img.blend(x, 3, (60, 60, 60), 1.0)
        red = images.tint(img, (168, 30, 34))
        self.assertGreater(red.data[0], red.data[1] * 3)
        self.assertLess(red.data[3 * 8 * 4], red.data[0])
        half = images.blank(8, 8, (0, 0, 0, 255))
        for y in range(4):
            for x in range(8):
                half.blend(x, y, (255, 255, 255), 1.0)
        part = images.tint(img, (168, 30, 34), half)
        self.assertEqual(part.data[7 * 8 * 4], 100)
        self.assertEqual(part.data[0], red.data[0])


class Metadata(Temp):
    @needs("rage")
    def test_a_variation_file_keeps_everything(self):
        shoes = ymt.Row([(0, 255), (1, 255)], mask=1, audio="shoe_high_heels", mods=(0.0, 0.0, 0.0, 0.0, 1.25), flags=65536)
        legs = ymt.Row([(1, 255)], mask=17, alternates=1, cloth=True, inclusions=3, exclusions=0x80000001, vfx=0)
        hat = ymt.Prop([(0, 0, 0, 0, 0, 255), (0, 0, 1, 0, 0, 255)], mods=(-0.5, 0.0, 0.0, 0.0, 0.0), prop_flags=65569, render_flags=1)
        v = ymt.Variation("pack_f", {4: [legs], 6: [ymt.Row(), shoes]}, {0: [hat]})
        ymt.write(ymt.variation_xml(v), self.dir / "a.ymt")
        got = ymt.read_variation(self.dir / "a.ymt")
        self.assertEqual(got.components, v.components)
        self.assertEqual(got.props, v.props)
        self.assertEqual(got.collection, "pack_f")

    def test_alternates_are_read_back(self):
        s = ymt.Switch(M, "pack_m", 2, 4, 1, (("pack_m", 255, 0, 3), ("", 1, 255, 12)))
        self.assertEqual(ymt.read_switches(self.write("a.meta", ymt.switches_xml([s]))), [s])
        self.assertEqual(ymt.read_first_person(self.write("b.meta", ymt.first_person_xml([f"{M}_pack_m/jbib_000_u"]))), [f"{M}_pack_m/jbib_000_u"])

    def test_other_files_get_a_clear_answer(self):
        with self.assertRaisesRegex(ForgeError, "not a game resource"):
            ymt.read_variation(self.write("x.ymt", "hello, this is text and no resource"))


@needs("rage", "texconv")
class Packs(unittest.TestCase):
    """One pack is made for the whole class: male tops with two variants, a coat and a hat, female trousers with skin and heels."""

    @classmethod
    def setUpClass(cls):
        cls.home = Path(tempfile.mkdtemp(prefix="forge-cloth-"))
        cls.addClassCleanup(shutil.rmtree, cls.home, ignore_errors=True)
        s = cls.src = cls.home / "src"
        shapes.model(s / "male/tops/red_shirt.ydd")
        shapes.picture(s / "male/tops/red_shirt_a.png")
        shapes.picture(s / "male/tops/red_shirt_b.png", (20, 20, 160, 255))
        shutil.copy(s / "male/tops/red_shirt.ydd", s / "male/tops/coat.ydd")
        shapes.picture(s / "male/tops/coat.png", (90, 90, 90, 120))
        shapes.model(s / "male/first_person_coat.ydd", rings=2)
        shapes.model(s / "male/hats/cap.ydd", "p_head", lods=("high",))
        shapes.picture(s / "male/hats/cap.png")
        shapes.model(s / "female/shoes/pumps.ydd", "feet", heels=True)
        shapes.picture(s / "female/shoes/pumps.png")
        shapes.model(s / "female/lowr_007_r.ydd", "lowr")
        shapes.picture(s / "female/lowr_diff_007_a_whi.png")
        (s / "clothing.json").write_text(
            json.dumps(
                {
                    "items": {
                        "female/shoes/pumps.ydd": {"heels": 1.0, "sound": "shoe_high_heels"},
                        "male/hats/cap.ydd": {"cut_hair": 0.5},
                        "male/tops/coat.ydd": {
                            "first_person": "male/first_person_coat.ydd",
                            "switch": {"1": ["male/hats/cap.ydd", {"slot": "p_head", "index": 3}]},
                        },
                    }
                }
            ),
            encoding="utf-8",
        )
        cls.pack = cls.home / "street"
        cls.report = run("clothing", "build", s, "--out", cls.pack, code=0)

    def rows(self, report):
        return report["findings"]["items"] if "findings" in report else []

    def test_the_pack_passes_both_checks(self):
        self.assertEqual(self.rows(self.report), [])
        self.assertEqual(self.rows(run("clothing", "check", self.pack, code=0)), [])
        run("check", self.pack, code=0)

    def test_files_are_numbered_and_named(self):
        have = {p.name for p in self.pack.rglob("*") if p.is_file()}
        for want in (
            f"{M}_street_m^jbib_000_u.ydd",
            f"{M}_street_m^jbib_000_u_1.ydd",
            f"{M}_street_m^jbib_diff_001_b_uni.ytd",
            f"{M}_p_street_m^p_head_000.ydd",
            f"{M}_p_street_m^p_head_diff_000_a.ytd",
            f"{F}_street_f^lowr_000_r.ydd",
            f"{F}_street_f^lowr_diff_000_a_whi.ytd",
            f"{F}_street_f^feet_000_u.ydd",
            f"{M}_street_m.ymt",
            "mp_creaturemetadata_street_f.ymt",
            "first_person_alternates_street.meta",
            "pedalternatevariations_street.meta",
            "items.json",
        ):
            self.assertIn(want, have)

    def test_reading_gives_back_what_was_built(self):
        found = pack.read(self.pack)
        self.assertEqual({c.name: c.count() for c in found.collections}, {"street_m": {"jbib": 2, "p_head": 1}, "street_f": {"lowr": 1, "feet": 1}})
        male = next(c for c in found.collections if c.name == "street_m")
        coat, hat = male.items["jbib"][0], male.items["p_head"][0]
        self.assertTrue(coat.first_person)
        self.assertEqual(coat.switches, [(1, [hat, ("", 255, 0, 3)])])
        self.assertEqual(hat.row.mods[ymt.HAIR], -0.5)
        shoe = next(c for c in found.collections if c.name == "street_f").items["feet"][0]
        self.assertEqual((shoe.row.audio, shoe.row.mods[ymt.HEEL]), ("shoe_high_heels", 1.0))
        self.assertEqual(found.unused + found.notes, [])

    def test_merging_moves_everything_that_points_at_an_item(self):
        other, out = self.home / "other", self.home / "all"
        run("clothing", "build", self.src, "--out", other, code=0)
        r = run("clothing", "merge", other, self.pack, "--out", out, code=0)
        self.assertEqual([c["drawables"] for c in r["collections"]], [{"jbib": 4, "p_head": 2}, {"lowr": 2, "feet": 2}])
        rows = json.loads((out / "remap.json").read_text(encoding="utf-8"))["rows"]
        self.assertIn({"ped": M, "from": "street_m", "slot": "jbib", "first": 0, "count": 2, "to": "all_m", "at": 2}, rows)
        male = next(c for c in pack.read(out).collections if c.name == "all_m")
        self.assertEqual([len(i.textures) for i in male.items["jbib"]], [1, 2, 1, 2])
        self.assertIs(male.items["jbib"][2].switches[0][1][0], male.items["p_head"][1])
        self.assertTrue(male.items["jbib"][2].first_person)
        old = next(c for c in pack.read(self.pack).collections if c.name == "street_m").items["jbib"][1]
        self.assertEqual(old.model.read_bytes(), male.items["jbib"][3].model.read_bytes())
        self.assertEqual(self.rows(run("clothing", "check", out, code=0)), [])

    def test_a_new_build_keeps_the_numbers_of_the_last_one(self):
        src, out = self.home / "src2", self.home / "again"
        shutil.copytree(self.src, src)
        run("clothing", "build", src, "--out", out, code=0)
        run("clothing", "texture", out, "--item", "m/jbib_001", "--colour", "black", "--no-picture", code=0)
        shutil.copy(src / "male/tops/coat.ydd", src / "male/tops/anorak.ydd")
        shapes.picture(src / "male/tops/anorak.png")
        shapes.picture(src / "male/tops/red_shirt_0.png", (200, 200, 200, 255))  # sorts before a and b
        run("clothing", "build", src, "--out", out, code=0)

        def tops():
            d = json.loads((out / "items.json").read_text(encoding="utf-8"))["collections"]["again_m"]["items"]["jbib"]
            return [(Path(i["from"]).stem, len(i["textures"])) for i in d]

        self.assertEqual(tops(), [("coat", 1), ("red_shirt", 4), ("anorak", 1)])
        male = next(c for c in pack.read(out).collections if c.name == "again_m")
        colours = [tuple(images.load(t).data[:3]) for t in male.items["jbib"][1].textures]
        self.assertGreater(colours[0][0], 150)  # a: the red one
        self.assertGreater(colours[1][2], 150)  # b: the blue one
        self.assertLess(max(colours[2]), 60)  # c: made black in the finished pack
        self.assertGreater(min(colours[3]), 190)  # d: the new one
        for f in ("male/tops/coat.ydd", "male/first_person_coat.ydd", "clothing.json"):
            (src / f).unlink()
        before = sorted((p.name, p.stat().st_size) for p in out.rglob("*") if p.is_file())
        self.assertIn("again_m/jbib_000 (male/tops/coat.ydd)", run("clothing", "build", src, "--out", out, code=2)["error"])
        self.assertIn("was called", run("clothing", "build", src, "--out", out, "--name", "other", code=2)["error"])
        self.assertEqual(sorted((p.name, p.stat().st_size) for p in out.rglob("*") if p.is_file()), before)
        run("clothing", "build", src, "--out", out, "--force", code=0)
        self.assertEqual([t[0] for t in tops()], ["red_shirt", "anorak"])
        rows = json.loads((out / "remap.json").read_text(encoding="utf-8"))["rows"]
        self.assertIn({"ped": M, "from": "again_m", "slot": "jbib", "first": 1, "count": 2, "to": "again_m", "at": 0}, rows)

    def test_a_changed_manifest_is_not_lost(self):
        out = self.home / "edited"
        run("clothing", "build", self.src, "--out", out, code=0)
        m = out / "fxmanifest.lua"
        m.write_text(m.read_text(encoding="utf-8") + "client_script 'menu.lua'\n", encoding="utf-8")
        run("clothing", "build", self.src, "--out", out, code=0)
        self.assertIn("menu.lua", (out / "fxmanifest.old.lua").read_text(encoding="utf-8"))

    def test_files_that_are_no_game_files_stop_a_merge(self):
        broken = self.home / "pointer"
        shutil.copytree(self.pack, broken)
        next(broken.rglob("*jbib_000_u.ydd")).write_text("version https://git-lfs.github.com/spec/v1\n", encoding="utf-8")
        for argv in (("merge", broken), ("split", broken)):
            self.assertIn("LFS", run("clothing", *argv, "--out", self.home / "never", code=2)["error"])
        self.assertFalse((self.home / "never").exists())
        self.assertIn("CLOTH-FILE", {f["rule"] for f in self.rows(run("clothing", "check", broken, code=1))})

    def test_both_editions(self):
        out, only = self.home / "both", self.home / "only"
        run("clothing", "build", self.src, "--out", out, "--edition", "both", code=0)
        self.assertEqual({rage.header(f)["edition"] for f in (out / "stream_enhanced").rglob("*.y[dt]d")}, {"enhanced"})
        got = run("clothing", "check", out, "--edition", "enhanced", code=0)
        self.assertEqual({f["rule"] for f in self.rows(got)}, {"CLOTH-ENHANCED-HATS"})
        a = next((out / "stream").rglob("*jbib_001_u.ydd"))
        b = next((out / "stream_enhanced").rglob("*jbib_001_u.ydd"))
        one, two = (rsc.drawables(f)[0].lods["high"][0].vertices() for f in (a, b))
        self.assertEqual((one.columns, one.indices), (two.columns, two.indices))
        next((out / "stream_enhanced").rglob("*feet_000_u.ydd")).unlink()
        shutil.copy(a, b)
        found = [f for f in self.rows(run("clothing", "check", out, code=1)) if f["rule"] == "CLOTH-EDITION"]
        self.assertEqual(len(found), 2, found)
        run("clothing", "build", self.src, "--out", only, "--edition", "enhanced", code=0)
        self.assertFalse((only / "stream").exists())
        self.assertEqual(len(run("clothing", "info", only, code=0)["collections"]["items"]), 2)
        self.assertIn("Enhanced", run("clothing", "merge", only, "--out", self.home / "never", code=2)["error"])

    def test_the_same_collection_twice_is_refused_and_found(self):
        server = self.home / "server"
        shutil.copytree(self.pack, server / "copy")
        shutil.copytree(self.pack, server / "street")
        self.assertIn("only one of them", run("clothing", "merge", self.pack, server / "copy", "--out", self.home / "no", code=2)["fix"])
        for command in (("clothing", "check"), ("check",)):
            found = run(*command, server, code=1)["findings"]
            self.assertIn("CLOTH-COLLISION", {f["rule"] for f in (found if isinstance(found, list) else found["items"])})

    def test_a_collection_spread_over_two_resources(self):
        """Variation file and shop metadata in one resource, the models in another: the game sees one list of files."""
        server = self.home / "spread"
        shutil.copytree(self.pack, server / "street")
        for f in [f for f in (server / "street").rglob(f"{M}_street_m^*") if "jbib" in f.name]:
            to = server / "street_tops/stream" / f.name
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(f, to)
        (server / "street_tops/fxmanifest.lua").write_text("fx_version 'cerulean'\ngame 'gta5'\nversion '1.0.0'\n", encoding="utf-8")

        def clothing(*argv):
            found = run(*argv).get("findings", [])
            return sorted({f["rule"] for f in (found if isinstance(found, list) else found["items"]) if f["rule"].startswith("CLOTH")})
        for command in (("check",), ("clothing", "check")):
            self.assertEqual([], clothing(*command, server), command)
        self.assertEqual([], clothing("check", server / "street_tops"), "the other half lies next to it")
        lost = next((server / "street_tops/stream").glob("*jbib_000_u.ydd"))
        lost.rename(lost.with_name(lost.name.replace("000", "009")))
        for command in (("check",), ("clothing", "check")):
            self.assertEqual(["CLOTH-EXTRA", "CLOTH-MISSING"], clothing(*command, server), command)

    def test_splitting(self):
        out = self.home / "parts"
        r = run("clothing", "split", self.pack, "--out", out, code=0)
        self.assertEqual([Path(p["resource"]).name for p in r["parts"]], ["street_male", "street_female"])
        self.assertEqual(self.rows(run("clothing", "check", out, code=0)), [])
        run("clothing", "split", self.pack, "--out", out, "--by", "colour", code=2)

    def test_a_full_component_starts_a_second_collection(self):
        top = next(i for p, i in pack.scan(self.src).items if i.slot == "jbib")
        cols = pack.arrange([(M, top)] * 256, "big")
        self.assertEqual([(c.name, c.count()) for c in cols], [("big_m", {"jbib": 255}), ("big_m_2", {"jbib": 1})])
        hats = [(M, pack.Item(slot, None, [], ymt.Prop())) for slot in ("p_head", "p_eyes") for _ in range(130)]
        self.assertEqual([sum(c.count().values()) for c in pack.arrange(hats, "big")], [255, 5])

    def test_damage_is_found(self):
        broken = self.home / "broken"
        shutil.copytree(self.pack, broken)
        s = broken / "stream" / f"{M}_street_m"
        (s / f"{M}_street_m^jbib_diff_001_b_uni.ytd").rename(s / f"{M}_street_m^jbib_diff_001_d_uni.ytd")
        shutil.copy(s / f"{M}_street_m^jbib_000_u.ydd", s / f"{M}_street_m^jbib_007_u.ydd")
        shutil.copy(s / f"{M}_street_m^jbib_000_u.ydd", s / f"{M}_street_m_jbib_001_u.ydd")
        w = broken / "stream" / f"{F}_street_f"
        (w / f"{F}_street_f^lowr_000_r.ydd").rename(w / f"{F}_street_f^lowr_000_u.ydd")
        (w / "mp_creaturemetadata_street_f.ymt").unlink()
        m = broken / "fxmanifest.lua"
        m.write_text(
            "\n".join(x for x in m.read_text(encoding="utf-8").splitlines() if not x.startswith("data_file 'SHOP_PED_APPAREL_META_FILE' 'mp_m")),
            encoding="utf-8",
        )
        got = {f["rule"] for f in self.rows(run("clothing", "check", broken, "--full", code=1))}
        want = {"CLOTH-MISSING", "CLOTH-EXTRA", "CLOTH-NAME", "CLOTH-RACE", "CLOTH-CREATURE", "CLOTH-REGISTER"}
        self.assertEqual(got, want)
        found = run("check", broken, "--full", code=1)["findings"]
        self.assertEqual({f["rule"] for f in (found if isinstance(found, list) else found["items"]) if f["rule"].startswith("CLOTH")}, want)

    def test_adding_textures_to_an_item(self):
        copy = self.home / "more"
        shutil.copytree(self.pack, copy)
        r = run("clothing", "texture", copy, "--item", "m/jbib_001", "--colour", "black,#d0b040", "--no-picture", code=0)
        self.assertEqual(r["textures_now"], 4)
        male = next(c for c in pack.read(copy).collections if c.name == "street_m")
        self.assertEqual([len(i.textures) for i in male.items["jbib"]], [1, 4])
        self.assertTrue(male.items["jbib"][0].first_person)
        self.assertLess(max(images.load(male.items["jbib"][1].textures[2]).data[:3]), 60)
        self.assertEqual(self.rows(run("clothing", "check", copy, code=0)), [])

    def test_replacing_an_item_of_the_game(self):
        out = self.home / "instead"
        item = run("clothing", "replace", self.src / "male/tops/red_shirt.ydd", "--as", "m/jbib 312", "--out", out, code=0)["replaces"]
        self.assertTrue((out / "stream" / item["model"]).is_file())
        self.assertTrue((out / "stream" / item["first_texture"]).is_file())
        self.assertEqual(pack.read(out).replacements[0].name.split("^")[0], f"{M}_{item['collection']}")
        self.assertEqual(self.rows(run("clothing", "check", out, code=0)), [])

    def test_bad_input(self):
        empty, x = self.home / "empty", self.home / "spare"
        empty.mkdir(exist_ok=True)
        coat = self.src / "male/tops/coat.ydd"
        for argv, part in (
            (("build", empty, "--out", x), "no clothing models"),
            (("build", self.src), "where should"),
            (("build", self.home / "nothing"), "no file or folder"),
            (("build", self.src, "--out", self.src), "inside"),
            (("build", self.src, "--out", x, "--name", "My Pack"), "pack name"),
            (("model", self.src / "clothing.json", "--slot", "tops"), "cannot be read"),
            (("replace", coat, "--as", "jbib", "--out", x), "names no item"),
            (("id", "m/jbib 9999"), "no official item"),
            (("info", empty), "no clothing pack"),
            (("texture", coat), "what should change"),
            (("texture", self.pack, "--item", "m/jbib_044", "--colour", "red"), "0 items match"),
            (("build", self.src, "--out", x, "--slot", "trouserz"), "no clothing slot"),
            (("texture", coat, "--colour", "reddish"), "not a colour"),
            (("check", empty), "no clothing models"),
            (("merge", empty, "--out", x), "no clothing collection"),
        ):
            r = run("clothing", *argv, code=2)
            self.assertIn(part, r["error"], argv)
            self.assertTrue(r["fix"])
        used = self.home / "in_use"
        used.mkdir(exist_ok=True)
        (used / "mine.txt").write_text("x", encoding="utf-8")
        self.assertIn("already holds files", run("clothing", "build", self.src, "--out", used, code=2)["error"])
        self.assertTrue((used / "mine.txt").is_file())


@needs("rage", "texconv")
class Models(Temp):
    def test_what_is_written_can_be_read(self):
        g = shapes.geometry("jbib")
        out = self.dir / "jbib_000_u.ydd"
        ydd.write("jbib_000_u", {"high": [g], "medium": [g], "low": [g]}, {}, out)
        d = rsc.drawables(out)[0]
        self.assertEqual(list(d.lods), ["high", "medium", "low"])
        back = d.lods["high"][0].vertices()
        self.assertEqual(list(back.indices), g.triangles)
        self.assertLess(max(abs(a - b) for p, q in zip(back.columns["Position"], g.positions) for a, b in zip(p, q)), 1e-4)
        self.assertEqual(set(back.columns["Colour0"]), {ydd.SHADE})
        self.assertTrue(all(sum(w) == 255 for w in back.columns["BlendWeights"]))
        self.assertEqual({t.name for t in d.textures}, {"jbib_normal_000", "jbib_spec_000"})

    def test_faults_in_models_are_found(self):
        def rules(slot="jbib", **how):
            f = shapes.model(self.dir / f"{slot}_000_u.ydd", slot, **how)
            row = ymt.Prop() if names.is_prop(slot) else ymt.Row(mods=(0, 0, 0, 0, 1.0 if slot == "feet" else 0.0))
            return {x["rule"] for x in check.model(f, pack.Item(slot, f, [], row))}

        self.assertEqual(rules(), set())
        self.assertEqual(rules(lift=1.0), {"CLOTH-PLACE"})
        self.assertEqual(rules(weights="spine"), {"CLOTH-WEIGHTS"})
        self.assertEqual(rules(weights=None), {"CLOTH-RIG"})
        self.assertEqual(rules(rings=80, lods=("high",)), {"CLOTH-LOD"})
        self.assertEqual(rules("feet"), {"CLOTH-HEELS"})
        self.assertEqual(rules("feet", heels=True), set())

    def test_a_heavy_file_names_what_is_heavy(self):
        """A model below the line for triangles was told to lose triangles; its normal map had a million pixels."""
        g, f = shapes.geometry("jbib"), self.dir / "jbib_000_u.ydd"
        noise = images.blank(1024, 1024, (128, 128, 255, 255)).save(self.dir / "bumps.png")
        ydd.write(f.stem, {k: [g] for k in ("high", "medium", "low")}, {"normal": noise}, f)
        row = next(x for x in check.model(f, pack.Item("jbib", f, [], ymt.Row())) if x["rule"] == "CLOTH-HEAVY")
        self.assertIn("jbib_normal_000 inside it has 1024x1024", row["message"])
        self.assertIn("--size 512", row["fix"])
        self.assertNotIn("--triangles", row["fix"])

    def test_a_logo_lands_on_the_side_it_was_sent_to(self):
        s = texture.surface(shapes.model(self.dir / "jbib_000_u.ydd"))
        img, logo = images.blank(256, 256, (40, 40, 40, 255)), images.blank(16, 16, (250, 220, 20, 255))
        got = texture.stamp(img, s, logo, "back", 0.1)
        self.assertGreater(got["covered"], 0.95)
        self.assertEqual(got["repeated"], 0)
        painted = [i % 256 for i in range(256 * 256) if img.data[i * 4] > 200]  # columns; the seam of the tube runs down the back
        self.assertTrue(painted and all(x < 40 or x > 216 for x in painted))
        with self.assertRaisesRegex(ForgeError, "no place"):
            texture.stamp(img, s, logo, "nose", 0.1)
        with self.assertRaisesRegex(ForgeError, "faces front"):
            texture.stamp(img, s, logo, "front,0,1.7", 0.1)


def _arms(widen=0.0):
    """Two tubes along the arms of the body, as parts() gives them."""
    pos, _, _, tri = shapes.tube(-0.05, 0.40, 0.17 + widen, 0.11 + widen)
    return [(pos, [[(38, 1.0)]] * len(pos), tri)]


class Body(Temp):
    def test_joints_and_arms_without_the_game(self):
        with mock.patch.object(body.vanilla, "ready", return_value=False):
            body.parts.cache_clear()
            r = run("clothing", "body", "--ped", "female", code=0)
            self.assertEqual(r["joints"]["wrist"], [0.49, 0.042, 0.012])
            self.assertIn("vanilla index", r["body"])
            self.assertIn("vanilla index", run("clothing", "body", "--out", self.dir / "b.obj", code=2)["next"])
        body.parts.cache_clear()

    def test_the_body_goes_into_a_file(self):
        with mock.patch.object(body, "parts", return_value={"uppr": _arms()}):
            run("clothing", "body", "--out", self.dir / "b.obj", code=0)
            self.assertIn("exists", run("clothing", "body", "--out", self.dir / "b.obj", code=2)["error"])
        lines = (self.dir / "b.obj").read_text().splitlines()
        self.assertIn("o body_uppr", lines)
        x, y, z = (float(v) for v in next(s for s in lines if s.startswith("v "))[2:].split())
        first = _arms()[0][0][0]
        self.assertTrue(all(abs(a - b) < 1e-4 for a, b in zip((x, -z, y), first)))  # Y up

    def test_sleeves(self):
        self.assertEqual([body.sleeves([(x, 0, 0)]) for x in (0.21, 0.33, -0.48)], ["no sleeves", "short sleeves", "long sleeves"])

    def test_the_ped_comes_from_name_or_folder(self):
        for path, want in (("x/female/jbib/a.ydd", "f"), ("mp_f_freemode_01_p^jbib_000_u.ydd", "f"), ("male/a.ydd", "m"), ("a.ydd", "m")):
            self.assertEqual(look.ped_of(Path(path)), want, path)

    def test_out_is_a_picture_or_a_folder(self):
        """`clothing view --out views` wrote views.png and then reported that Blender drew nothing."""
        for out, want in (("v.png", "v.png"), ("V.PNG", "V.PNG"), ("views", "views/a.png"), ("", "a.png")):
            self.assertEqual(look.target(out, "a.png"), Path(want))

    @needs("blender")
    def test_every_colour_and_skin_that_shows(self):
        """clothing view drew texture a only, and said nothing of skin outside the cloth."""
        f = shapes.model(self.dir / "male" / "jbib_000_u.ydd")
        for letter, colour in (("a", (160, 40, 40, 255)), ("b", (40, 160, 40, 255)), ("c", (40, 40, 160, 255))):
            shapes.picture(f.with_name(f"jbib_diff_000_{letter}_uni.png"), colour)
        for widen, seen in ((0.0, False), (0.04, True)):
            with mock.patch.object(body, "parts", return_value={"uppr": _arms(widen)}):
                r = run("clothing", "view", f, "--out", self.dir / "v.png", code=0)
            self.assertEqual([t[14:15] for t in r["textures"]], ["a", "b", "c"])
            self.assertEqual((r["sleeves"], r["arms"]), ("no sleeves", 2))
            self.assertEqual("skin_through" in r, seen, r)
        img = images.load(self.dir / "v.png").data
        self.assertTrue(any(img[i + 1] > 2 * img[i] and img[i + 1] > 2 * img[i + 2] for i in range(0, len(img), 4)))  # green is there
        with mock.patch.object(body, "parts", return_value={}):
            self.assertIn("dummy", run("clothing", "view", f, "--out", self.dir / "v.png", code=0)["on"])


if __name__ == "__main__":
    unittest.main()
