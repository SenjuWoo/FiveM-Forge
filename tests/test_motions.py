"""anim make, edit, timing, preview: motions from words, changed clips, the moments for sounds; scenes and emotes that play them."""
import json
import math
import re
import unittest
from pathlib import Path

from support import Temp, needs, run

from fivemforge.anims import compose, edit, pose, timing, ycd
from fivemforge.audio import effects, synth, wave
from fivemforge.clothing.skeleton import index
from fivemforge.commands.anims import _emote
from fivemforge.util import ForgeError


def place(tracks: dict, bone: str, second: float) -> tuple:
    frame = {k: v[round(second * ycd.FPS)] if len(v) > 1 else v[0] for k, v in tracks.items()}
    return pose.world(frame)[index()[bone]][0]


def made(name: str) -> list:
    return compose.make(compose.ready()[name], name)


class Make(Temp):
    def test_every_ready_motion_can_be_played(self):
        """No limb out of reach for long, nobody in the ground, loops close, every sound exists."""
        known = synth.library()
        for name, data in compose.ready().items():
            with self.subTest(name):
                for m in compose.make(data, name):
                    self.assertEqual([], m.problems)
                    self.assertGreater(pose.lowest(m.motion.tracks) - pose.GROUND, -0.06)
                    if data.get("loop"):
                        first, last = (place(m.motion.tracks, "SKEL_R_Hand", s) for s in (0, m.motion.seconds))
                        self.assertLess(math.dist(first, last), 0.01)
                    for cue in m.cues:
                        self.assertIn(cue["sound"], known)
                        self.assertLess(cue["at"], m.motion.seconds)

    def test_hands_are_where_the_words_say(self):
        """At the mouth, on the partner's hand; the other hand hangs."""
        drink = made("drink")[0].motion.tracks
        self.assertLess(math.dist(place(drink, "SKEL_R_Hand", 1.5), place(drink, "SKEL_Head", 1.5)), 0.3)
        self.assertGreater(math.dist(place(drink, "SKEL_L_Hand", 1.5), place(drink, "SKEL_Head", 1.5)), 0.5)

        one, two = made("high_five")
        partner = compose.ready()["high_five"]["partner"]
        a, b = place(one.motion.tracks, "SKEL_R_Hand", 0.7), place(two.motion.tracks, "SKEL_R_Hand", 0.7)
        other = (partner.get("right", 0) - b[0], partner["front"] - b[1], b[2])  # the partner looks the other way
        self.assertLess(math.dist(a, other), 0.15)

    @needs("rage")
    def test_from_words_to_a_resource(self):
        shown = run("anim", "make", "drink", "--show", code=0)
        own = self.write("my_drink.json", json.dumps(shown))  # the saved answer is a file too
        res = self.dir / "my_emotes"
        out = run("anim", "make", own, "high_five", "--dict", "me@emotes_01", "--out", res, code=0)
        self.assertEqual([c["clip"] for c in out["clips"]], ["my_drink", "high_five", "high_five_2"])
        self.assertLess(float(re.search(r"by ([\d.]+) degrees", out["read_back"])[1]), 0.1)
        for picture in out["look_at"]:
            self.assertGreater(Path(picture).stat().st_size, 2000)
        self.assertIn("sounds = { { at = 0.389, name = 'clap' } }", out["emotes"][1])
        self.assertIn("clip = 'high_five_2'", out["emotes"][1])
        self.assertEqual(run("check", res, code=0)["errors"], 0)
        self.assertIn("there already", run("anim", "make", "clap", "--dict", "me@emotes_01", "--out", res, code=2)["error"])

    def test_the_list_and_bad_input(self):
        self.assertEqual(set(run("anim", "make", code=0)["ready"]), set(compose.ready()))
        out = ["--dict", "me@x", "--out", self.dir / "r"]
        self.assertIn("nonsense", run("anim", "make", "nonsense", *out, code=2)["error"])
        self.assertIn("no motion", run("anim", "make", self.write("a.json", "[1]"), *out, code=2)["error"])
        for keys, word in (([], "keys"), ([{"at": 0, "right_hand": {"to": "moon"}}], "moon"), ([{"at": 0, "rigth_hand": {"to": "hip"}}], "rigth_hand"), ([{"at": 9}], "9")):
            got = run("anim", "make", self.write("b.json", json.dumps({"seconds": 2, "keys": keys})), *out, code=2)
            self.assertIn(word, got["error"] + got["fix"], keys)
        self.assertFalse((self.dir / "r").exists())


