"""The list of hashes in a .ydd or .ytd has to rise: the game searches it by halving, and what it misses is missing on the ped."""
from __future__ import annotations

import shutil
import struct
import sys
import unittest
import zlib
from pathlib import Path

from support import Temp, needs, run

sys.path.insert(0, str(Path(__file__).parent / "fixtures" / "clothing"))
import shapes

from fivemforge import rage
from fivemforge.assets import order
from fivemforge.clothing import rsc
from fivemforge.util import ForgeError, joaat

# the order of a ped that had no head in the game; halving the list finds the first two
HASHES = (0x3C018829, 0xE439CA4F, 0xB4D83256)


def dictionary(path, hashes, version=165):
    """A file with nothing in it but the two lists."""
    body = bytearray(0x2000)
    struct.pack_into("<QHHI", body, 0x20, 0x50000100, len(hashes), len(hashes), 0)
    struct.pack_into("<QHHI", body, 0x30, 0x50000200, len(hashes), len(hashes), 0)
    struct.pack_into(f"<{len(hashes)}I", body, 0x100, *hashes)
    struct.pack_into(f"<{len(hashes)}Q", body, 0x200, *(0x50000400 + 0x100 * i for i in range(len(hashes))))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"RSC7" + struct.pack("<III", version, 1 << 17, 0) + zlib.compress(bytes(body))[2:-4])
    return path


def pairs(path):
    r = rsc.Resource(path)
    return dict(zip(r.unpack("3I", 0x100), r.unpack("3Q", 0x200)))


def backwards(f, out):
    """The same file with its list falling, the way CodeWalker writes what was exported so."""
    r = rsc.Resource(f)
    at, items, n = order._lists(r)
    body = bytearray(r.data)
    for fmt, where in (("I", at), ("Q", items)):
        struct.pack_into(f"<{n}{fmt}", body, where, *reversed(r.unpack(f"{n}{fmt}", where)))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(f.read_bytes()[:16] + zlib.compress(bytes(body))[2:-4])
    return out


class Order(Temp):
    def test_what_halving_the_list_misses_is_counted(self):
        self.assertEqual(order.unsorted(dictionary(self.dir / "a.ydd", HASHES)), (1, 3))
        self.assertIsNone(order.unsorted(dictionary(self.dir / "b.ydd", sorted(HASHES))))
        self.assertIsNone(order.unsorted(dictionary(self.dir / "c.ydd", HASHES[:1])))
        self.assertEqual(order.unsorted(dictionary(self.dir / "d.ytd", HASHES, 13)), (1, 3))
        self.assertIsNone(order.unsorted(dictionary(self.dir / "e.ydr", HASHES)), "a model alone has no list")

    def test_a_file_without_its_end_is_not_made_to_look_whole(self):
        f = dictionary(self.dir / "cut.ydd", HASHES)
        f.write_bytes(f.read_bytes()[:-1])
        before = f.read_bytes()
        self.assertTrue(order.unsorted(f))
        self.assertIn("its end is missing", run("asset", "repack", f, "--force", code=1)["left"]["items"][0]["error"])
        self.assertEqual(f.read_bytes(), before)

    def test_one_damaged_file_does_not_stop_the_others(self):
        good = dictionary(self.dir / "peds" / "a.ydd", HASHES)
        bad = dictionary(self.dir / "peds" / "b.ydd", HASHES)
        bad.write_bytes(bad.read_bytes()[:16] + b"\xff" * 60)
        got = run("asset", "repack", self.dir / "peds", "--force", code=1)
        self.assertIsNone(order.unsorted(good))
        self.assertIn("damaged", str(got["left"]))
        self.assertIn("damaged", run("asset", "repack", bad, "--force", code=2)["error"])

    def test_repack_moves_hash_and_pointer_together(self):
        f = dictionary(self.dir / "my ped.ydd", HASHES)
        before = pairs(f)
        self.assertIn("--force", run("asset", "repack", f, code=2)["fix"])
        got = run("asset", "repack", f, "--out", self.dir / "right", code=0)
        self.assertEqual(got["written"]["total"], 1)
        self.assertEqual(pairs(self.dir / "right" / f.name), before)
        self.assertTrue(order.unsorted(f), "the source stays as it was")
        run("asset", "repack", f, "--force", code=0)
        self.assertIsNone(order.unsorted(f))
        self.assertIn("nothing", run("asset", "repack", f, "--force", code=2)["fix"])
        with self.assertRaises(ForgeError):
            order.put_right(dictionary(self.dir / "one.ydd", HASHES[:1]), self.dir / "x.ydd")

    def test_check_names_the_file_and_the_repair_works(self):
        self.write("res/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\n")
        dictionary(self.dir / "res/stream/guard.ydd", HASHES)
        row, = [f for f in run("check", self.dir / "res", code=1)["findings"] if f["rule"] == "STREAM-FILE"]
        self.assertIn("1 of them is in the file and never found", row["message"])
        run(*row["fix"].replace('"', "").split(" ")[1:], code=0)
        self.assertFalse([f for f in run("check", self.dir / "res")["findings"] if f["rule"] == "STREAM-FILE"])


