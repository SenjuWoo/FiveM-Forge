"""audio: reading and levelling samples, sound resources, gun shots, engines, the checks. Every sample is synthesised here."""
import array
import json
import math
import random
import re
import struct
import unittest
from pathlib import Path
from unittest import mock

from support import Temp, needs, one_browser, run

from fivemforge.audio import bank, base, wave
from fivemforge.util import ForgeError, joaat

setUpModule = one_browser


def pcm(values, bits=16, code=1) -> bytes:
    if code == 3:
        return array.array("f", values).tobytes()
    if bits == 8:
        return bytes(round(v * 127) + 128 for v in values)
    if bits == 24:
        return b"".join(round(v * 8388607).to_bytes(3, "little", signed=True) for v in values)
    top, kind = (32767, "h") if bits == 16 else (2147483647, "i")
    return array.array(kind, (round(v * top) for v in values)).tobytes()


def wav(path: Path, values, rate=32000, channels=1, bits=16, code=1) -> Path:
    data = pcm([v for v in values for _ in range(channels)], bits, code)
    size = bits // 8 * channels
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, code, channels, rate, rate * size, size, bits)
                     + b"data" + struct.pack("<I", len(data)) + data)
    return path


def tone(freq=440.0, seconds=0.5, rate=32000, level=0.3):
    return [level * math.sin(2 * math.pi * freq * i / rate) for i in range(int(seconds * rate))]


def burst(seconds=0.3, rate=32000, level=0.5, seed=1):
    """A shot: noise that dies away."""
    r = random.Random(seed)
    return [level * r.uniform(-1, 1) * math.exp(-i / rate * 18) for i in range(int(seconds * rate))]


class Samples(Temp):
    def test_every_plain_wav_reads_the_same(self):
        values = tone(500, 0.2)
        first = None
        for bits, code in ((8, 1), (16, 1), (24, 1), (32, 1), (32, 3)):
            s, was = wave.read(wav(self.dir / f"{bits}_{code}.wav", values, bits=bits, code=code))
            self.assertEqual((s.rate, len(s.data), was["channels"]), (32000, 6400, 1))
            first = first or s
            self.assertLess(max(abs(a - b) for a, b in zip(first.data, s.data)), 400)

    def test_loudness_matches_the_standard(self):
        """BS.1770: a 997 Hz sine at full scale in one channel measures -3.01 LUFS, whatever the sample rate."""
        for rate in (32000, 48000):
            s = wave.Sound(rate, array.array("h", (round(32767 * math.sin(2 * math.pi * 997 * i / rate)) for i in range(rate))))
            self.assertAlmostEqual(wave.loudness(s), -3.0, delta=0.1)

    def test_level_silence_and_loop(self):
        quiet = [0.0] * 6400 + tone(440, 0.5, level=0.02) + [0.0] * 16000
        s, _ = wave.read(wav(self.dir / "q.wav", quiet))
        now = wave.stats(s)
        self.assertAlmostEqual(now["silence_start_ms"], 200, delta=2)
        cut = wave.trimmed(s, now)
        self.assertLess(cut.seconds, 0.56)
        loud, db = wave.normalise(cut, -16, wave.stats(cut))
        self.assertAlmostEqual(wave.stats(loud)["lufs"], -16, delta=0.3)
        self.assertGreater(db, 15)
        spike = wave.Sound(32000, array.array("h", [20000] + [40, -40] * 16000))
        self.assertLessEqual(wave.stats(wave.normalise(spike, -10, wave.stats(spike))[0])["peak_db"], -1.9)
        broken = wave.Sound(32000, array.array("h", (round(9000 * math.sin(i / 32000 * 2 * math.pi * 110.4)) for i in range(32000))))
        self.assertGreater(wave.seam(broken), 3)
        self.assertLess(wave.seam(wave.looped(broken)), 1.6)

    def test_without_ffmpeg_wav_still_works(self):
        wav(self.dir / "stereo.wav", tone(440, 0.2, 44100), rate=44100, channels=2)
        (self.dir / "x.mp3").write_bytes(b"ID3")
        with mock.patch.object(wave, "which", lambda *_: None):
            s, was = wave.read(self.dir / "stereo.wav")
            self.assertEqual((s.rate, len(s.data), was["channels"]), (44100, 8820, 2))
            with self.assertRaises(ForgeError) as e:
                wave.read(self.dir / "x.mp3")
            self.assertIn("ffmpeg", str(e.exception))

    def test_what_is_no_sound_is_named(self):
        (self.dir / "a.wav").write_bytes(b"<html>")
        (self.dir / "b.txt").write_text("x")
        for f in ("a.wav", "b.txt", "missing.wav"):
            self.assertEqual(run("audio", "info", self.dir / f, code=2)["ok"], False)
        got = run("audio", "info", wav(self.dir / "c.wav", [1.0, -1.0] * 4000), code=0)
        self.assertGreater(got["clipped"], 1000)


