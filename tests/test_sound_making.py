"""audio make, say, edit, presets: the synthesizer, the steps, and the way to the models of this computer, which are played by a stand-in here."""
import json
import math
import os
import random
import re
import unittest
from pathlib import Path
from unittest import mock

from support import Temp, needs, run

from fivemforge.audio import effects, local, look, synth, wave
from fivemforge.util import ForgeError, run_proc

RATE = 32000


def burst(at: float, long: float = 0.05, total: float = 2.0, freq: float = 900, rumble: float = 0.0) -> wave.Sound:
    r = random.Random(1)
    x = [rumble * math.sin(2 * math.pi * 30 * i / RATE) for i in range(int(total * RATE))]
    for i in range(int(long * RATE)):
        x[int(at * RATE) + i] += 0.6 * math.sin(2 * math.pi * freq * i / RATE) * (1 - i / (long * RATE)) + 0.05 * r.uniform(-1, 1)
    return effects.closed(effects.Clip(RATE, x))


class Synth(Temp):
    def test_every_ready_sound_has_a_description_and_a_prompt(self):
        known, asked = synth.library(), local.prompts()
        self.assertEqual(set(known), set(asked))
        for name, row in asked.items():
            self.assertTrue(known[name].get("layers"), name)
            if row:
                self.assertGreater(len(row["prompt"]), 8, name)
                self.assertTrue(0.5 <= row["seconds"] <= local.LONGEST, name)

    def test_some_of_them(self):
        """One of each family; a loop closes, takes differ, the same take is the same again."""
        for name in ("door-knock", "step-gravel", "ekg", "gun-cock", "cough"):
            s = synth.render(synth.library()[name], where=name)
            peak = max(map(abs, s.data))
            self.assertTrue(6000 < peak <= 32767, (name, peak))
        knock = synth.library()["door-knock"]
        self.assertEqual(synth.render(knock, 1, 1).data[:4000], synth.render(knock, 1, 1).data[:4000])
        self.assertNotEqual(synth.render(knock, 1, 1).data[:4000], synth.render(knock, 1, 2).data[:4000])
        tone = synth.render({"layers": [{"kind": "tone", "hz": 1000, "seconds": 0.5}]})
        self.assertAlmostEqual(look.nature(tone)["strongest_hz"], 1000, delta=70)

    @needs("rage")
    def test_files_that_become_a_resource(self):
        wav = self.dir / "wav"
        out = run("audio", "make", "door-knock", "rain", "--engine", "synth", "--takes", "2", "--out", wav, code=0)
        self.assertEqual([r["file"] for r in out["sounds"]["items"]], ["door_knock_1.wav", "door_knock_2.wav", "rain_loop.wav"])
        self.assertGreater(Path(out["look_at"]).stat().st_size, 2000)
        self.assertTrue(wave.read(wav / "rain_loop.wav")[1].get("loops"))
        run("audio", "sounds", wav, "--out", self.dir / "my_sounds", code=0)
        self.assertEqual(run("audio", "check", self.dir / "my_sounds", code=0)["findings"], [])
        self.assertIn("door_knock_1.wav", run("audio", "make", "door-knock", "--engine", "synth", "--takes", "2", "--out", self.write("wav2/door_knock_1.wav", "mine").parent, code=2)["error"])

    def test_a_description_of_ones_own(self):
        shown = run("audio", "make", "door-knock", "--show", code=0)
        run("audio", "make", self.write("knock.json", json.dumps(shown)), "--engine", "synth", "--out", self.dir / "w", code=0)
        self.assertTrue(list((self.dir / "w").glob("*.wav")))
        self.assertIn("no sound", run("audio", "make", self.write("a.json", "[]"), "--out", self.dir / "w", code=2)["error"])
        self.assertIn("near it", run("audio", "make", "knock", "--engine", "synth", "--out", self.dir / "w", code=2)["fix"])
        self.assertIn("synthesizer", run("audio", "make", "a rusty gate", "--engine", "synth", "--out", self.dir / "w", code=2)["error"])