@needs("rage", "texconv")
class Written(Temp):
    def models(self):
        """Three models in one XML, in the wrong order."""
        names = sorted(("head_000_r", "uppr_000_u", "lowr_000_u"), key=joaat, reverse=True)
        items = []
        for n in names:
            f = shapes.model(self.dir / "one" / f"{n}.ydd", "jbib")
            rage.to_xml(f, self.dir / "xml" / f"{n}.ydd.xml")
            text = (self.dir / "xml" / f"{n}.ydd.xml").read_text(encoding="utf-8")
            items.append(text[text.index("<Item>"):text.rindex("</Item>") + 7])
            shutil.copytree(self.dir / "xml" / n, self.dir / "xml" / "guard", dirs_exist_ok=True)
        xml = self.write("xml/guard.ydd.xml", "<DrawableDictionary>" + "".join(items) + "</DrawableDictionary>")
        return names, xml

    def test_the_converter_writes_models_sorted_and_loses_none(self):
        names, xml = self.models()
        for edition in ("legacy", "enhanced"):
            out = self.dir / edition / "guard.ydd"
            lost = rage.to_bin(xml, out, gen9=edition == "enhanced").get("not_imported")
            if edition == "legacy":     # Enhanced has no place for some values of a Legacy material, sorted or not
                self.assertFalse(lost)
            self.assertIsNone(order.unsorted(out), edition)
            self.assertEqual({d.hash for d in rsc.drawables(out)}, {d.hash for n in names for d in rsc.drawables(self.dir / "one" / f"{n}.ydd")})
        rage.regen(self.dir / "legacy/guard.ydd", self.dir / "twin.ydd", "gen9")
        self.assertIsNone(order.unsorted(self.dir / "twin.ydd"))

    def test_a_real_ped_is_found_by_ped_check_and_keeps_its_vertices(self):
        _, xml = self.models()
        f = self.dir / "guard.ydd"
        rage.to_bin(xml, f)
        bad = backwards(f, self.dir / "bad" / "guard.ydd")
        self.assertEqual(order.unsorted(bad), (2, 3))
        self.assertTrue([x for x in run("asset", "check", bad, code=1)["findings"] if "asset repack" in x["fix"]])
        want = {d.hash: [g.vertices().columns for g in d.lods["high"]] for d in rsc.drawables(bad)}
        order.put_right(bad, self.dir / "right.ydd")
        self.assertEqual({d.hash: [g.vertices().columns for g in d.lods["high"]] for d in rsc.drawables(self.dir / "right.ydd")}, want)

    def test_whatever_changes_an_unsorted_file_writes_it_sorted(self):
        names, xml = self.models()
        rage.to_bin(xml, self.dir / "guard.ydd")
        bad = backwards(self.dir / "guard.ydd", self.dir / "bad" / "guard.ydd")
        inside = rsc.drawables(bad)[0].textures[0].name
        shapes.picture(self.dir / "new" / f"{inside}.png")
        run("texture", "set", bad, self.dir / "new", "--out", self.dir / "set.ydd", code=0)
        self.assertIsNone(order.unsorted(self.dir / "set.ydd"))
        self.assertEqual({d.hash for d in rsc.drawables(self.dir / "set.ydd")}, {d.hash for d in rsc.drawables(bad)})
        for n in ("a_diff", "b_diff", "c_diff"):
            shapes.picture(self.dir / "pix" / f"{n}.png")
        run("texture", "make", self.dir / "pix", "--out", self.dir / "t.ytd", code=0)
        self.assertIsNone(order.unsorted(self.dir / "t.ytd"))
        bad = backwards(self.dir / "t.ytd", self.dir / "bad" / "t.ytd")
        self.assertTrue(order.unsorted(bad))
        rage.regen(bad, self.dir / "twin.ytd", "gen9")
        self.assertIsNone(order.unsorted(self.dir / "twin.ytd"))
        self.assertEqual({t.name for t in rsc.textures(self.dir / "twin.ytd")}, {"a_diff", "b_diff", "c_diff"})


if __name__ == "__main__":
    unittest.main()