class Edit(Temp):
    def test_steps(self):
        tracks = made("wave")[0].motion.tracks
        long = (edit.count(edit.full(tracks)) - 1) / ycd.FPS
        for steps, seconds in (("cut 0.5 1.5", 1), ("speed 2", long / 2), ("length 3", 3), ("hold 1", long + 1), ("repeat 3", long * 3), ("reverse", long), ("cut 0 1; hold 0.5", 1.5)):
            got, _ = edit.apply(tracks, edit.parse(steps))
            self.assertAlmostEqual((edit.count(got) - 1) / ycd.FPS, seconds, delta=0.05, msg=steps)
        back, _ = edit.apply(tracks, edit.parse("reverse"))
        self.assertLess(math.dist(place(back, "SKEL_R_Hand", 0.5), place(edit.full(tracks), "SKEL_R_Hand", long - 0.5)), 0.03)
        for text in ("cut 1", "spin 3", "speed fast", "speed -1"):
            with self.assertRaises(ForgeError, msg=text):
                edit.parse(text)
        for text in ("cut 1 1.01", "speed 0", "repeat 999"):
            with self.assertRaises(ForgeError, msg=text):
                edit.apply(tracks, edit.parse(text))

    def test_a_mirror_shows_the_same_from_the_other_side(self):
        tracks = made("wave")[0].motion.tracks
        turned = edit.mirrored(tracks)
        for bone, other in (("SKEL_R_Hand", "SKEL_L_Hand"), ("SKEL_L_Foot", "SKEL_R_Foot"), ("SKEL_Head", "SKEL_Head")):
            for second in (0, 0.7, 1.4):
                x, y, z = place(tracks, bone, second)
                self.assertLess(math.dist((-x, y, z), place(turned, other, second)), 0.01, (bone, second))
        again = edit.mirrored(turned)
        self.assertLess(math.dist(place(again, "SKEL_R_Hand", 0.7), place(tracks, "SKEL_R_Hand", 0.7)), 0.01)

    def test_joining_and_the_upper_body(self):
        wave_, squat = made("wave")[0].motion.tracks, made("search_ground")[0].motion.tracks
        n, m = edit.count(edit.full(wave_)), edit.count(edit.full(squat))
        self.assertEqual(edit.count(edit.joined(wave_, squat)), n + m - 6)
        both = edit.combined(squat, wave_)
        self.assertLess(math.dist(place(both, "SKEL_R_Foot", 1), place(squat, "SKEL_R_Foot", 1)), 0.001)
        self.assertGreater(place(both, "SKEL_R_Hand", 1)[2], place(both, "SKEL_Pelvis", 1)[2])

    @needs("rage")
    def test_files(self):
        res = self.dir / "r"
        out = run("anim", "edit", "wave", "clap", "--do", "mirror", "--clip", "wave_clap", "--dict", "me@e", "--out", res, code=0)
        self.assertEqual(out["clips"][0]["clip"], "wave_clap")
        again = run("anim", "edit", f"{out['file']}:wave_clap", "--do", "cut 0 1", "--dict", "me@f", "--out", res, code=0)
        self.assertAlmostEqual(again["clips"][0]["seconds"], 1.0, delta=0.05)
        self.assertIn("nope", run("anim", "edit", f"{out['file']}:nope", "--do", "loop", "--dict", "me@g", "--out", res, code=2)["error"])
        self.assertIn("nothing to do", run("anim", "edit", "wave", "--dict", "me@g", "--out", res, code=2)["error"])