@needs("rage", "sim")
class SoundResource(Temp):
    def setUp(self):
        super().setUp()
        self.src, self.res = self.dir / "in", self.dir / "shop_sounds"
        wav(self.src / "bell.wav", [0.0] * 8000 + burst(0.6))
        for i in (1, 2, 3):
            wav(self.src / f"step_{i}.wav", burst(0.1, seed=i))
        wav(self.src / "hum loop.wav", tone(110.3, 1.0))

    def make(self, *more, code=0):
        return run("audio", "sounds", self.src, "--out", self.res, *more, code=code)

    def test_a_folder_becomes_a_resource_that_plays_for_everyone_near(self):
        got = self.make("--distance", 25, "--set", "bell.distance=60,step.pitch=0.5,bell.category=doors")
        rows = {r["name"]: r for r in got["sounds"]["items"]}
        self.assertEqual({n: r["loop"] for n, r in rows.items()}, {"bell": False, "step": False, "hum": True})
        self.assertEqual(len(rows["step"]["takes"]), 3)
        self.assertGreater(got["noise_db"]["worst"], 12)
        self.assertEqual(Path(got["picture"]).read_bytes()[:4], b"\x89PNG")
        self.assertEqual(run("check", self.res, code=0)["findings"], [])
        self.assertEqual(run("test", self.res, code=0)["failed"], 0)

        d = bank.read_dat54(self.res / "data/shop_sounds.dat54.rel", {"shop_sounds_bell", "shop_sounds_step", "shop_sounds_hum", "shop_sounds_step_take1", "doors"})
        bell, hum, step = (d["sounds"][f"shop_sounds_{n}"] for n in ("bell", "hum", "step"))
        self.assertEqual((bell["header"]["Category"], bell["header"]["VolumeCurveScale"]), ("doors", str(bank.scale(60))))
        self.assertEqual(hum["header"]["VolumeCurveScale"], str(bank.scale(25)))
        self.assertEqual((step["type"], len(step["children"])), ("RandomizedSound", 3))
        self.assertEqual(d["sounds"]["shop_sounds_step_take1"]["header"]["PitchVariance"], "50")
        streams = bank.read_awc(self.res / "audiodirectory/shop_sounds_1.awc", self.dir / "back")
        self.assertEqual({n: streams[bank.stream_id(n)]["loop"] for n in ("bell", "step_2", "hum")}, {"bell": -1, "step_2": -1, "hum": 0})
        checked = run("audio", "check", self.res, code=0)
        self.assertEqual(run("audio", "check", self.res.parent, code=0)["samples"], checked["samples"])
        self.assertEqual((checked["samples"], checked["findings"]), (5, []))
        self.assertEqual(sorted(checked["sets"]["shop_sounds_sounds"]["names"]), ["bell", "hum", "step"])

    def test_building_again_keeps_scripts_and_options(self):
        self.make("--set", "bell.distance=80")
        client = self.res / "client/main.lua"
        client.write_text(client.read_text(encoding="utf-8") + "-- mine\n", encoding="utf-8")
        (self.src / "hum loop.wav").unlink()
        wav(self.src / "ding.wav", burst(0.2))
        got = self.make()
        rows = {r["name"]: r["distance"] for r in got["sounds"]["items"]}
        self.assertEqual(rows, {"bell": 80.0, "ding": 40.0, "step": 40.0})
        self.assertTrue(client.read_text(encoding="utf-8").endswith("-- mine\n"))
        self.assertNotIn("hum", (self.res / "data/sounds.lua").read_text(encoding="utf-8"))
        self.assertEqual(run("test", self.res, code=0)["failed"], 0)

    def test_bad_input_is_explained(self):
        for more, word in ((["--category", "loud"], "category"), (["--set", "bell.distance=far"], "distance"), (["--set", "bell.colour=1"], "colour"), (["--set", "bell"], "sound.option"),
                           (["--set", "horn.volume=2"], "horn"), (["--loudness", "3"], "loudness")):
            self.assertIn(word, json.dumps(self.make(*more, code=2)))
        self.assertIn("--out", run("audio", "sounds", self.src, code=2)["fix"])
        self.assertIn("neither", run("audio", "sounds", self.dir / "none", "--out", self.res, code=2)["error"])
        self.assertIn("name", run("audio", "sounds", self.src, "--out", self.dir / "Shop Sounds", code=2)["error"])
        other = self.resource("taken", {"client.lua": "print('x')"})
        self.assertIn("--force", run("audio", "sounds", self.src, "--out", other, code=2)["fix"])
        wav(self.src / "nothing.wav", [0.0] * 9000)
        self.assertIn("silent", self.make(code=2)["error"])
        (self.src / "nothing.wav").unlink()
        wav(self.src / "hum.wav", tone())
        self.assertIn("hum", self.make(code=2)["error"])

    def test_long_tracks_and_many_sounds(self):
        with self.assertRaises(ForgeError) as e:
            bank.build("x_sounds", {"song": bank.Entry([wave.Sound(8000, array.array("h", [1000]) * 8000 * 90)])}, self.dir)
        self.assertIn("NUI", e.exception.fix)
        long = wave.Sound(32000, array.array("h", (round(9000 * math.sin(i / 7)) for i in range(32000 * 30))))
        with mock.patch.object(bank, "make_awc", lambda streams, out, plain=False: (out.parent.mkdir(parents=True, exist_ok=True), out.write_bytes(b"x"), {n: 30.0 for n in streams})[2]):
            made = bank.build("many", {f"s{i}": bank.Entry([long]) for i in range(5)}, self.dir)
        self.assertEqual([b["sounds"] for b in made["banks"]], [2, 2, 1])


