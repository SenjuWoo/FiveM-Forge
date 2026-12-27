"""Library checks use generated samples only."""
import array
import json
import math
from pathlib import Path
from unittest import mock

from support import Temp, needs, run

from fivemforge.audio import bank, wave
from fivemforge.util import ForgeError, run_proc, which


def tone(level=6000):
    return wave.Sound(32000, array.array("h", (round(level * math.sin(i * math.pi / 32)) for i in range(3200))))


class AudioScan(Temp):
    def test_ranked_findings_and_only_indicated_loops(self):
        p = self.dir / "web" / "bad.wav"
        s = tone()
        s.data[-1] = -16000
        wave.write(p, s)
        wave.write(p.with_name("fan_loop.wav"), s)
        wave.write(p.with_name("marked.wav"), s, loop=True)
        wave.write(p.with_name("quiet.wav"), tone(0))
        wave.write(p.with_name("hot.wav"), tone(32767))
        self.write("broken.wav", "invalid")
        self.write("node_modules/ignored.wav", "invalid")
        self.write("cache/ignored.ogg", "invalid")
        self.write("web/page.js", "")
        before = {f: f.read_bytes() for f in self.dir.rglob("*") if f.is_file()}
        r = run("audio", "scan", self.dir, "--full", code=1)
        self.assertEqual((r["files"], r["measured"]), (6, 5))
        self.assertEqual(r["findings"][0]["issue"], "unreadable")
        self.assertEqual(r["counts"]["silent"], 1)
        self.assertEqual(r["counts"]["clipped"], 1)
        self.assertEqual(r["counts"]["duplicate"], 1)
        self.assertEqual([x["file"] for x in r["findings"] if x["issue"] == "loop_seam"], ["web/fan_loop.wav", "web/marked.wav"])
        self.assertIn("audio edit", str(r["findings"]))
        self.assertEqual(before, {f: f.read_bytes() for f in self.dir.rglob("*") if f.is_file()})

    def test_outliers_and_single_file(self):
        for i, level in enumerate([5000, 5100, 5200, 200]):
            wave.write(self.dir / f"{i}.wav", tone(level))
        run("audio", "scan", self.dir / "0.wav", code=0)
        r = run("audio", "scan", self.dir, code=1)
        self.assertEqual(r["counts"], {"level_outlier": 1})
        self.assertEqual(r["findings"][0]["file"], "3.wav")
        self.assertLess(r["findings"][0]["lufs"], r["median"]["lufs"] - 12)

    def test_no_measurement(self):
        run("audio", "scan", self.dir / "missing", code=2)
        run("audio", "scan", self.dir, self.dir, code=2)
        run("audio", "scan", self.dir, code=2)
        p = self.write("music.mp3", "no converter")
        with mock.patch.object(wave, "which", return_value=None):
            r = run("audio", "scan", p, code=1)
            self.assertEqual(r["measured"], 0)
            self.assertIn("setup ffmpeg", str(r))
        with (self.dir / "large.wav").open("wb") as f:
            f.truncate(32 * 1024 * 1024)
        wave.write(self.dir / "short.wav", tone())
        p = self.dir / "short.wav"
        p.write_bytes(p.read_bytes()[:-100])
        r = run("audio", "scan", self.dir, code=1)
        self.assertEqual(r["skipped"]["too_large"], 1)
        self.assertEqual(r["measured"], 0)

    def test_byte_budget(self):
        for i in range(80):
            self.write("effects/" + "é" * 40 + f"{i}.wav", "broken")
        r = run("audio", "scan", self.dir, code=1)
        self.assertLess(len(json.dumps(r, indent=2, ensure_ascii=False).encode()), 8000)
        self.assertEqual(len(r["findings"]) + r["more"], 80)
        self.assertEqual(len(run("audio", "scan", self.dir, "--full", code=1)["findings"]), 80)

    def test_skips_links_and_reuses_measurements(self):
        root = self.dir / "ui"
        wave.write(root / "a.wav", tone())
        wave.write(root / "b.wav", tone())
        outside = self.write("outside/broken.wav", "broken")
        link = root / "link"
        try:
            link.symlink_to(outside.parent, target_is_directory=True)
        except OSError:
            # Windows without permission to create links: exercise the reparse-point path.
            link.mkdir()
            self.write("ui/link/broken.wav", "broken")
            original = Path.lstat

            def lstat(p):
                if p == link:
                    return mock.Mock(st_mode=original(p).st_mode, st_file_attributes=0x400)
                return original(p)

            patch = mock.patch.object(Path, "lstat", lstat)
            patch.start()
            self.addCleanup(patch.stop)
        with mock.patch.object(wave, "stats", wraps=wave.stats) as stats:
            r = run("audio", "scan", root, code=1)
            self.assertEqual(stats.call_count, 1)
        self.assertEqual(r["skipped"]["links"], 1)
        self.assertEqual(r["counts"], {"duplicate": 1})

    def test_missing_bank_converter_and_unavailable_stream(self):
        p = self.write("not_ready.awc", "fixture")
        with mock.patch.object(bank, "read_awc", side_effect=ForgeError("absent", next="fivemforge setup rage")):
            r = run("audio", "scan", p, code=1)
            self.assertEqual(r["findings"][0]["next"], "fivemforge setup rage")
        with mock.patch.object(bank, "read_awc", return_value={1: {"name": "multi", "sound": None}}):
            r = run("audio", "scan", p, code=1)
            self.assertEqual(r["skipped"]["no_samples"], 1)
            self.assertEqual(r["measured"], 0)

    @needs("rage")
    def test_native_bank(self):
        p = self.dir / "effects.awc"
        bank.make_awc({"click": (tone(), False), "hum": (tone(0), True)}, p)
        r = run("audio", "scan", p, "--full", code=1)
        self.assertEqual(r["measured"], 2)
        self.assertTrue(r["findings"][0]["stream"])
        self.assertEqual(r["counts"]["silent"], 1)

    @needs("ffmpeg")
    def test_compressed(self):
        p = self.dir / "song.wav"
        wave.write(p, tone())
        q = p.with_suffix(".ogg")
        self.assertEqual(run_proc([which("ffmpeg"), "-v", "error", "-i", p, q], timeout=10)["code"], 0)
        self.assertEqual(run("audio", "scan", q, code=0)["measured"], 1)
