"""Screen comparisons use the pictures of a real run, never the marked-up sheets."""

import json
from unittest import mock

from support import Temp, needs, one_browser, run

from fivemforge import uidiff

setUpModule = one_browser


class Compare(Temp):
    def setUp(self):
        super().setUp()
        self.res = self.resource("panel", {"index.html": self.page(20), "tests/ui/offers.json": '{"steps":[{"shot":"Main menu"}]}'},
                                 "ui_page 'index.html'\nfiles {'index.html'}")
        self.before, self.after = self.dir / "before", self.dir / "after"
        self.args = ("ui", self.res, "--size", "640x360")

    @staticmethod
    def page(red):
        # Cover the simulated game backdrop, which scales with the viewport.
        return ('<!doctype html><style>html{background:#123}</style>'
                f'<div style="position:absolute;left:10px;top:25px;width:64px;height:36px;background:rgb({red},20,20)"></div>')

    @needs("browser")
    def test_real_page(self):
        run(*self.args, "--out", self.before, code=0)
        self.write("before/notes.png", "ignore me")
        saved = {p.name: p.read_bytes() for p in self.before.iterdir()}
        compare = (*self.args, "--baseline", self.before, "--out", self.after)
        self.write("panel/index.html", self.page(24))
        same = run(*compare, "--max-change", "0", code=0)["comparison"]
        self.assertEqual((same["pairs"], same["changed"]), (1, 0))
        self.write("panel/index.html", self.page(200))
        change = run(*compare, "--max-change", "0.99", code=1)["comparison"]
        row = change["rows"][0]
        self.assertEqual((row["file"], row["changed_percent"], row["bbox"]), ("offers-main-menu-640x360.png", 1, [10, 25, 74, 61]))
        self.assertTrue((self.after / row["diff"]).is_file())
        run(*compare, "--max-change", "1", code=0)
        self.assertEqual(saved, {p.name: p.read_bytes() for p in self.before.iterdir()})
        run(*self.args, "--out", self.after, code=0)
        self.assertFalse((self.after / row["diff"]).exists(), "a new capture must not leave stale differences")

    @needs("browser")
    def test_resized_and_unpaired(self):
        run(*self.args, "--out", self.before, code=0)
        shot = self.before / "offers-main-menu-640x360.png"
        (self.before / "offers-retired-640x360.png").write_bytes(shot.read_bytes())
        self.write("panel/tests/ui/offers.json", '{"steps":[{"shot":"Main menu"},{"shot":"Updated"}]}')
        compare = ("ui", self.res, "--size", "800x360", "--baseline", self.before, "--out", self.after)
        result = run(*compare, code=0)["comparison"]
        self.assertEqual((result["resized"], result["missing_current"], result["missing_baseline"]), (1, 1, 1))
        row = next(r for r in result["rows"] if r["status"] == "resized")
        self.assertEqual((row["before"], row["after"], row["bbox"]), ([640, 360], [800, 360], [640, 0, 800, 360]))
        gated = run(*compare, "--max-change", "100", code=1)["comparison"]
        self.assertTrue(all(r["failed"] for r in gated["rows"]))

    def test_input_before_browser(self):
        self.before.mkdir()
        with mock.patch("fivemforge.uishot.start") as start:
            for flags in [("--max-change", "0"), ("--baseline", self.before), ("--baseline", self.dir / "missing")]:
                run(*self.args, *flags, "--out", self.after, code=2)
            start.assert_not_called()
        self.assertFalse(self.after.exists())

    def test_overlap_and_invalid_flags(self):
        self.write("before/offers-main-640x360.png", "corrupt")
        with mock.patch("fivemforge.uishot.start") as start:
            for out in (self.before, self.before / "new", self.dir):
                result = run(*self.args, "--baseline", self.before, "--out", out, "--force", code=2)
                self.assertIn("overlaps", result["error"])
            for value in ("nan", "inf", "-1", "101"):
                result = run(*self.args, "--baseline", self.before, "--out", self.after, "--max-change", value, code=2)
                self.assertIn("--max-change", result["error"])
            self.assertIn("invalid baseline PNG", run(*self.args, "--baseline", self.before, "--out", self.after, code=2)["error"])
            start.assert_not_called()

    def test_pairing_and_summary(self):
        old = {"x-open-640x360.png", "x-removed-640x360.png"}
        new = {"x-open-1280x720.png", "x-added-640x360.png"}
        self.assertCountEqual(uidiff._pairs(old, new), [
            ("x-open-640x360.png", "x-open-1280x720.png"), ("x-removed-640x360.png", None), (None, "x-added-640x360.png")
        ])
        report = {"comparison": {"rows": [{"file": "x" * 140}] * 100}, "findings": [],
                  "scenarios": [{"name": "menu" * 70}] * 100, "look_at": ["file" * 50] * 100}
        uidiff.compact(report, 20)
        self.assertLess(len(json.dumps(report)), 8000)
        self.assertEqual(report["comparison"]["rows_total"], 100)
