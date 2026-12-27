"""Freemode selections by collection and local number, with and without an indexed game."""

import json
import sys
import unittest
from unittest import mock

from support import FIXTURES, Temp, needs, run

from fivemforge import vanilla
from fivemforge.clothing import appearance
from fivemforge.util import ForgeError


class Appearance(Temp):
    def resolve(self, **fields):
        return appearance.resolve(self.write("looks/look.json", json.dumps({"gender": "male", **fields})))

    def test_bad_selections_are_input_errors_before_extraction(self):
        top = {"slot": "tops", "localIndex": 0}
        for fields in (
            {"gender": "neutral"}, {"paks": []}, {"packs": "pack"}, {"components": {}},
            {"hair": {"color": 1}}, {"hair": {"localIndex": 1, "highlight": 64}},
            {"components": [top, {"component_id": 11, "localIndex": 1}]},
            {"head": {"localIndex": 0}, "components": [{"slot": "face", "localIndex": 1}]},
            {"props": [top]}, {"components": [{"slot": "hat", "localIndex": 0}]},
            {"props": [{"slot": "hat", "localIndex": -2}]}, {"components": [dict(top, localIndex=-1)]},
            {"components": [dict(top, slot="oops-tops")]}, {"props": [{"slot": "hat", "localIndex": -1, "texture": 1}]},
            {"components": [{"slot": "tops", "drawable": 0}]}, {"components": [dict(top, drawable=2)]},
            {"components": [dict(top, localIndex=True)]}, {"components": [dict(top, texture=16)]},
            {"components": [dict(top, localIndex=16)]}, {"props": [{"prop_id": -1, "localIndex": 0}]},
            {"components": [dict(top, collection="female_heist")]}, {"components": [dict(top, collection=None)]},
            {"skin": -1}, {"headBlend": {"shapeMix": float("nan")}}, {"faceFeatures": {"noseWidth": 1.1}},
            {"faceFeatures": {"noiseWidth": 0}}, {"tattoos": [{"collection": "ink"}]},
        ):
            with self.subTest(fields=fields), mock.patch.object(appearance.place, "fetch") as fetch:
                with self.assertRaises(ForgeError) as error:
                    self.resolve(**fields)
                self.assertEqual(error.exception.code, 2)
                fetch.assert_not_called()

    def test_malformed_or_duplicate_json(self):
        for data in ("[", "[]", '{"gender":"male","gender":"female"}'):
            with self.subTest(data=data), self.assertRaises(ForgeError):
                appearance.resolve(self.write("look.json", data))

    def test_names_numbers_and_selected_textures(self):
        def extract(places):
            return {at: self.write(at, "fixture") for at in places}

        ink = [{"collection": "ink", "overlay": "flower"}]
        with mock.patch.object(vanilla, "file", lambda stem, ext: {"at": f"{stem}.{ext}"}), \
                mock.patch.object(appearance.place, "fetch", side_effect=extract) as fetch:
            look, parts, notes = self.resolve(
                hair={"localIndex": 1, "color": 4, "highlight": 3}, skin=3, tattoos=ink,
                faceFeatures={"noseWidth": -0.25}, headBlend={"shapeSecond": 15, "shapeMix": 0.3},
                components=[{"component_id": 11, "localIndex": 0, "texture": 2}],
                props=[{"prop_id": 0, "localIndex": 0, "texture": 1}],
            )
        fetch.assert_called_once()
        by_slot = {p.slot: p for p in parts}
        self.assertEqual(set(by_slot), {"head", "hair", "uppr", "lowr", "feet", "jbib", "p_head"})
        self.assertEqual(by_slot["jbib"].texture.name, "mp_m_freemode_01^jbib_diff_000_c_uni.ytd")
        self.assertEqual(by_slot["p_head"].texture.name, "mp_m_freemode_01_p^p_head_diff_000_b.ytd")
        self.assertEqual(look["hair"]["style"], 0)
        self.assertEqual(look["hair"]["localIndex"], 1)
        self.assertEqual(look["headBlend"]["skinFirst"], 3)
        self.assertEqual(look["headBlend"]["shapeSecond"], 15)
        self.assertEqual(look["faceFeatures"]["noseWidth"], -0.25)
        self.assertEqual(look["tattoos"], ink)
        self.assertTrue(notes)
        for item in look["components"] + look["props"]:
            self.assertEqual((item["collection"], item["drawable"], item["collectionDrawable"]), ("", 0, 0))

    def test_unavailable_explicit_asset_names_the_piece(self):
        with mock.patch.object(vanilla, "file", return_value=None):
            with self.assertRaisesRegex(ForgeError, "p_head"):
                self.resolve(props=[{"slot": "hat", "localIndex": 0}])
            with self.assertRaisesRegex(ForgeError, "default head") as error:
                self.resolve()
            self.assertEqual(error.exception.next, "fivemforge vanilla index")

    def test_payload_without_game_or_pack(self):
        spec = self.write("look.json", json.dumps({
            "gender": "female", "packs": ["missing"], "head": {"collection": "custom_f", "localIndex": 9}
        }))
        with mock.patch.object(appearance.place, "fetch") as fetch:
            look = appearance.payload(spec)
            fetch.assert_not_called()
        self.assertEqual(look["components"][0]["localIndex"], 9)
        self.assertEqual(look["headBlend"]["shapeFirst"], 21)
        self.assertNotIn("tattoos", look)

    def test_explicit_clear_needs_no_prop_file(self):
        with mock.patch.object(vanilla, "file", return_value={"at": "base"}) as lookup, \
                mock.patch.object(appearance.place, "fetch", return_value={"base": self.dir}):
            look, parts, _ = self.resolve(props=[{"slot": "hat", "localIndex": -1}], tattoos=[])
        self.assertEqual(look["tattoos"], [])
        self.assertEqual(look["props"][0]["localIndex"], -1)
        self.assertNotIn("p_head", [part.slot for part in parts])
        self.assertFalse(any("p_head" in call.args[0] for call in lookup.call_args_list))

    @needs("rage")
    def test_relative_pack_and_missing_texture(self):
        sys.path.insert(0, str(FIXTURES / "clothing"))
        self.addCleanup(sys.path.pop, 0)
        import shapes

        src = self.dir / "src"
        shapes.model(src / "male/tops/shirt.ydd")
        shapes.picture(src / "male/tops/shirt_a.png")
        shapes.picture(src / "male/tops/shirt_b.png")
        with mock.patch.dict(shapes.SHAPES, head=[{"z0": 0.51, "z1": 0.81, "rx": 0.09, "ry": 0.11}]):
            shapes.model(src / "male/head/face.ydd", "head")
        shapes.picture(src / "male/head/face.png")
        run("clothing", "build", src, "--out", self.dir / "street", code=0)
        top = {"slot": "tops", "collection": "street_m", "localIndex": 0, "texture": 1}
        head = {"collection": "street_m", "localIndex": 0}
        with mock.patch.object(vanilla, "file", return_value={"at": "base"}), \
                mock.patch.object(appearance.place, "fetch", return_value={"base": src}):
            look, parts, notes = self.resolve(packs=["../street"], components=[top], head=head)
            self.assertEqual(parts[0].slot, "head")
            self.assertIn("street_m^head_000", parts[0].model.name)
            self.assertTrue(parts[0].texture.is_file())
            with self.assertRaisesRegex(ForgeError, "no collection"):
                self.resolve(gender="female", packs=["../street"], head=head)
            with self.assertRaisesRegex(ForgeError, "duplicate collection"):
                self.resolve(packs=["../street", "../street"], head=head)
            with self.assertRaisesRegex(ForgeError, "out of range"):
                self.resolve(packs=["../street"], components=[dict(top, texture=2)])
            shirt = next(p for p in parts if p.slot == "jbib")
            self.assertIn("_b_uni.ytd", shirt.texture.name)
            self.assertTrue(notes)
            self.assertIn("street_m", [x["collection"] for x in look["components"]])
            shirt.texture.unlink()
            with self.assertRaisesRegex(ForgeError, "texture"):
                self.resolve(packs=["../street"], components=[top])

    @needs("rage")
    @unittest.skipUnless(vanilla.ready(), "fivemforge vanilla index")
    def test_game_body_and_dlc_top(self):
        for gender in ("male", "female"):
            top = {"slot": "tops", "collection": gender + "_heist", "localIndex": 2}
            look, parts, _ = self.resolve(gender=gender, components=[top])
            self.assertEqual(look["model"], f"mp_{gender[0]}_freemode_01")
            self.assertEqual({p.slot for p in parts}, {"head", "hair", "uppr", "lowr", "feet", "jbib"})
            self.assertTrue(all(p.model.is_file() and p.texture.is_file() for p in parts))
            self.assertTrue(any("jbib_002_u.ydd" in p.model.name for p in parts))
