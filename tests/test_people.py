"""Tattoos, add-on peds, models from meshes, and the templates about people. Every picture, model and ped is made in code."""

import json
import shutil
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

from support import FIXTURES, Temp, needs, run

sys.path.insert(0, str(FIXTURES / "clothing"))
import shapes

from fivemforge import scaffold
from fivemforge.clothing import images, names, numbers, pack, peds, rsc, tattoo, ymt
from fivemforge.resources import Resource
from fivemforge.util import ForgeError

M, F = names.PEDS["m"], names.PEDS["f"]


def rules(report: dict) -> set[str]:
    rows = report.get("findings", [])
    return {f["rule"] for f in (rows if isinstance(rows, list) else rows["items"])}


def pixel(img, x: int, y: int) -> tuple:
    i = (y * img.width + x) * 4
    return tuple(img.data[i : i + 4])


def design(path: Path, size=(64, 64), paper=(0, 0, 0, 0), ink=(10, 10, 10, 255)) -> Path:
    """A bar in the upper half, so that upside down and stretched pictures show."""
    img = images.blank(*size, paper)
    for y in range(size[1] // 4, size[1] // 2):
        for x in range(size[0] // 4, size[0] * 3 // 4):
            img.blend(x, y, ink, 1.0)
    path.parent.mkdir(parents=True, exist_ok=True)
    return img.save(path)


@needs("rage", "texconv")
class Tattoos(Temp):
    def ink(self, **how) -> Path:
        design(self.dir / "ink/skull@left-forearm.png")
        design(self.dir / "ink/back/wings.png", (64, 32))
        return self.dir / "ink"

    def build(self, *more, code=0) -> dict:
        return run("tattoo", "build", self.ink(), "--out", self.dir / "res/ink", "--no-picture", *more, code=code)

    def test_pictures_become_a_resource_that_passes(self):
        got = self.build()
        out = self.dir / "res/ink"
        self.assertEqual((got["collection"], got["designs"], rules(got)), ("ink_overlays", 2, set()))
        run("check", out, code=0)
        self.assertEqual(rules(run("tattoo", "check", out, code=0)), set())
        rows = {p["name"]: p for p in tattoo.overlays(out / "ink_overlays.xml")["presets"]}
        self.assertEqual(set(rows), {"ink_skull_M", "ink_skull_F", "ink_wings_M", "ink_wings_F"})
        self.assertEqual(rows["ink_skull_M"]["zone"], "ZONE_LEFT_ARM")
        texture = rsc.textures(out / "stream/ink_wings.ytd")[0]
        self.assertEqual((texture.name, texture.width), ("ink_wings", texture.height), "wide pictures are padded, not stretched")
        self.assertIn('collection = "ink_overlays"', (out / "illenium_tattoos.txt").read_text(encoding="utf-8"))

    @needs("blender")
    def test_the_picture_is_drawn(self):
        """The renderer that clothing shares wanted a row and a body in every figure: no tattoo picture came out, and `build` failed."""
        self.build()
        for what, more in ((self.dir / "res/ink", ()), (self.dir / "ink/back/wings.png", ("--place", "back"))):
            got = run("tattoo", "view", what, *more, "--out", self.dir / "pics", code=0)
            img = images.load(got["picture"])
            self.assertEqual(Path(got["picture"]).parent, self.dir / "pics")
            self.assertTrue(any(max(img.data[i : i + 3]) < 60 for i in range(0, len(img.data), 4)), "no ink in the picture")

    def test_shop_ids_stay_when_designs_are_added(self):
        self.build()
        before = {s["preset"]: s["id"] for s in tattoo.shop(self.dir / "res/ink/shop_tattoo.meta")}
        design(self.dir / "ink/chest/anchor.png")
        self.build("--force")
        after = {s["preset"]: s["id"] for s in tattoo.shop(self.dir / "res/ink/shop_tattoo.meta")}
        self.assertEqual({k: after[k] for k in before}, before)
        self.assertEqual(len(set(after.values())), len(after))

    def test_white_paper_goes_and_ink_stays(self):
        d = tattoo.Design(design(self.dir / "p.png", paper=(255, 255, 255, 255)), "p", "chest", white=True)
        img, _ = tattoo.canvas(d, 64)
        self.assertEqual(pixel(img, 2, 2)[3], 0)
        self.assertGreater(pixel(img, 32, 20)[3], 230)
        self.assertLess(max(pixel(img, 32, 20)[:3]), 30)

    def test_a_fade_becomes_a_tinted_overlay_of_the_head(self):
        design(self.dir / "ink/fade.png")
        spec = {"name": "ink", "tattoos": [{"image": "fade.png", "place": "hair", "fade": True, "ped": "male"}]}
        (self.dir / "ink/tattoos.json").write_text(json.dumps(spec), encoding="utf-8")
        run("tattoo", "build", self.dir / "ink", "--out", self.dir / "fades", "--no-picture", code=0)
        text = (self.dir / "fades/ink_overlays.xml").read_text(encoding="utf-8")
        self.assertIn('<usesTintColor value="true" />', text)
        self.assertIn("<zone>ZONE_HEAD</zone>", text)
        self.assertNotIn("GENDER_FEMALE", text)

    def test_damage_is_found(self):
        self.build()
        out = self.dir / "res/ink"
        (out / "stream/ink_wings.ytd").unlink()
        overlay = out / "ink_overlays.xml"
        overlay.write_text(overlay.read_text(encoding="utf-8").replace("ZONE_LEFT_ARM", "ZONE_ELBOW", 1), encoding="utf-8")
        manifest = out / "fxmanifest.lua"
        manifest.write_text(manifest.read_text(encoding="utf-8").replace("data_file 'PED_OVERLAY_FILE' 'ink_overlays.xml'", ""), encoding="utf-8")
        want = {"TATTOO-TEXTURE", "TATTOO-ZONE", "TATTOO-REGISTER"}
        self.assertEqual(rules(run("tattoo", "check", out, "--full", code=1)), want)
        self.assertLessEqual(want, rules(run("check", out, code=1)))

    def test_two_packs_with_one_name_are_found(self):
        self.build()
        shutil.copytree(self.dir / "res/ink", self.dir / "res/ink2")
        self.assertIn("TATTOO-TWICE", rules(run("check", self.dir / "res", code=1)))

    def test_bad_input(self):
        plain = design(self.dir / "skull.png")
        self.assertIn("left-forearm", json.dumps(run("tattoo", "build", plain, "--place", "left-forarm", "--out", self.dir / "o", code=2)))
        self.assertIn("where on the body", run("tattoo", "build", plain, "--out", self.dir / "o", code=2)["error"])
        self.assertIn("fix", run("tattoo", "build", self.dir / "nothing", "--out", self.dir / "o", code=2))
        self.build()
        self.assertIn("finished", run("tattoo", "build", self.dir / "res/ink", "--out", self.dir / "o", code=2)["error"])
        self.assertIn("fix", run("tattoo", "check", self.dir / "nothing", code=2))
        self.assertFalse((self.dir / "o").exists())


class Places(unittest.TestCase):
    def test_every_place_is_on_the_body_for_both(self):
        got = run("tattoo", "places", "--full", code=0)
        self.assertGreaterEqual(len(tattoo.places()), 40)
        self.assertIn("left-forearm", json.dumps(got))
        for name, p in tattoo.places().items():
            for sex in "mf":
                u, v, scale = p[sex]
                self.assertTrue(-0.1 <= u <= 1.1 and -0.2 <= v <= 1.2 and 0 < scale <= 0.7, (name, sex, p[sex]))


@needs("rage", "texconv")
class Peds(Temp):
    """A ped of one top and no head, packed or as single files. The .yft is only a header: the forge copies it and never opens it."""

    def ped(self, name: str, streamed=False, rows=1) -> Path:
        home = self.dir / "in" / name
        home.mkdir(parents=True)
        flags = 0x10000000  # one small page
        (home / f"{name}.yft").write_bytes(b"RSC7" + struct.pack("<III", 162, flags, 0) + zlib.compress(bytes(512))[2:-4])
        ymt.write(ymt.variation_xml(ymt.Variation("", {11: [ymt.Row() for _ in range(rows)]})), home / f"{name}.ymt")
        png = shapes.picture(self.dir / "t.png")
        if streamed:
            shapes.model(home / name / "jbib_000_u.ydd")
            images.ytd(png, home / name / "jbib_diff_000_a_uni.ytd", "jbib_diff_000_a_uni")
        else:
            made = shapes.model(self.dir / "tmp" / "jbib_000_u.ydd")
            made.replace(home / f"{name}.ydd")
            images.ytd(png, home / f"{name}.ytd", "jbib_diff_000_a_uni")
        return home

    def test_a_replacement_becomes_a_ped_of_its_own(self):
        out = self.dir / "guard"
        got = run("ped", "new", self.ped("ig_someone"), "--name", "my_guard", "--gender", "female", "--out", out, code=0)
        self.assertEqual((got["peds"][0]["model"], got["peds"][0]["kind"], rules(got)), ("my_guard", "packed", {"PED-HEAD"}))
        self.assertEqual({f.name for f in (out / "stream").iterdir()}, {f"my_guard{e}" for e in (".ydd", ".yft", ".ymt", ".ytd")})
        e = peds.entries(out / "peds.meta")[1]["my_guard"]
        self.assertEqual(
            (e.findtext("MovementClipSet"), e.findtext("Pedtype"), e.find("IsStreamedGfx").get("value")), ("move_f@generic", "CIVFEMALE", "false")
        )
        run("check", out, code=0)
        self.assertEqual(run("ped", "info", out, code=0)["peds"]["items"][0]["components"], {"jbib": 1})

    def test_a_comment_with_dashes_does_not_hide_the_file(self):
        """The game reads a comment up to the next -->; strict XML would refuse everything in the file."""
        xml = peds.meta_xml([peds.entry("a_c_beast", "male", False, False)]).replace("<InitDatas>", "<!---guards--one---><InitDatas>")
        self.assertIn("<!---", xml)
        self.assertIn("a_c_beast", peds.entries(self.write("peds.meta", xml))[1])

    def test_a_streamed_ped_gets_its_file_names_and_the_warning(self):
        out = self.dir / "res"
        got = run("ped", "new", self.ped("dancer", streamed=True), "--gender", "male", "--out", out, code=0)
        self.assertIn("subdir_file_mapping", json.dumps(got["watch"]))
        self.assertIn("dancer^jbib_000_u.ydd", {f.name for f in (out / "stream").iterdir()})
        self.assertEqual(peds.entries(out / "peds.meta")[1]["dancer"].find("IsStreamedGfx").get("value"), "true")
        self.assertEqual(pack.read(out).items, [], "a whole ped is no clothing pack")
        run("check", out, code=0)

    def test_the_entry_it_came_with_is_kept(self):
        home = self.ped("a_c_beast")
        self.assertIn("peds.meta", run("ped", "new", home, "--gender", "male", "--out", self.dir / "o", code=2)["error"])
        xml = peds.meta_xml([peds.entry("a_c_beast", "male", False, False)]).replace("move_m@generic", "creatures@beast@move")
        (home / "peds.meta").write_text(xml, encoding="utf-8")
        run("ped", "new", home, "--name", "hell_hound", "--out", self.dir / "o", code=0)
        self.assertEqual(peds.entries(self.dir / "o/peds.meta")[1]["hell_hound"].findtext("MovementClipSet"), "creatures@beast@move")

    def test_damage_is_found(self):
        out = self.dir / "res/guard"
        run("ped", "new", self.ped("guard", rows=2), "--gender", "male", "--out", out, code=0)
        self.assertEqual(rules(run("ped", "check", out, code=0)), {"PED-VARIATION", "PED-HEAD"})
        shutil.copytree(out, self.dir / "res/guard2")
        meta = self.dir / "res/guard2/peds.meta"
        text = meta.read_text(encoding="utf-8")
        meta.write_text(text.replace('<IsStreamedGfx value="false" />', '<IsStreamedGfx value="true" />'), encoding="utf-8")
        found = rules(run("check", self.dir / "res", code=1))
        self.assertLessEqual({"PED-TWICE", "PED-KIND"}, found)

    def test_bad_input(self):
        home = self.ped("someone")
        self.assertIn("--gender", run("ped", "new", home, "--out", self.dir / "o", code=2)["fix"])
        self.assertIn("model name", run("ped", "new", home, "--name", "My Guard", "--gender", "male", "--out", self.dir / "o", code=2)["error"])
        self.assertIn("--out", run("ped", "new", home, "--gender", "male", code=2)["fix"])
        (home / "someone.ytd").unlink()
        self.assertIn("someone.ytd", run("ped", "new", home, "--gender", "male", "--out", self.dir / "o", code=2)["error"])
        self.assertIn("no ped", run("ped", "info", self.dir / "tmp", code=2)["error"])
        self.assertFalse((self.dir / "o").exists())

    def test_the_sixth_ped_needs_a_setting_on_enhanced(self):
        text = peds.meta_xml([peds.entry(f"guard_{i}", "male", False, False) for i in range(6)])
        res = self.resource("many", {"peds.meta": text}, "files { 'peds.meta' }\ndata_file 'PED_METADATA_FILE' 'peds.meta'")
        self.assertIn("PED-POOL", {f["rule"] for f in peds.check(Resource(res), enhanced=True)[0]})
        self.assertNotIn("PED-POOL", {f["rule"] for f in peds.check(Resource(res))[0]})


@needs("rage", "texconv")
class Hair(Temp):
    def test_a_picture_becomes_the_mask_the_game_tints(self):
        img = images.blank(64, 64, (120, 80, 40, 255))
        for x in range(0, 64, 8):
            for y in range(64):
                img.blend(x, y, (40, 25, 10), 1.0)
        self.assertFalse(images.is_hair_mask(img))
        mask = images.hair_mask(img)
        self.assertTrue(images.is_hair_mask(mask))
        self.assertLess(pixel(mask, 0, 5)[1], pixel(mask, 4, 5)[1], "strands keep their shade")
        img.save(self.dir / "hair.png")
        got = run("clothing", "texture", self.dir / "hair.png", "--hair", "--out", self.dir / "out", "--no-picture", code=0)
        made = [f for f in (self.dir / "out").rglob("*") if f.suffix in (".png", ".ytd")]
        self.assertTrue(made, got)


@needs("rage", "texconv", "blender")
class Meshes(Temp):
    """The way of a stranger: an .obj in, a pack out, then a logo and the UV map."""

    @classmethod
    def setUpClass(cls):
        cls.home = Path(tempfile.mkdtemp(prefix="forge-mesh-"))
        cls.addClassCleanup(shutil.rmtree, cls.home, ignore_errors=True)
        pos, nor, uv, tri = shapes.tube(-0.10, 0.45, 0.20, 0.14, rings=12, sides=32)
        rows = [f"v {x:.5f} {z:.5f} {-y:.5f}" for x, y, z in pos] + [f"vt {u:.5f} {1 - v:.5f}" for u, v in uv]
        rows += [f"vn {x:.5f} {z:.5f} {-y:.5f}" for x, y, z in nor]
        rows += ["f " + " ".join(f"{i + 1}/{i + 1}/{i + 1}" for i in tri[k : k + 3]) for k in range(0, len(tri), 3)]
        (cls.home / "shirt.obj").write_text("\n".join(rows) + "\n", encoding="utf-8")
        cls.work = cls.home / "work"
        picture = shapes.picture(cls.home / "red.png")
        run("clothing", "model", cls.home / "shirt.obj", "--slot", "tops", "--ped", "male", "--image", picture, "--out", cls.work, code=0)

    def test_the_mesh_is_wearable(self):
        ydd = next(self.work.rglob("*.ydd"))
        d = rsc.drawables(ydd)[0]
        self.assertLessEqual({"high", "medium", "low"}, set(d.lods))
        self.assertTrue(list(self.work.rglob("*.png")) or list(self.work.rglob("*.ytd")))
        run("clothing", "build", self.work, "--out", self.home / "res/shirts", code=0)
        self.assertEqual(rules(run("clothing", "check", self.home / "res/shirts", code=0)), set())

    def test_logo_and_uv_map(self):
        ydd = next(self.work.rglob("*.ydd"))
        logo = design(self.home / "logo.png", ink=(255, 255, 0, 255))
        out = self.home / "logo_out"
        got = run("clothing", "texture", ydd, "--logo", logo, "--at", "back", "--width", 0.2, "--template", out / "uv.png", "--out", out, code=0)
        self.assertTrue((out / "uv.png").is_file(), got)
        self.assertTrue([f for f in out.rglob("*") if f.suffix in (".ytd", ".png") and f.name != "uv.png"])


class Before(Temp):
    def after(self) -> Path:
        table = {}
        for ped in (M, F):
            at, rows = {}, []
            for name, counts in [*numbers.loaded(ped), ("mypack", {"jbib": ["1"] * 10})]:
                rows.append({"name": name, "slots": {s: {"first": at.get(s, 0), "count": len(n)} for s, n in counts.items()}})
                for s, n in counts.items():
                    at[s] = at.get(s, 0) + len(n)
            table[ped] = rows
        return self.write("data/after.json", json.dumps(table))

    def test_the_numbers_of_an_older_build(self):
        got = run("clothing", "before", self.after(), "--build", 3258, code=0)
        self.assertEqual(got["packs"][M], ["mypack"])
        last = json.loads((self.dir / "data/before.json").read_text(encoding="utf-8"))[M][-1]
        self.assertEqual((last["name"], last["slots"]["jbib"]["first"]), ("mypack", numbers.totals(M, build=3258)["jbib"]))
        self.assertIn("exists", run("clothing", "before", self.dir / "data/after.json", code=2)["error"])

    def test_other_files_are_refused(self):
        self.assertIn("no number table", run("clothing", "before", self.write("x.json", "[]"), code=2)["error"])
        self.assertIn("no number table", run("clothing", "before", self.write("x.md", "text"), code=2)["error"])


@needs("sim")
class Templates(Temp):
    def passes(self, kind: str, *options, frameworks=(None,)):
        where = self.dir / kind
        run("new", kind, kind, "--in", self.dir, *options, code=0)
        report = run("check", where, code=0)
        self.assertEqual((report["errors"], report["warnings"]), (0, 0), report)
        for framework in frameworks:
            run("test", where, *(["--framework", framework] if framework else []), code=0)
        return where

    @needs("libs", "esx", "qbcore", "qbox", "ox")
    def test_outfits(self):
        for framework in scaffold.kinds()["outfits"]["vars"]["framework"]["choices"]:
            if framework == "own":  # needs a server with that core: test_templates runs it there
                continue
            with self.subTest(framework):
                every = ("esx", "qbcore", "qbox", "ox") if framework == "auto" else (None,)
                where = self.passes("outfits", "--set", f"framework={framework}", frameworks=every)
                shutil.move(where, self.dir / f"done_{framework}")

    def test_the_first_outfits_exist_in_the_game(self):
        file = Path(scaffold.__file__).parent / "templates/outfits/files/data/outfits.json"
        for outfit in json.loads(file.read_text(encoding="utf-8"))["{{job}}"]:
            for sex, ped in (("male", M), ("female", F)):
                look = outfit[sex]
                rows = [(names.COMPONENTS[p["slot"]], p) for p in look["components"]]
                rows += [(names.PROPS[p["slot"]], p) for p in look["props"] if p["index"] >= 0]
                for slot, p in rows:
                    self.assertGreaterEqual(numbers.to_global(ped, p["collection"], slot, p["index"])["textures"], p["texture"] + 1)

    def test_clothing_migrate(self):
        self.passes("clothing-migrate")


class Names(unittest.TestCase):
    def test_a_wrong_place_is_an_answer_not_a_crash(self):
        with self.assertRaises(ForgeError) as e:
            tattoo.place("lft forearm")
        self.assertIn("left-forearm", str(e.exception.fix))


if __name__ == "__main__":
    unittest.main()
