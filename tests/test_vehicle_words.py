"""What people say about vehicles: wishes for the handling, slots, lengths, wrong calls, the way through plan, and the way back."""

import json
import unittest

from support import Temp, run

from fivemforge import data as tables
from fivemforge import planning
from fivemforge.resources import Resource
from fivemforge.util import ForgeError
from fivemforge.vehicles import body, data, handling, parts, reshape, undo, wishes


class Words(unittest.TestCase):
    def test_lengths(self):
        for text, want in (("0.05", 0.05), ("5cm", 0.05), ("50 mm", 0.05), ("2in", 0.0508), ("-3cm", -0.03), ("0,05", 0.05)):
            self.assertAlmostEqual(reshape.metres(text, "--lower"), want, msg=text)
        for text in ("5", "far", "", "1e9"):
            with self.assertRaises(ForgeError, msg=text) as e:
                reshape.metres(text, "--lower")
            self.assertIn("--lower", f"{e.exception} {e.exception.fix}")

    def test_slots_by_any_name(self):
        for word in ("spoiler", "Spoiler", "VMT_SPOILER", "0", "wing", "heckspoiler"):
            self.assertEqual(parts.slot(word)["slot"], "spoiler", word)
        with self.assertRaises(ForgeError) as e:
            parts.slot("spoler")
        self.assertIn("spoiler", e.exception.fix)
        slots = {r[2] for r in tables.table("vehicle-slots").rows}
        self.assertLessEqual(set(parts.MAKE.values()), slots)

    def test_handling_wishes(self):
        def heard(text: str) -> tuple[list, dict]:
            e = handling.Entry(data.handling("SULTAN"))
            said, targets = wishes.apply(e, text, handling.performance(e))
            return said, {**{c[0]: (float(c[1]), float(c[2])) for c in e.changes() if c[0].startswith("f")}, **targets}

        said, got = heard("more grip, less top speed")
        self.assertEqual(len(said), 2, said)
        self.assertGreater(got["fTractionCurveMax"][1], got["fTractionCurveMax"][0])
        self.assertLess(got["top"], handling.performance(handling.Entry(data.handling("SULTAN")))["top_speed"])
        for text in (
            "mehr Grip",
            "mas agarre",
            "bremst zu schlecht",
            "it understeers",
            "a bit softer suspension",
            "brakes 20% stronger",
            "raise it a little",
        ):
            self.assertTrue(heard(text)[0], text)
        now = handling.performance(handling.Entry(data.handling("SULTAN")))["top_speed"]
        self.assertAlmostEqual(heard("20% less top speed")[1]["top"], now * 0.8, delta=0.1)
        self.assertAlmostEqual(heard("20% more top speed")[1]["top"], now * 1.2, delta=0.1)
        for text in ("purple elephants", "", "more", "100% less grip"):
            with self.assertRaises(ForgeError, msg=text):
                heard(text)

    def test_wishes_through_the_command(self):
        r = run("vehicle", "handling", "sultan", "--want", "more grip, less top speed", "--live", code=0)
        self.assertEqual(len(r["understood"]), 2, r)
        speed = r.get("performance", r)
        self.assertIn("top_speed", json.dumps(speed))
        self.assertIn("purple", run("vehicle", "handling", "sultan", "--want", "purple elephants", code=2)["error"])

    def test_plan_finds_the_way(self):
        for text, want in (
            ("i want my car lower on the road", "vehicle-edit"),
            ("mein auto soll tiefer liegen", "vehicle-edit"),
            ("quiero bajar mi coche", "vehicle-edit"),
            ("chop the roof off my car", "vehicle-edit"),
            ("i want a spoiler for my car in the tuning shop", "vehicle-parts"),
            ("ein spoiler für mein auto", "vehicle-parts"),
            ("un aleron para mi coche", "vehicle-parts"),
            ("replace the police cruiser with my own model", "vehicle-replace"),
            ("die polizeiautos im spiel ersetzen", "vehicle-replace"),
            ("script to tint car windows", "vehicle-workshop"),
            ("neon für autos", "vehicle-workshop"),
            ("motorbike glb into fivem", "vehicle-new"),
            ("make my drift car slide more", "vehicle-handling"),
        ):
            self.assertEqual(planning.rank(text)[0][0][1]["id"], want, text)

    def test_kinds_of_vehicles(self):
        for word, base, option in (
            ("SUV", "baller2", {"plan": "suv"}),
            ("lieferwagen", "speedo", {"plan": "van"}),
            ("motorbike", "bati", {"kind": "bike"}),
            ("remolque", "trailersmall", {"kind": "trailer"}),
        ):
            got = body.choose(None, None, word, True)
            self.assertEqual((got.base, option.items() <= got.options.items()), (base, True), got)
        for word, copy in (("bus", "bus"), ("helicopter", "maverick"), ("cabrio", "zion2")):
            with self.assertRaises(ForgeError) as e:
                body.choose(None, None, word, True)
            self.assertEqual(e.exception.next, f"fivemforge vehicle new my{copy} {copy}")
        with self.assertRaises(ForgeError) as e:
            body.choose("mule", None, "boat", False)
        self.assertIn("do not fit", str(e.exception))

    def test_every_gauge_has_a_texture(self):
        styles = data.table("dials")["styles"]
        self.assertGreater(len(styles), 15)
        for name, row in styles.items():
            self.assertRegex(row["texture"], r"^script_rt_", name)