class Timing(Temp):
    def test_the_moments_of_known_motions(self):
        """The time is known from the description; what comes by itself has to agree."""
        def at(name: str, what: str) -> list:
            return [m["at"] for m in timing.moments(made(name)[0].motion.tracks) if what in m["what"]]
        for got, wanted in ((at("clap", "hands meet"), [0.3]), (at("surrender", "knee"), [2.2]), (at("facepalm", "hand reaches"), [0.6])):
            self.assertTrue(got, wanted)
            self.assertAlmostEqual(got[0], wanted[0], delta=0.2)
        self.assertEqual([], timing.moments(made("arms_folded")[0].motion.tracks))

    def test_the_line_and_the_commands(self):
        out = run("anim", "timing", "clap", code=0)
        self.assertRegex(out["sounds"], r"^sounds = \{ \{ at = 0\.\d{3}, name = 'clap' \} \}$")
        shown = run("anim", "preview", "clap", code=0)
        for picture in shown["look_at"]:
            self.assertGreater(Path(picture).stat().st_size, 2000)
        self.assertIn("--sound", run("anim", "preview", "sit_chair", code=0)["note"])
        self.assertIn("lasts", run("anim", "preview", "clap", "--sound", "clap@9", code=2)["fix"])
        self.assertIn("no sound", run("anim", "preview", "clap", "--sound", "zzz@0.1", code=2)["error"])

    def test_sounds_lie_on_their_second(self):
        folder = self.dir / "wav"
        folder.mkdir()
        wave.write(folder / "tick_1.wav", effects.closed(effects.Clip(32000, [0.5] * 320 + [0.0] * 320)))
        heard = timing.mixed([{"at": 0.5, "sound": "tick"}, {"at": 1.25, "sound": "tick", "level": -6}], 2.0, 2, folder)
        x = heard.data
        starts = [i / heard.rate for i in range(1, len(x)) if abs(x[i]) > 1500 and max(map(abs, x[max(0, i - 200):i])) <= 1500]
        self.assertEqual([round(s, 2) for s in starts], [0.5, 1.25, 2.5, 3.25])

    @needs("ffmpeg")
    def test_a_film(self):
        film = self.dir / "look.mp4"
        self.assertEqual(run("anim", "preview", "high_five", "--out", film, code=0)["film"], str(film))
        self.assertGreater(film.stat().st_size, 10000)
        self.assertIn("there already", run("anim", "preview", "high_five", "--out", film, code=2)["error"])


class Odd(Temp):
    WHOLE = {"seconds": 0.3, "loop": False, "label": "Test", "prop": "prop_x:left", "alive": 0.5, "base": "stand", "cues": [{"at": 0.1, "sound": "clap"}],
             "keys": [{"at": 0, "pose": "kneel", "head": {"nod": 5}, "hips": [0, 0, 0]},
                      {"at": 0.1, "right_hand": {"to": [0.2, 0.4, 1], "palm": "down", "elbow": "out"}, "fingers": "fist", "ease": "hit", "hold": 0.1, "left_foot": {"to": [-0.1, 0, 0], "turn": 5}}],
             "partner": {"right": 0, "front": 1, "heading": 180, "keys": [{"at": 0, "hands": "mouth"}]}}

    def test_odd_descriptions(self):
        """Every value replaced by things nobody can mean: made, or refused with words."""
        from test_sound_making import Odd as Sounds
        for place_, odd, data in Sounds.variants(Sounds(), self.WHOLE):
            with self.subTest(place=place_, odd=odd):
                try:
                    _emote(data, compose.make(data, "x"), "me@x_01")
                except ForgeError as e:
                    self.assertTrue(e.fix)

    def test_a_label_stays_one_text(self):
        data = {**self.WHOLE, "label": "It's\nmine\\"}
        self.assertIn("label = 'Its mine'", _emote(data, compose.make(data, "x"), "me@x_01"))

    @needs("rage")
    def test_a_name_no_clip_can_have_leaves_no_file(self):
        out = self.dir / "r"
        got = run("anim", "edit", "salute", "--do", "mirror", "--dict", "me@x_01", "--out", out, "--clip", "MyWave", code=2)
        self.assertIn("lower-case", got["fix"])
        self.assertFalse(out.exists())
        self.assertIn("edit needs --dict", run("anim", "edit", "salute", "--do", "mirror", code=2)["error"])
        self.assertIn("at most 120", run("anim", "edit", "salute", "--do", "hold 500", "--dict", "me@x_01", "--out", out, code=2)["fix"])

    def test_cues_without_a_sound_and_odd_levels(self):
        for cue, code in (({"at": 0.1, "fx": "smoke"}, 0), ({"at": 0.1, "sound": "clap", "level": "x"}, 2), ({"at": 0.1, "sound": "clap", "level": 1e9}, 2)):
            path = self.write("m.json", json.dumps({**self.WHOLE, "cues": [cue]}))
            for action in ("preview", "timing"):
                run("anim", action, path, code=code)
        with self.assertRaises(ForgeError) as e:
            compose.make({**self.WHOLE, "partner": {**self.WHOLE["partner"], "front": 9}}, "x")
        self.assertIn("metres", e.exception.fix)

    def test_a_motion_without_sounds_has_a_preview(self):
        got = run("anim", "preview", "point", code=0)
        self.assertNotIn("sounds", got)
        self.assertIn("anim timing", got["next"])