@needs("rage")
class Guns(Temp):
    def setUp(self):
        super().setUp()
        self.shots = [wav(self.dir / "in" / f"shot_{i}.wav", burst(seed=i)) for i in (1, 2)]

    def gun(self, like, *more):
        run("weapon", "new", "WEAPON_VIPER", "--like", like, "--label", "Viper", "--out", self.dir, "--name", "viper", code=0)
        return run("audio", "gun", self.dir / "viper", *self.shots, *more, code=0)

    def settings(self):
        d = bank.read_dat151(self.dir / "viper/data/viper_game.dat151.rel", {"viper", "viper_shot", "viper_shot_auto", "viper_tail", "viper_suppressed", "silence", "player"})
        return d[joaat("viper")]["fields"], d

    def test_an_automatic_gun_repeats_at_its_own_rate(self):
        got = self.gun("carbinerifle", wav(self.dir / "in/tail.wav", burst(0.8, seed=9)), wav(self.dir / "in/suppressed.wav", burst(0.2, level=0.2)))
        self.assertIn("automatic, a shot every", got["fires"])
        s, all_ = self.settings()
        self.assertEqual((s["FireSound"], s["AutoSound"], s["Flags"][-3:]), ("silence", "viper_shot_auto", "801"))
        self.assertIn(joaat("audio_item_viper"), all_)
        sounds = bank.read_dat54(self.dir / "viper/data/viper_sounds.dat54.rel", {"viper_shot", "viper_shot_auto", "viper_suppressed_auto", "viper_tail"})["sounds"]
        self.assertEqual({sounds[n]["type"] for n in ("viper_shot_auto", "viper_suppressed_auto")}, {"RetriggeredOverlappedSound"})
        self.assertEqual(sounds["viper_shot"]["type"], "RandomizedSound")
        self.assertIn("<Audio>AUDIO_ITEM_VIPER</Audio>", (self.dir / "viper/data/weapons.meta").read_text(encoding="utf-8"))
        self.assertEqual(run("audio", "check", self.dir / "viper", code=0)["findings"], [])
        self.assertEqual([f for f in run("check", self.dir / "viper", code=0)["findings"] if f["level"] != "info"], [])

    def test_a_pistol_plays_one_sound_per_shot_and_can_be_built_again(self):
        self.assertEqual(self.gun("pistol")["fires"], "one sound per shot")
        self.assertEqual((self.settings()[0]["FireSound"], self.settings()[0]["Flags"][-3:]), ("viper_shot", "800"))
        manifest = (self.dir / "viper/fxmanifest.lua").read_text(encoding="utf-8")
        run("audio", "gun", self.dir / "viper", self.shots[0], code=0)
        self.assertEqual((self.dir / "viper/fxmanifest.lua").read_text(encoding="utf-8"), manifest)
        self.assertEqual((self.dir / "viper/client/gunsounds.lua").read_text(encoding="utf-8").count("audiodirectory/viper'"), 1)

    def test_bad_input(self):
        run("weapon", "new", "WEAPON_CLUB", "--like", "bat", "--label", "Club", "--out", self.dir, "--name", "club", code=0)
        self.assertIn("--like", json.dumps(run("audio", "gun", self.dir / "club", *self.shots, code=2)))
        self.assertIn("which sound files", run("audio", "gun", self.dir / "club", code=2)["error"])
        self.assertIn("boom", run("audio", "gun", self.dir / "club", wav(self.dir / "boom.wav", burst()), code=2)["error"])

    def test_the_bundled_settings_are_whole(self):
        for item in base.bundled()["weapons"]:
            settings, category = base.weapon(item)
            self.assertTrue(settings["Flags"].startswith("0x") and "FireSound" in settings and category, item)
        car, engine = base.car("sultan")
        self.assertIn("HornSounds", car)
        self.assertIn("LowEngineLoop", engine)