class Asked(Temp):
    """Wrong calls are answered before anything is opened."""

    def test_edit(self):
        yft = self.dir / "abc.yft"
        yft.write_bytes(b"RSC7" + bytes(60))
        for argv, word in (
            ([yft], "--lower"),
            (["sultan", "--lower", "5cm"], "vehicle new mysultan sultan"),
            ([self.dir / "none", "--lower", "5cm"], "path"),
            ([yft, "--lower", "5"], "0.05"),
            ([yft, "--scale", "1.1", "--size", "4.5"], "one of them"),
            ([yft, "--size", "long"], "--size 4.6"),
            ([yft, "--size", "4,6"], "decimals take a point"),
            ([yft, "--wheels", "none.glb"], "path"),
            ([yft, "--part", "bonnet"], "wing_lf"),
            ([yft, "--extra", "15=a.glb"], "1 to 14"),
            ([yft, "--bone", "siren1"], "siren1@"),
            ([yft, "--paint", "bonnet=gold"], "secondary"),
            ([yft, "--script", "none.py"], "vehicle-edit"),
        ):
            r = run("vehicle", "edit", *argv, code=2)
            self.assertIn(word, " ".join(str(r.get(k)) for k in ("error", "fix", "next")), argv)

    def test_part_and_replace(self):
        for argv, word in (
            (["part", self.dir / "none", "--slot", "spoiler"], "path"),
            (["replace", "sultn", "x.glb"], "sultan"),
            (["replace", "sultan"], "missing"),
            (["replace", "sultan", self.dir / "none.glb"], "path"),
        ):
            r = run("vehicle", *argv, code=2)
            self.assertIn(word, f"{r['error']} {r['fix']}", argv)


class Undo(Temp):
    def test_the_way_back(self):
        folder = self.resource("cars", {"client.lua": "-- one\n", "data/a.meta": "a"})
        res = Resource(folder)
        with undo.keep(res) as step:
            (folder / "client.lua").write_text("-- two\n", "utf-8")
            (folder / "new.txt").write_text("x", "utf-8")
        self.assertEqual(step.changed, ["client.lua", "new.txt"])
        with self.assertRaises(ZeroDivisionError), undo.keep(res):
            (folder / "client.lua").write_text("-- three\n", "utf-8")
            (folder / "data/a.meta").unlink()
            raise ZeroDivisionError
        self.assertEqual(((folder / "client.lua").read_text("utf-8"), (folder / "data/a.meta").read_text("utf-8")), ("-- two\n", "a"))
        (folder / "client.lua").write_text("-- by hand\n", "utf-8")
        with self.assertRaises(ForgeError):
            undo.back(res)
        undo.back(res, force=True)
        self.assertEqual(((folder / "client.lua").read_text("utf-8"), (folder / "new.txt").exists()), ("-- one\n", False))
        with self.assertRaises(ForgeError):
            undo.back(res)

    def test_one_known_file(self):
        """Only that file is copied and put back, whatever else happens beside it."""
        folder = self.resource("pack", {"data/handling.meta": "a", "stream/big.yft": "b"})
        res = Resource(folder)
        with undo.keep(res, (folder / "data/handling.meta",)) as step:
            (folder / "data/handling.meta").write_text("c", "utf-8")
            (folder / "stream/big.yft").write_text("d", "utf-8")
        self.assertEqual(step.changed, ["data/handling.meta"])
        self.assertEqual(undo.back(res)["put_back"], ["data/handling.meta"])
        self.assertEqual(((folder / "data/handling.meta").read_text("utf-8"), (folder / "stream/big.yft").read_text("utf-8")), ("a", "d"))


if __name__ == "__main__":
    unittest.main()