@needs("sim", "libs")
class InStep(Temp):
    def test_the_recipe_beside_emotes_that_have_sounds(self):
        """The recipe takes the resource with the sounds from what is there, and one clip has one list of sounds."""
        res = self.dir / "both"
        run("new", "emotes", "both", "--in", self.dir, "--set", "sounds=my_bank", code=0)
        self.assertIn("already has sounds=my_bank", run("recipe", "emote-sounds", "--into", res, "--set", "sounds=other", code=2)["error"])
        self.assertEqual(run("recipe", "emote-sounds", "--into", res, code=0)["options"], {"sounds": "my_bank"})
        self.assertEqual(run("recipe", "emote-sounds", "--into", res, "--force", code=0)["options"], {"sounds": "my_bank"})
        result = run("test", res)
        self.assertEqual(result["failed"], 0, result)

    def test_every_sound_of_the_scenes_can_be_made(self):
        """`next` of the template makes the sounds, under the names config/scenes.lua plays."""
        made = run("new", "roleplay-scene", "stage_1", "--in", self.dir, code=0)
        make = next(n for n in made["next"] if "audio make" in n).split("make ")[1].split(" --")[0].split()
        wanted = set(re.findall(r"sound = '(\w+)'", (self.dir / "stage_1/config/scenes.lua").read_text(encoding="utf-8")))
        self.assertEqual(wanted, {n.replace("-", "_") for n in make})
        self.assertLessEqual(set(make), set(synth.library()))
        self.assertTrue(any("audio sounds" in n and "scene_sounds" in n for n in made["next"]))

    def test_emotes_with_sounds(self):
        for n, choice in enumerate(("own", "rpemotes")):
            res = self.dir / f"heard_{n}"
            run("new", "emotes", res.name, "--in", self.dir, "--set", f"format={choice}", "--set", "sounds=emote_sounds", code=0)
            self.assertEqual(run("check", res, "--edition", "both")["findings"], [], choice)
            result = run("test", res)
            self.assertEqual(result["failed"], 0, (choice, result))
            self.assertGreaterEqual(result["passed"], 3)

    @needs("rage")
    def test_an_emote_made_here_fits_the_menu(self):
        """The line that anim make prints goes into the list as it is."""
        res = self.dir / "menu"
        run("new", "emotes", "menu", "--in", self.dir, "--set", "sounds=emote_sounds", code=0)
        line = run("anim", "make", "clap", "drink", "--dict", "me@emotes_01", "--out", res, code=0)["emotes"]
        config = res / "config" / "shared.lua"
        config.write_text(config.read_text(encoding="utf-8").replace("Config.Emotes = {\n", "Config.Emotes = {\n    " + "\n    ".join(line) + "\n"), encoding="utf-8", newline="\n")
        self.assertEqual(run("check", res)["errors"], 0)
        self.assertEqual(run("test", res)["failed"], 0)

    def test_scenes(self):
        for who in ("all", "ace"):
            res = self.dir / f"scene_{who}"
            run("new", "roleplay-scene", res.name, "--in", self.dir, "--set", f"who={who}", code=0)
            self.assertEqual(run("check", res, "--edition", "both")["findings"], [], who)
            result = run("test", res)
            self.assertEqual(result["failed"], 0, (who, result))


if __name__ == "__main__":
    unittest.main()