@needs("rage")
class Engines(Temp):
    def test_loops_become_an_engine(self):
        for n, f in (("idle", 40), ("low", 70), ("high", 140)):
            wav(self.dir / "in" / f"{n}.wav", tone(f, 1.0))
        got = run("audio", "engine", self.dir / "in", "--out", self.dir / "v8_sound", "--like", "dominator", code=0)
        self.assertEqual(got["silent"], ["off", "exhaust_idle", "exhaust_low", "exhaust_high"])
        self.assertEqual(got["extra"], [])
        d = bank.read_dat151(self.dir / "v8_sound/audio/v8_sound_game.dat151.rel", {"v8_sound_engine", "v8_sound_low"})
        self.assertEqual(d[joaat("v8_sound")]["fields"]["Engine"], "v8_sound_engine")
        self.assertEqual(d[joaat("v8_sound")]["fields"]["GranularEngine"], "")
        self.assertEqual(d[joaat("v8_sound_engine")]["fields"]["LowEngineLoop"], "v8_sound_low")
        self.assertEqual(run("check", self.dir / "v8_sound", code=0)["findings"], [])
        self.assertEqual(run("audio", "check", self.dir / "v8_sound", code=0)["samples"], 3)

    def test_turbo_exhaust_and_gears_become_part_of_the_engine(self):
        loops = (("idle", 40), ("low", 70), ("high", 140), ("turbo", 900), ("induction", 300), ("gears", 600), ("off", 50),
                 ("exhaust_idle", 45), ("exhaust_low", 75), ("exhaust_high", 150))
        for n, f in loops:
            wav(self.dir / "in" / f"{n}.wav", tone(f, 0.6))
        for n, f in (("dump", 800), ("pops", 90), ("startup", 50), ("shutdown", 30)):
            wav(self.dir / "in" / f"{n}.wav", burst(0.25, seed=f))
        got = run("audio", "engine", self.dir / "in", "--out", self.dir / "full", "--like", "sultan", code=0)
        self.assertEqual(got["extra"], ["dump", "gears", "induction", "pops", "shutdown", "startup", "turbo"])
        self.assertEqual(got["silent"], [])
        self.assertEqual(got["others_from_like"], [])
        names = {f"full_{row[0]}" for row in loops} | {f"full_{n}" for n in ("dump", "pops", "shutdown", "startup")}
        d = bank.read_dat151(self.dir / "full/audio/full_game.dat151.rel", names | {"full_engine"})
        f = d[joaat("full_engine")]["fields"]
        for name, field in (("turbo", "TurboWhine"), ("turbo", "UpgradedTurboWhine"), ("induction", "InductionLoop"),
                            ("induction", "UpgradedInductionLoop"), ("dump", "DumpValve"), ("dump", "UpgradedDumpValve"),
                            ("pops", "ExhaustPops"), ("pops", "UpgradedExhaustPops"), ("gears", "GearTransLoop"),
                            ("gears", "UpgradedGearTransLoop"), ("startup", "EngineStartUp"), ("shutdown", "EngineShutdown")):
            self.assertEqual(f[field], f"full_{name}", field)
        self.assertEqual(f["DumpValveProb"], "100")
        self.assertEqual(run("check", self.dir / "full", code=0)["findings"], [])
        self.assertEqual(run("audio", "check", self.dir / "full", code=0)["samples"], 14)
        info = {r["name"]: r for r in run("audio", "info", self.dir / "full/audio/sfx/dlc_full/full.awc", code=0)["streams"]["items"]}
        for part in ("idle", "low", "high", "off", "exhaust_idle", "exhaust_low", "exhaust_high", "turbo", "induction", "gears",
                     "dump", "pops", "startup", "shutdown"):
            loop = part not in ("dump", "pops", "startup", "shutdown")
            self.assertEqual(loop, info[f"hash_{bank.stream_id('full_' + part):08X}"]["loop"], part)

    def test_an_engine_without_turbo_leaves_those_to_the_car_it_is_like(self):
        for n, f in (("idle", 40), ("low", 70), ("high", 140)):
            wav(self.dir / "in" / f"{n}.wav", tone(f, 0.6))
        got = run("audio", "engine", self.dir / "in", "--out", self.dir / "plain", "--like", "sultan", code=0)
        self.assertEqual(got["others_from_like"], ["dump", "gears", "induction", "pops", "shutdown", "startup", "turbo"])
        d = bank.read_dat151(self.dir / "plain/audio/plain_game.dat151.rel", {"plain_engine"})
        self.assertEqual(d[joaat("plain_engine")]["fields"]["UpgradedTurboWhine"], "hash_D7E28E12")  # sultan's own

    def test_other_names_and_mistakes_are_explained(self):
        for n, f in (("idle", 40), ("low", 70), ("high", 140)):
            wav(self.dir / "in" / f"{n}.wav", tone(f, 0.6))
        wav(self.dir / "in/dump_valve.wav", burst(0.25))
        wav(self.dir / "in/exhaust_pops.wav", burst(0.25, seed=3))
        wav(self.dir / "in/transmission.wav", tone(300, 0.6))
        got = run("audio", "engine", self.dir / "in", "--out", self.dir / "alias", "--like", "sultan", code=0)
        self.assertEqual(got["extra"], ["dump", "gears", "pops"])
        wav(self.dir / "in/rev.wav", tone(60, 0.6))
        bad = run("audio", "engine", self.dir / "in", "--out", self.dir / "e2x", "--like", "sultan", code=2)
        self.assertIn("rev", bad["error"])
        self.assertIn("turbo", bad["fix"])
        wav(self.dir / "in/dump.wav", burst(0.25, seed=4))
        twice = run("audio", "engine", self.dir / "in", "--out", self.dir / "e3x", "--like", "sultan", code=2)
        self.assertIn("dump", twice["error"])

    def test_a_supercharger_uses_the_one_whine_the_game_has(self):
        for n, f in (("idle", 40), ("low", 70), ("high", 140)):
            wav(self.dir / "in" / f"{n}.wav", tone(f, 0.6))
        wav(self.dir / "in/supercharger.wav", tone(1200, 0.6))
        got = run("audio", "engine", self.dir / "in", "--out", self.dir / "scx", "--like", "tampa", code=0)
        self.assertEqual(got["extra"], ["turbo"])
        d = bank.read_dat151(self.dir / "scx/audio/scx_game.dat151.rel", {"scx_engine", "scx_turbo"})
        f = d[joaat("scx_engine")]["fields"]
        self.assertEqual((f["TurboWhine"], f["UpgradedTurboWhine"]), ("scx_turbo", "scx_turbo"))
        self.assertEqual(run("audio", "check", self.dir / "scx", code=0)["samples"], 4)

    def test_bad_input(self):
        wav(self.dir / "in/idle.wav", tone(40, 1.0))
        self.assertIn("high, low", run("audio", "engine", self.dir / "in", "--out", self.dir / "e1x", "--like", "sultan", code=2)["error"])
        for n in ("low", "high"):
            wav(self.dir / "in" / f"{n}.wav", tone(80, 1.0))
        self.assertIn("sultan", run("audio", "engine", self.dir / "in", "--out", self.dir / "e1x", "--like", "sultn", code=2)["fix"])
        self.assertIn("--like", run("audio", "engine", self.dir / "in", "--out", self.dir / "e1x", code=2)["fix"])