class Steps(Temp):
    def test_each_step_of_the_help_works(self):
        c = effects.opened(burst(0.2))
        for name, (_, _, _, _, example) in effects.STEPS.items():
            with self.subTest(name):
                got = effects.apply(c, effects.parse(example)).x
                self.assertTrue(got and all(map(math.isfinite, got)))

    def test_what_they_do(self):
        s = burst(0.2, long=0.5)

        def after(text: str) -> wave.Sound:
            return effects.closed(effects.apply(effects.opened(s), effects.parse(text)))
        self.assertAlmostEqual(after("cut 0.2 0.7").seconds, 0.5, delta=0.01)
        self.assertAlmostEqual(look.nature(after("cut 0.2 0.7; pitch 12"))["strongest_hz"], 1800, delta=130)
        self.assertGreater(after("room hall").seconds, 3)
        for text in ("cut", "pitch 99", "nonsense 3", "room moon"):
            with self.assertRaises(ForgeError, msg=text):
                effects.parse(text)


class Models(Temp):
    """AssetForge is answered for here: what it is asked, and what is made of its takes."""

    def setUp(self):
        super().setUp()
        self.asked = []
        for patch in (mock.patch.object(local, "_folder", return_value=self.dir / "models"), mock.patch.object(local, "which", return_value="assetforge"),
                      mock.patch.object(local, "ready", return_value={"sfx": True, "speech": True, "kokoro": False}), mock.patch.object(local, "run_proc", side_effect=self.answer)):
            patch.start()
            self.addCleanup(patch.stop)
        self.takes = [(0.4, burst(0.6, rumble=0.2)), (0.9, burst(0.3, rumble=0.2)), (0.1, burst(0.0, long=0.001, rumble=0.5))]

    def answer(self, argv, cwd=None, timeout=0):
        if argv[1] == "init":
            (Path(argv[2]) / "assetforge.json").write_text("{}", encoding="utf-8")
            return {"code": 0, "stdout": "{}", "stderr": ""}
        self.asked.append(argv)
        names = [line.split(": ")[0] for line in (Path(cwd) / "wishes.txt").read_text(encoding="utf-8").splitlines()]
        items = []
        for n in names:
            rows = []
            for i, (score, s) in enumerate(self.takes):
                path = Path(cwd) / f"{n}_{i}.wav"
                wave.write(path, s)
                rows.append({"path": str(path), "score": score, "usable": True, "judged": {"status": "PASS"}})
            items.append({"name": n, "takes": rows})
        (Path(cwd) / "audio-generation.json").write_text(json.dumps({"items": items}), encoding="utf-8")
        return {"code": 0, "stdout": json.dumps({"asset": {"artifacts": [{"path": "audio-generation.json"}]}}), "stderr": ""}

    def test_the_best_take_without_rumble_from_its_blow_on(self):
        out = run("audio", "make", "door-knock", "clap", "--takes", "1", "--out", self.dir / "w", code=0)
        rows = {r["file"]: r for r in out["sounds"]["items"]}
        self.assertIn("MOSS", rows["clap.wav"]["made_by"])
        self.assertLess(rows["clap.wav"]["strikes_at"][0], 0.03)
        self.assertLess(rows["clap.wav"]["length_s"], 0.3)
        self.assertGreater(rows["clap.wav"]["strongest_hz"], 500)
        before = len(self.asked)
        run("audio", "make", "clap", "--takes", "1", "--out", self.dir / "w2", code=0)
        self.assertEqual(len(self.asked), before, "made once, kept")
        run("audio", "make", "clap", "--takes", "1", "--seed", "2", "--out", self.dir / "w3", code=0)
        self.assertEqual(len(self.asked), before + 1)

    def test_a_repeat_after_a_silence_is_cut_unless_a_length_was_asked_for(self):
        """A cough, 1.2 s of nothing, the cough again: timed to a movement only one of them can be right."""
        a, gap = effects.opened(burst(0.0)).x, [0.0] * int(1.2 * RATE)
        faint = [0.004 * math.sin(i / 5) for i in range(RATE // 2)]
        self.takes = [(0.9, effects.closed(effects.Clip(RATE, faint + a + gap + a)))]
        row = run("audio", "make", "cough", "--out", self.dir / "w", code=0)["sounds"]["items"][0]
        self.assertLess(row["length_s"], 0.8)
        self.assertLess(row["strikes_at"][0], 0.05)
        self.assertIn("--seconds", row["cut"])
        for name in ("spray-can", "a can is shaken, then it sprays"):  # two things that belong together
            row = run("audio", "make", name, "--out", self.dir / "w3", code=0)["sounds"]["items"][0]
            self.assertGreater(row["length_s"], 1.5)
            self.assertNotIn("cut", row)
        row = run("audio", "make", "cough", "--seconds", "4", "--out", self.dir / "w2", code=0)["sounds"]["items"][0]
        self.assertGreater(row["length_s"], 1.5)

    def test_a_take_with_nothing_but_a_hum_is_left_out(self):
        self.takes = [(0.9, effects.closed(effects.Clip(RATE, [0.5 * math.sin(2 * math.pi * 25 * i / RATE) for i in range(RATE)])))]
        self.assertIn("nothing usable", run("audio", "make", "clap", "--engine", "local", "--out", self.dir / "w", code=2)["error"])
        out = run("audio", "make", "clap", "--out", self.dir / "w", code=0)
        self.assertIn("synthesizer", out["note"])
        self.assertEqual(out["sounds"]["items"][0]["made_by"], "synthesizer")

    def test_tones_stay_with_the_synthesizer(self):
        run("audio", "make", "ekg", "--out", self.dir / "w", code=0)
        self.assertEqual(self.asked, [])

    def test_words_and_lines(self):
        out = run("audio", "make", "a rusty prison gate slides open", "--out", self.dir / "w", code=0)
        self.assertTrue(out["sounds"]["items"][0]["file"].startswith("a_rusty_prison_gate"))
        self.asked.clear()
        got = run("audio", "say", "Hands up!", "(laughs)", "Hey (coughs) you", "--voice", "an old man", "--out", self.dir / "v", code=0)["sounds"]["items"]
        self.assertEqual([r["file"] for r in got], ["hands_up.wav", "laughs.wav", "hey_coughs_you.wav"])
        self.assertIn("Qwen3-TTS + MOSS", got[2]["made_by"], "a noise inside a line comes from the effect model")
        said = [" ".join(map(str, a)) for a in self.asked]
        self.assertTrue(all("voice=an old man" in a for a in said if "audio-voice" in a))
        self.assertNotIn("engine=dia", " ".join(said))
        self.assertIn("nothing to say", run("audio", "say", "...", "--out", self.dir / "v", code=2)["error"])

    def test_a_failure_is_named(self):
        with mock.patch.object(local, "run_proc", return_value={"code": 5, "stdout": "", "stderr": "out of memory"}):
            got = run("audio", "make", "clap", "--engine", "local", "--out", self.dir / "w", code=2)
        self.assertIn("out of memory", got["error"])
        with mock.patch.object(local, "ready", return_value={}):
            self.assertIn("sfx", run("audio", "make", "a rusty gate opens", "--out", self.dir / "w", code=2)["error"])

    def test_no_file_takes_the_place_of_another(self):
        """Lines that begin alike or have no Latin letter in them, a word given twice, and the ending a loop gets."""
        got = run("audio", "say", "Руки вверх!", "Не двигаться!", "Get out of the car now, sir", "Get out of the car now, madam", "Unit 7", "--language", "Russian", "--out", self.dir / "v", code=0)
        names = [r["file"] for r in got["sounds"]["items"]]
        self.assertEqual(len(set(names)), 5)
        self.assertEqual([re.sub(r"_[a-p]{4}\.wav$", "", n) for n in names], ["line", "line", "get_out_of_the_car_now", "get_out_of_the_car_now", "unit_no7.wav"])
        again = run("audio", "say", "Не двигаться!", "--language", "Russian", "--out", self.dir / "v", code=0)["sounds"]["items"][0]["file"]
        self.assertEqual(again, names[1])  # a call of its own writes to its own file
        self.assertEqual(run("audio", "say", "Stay in the loop", "--out", self.dir / "s", code=0)["sounds"]["items"][0]["file"], "stay_in_the_looped.wav")
        self.assertEqual(sorted(names), sorted(p.name for p in (self.dir / "v").iterdir()))
        self.assertEqual(run("audio", "make", "clap", "clap", "--takes", "1", "--out", self.dir / "w", code=0)["sounds"]["total"], 1)
        mine = self.write("own/clap_loop.wav", "mine")
        for argv in (("make", "clap", "--engine", "synth", "--takes", "1"), ("say", "clap")):
            self.assertIn("not made by the forge", run("audio", *argv, "--do", "loop", "--out", self.dir / "own", code=2)["error"])
        self.assertEqual(mine.read_text(encoding="utf-8"), "mine")

    def test_the_names_of_descriptions(self):
        """A number somebody gave is a take, and rain beside rain_loop are two files."""
        one = {"seconds": 0.05, "layers": [{"kind": "tone", "hz": 400, "seconds": 0.05}]}
        files = [self.write(f"{n}.json", json.dumps({**one, **more})) for n, more in (("step_1", {}), ("step_2", {}), ("rain_loop", {"loop": False}))]
        made = run("audio", "make", "rain", *files, "--engine", "synth", "--out", self.dir / "w", code=0)["sounds"]["items"]
        self.assertEqual([r["file"] for r in made], ["rain_loop.wav", "step_1.wav", "step_2.wav", "rain_looped.wav"])

    def test_odd_files(self):
        """What a file says is refused with words or made, also what only the way to a model reads."""
        whole = {"name": "x", "seconds": 0.05, "takes": 1, "loop": False, "prompt": "a click", "about": "x", "layers": [{"kind": "tone", "hz": 400, "seconds": 0.05}]}
        for data in ({"sounds": {"a": v}} for v in (5, None, "", [], {}, whole)):
            self.assertIn(run("audio", "make", self.write("x.json", json.dumps(data)), "--out", self.dir / "o")["_exit"], (0, 2), data)
        for key in whole:
            for odd in Odd.ODD:
                data = json.dumps({**whole, key: odd})
                for engine in ("auto", "synth"):
                    with self.subTest(key=key, odd=odd, engine=engine):
                        self.assertIn(run("audio", "make", self.write("x.json", data), "--engine", engine, "--out", self.dir / "o")["_exit"], (0, 2))

    def test_what_cannot_be_meant_is_said_before_a_model_starts(self):
        for argv in (("say", "Hello", "--do", "pitch 999"), ("say", "Hello", "--language", "x&calc"), ("make", "a gate opens", "--do", "pitch 999"), ("make", "a gate opens", "--out", self.write("file.txt", ""))):
            out = [] if "--out" in argv else ["--out", self.dir / "v"]
            run("audio", *argv, *out, code=2)
        self.assertEqual(self.asked, [])


class Odd(Temp):
    ODD = (None, float("nan"), "", "x", [], {}, [None], 5, -1, 1e9, True, [[1, 2, 3]])

    def variants(self, data):
        """The description with one value after the other replaced by something nobody can mean."""
        def places(x, at=()):
            for k in list(x) if isinstance(x, dict) else range(len(x)) if isinstance(x, list) else ():
                yield (*at, k)
                yield from places(x[k], (*at, k))
        for place in places(data):
            for odd in self.ODD:
                new = json.loads(json.dumps(data))
                here = new
                for k in place[:-1]:
                    here = here[k]
                here[place[-1]] = odd
                yield place, odd, new

    def test_odd_descriptions_of_sounds(self):
        """Every one is made or refused with words, none ends in an error of the program."""
        whole = {"seconds": 0.05, "takes": 1, "do": "fade 0.01 0.01", "layers": [
            {"kind": "tone", "hz": [400, 300], "partials": [[2, -6]], "vibrato": [5, 0.3], "seconds": 0.05, "at": [0], "level": -3},
            {"kind": "hit", "material": "wood", "size": 1, "seconds": 0.05}, {"kind": "grains", "of": {"kind": "noise", "colour": "pink", "seconds": 0.01}, "a_second": 20, "seconds": 0.05}]}
        for place, odd, data in self.variants(whole):
            with self.subTest(place=place, odd=odd):
                try:
                    synth.render(data, where="x")
                except ForgeError as e:
                    self.assertTrue(e.fix)

    def test_a_file_cut_off_in_its_loop(self):
        path = self.dir / "cut_loop.wav"
        wave.write(path, burst(0.0), True)
        raw = path.read_bytes()
        path.write_bytes(raw[:raw.index(b"smpl") + 20])
        self.assertIn(run("audio", "info", path)["_exit"], (0, 2))

    @unittest.skipUnless(os.name == "nt", "cmd.exe")
    def test_a_batch_file_gets_words_and_no_commands(self):
        inner = self.write("in ner/show.cmd", "@echo off\r\npython -c \"import sys; print(sys.argv[1:])\" %*\r\n")
        outer = self.write("outer.cmd", f'@echo off\r\n"{inner}" %*\r\n')
        words = ["calm&echo>INJECTED.txt", "a & b", "x|y", "(z)", "end\\", "a^b", "it's"]
        got = run_proc([outer, *words], cwd=self.dir)
        self.assertEqual(got["stdout"].strip(), str(words))
        self.assertFalse(list(self.dir.rglob("INJECTED*")))
        for bad in ('a" & echo x', "%PATH%", "a\nb"):
            with self.assertRaises(ForgeError):
                run_proc([outer, bad], cwd=self.dir)


if __name__ == "__main__":
    unittest.main()
