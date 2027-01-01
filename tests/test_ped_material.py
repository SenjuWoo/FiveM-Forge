"""What makes a ped or a garment look wrong in the game although the file is whole: strands in the head, and maps that do not shine."""
from __future__ import annotations

import struct
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from support import Temp, needs, run

sys.path.insert(0, str(Path(__file__).parent / "fixtures" / "clothing"))
import shapes

from fivemforge import rage
from fivemforge.clothing import check, images, pack, peds, rig, strands, ydd, ymt


class Shine(Temp):
    def test_roughness_becomes_the_values_of_the_game(self):
        def made(rough):
            got = images.gloss(images.blank(1, 1, (0, rough, 0, 255)))
            return [got.channel(i)[0] for i in range(4)]

        cloth, skin, metal = made(232), made(128), made(51)
        for got, (red, green) in ((cloth, (25, 30)), (skin, (140, 60)), (metal, (225, 200))):
            self.assertLess(abs(got[0] - red), 12, got)
            self.assertLess(abs(got[1] - green), 15, got)
            self.assertEqual(got[2:], [0, 0], "no grain on what nobody knows the cloth of")

    @needs("texconv")
    def test_a_grey_picture_asks_for_no_grain(self):
        for given, want in (((90, 90, 90, 255), (90, 90, 0, 0)), ((22, 30, 58, 255), (22, 30, 58, 255))):
            png = images.blank(4, 4, given).save(self.dir / "given.png")
            self.assertEqual(tuple(images.load(images.shine(png, self.dir)).data[:4]), want)

    def test_ped_check_goes_on_after_a_damaged_file(self):
        f = self.dir / "guard.ydd"
        f.write_bytes(b"RSC7" + (165).to_bytes(4, "little") + bytes(8) + b"\xff" * 60)
        told = []
        peds._deep(peds.Ped("guard", {".ydd": f}), "stream/", lambda rule, file, said, *_: told.append((rule, said)))
        self.assertEqual([r for r, _ in told], ["PED-FILE"])
        self.assertIn("damaged", told[0][1])


@needs("rage", "texconv")
class Written(Temp):
    def made(self, name, material="cloth"):
        g, f = shapes.geometry("jbib"), self.dir / f"{name}.ydd"
        g.material = material
        ydd.write(name, {k: [g] for k in ("high", "medium", "low")}, {}, f)
        return f

    def test_an_item_without_maps_shines_like_a_shirt(self):
        """The neutral map was BC1 with alpha 0, which is black: nothing shone."""
        for name, grain in (("jbib_000_u", 255), ("uppr_000_r", 0)):
            xml = self.dir / f"{name}.ydd.xml"
            rage.to_xml(self.made(name), xml)
            shaders = {s.findtext("Name"): {p.get("name"): p for p in s.find("Parameters")} for s in ET.parse(xml).iterfind("Item/ShaderGroup/Shaders/Item")}
            self.assertEqual([float(shaders[s]["specularIntensityMult"].get("x")) for s in ("ped", "ped_default")], [1.0, 0.125])
            self.assertEqual(float(shaders["ped"]["specularFalloffMult"].get("x")), 250)
            img = images.load(next((self.dir / name).glob("*spec*.dds")))
            for i, (got, want) in enumerate(zip((img.channel(k)[0] for k in range(4)), (22, 30, 58, grain))):
                self.assertLess(abs(got - want), 5, f"{name} channel {i}")

    def test_a_map_keeps_its_values_far_away(self):
        """With alpha 0 the encoder weighed the colour away in every smaller level, and when it made the picture smaller."""
        given = images.gloss(images.blank(300, 300, (0, 128, 0, 255))).save(self.dir / "shine.png")
        g, f = shapes.geometry("jbib"), self.dir / "jbib_000_u.ydd"
        ydd.write(f.stem, {k: [g] for k in ("high", "medium", "low")}, {"specular": given}, f)
        rage.to_xml(f, self.dir / "x.ydd.xml")
        data = next(self.dir.rglob("jbib_spec*.dds")).read_bytes()
        self.assertEqual(rage.dds_size(next(self.dir.rglob("jbib_spec*.dds"))), (256, 256, 7))
        at, side = 128, 256
        while side >= 4:      # BC3: a block is 16 bytes, its first colour stands at 8
            red = struct.unpack_from("<H", data, at + 8)[0] >> 11
            self.assertLess(abs(red * 255 / 31 - 140), 12, f"{side} pixels")
            at, side = at + side * side, side // 2

    def test_a_repainted_shine_map_keeps_them_too(self):
        png = images.gloss(images.blank(128, 128, (0, 128, 0, 255))).save(self.dir / "jbib_spec_000.png")
        run("texture", "make", png, "--out", self.dir / "dds", code=0)
        data = next((self.dir / "dds").glob("*.dds")).read_bytes()
        self.assertEqual(data[84:88], b"DXT5")
        self.assertGreater(struct.unpack_from("<H", data, 128 + 128 * 128 + 8)[0] >> 11, 15, "the second level")

    def test_strands_in_the_head_are_named_and_hair_is_not(self):
        for slot, kind, want in (("head", "hair", True), ("hair", "hair", False), ("head", "cloth", False)):
            f = self.made(f"{slot}_000_u", kind)
            self.assertEqual(want, "CLOTH-HAIR" in {x["rule"] for x in check.model(f, pack.Item(slot, f, [], ymt.Row()))}, (slot, kind))
            self.assertEqual(want, strands.in_ped(f), (slot, kind))


@needs("rage", "texconv")
class Heads(Written):
    def test_a_head_without_skeleton_is_named(self):
        bones = '<Skeleton><Unknown1C value="0" /><Unknown50 value="0" /><Unknown54 value="0" /><Unknown58 value="0" /><Bones><Item><Name>SKEL_ROOT' \
                '</Name><Tag value="0" /><Index value="0" /><ParentIndex value="-1" /><SiblingIndex value="-1" /><Flags>RotX</Flags><Translation x="0" ' \
                'y="0" z="0" /><Rotation x="0" y="0" z="0" w="1" /><Scale x="1" y="1" z="1" /><TransformUnk x="0" y="4" z="-3" w="0" /></Item></Bones></Skeleton>'
        g, want = shapes.geometry("jbib"), {"head_000_r": ["error"], "head_001_u": ["error", "warning"], "jbib_000_u": ["warning"]}
        for name, levels in want.items():
            f = self.made(name)
            self.assertEqual([x for x, _ in rig.faults(f)], levels, name)
        self.assertEqual(rig.faults(f, "jbib_000_u"), [], "a streamed part is no whole ped")
        self.assertEqual([x for x, _ in rig.faults(self.dir / "head_001_u.ydd", animal=True)], ["error"], "a chimp has a head_000_u")
        ydd.write("head_002_r", {k: [g] for k in ("high", "medium", "low")}, {}, self.dir / "good.ydd", skeleton=bones)
        self.assertEqual(rig.faults(self.dir / "good.ydd"), [])
        told = []
        self.write("no.ymt", "no variation")
        peds._deep(peds.Ped("guard", pieces={"head_000_r.ydd": self.dir / "head_000_r.ydd"}, files={".ymt": self.dir / "no.ymt"}), "stream/",
                   lambda rule, file, said, fix="", level=None: told.append((rule, level)))
        self.assertIn(("PED-HEAD", "error"), told)


if __name__ == "__main__":
    unittest.main()