class CarLookup(Temp):
    def test_a_game_car_says_what_its_sound_is_made_of(self):
        d = run("audio", "car", "sultan", code=0)
        self.assertEqual(("sultan", "hash_42DA5C1F"), (d["model"], d["engine_settings"]))
        self.assertEqual("hash_FD7865A3", d["sounds"]["idle"])
        self.assertEqual("hash_FC385CC7", d["sounds"]["low"])
        self.assertEqual("null_sound", d["sounds"]["turbo"])
        self.assertEqual("hash_C8FA3AB8", d["car_changes"]["GranularEngine"])
        self.assertEqual("hash_D7E28E12", d["upgraded"]["turbo"])
        self.assertIn("--like sultan", " ".join(d["next"]))

    def test_a_partial_name_lists_the_cars_that_match(self):
        d = run("audio", "car", "sult", code=0)
        self.assertEqual(["sultan", "sultan2", "sultan3", "sultanrs"], [r["model"] for r in d["matches"]])
        bad = run("audio", "car", "notacar", code=2)
        self.assertIn("notacar", bad["error"])
        self.assertIn("sultan", bad["fix"])
        everything = run("audio", "car", code=0)
        self.assertEqual(len(base.bundled()["cars"]), everything["count"])
        self.assertIn("sultan", everything["examples"])


