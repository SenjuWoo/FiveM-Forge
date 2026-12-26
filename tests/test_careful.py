"""What an independent reading of 0.5.0 found: pictures of somebody else, wrong heights, names nobody looked for, old code without its neighbours."""
import json
import shutil
import struct
import subprocess
import sys
import unittest
import zlib
from unittest import mock

from support import ROOT, Temp, needs, run
from test_world_vision import _entity, _make_mlo_ytyp

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import optimize, pictures, uireport  # noqa: E402
from fivemforge.maps import edit  # noqa: E402
from fivemforge.server import live  # noqa: E402
from fivemforge.util import ForgeError  # noqa: E402

PNG = pictures.HEAD + b"\0\0\0\x0dIHDR" + b"\0" * 17 + b"the drawing of somebody"
JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"\0" * 40


class Pictures(Temp):
    def test_both_kinds_carry_the_sign(self):
        for name, raw in (("a.png", PNG), ("a.jpg", JPG)):
            p = self.dir / name
            p.write_bytes(raw)
            self.assertFalse(pictures.ours(p))
            self.assertRaises(ForgeError, pictures.claim, p)
            pictures.sign(p)
            self.assertTrue(pictures.ours(p))
            self.assertEqual(p, pictures.claim(p))
            self.assertEqual(p.read_bytes(), pictures.signed(p.read_bytes()))

    def test_a_live_shot_is_not_written_over_a_foreign_file(self):
        out = self.dir / "look.jpg"
        out.write_bytes(JPG)
        answer = {"image": "data:image/jpeg;base64,/9j/4AAQSkZJRg==", "width": 1, "height": 1, "player": 1, "pos": {}}
        with mock.patch.object(live, "call", return_value=answer) as called:
            self.assertRaises(ForgeError, live.shot, self.dir, None, out, 640)
            called.assert_not_called()
            live.shot(self.dir, None, out, 640, force=True)
            live.shot(self.dir, None, out, 640)  # now it is the forge's own
        self.assertNotEqual(JPG, out.read_bytes())

    def test_pictures_of_a_page(self):
        for name in ("shop-open-1920x1080.png", "beach-1920x1080.png"):
            (self.dir / name).write_bytes(PNG)
        res = mock.Mock(files=[], path=self.dir)
        res.name = "shop"
        with mock.patch.object(uireport, "registered", return_value=set()), mock.patch.object(uireport.uishot, "start") as start:
            self.assertRaises(ForgeError, uireport.play, res, [], [{"name": "shop"}], [], self.dir)
            start.assert_not_called()
        self.assertEqual(2, len(list(self.dir.glob("*.png"))))

    def test_a_png_without_any_program(self):
        """Every filter and kind, as an icon folder on Linux without ffmpeg brings them."""
        def png(kind, depth, w, h, lines, *more):
            def chunk(name, body):
                return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))
            head = chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, depth, kind, 0, 0, 0))
            return pictures.HEAD + head + b"".join(chunk(*m) for m in more) + chunk(b"IDAT", zlib.compress(lines)) + chunk(b"IEND", b"")

        def filtered(rows, step):
            out, up = b"", bytes(len(rows[0]))
            for y, row in enumerate(rows):
                how, line = y % 5, bytearray()
                for i, v in enumerate(row):
                    a, b, c = (row[i - step] if i >= step else 0), up[i], (up[i - step] if i >= step else 0)
                    paeth = min((abs(b - c), 0, a), (abs(a - c), 1, b), (abs(a + b - 2 * c), 2, c))[2]
                    line.append((v - (0, a, b, (a + b) // 2, paeth)[how]) & 255)
                out, up = out + bytes([how]) + line, row
            return out

        rows = [bytes((x * 37 + y * 11 + c * 5) % 256 for x in range(7) for c in range(4)) for y in range(10)]
        self.assertEqual((7, 10, b"".join(rows)), pictures.read_png(png(6, 8, 7, 10, filtered(rows, 4))))
        rgb = [bytes(v for i, v in enumerate(r) if i % 4 != 3) for r in rows]
        solid = b"".join(r[i : i + 3] + b"\xff" for r in rgb for i in range(0, 21, 3))
        self.assertEqual(solid, pictures.read_png(png(2, 8, 7, 10, filtered(rgb, 3)))[2])
        two = pictures.read_png(png(3, 1, 9, 1, b"\0\xaa\x80", (b"PLTE", b"\x01\x02\x03\x0a\x0b\x0c"), (b"tRNS", b"\0")))[2]
        self.assertEqual(b"\x0a\x0b\x0c\xff\x01\x02\x03\0", two[:8])
        for raw in (b"", png(6, 8, 7, 10, b"\0" * 9), png(6, 8, 60000, 60000, b""), PNG):
            self.assertRaises(ValueError, pictures.read_png, raw)
        p = self.dir / "icon.png"
        p.write_bytes(png(2, 8, 4, 2, (b"\0" + b"\xc8\x32\x32" * 4) * 2))
        with mock.patch("fivemforge.util.which", return_value=None):
            flat = pictures.tile(p, 16, 16)
        self.assertEqual((bytes(pictures.TILE), b"\xc8\x32\x32"), (flat[:3], flat[(8 * 16 + 8) * 3 :][:3]))

    def test_a_sheet_to_paint_on(self):
        p = self.dir / "uv.png"
        p.write_bytes(PNG)
        self.assertRaises(ForgeError, pictures.fresh, p)
        self.assertEqual(p, pictures.fresh(p, True))


class Heights(unittest.TestCase):
    """A room of 6 by 6 metres: floor at 0, ceiling at 3."""

    def work(self, there):
        mlo = _make_mlo_ytyp("test_mlo", "main", size=(6.0, 6.0, 3.0), entities=[_entity(n, p) for n, p in there])["archetypes"][0]
        ground = [tuple((x, y, z) for x, y in t) for z in (0.0, 3.0) for t in (((0, 0), (6, 0), (6, 6)), ((0, 0), (6, 6), (0, 6)))]
        return edit.Work(mlo, None, {}, ground, [])

    @staticmethod
    def dims(name, own=None):
        size = {"shell": ((0, 0, 0), (6.0, 6.0, 3.0)), "shelf": ((-2.5, -0.3, 0), (2.5, 0.3, 2.2))}.get(str(name)[:5], ((-0.3, -0.3, 0.0), (0.3, 0.3, 0.9)))
        return {"lo": size[0], "hi": size[1], "kind": "prop", "lod": 100}

    def test_four_things_on_the_ceiling_are_no_floor(self):
        for name in ("prop_wall_light_01", "prop_something"):
            work = self.work([(name, (x, y, 3.0)) for x in (1.0, 5.0) for y in (1.0, 5.0)])
            with mock.patch.object(edit.build, "dims", side_effect=self.dims):
                self.assertEqual(0.0, work.floor(2.0, 3.0, 1), name)

    def test_the_walls_of_a_small_room_hold_nothing_up(self):
        work = self.work([("shell_01", (0.0, 0.0, 0.0)), ("shelf_01", (3.0, 5.5, 0.0))])
        with mock.patch.object(edit.build, "dims", side_effect=self.dims):
            for at in ([3.0, 3.0, 1.2], [3.0, 5.5, 1.2]):  # in the air, and in the shelf
                work.add({"do": "add", "model": "prop_chair_01a", "at": at, "room": 1}, "t")
            said = [w for w in work.placement_warnings() if "floats" in w]
        self.assertEqual(["object 2 (prop_chair_01a) floats 1.20 m above what is below it"], said)


class Scans(Temp):
    def test_a_model_kept_under_any_name(self):
        res = self.resource("srv/resources/guard", {
            "server.lua": "local hash = joaat('a_m_y_skater_01')\nCreatePed(4, hash, 1.0, 2.0, 3.0, 0.0, true, true)\n"
                          "local own = `my_guard`\nCreatePed(4, own, 1.0, 2.0, 3.0, 0.0, true, true)\nlocal word = 'my_word'\n"
                          "function Put(model) CreatePed(4, model, 1.0, 2.0, 3.0, 0.0, true, true) end\nfunction Box() local model = 'prop_box_a' return model end\n",
            "client.js": "const hash = GetHashKey('s_m_y_cop_01');\nconst text = 'some words';\n"})
        got = {p["model"]: p["at"] for p in run("ped", "scan", res.parents[1], code=None)["peds"]}
        self.assertEqual({"a_m_y_skater_01": ["guard/server.lua:1"], "my_guard": ["guard/server.lua:3"], "s_m_y_cop_01": ["guard/client.js:1"]}, got)

    def test_cars_in_backticks(self):
        self.resource("srv/resources/shop", {"shared/vehicles.lua": "return {\n  { model = `sultan`, price = 100 },\n  { model = 'blista', price = 50 },\n}\n"})
        self.write("srv/server.cfg", "ensure shop\n")
        self.assertEqual({"sultan", "blista"}, {v["model"] for v in run("catalog", self.dir / "srv", "vehicles", code=None)["vehicles"]})

    def test_a_file_of_modifiers_whatever_it_is_called(self):
        res = self.resource("look", {"stream/grade.xml": '<timecycle_modifier_data version="1.0"><modifier name="a" numMods="3" userFlags="0">'
                                                         "<postfx_exposurr>1.0 0.0</postfx_exposurr></modifier></timecycle_modifier_data>", "data/other.xml": "<a/>"})
        r = run("graphics", "check", res, code=1)
        said = " ".join(f["message"] for f in r["findings"]["items"])
        for part in ("numMods=3", "postfx_exposurr", "stream/"):
            self.assertIn(part, said)
        self.assertEqual(1, r["files_checked"])

    def test_a_model_nobody_can_read(self):
        res = self.resource("props", {"client.lua": "-- none\n"})
        (res / "stream").mkdir()
        (res / "stream/crate.ydr").write_bytes(b"RSC7 broken")
        with mock.patch.object(optimize, "inspect", return_value=[{"ok": False, "error": "broken header"}]):
            r = run("optimize", res, code=None)
        self.assertEqual("fail", r["bars"]["models"]["status"])
        self.assertIn("MODEL-UNREADABLE", [x["rule"] for x in r["top_issues"]["items"]])

    def test_an_answer_about_a_long_log_stays_short(self):
        rows = []
        for i in range(90):
            rows += [f"[    c-scripting-core] Couldn't start resource some_rather_long_resource_name_{i}.",
                     f"[ script:shop{i}] SCRIPT ERROR: @shop{i}/server/some_long_file_name.lua:{i}: attempt to index a nil value (field 'something_{i}')"]
        self.write("big.log", "\n".join(rows))
        r = run("server", "logs", "--file", self.dir / "big.log", code=None)
        self.assertLess(len(json.dumps(r, separators=(",", ":")).encode()), 8192)


@needs("sim")
class OldCode(Temp):
    def git(self, *args):
        subprocess.run([shutil.which("git"), "-C", str(self.dir / "srv"), *args], capture_output=True, check=True)

    def test_the_old_code_gets_the_neighbours_of_the_new_one(self):
        spec = "it('doubles', function() local s = Sim.new() expect(s:export('calc', 'double', 4) + s:export('util', 'two')):is(10) end)\n"
        util = {"server.lua": "exports('two', function() return 2 end)\n"}
        for early in (False, True):
            self.dir = self.dir / "next"
            self.resource("srv/resources/calc", {"server.lua": "exports('double', function(n) return n * 2 end)\n"})
            if early:
                self.resource("srv/resources/util", util)
            self.git("init")
            for k, v in (("user.email", "t@example.invalid"), ("user.name", "Test"), ("core.autocrlf", "false"), ("commit.gpgsign", "false")):
                self.git("config", k, v)
            self.git("add", "-A")
            self.git("commit", "-m", "x")
            if not early:
                self.resource("srv/resources/util", util)
            new = {"server.lua": "exports('double', function(n) return n * exports.util:two() end)\n", "tests/a_spec.lua": spec}
            r = run("test", self.resource("srv/resources/calc", new, "dependency 'util'"), "--against", "HEAD", code=0)
            self.assertEqual(([], ["doubles"]), (r["fixed"], r["unchanged_pass"]), r)
            self.assertNotIn("cannot_compare", r)
            self.assertEqual(None if early else ["util"], r.get("ran_with_todays"))


if __name__ == "__main__":
    unittest.main()