class Radio(Temp):
    @needs("sim")
    def test_the_template_passes(self):
        run("new", "radio", "radio", "--in", self.dir, code=0)
        self.assertEqual(run("check", self.dir / "radio", "--edition", "both")["findings"], [])
        self.assertEqual(run("test", self.dir / "radio")["failed"], 0)

    @needs("sim", "browser")
    def test_the_page_plays(self):
        run("new", "radio", "radio", "--in", self.dir, code=0)
        result = run("ui", self.dir / "radio", code=0)
        self.assertEqual((result["ok"], result["findings"]), (True, []), result["scenarios"])

    @needs("sim", "browser")
    def test_the_page_catches_a_second_loop_out_of_sync(self):
        run("new", "radio", "radio", "--in", self.dir, code=0)
        path = self.dir / "radio/tests/ui/radio.json"
        scenario = json.loads(path.read_text(encoding="utf-8"))
        mix = next(step["send"] for step in scenario["steps"] if "send" in step)
        mix["data"]["list"][1]["since"] += 3
        path.write_text(json.dumps(scenario), encoding="utf-8")
        result = run("ui", self.dir / "radio", "--size", "1280x720", code=1)
        self.assertIn("currentTime", result["scenarios"][0]["failed"]["why"])


class Podcast(Temp):
    @needs("sim")
    def test_the_template_passes(self):
        run("new", "podcast", "podcast", "--in", self.dir, code=0)
        self.assertEqual(run("check", self.dir / "podcast", "--edition", "both")["findings"], [])
        self.assertEqual(run("test", self.dir / "podcast")["failed"], 0)

    @needs("sim", "browser")
    def test_the_page_plays_and_keeps_its_place(self):
        run("new", "podcast", "podcast", "--in", self.dir, code=0)
        result = run("ui", self.dir / "podcast", code=0)
        self.assertEqual((result["ok"], result["findings"]), (True, []), result["scenarios"])

    @needs("sim", "browser")
    def test_the_page_really_starts_where_the_episode_stopped(self):
        run("new", "podcast", "podcast", "--in", self.dir, code=0)
        path = self.dir / "podcast/tests/ui/podcast.json"
        scenario = json.loads(path.read_text(encoding="utf-8"))
        scenario["callbacks"]["ready"]["reply"]["config"]["shows"][0]["episodes"][0]["saved"]["position"] = 12.0
        path.write_text(json.dumps(scenario), encoding="utf-8")
        result = run("ui", self.dir / "podcast", "--size", "1280x720", code=1)
        why = result["scenarios"][0]["failed"]["why"]
        self.assertIn("0:12", why)
        self.assertIn("expected '0:04 / 0:16'", why)


class Rules(Temp):
    def found(self, name, files, manifest):
        for f in ("a/bank.awc", "data/x.dat54.rel", "data/y.dat151.rel"):
            p = self.dir / name / f
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"x")
        self.resource(name, files, manifest)
        return [(f["rule"], f["message"]) for f in run("check", self.dir / name)["findings"] if f["rule"].startswith("AUDIO")]

    def test_the_lines_people_get_wrong(self):
        good = "files { 'a/*.awc', 'data/*.rel' }\ndata_file 'AUDIO_WAVEPACK' 'a'\ndata_file 'AUDIO_SOUNDDATA' 'data/x.dat'\ndata_file 'AUDIO_GAMEDATA' 'data/y.dat'\n"
        self.assertEqual(self.found("good", {}, good), [])
        text = " ".join(m for _, m in self.found("bad", {}, good.replace("data/x.dat'", "data/x.dat54.rel'").replace("'a'", "'a/bank.awc'").replace("data/y", "data/z")))
        for part in ("the name ends in .dat", "the folder, not the file: a", "data/z.dat151.rel"):
            self.assertIn(part, text)
        self.assertIn("never download", " ".join(m for _, m in self.found("unsent", {}, good.replace("'a/*.awc', ", ""))))
        self.assertIn("is not loaded", " ".join(m for _, m in self.found("unnamed", {}, good.replace("data_file 'AUDIO_WAVEPACK' 'a'\n", ""))))

    def test_many_files_with_one_fault_are_one_finding(self):
        lines = "".join(f"data_file 'AUDIO_SOUNDDATA' 'data/car{i}.dat'\n" for i in range(36))
        found = self.found("pack", {}, "files { 'a/*.awc', 'data/*.rel' }\ndata_file 'AUDIO_WAVEPACK' 'a'\n" + lines)
        missing = [m for _, m in found if "have no file" in m]
        self.assertEqual(len(missing), 1)
        self.assertRegex(missing[0], r"^36 .*data/car0\.dat, .* and 33 more$")
        self.assertEqual(len(found), 2)  # and one for the two files on disk that no line names

    def test_scripts(self):
        good = "files { 'a/*.awc', 'data/*.rel' }\ndata_file 'AUDIO_WAVEPACK' 'a'\ndata_file 'AUDIO_SOUNDDATA' 'data/x.dat'\ndata_file 'AUDIO_GAMEDATA' 'data/y.dat'\n"
        lua = "local function play()\n    if RequestScriptAudioBank('%s', false) then\n        local id = GetSoundId()\n        PlaySoundFrontend(id, 'a', 'b', true)\n%s    end\nend\nplay()\n"
        self.assertEqual(self.found("fine", {"client.lua": lua % ("a/bank", "        ReleaseSoundId(id)\n")}, good), [])
        self.assertEqual([r for r, _ in self.found("wrong", {"client.lua": lua % ("a/bnak", "")}, good)], ["AUDIO-BANK", "AUDIO-ID"])

    def test_two_resources_with_one_bank_name(self):
        line = "files { 'sfx/%s/*.awc' }\ndata_file 'AUDIO_WAVEPACK' 'sfx/%s'\n"
        for name, folder in (("one", "dlc_cars_a"), ("two", "dlc_cars_b")):
            p = self.dir / name / "sfx" / folder / "engine.awc"
            p.parent.mkdir(parents=True)
            p.write_bytes(b"x")
            self.resource(name, {}, line % (folder, folder))
        self.assertIn("AUDIO-DOUBLE", [f["rule"] for f in run("check", self.dir)["findings"]])

    @needs("rage")
    def test_a_sound_without_its_sample(self):
        s = wave.Sound(32000, array.array("h", (round(9000 * math.sin(i / 7)) for i in range(16000))))
        bank.build("lost", {"bell": bank.Entry([s])}, self.dir / "lost")
        bank.make_awc({"other": (s, False)}, self.dir / "lost/audiodirectory/lost_1.awc")
        self.resource("lost", {"client.lua": "PlaySoundFrontend(-1, 'bel', 'lost_sounds', true)\n"},
                      "files { 'audiodirectory/*.awc', 'data/*.rel' }\ndata_file 'AUDIO_WAVEPACK' 'audiodirectory'\ndata_file 'AUDIO_SOUNDDATA' 'data/lost.dat'\n")
        text = json.dumps(run("audio", "check", self.dir / "lost", code=1)["findings"])
        self.assertTrue(re.search("not in the bank audiodirectory/lost_1", text) and "has no sound bel" in text, text)


if __name__ == "__main__":
    unittest.main()
