"""anim: finding animations and their code, moving foreign rigs onto the ped, clip dictionaries, the emotes template."""
import math
import random
import unittest
from pathlib import Path

from support import FIXTURES, Temp, needs, run

from fivemforge import blend, data
from fivemforge.anims import code, convert, pose, rigs, ycd
from fivemforge.clothing.skeleton import bones, index, turn
from fivemforge.util import ForgeError

PARTS = ["clavicle", "upperarm", "forearm", "hand", "thigh", "calf", "foot", "toe"]
# How programs name the same person: hips, spine, neck and head; then the left side in the order of PARTS; and how left becomes right.
STYLES = {
    "mixamo": (["mixamorig:Hips", "mixamorig:Spine", "mixamorig:Spine1", "mixamorig:Spine2", "mixamorig:Neck", "mixamorig:Head"],
               ["mixamorig:Left" + p for p in ("Shoulder", "Arm", "ForeArm", "Hand", "UpLeg", "Leg", "Foot", "ToeBase")], ("Left", "Right")),
    "unreal": (["pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "head"], [f"{p}_l" for p in ("clavicle", "upperarm", "lowerarm", "hand", "thigh", "calf", "foot", "ball")], ("_l", "_r")),
    "biped": (["Bip001 Pelvis", "Bip001 Spine", "Bip001 Spine1", "Bip001 Spine2", "Bip001 Neck", "Bip001 Head"],
              [f"Bip001 L {p}" for p in ("Clavicle", "UpperArm", "Forearm", "Hand", "Thigh", "Calf", "Foot", "Toe0")], (" L ", " R ")),
    "vrm": (["J_Bip_C_Hips", "J_Bip_C_Spine", "J_Bip_C_Chest", "J_Bip_C_UpperChest", "J_Bip_C_Neck", "J_Bip_C_Head"],
            [f"J_Bip_L_{p}" for p in ("Shoulder", "UpperArm", "LowerArm", "Hand", "UpperLeg", "LowerLeg", "Foot", "ToeBase")], ("_L_", "_R_")),
    "smpl": (["pelvis", "spine1", "spine2", "spine3", "neck", "head"], [f"left_{p}" for p in ("collar", "shoulder", "elbow", "wrist", "hip", "knee", "ankle", "foot")], ("left", "right")),
    "cmu": (["Hips", "LowerBack", "Spine", "Spine1", "Neck", "Head"], ["Left" + p for p in ("Shoulder", "Arm", "ForeArm", "Hand", "UpLeg", "Leg", "Foot", "ToeBase")], ("Left", "Right")),
    "rigify": (["DEF-spine", "DEF-spine.001", "DEF-spine.002", "DEF-spine.003", "DEF-spine.004", "DEF-spine.006"],
               [f"DEF-{p}.L" for p in ("shoulder", "upper_arm", "forearm", "hand", "thigh", "shin", "foot", "toe")], (".L", ".R")),
    "ped": (["SKEL_Pelvis", "SKEL_Spine1", "SKEL_Spine2", "SKEL_Spine3", "SKEL_Neck_1", "SKEL_Head"],
            [f"SKEL_L_{p}" for p in ("Clavicle", "UpperArm", "Forearm", "Hand", "Thigh", "Calf", "Foot", "Toe0")], ("_L_", "_R_")),
}


def tree(style: str) -> list[dict]:
    centre, left, (a, b) = STYLES[style]
    out = [{"name": n, "parent": i - 1} for i, n in enumerate(centre)]
    for side in (left, [n.replace(a, b) for n in left]):
        for part, name in zip(PARTS, side):
            above = {"clavicle": centre[3], "thigh": centre[0]}.get(part) or out[-1]["name"]
            out.append({"name": name, "parent": [o["name"] for o in out].index(above)})
    return out


def ped_rig() -> dict:
    """The ped's own skeleton as a foreign file: at rest it must stay as it is."""
    keep = [i for i, b in enumerate(bones()) if b[0].startswith("SKEL_")]
    where = {i: n for n, i in enumerate(keep)}

    def above(i):
        while i >= 0 and i not in where:
            i = bones()[i][2]
        return where.get(i, -1)
    return {"bones": [{"name": bones()[i][0], "parent": above(bones()[i][2]), "rest": [*pose.BIND[i][0], *pose.BIND[i][1]]} for i in keep]}


def spin(q, r):
    return pose.chain(r, q)


class Names(unittest.TestCase):
    def test_common_skeletons_are_understood(self):
        for style in STYLES:
            rig = tree(style)
            got = rigs.parts(rig)
            name = lambda i: rig[i]["name"]  # noqa: E731
            centre, left, (a, b) = STYLES[style]
            with self.subTest(style):
                self.assertEqual((name(got["hips"]), name(got["head"])), (centre[0], centre[5]))
                self.assertEqual([name(i) for i in got["spine"]], centre[1:4])
                self.assertEqual([name(i) for i in got["neck"]], centre[4:5])
                self.assertEqual([name(got["L"][p]) for p in PARTS], left)
                self.assertEqual([name(got["R"][p]) for p in PARTS], [n.replace(a, b) for n in left])

    def test_a_strange_name_can_be_given_and_is_asked_for(self):
        rig = tree("mixamo")
        for bone in rig:
            bone["name"] = bone["name"].replace("mixamorig:LeftHand", "mitten")
        with self.assertRaises(ForgeError) as e:
            rigs.parts(rig)
        self.assertIn("L.hand", str(e.exception))
        self.assertEqual(rig[rigs.parts(rig, {"L.hand": "mitten"})["L"]["hand"]]["name"], "mitten")
        for wrong in ({"L.hand": "nope"}, {"hand": "mitten"}, {"L.tail": "mitten"}):
            with self.assertRaises(ForgeError):
                rigs.parts(rig, wrong)


class Poses(unittest.TestCase):
    """Without Blender: the ped's skeleton in, the same pose out."""

    def setUp(self):
        self.rig = ped_rig()
        self.rest = [b["rest"] for b in self.rig["bones"]]

    def turned(self, degrees: float, x: float = 0.0, y: float = 0.0) -> list:
        """The whole body turned around the vertical and moved."""
        q = turn((0.0, 0.0, 1.0), degrees)
        out = []
        for row in self.rest:
            p = pose.rotate(q, tuple(row[:3]))
            out.append([p[0] + x, p[1] + y, p[2], *pose.chain(q, tuple(row[3:]))])
        return out

    def test_rest_stays_rest(self):
        parts = rigs.parts(self.rig["bones"])
        world = pose.world(pose.at(pose.retarget(self.rig, [self.rest, self.rest], parts), 0))
        for name in ("SKEL_L_Hand", "SKEL_R_Foot", "SKEL_Head", "SKEL_L_Finger21", "SKEL_R_Toe0"):
            self.assertLess(math.dist(world[index()[name]][0], pose.BIND[index()[name]][0]), 0.02, name)

    def test_facing_standing_and_travelling(self):
        frames = [self.turned(120 + i, x=2 + i / 10) for i in range(31)]
        clip = {"name": "x", "seconds": 1.0, "frames": frames}
        stay, note = convert.convert(self.rig, clip)
        self.assertIn("-120", note["turned"])
        self.assertIn("3.00 m", note["travels"])
        self.assertNotIn((0, ycd.MOVER), stay.tracks)
        root = stay.tracks[(0, ycd.POSITION)]
        self.assertLess(math.dist(root[0][:2], root[-1][:2]), 0.01)

        go, _ = convert.convert(self.rig, clip, move=True)
        mover = go.tracks[(0, ycd.MOVER)]
        self.assertAlmostEqual(math.dist(mover[0], mover[-1]), 3.0, delta=0.05)
        self.assertAlmostEqual(pose.heading(go.tracks[(0, ycd.MOVER_ROTATION)][-1]), 30, delta=0.5)
        self.assertAlmostEqual(pose.lowest(stay.tracks), 0.0, delta=0.01)

        kept, note = convert.convert(self.rig, clip, turn=0.0, floor=True)
        self.assertNotIn("turned", note)
        self.assertAlmostEqual(pose.heading(kept.tracks[(0, ycd.ROTATION)][0]), 120, delta=0.5)

    def test_an_end_that_does_not_fit_is_mixed_into_the_start(self):
        frames = [self.turned(i * 1.5) for i in range(41)]
        motion, note = convert.convert(self.rig, {"name": "x", "seconds": 40 / 30, "frames": frames}, loop=True)
        self.assertIn("60 degrees", note["loop"])
        spins = motion.tracks[(0, ycd.ROTATION)]
        self.assertLess(ycd.error(spins[0], spins[-1]), 0.01)
        self.assertLess(max(ycd.error(a, b) for a, b in zip(spins, spins[1:])), 15)
        with self.assertRaises(ForgeError):
            convert.convert(self.rig, {"name": "x", "seconds": 0.2, "frames": frames[:7:3]}, loop=True)

    def test_cutting(self):
        clip = {"name": "x", "seconds": 2.0, "frames": [self.rest] * 61}
        self.assertEqual(convert.convert(self.rig, clip, start=0.5, end=1.5)[0].frames, 31)
        with self.assertRaises(ForgeError):
            convert.convert(self.rig, clip, start=2.5)


@needs("rage")
class Dictionaries(Temp):
    def motion(self, frames: int, seed: int) -> ycd.Motion:
        r = random.Random(seed)
        tracks = {(0, ycd.POSITION): [(math.sin(i / 20), i / 100, 0.1) for i in range(frames)]}
        for name in ("SKEL_ROOT", "SKEL_L_UpperArm", "SKEL_R_Calf", "SKEL_Head"):
            axis, speed = [r.uniform(-1, 1) for _ in range(3)], r.uniform(1, 9)
            tracks[(bones()[index()[name]][1], ycd.ROTATION)] = [turn(axis, i * speed) for i in range(frames)]
        tracks[(bones()[index()["PH_R_Hand"]][1], ycd.POSITION)] = [(0.1, 0.0, 0.0)]
        return ycd.Motion(frames, (frames - 1) / ycd.FPS, tracks)

    def test_what_was_written_is_read_back(self):
        """600 frames do not fit into one block of the format; full turns pass through every rotation."""
        clips = {"long": self.motion(600, 1), "short": self.motion(2, 2), "block": self.motion(256, 3)}
        out = self.dir / "me@x.ycd"
        lost = ycd.write("me@x", clips, out)
        self.assertLess(lost["degrees"], 0.1)
        self.assertLess(lost["mm"], 1)
        back = {c.name: c for c in ycd.read(out)}
        self.assertEqual(set(back), set(clips))
        self.assertAlmostEqual(back["long"].seconds, 599 / 30, delta=0.001)

        info = run("anim", "info", out, "--clip", "long", code=0)
        self.assertEqual([c["clip"] for c in info["clips"]], ["long"])
        self.assertGreater(Path(info["look_at"][0]).stat().st_size, 2000)
        self.assertIn("nope", run("anim", "info", out, "--clip", "nope", code=2)["error"])

        play = run("anim", "play", out, "short", code=0)
        self.assertEqual((play["dict"], play["clip"]), ("me@x", "short"))

    def test_what_is_no_dictionary(self):
        self.assertIn("no such file", run("anim", "info", self.dir / "x.ycd", code=2)["error"])
        bad = self.dir / "bad.ycd"
        bad.write_bytes(b"RSC7nonsense")
        self.assertFalse(run("anim", "info", bad, code=2)["ok"])


PED = {"upperarm": "UpperArm", "forearm": "Forearm", "hand": "Hand", "middle1": "Finger20", "middle2": "Finger21", "index1": "Finger10", "index2": "Finger11",
       "thigh": "Thigh", "calf": "Calf", "foot": "Foot", "toe": "Toe0"}
LIMBS = [("upperarm", "forearm"), ("forearm", "hand"), ("hand", "middle1"), ("middle1", "middle2"), ("index1", "index2"), ("thigh", "calf"), ("calf", "foot")]


@needs("rage", "blender")
class Conversion(Temp):
    """A stick human made in Blender with the names, rest pose and format of a program; its joints are compared with the ped's."""

    def source(self, style: str, suffix: str, travel: float = 0.0) -> tuple[Path, list]:
        out = self.dir / f"{style}.{suffix}"
        return out, blend.run(str(FIXTURES / "anims" / "rig.py"), {"style": style, "out": str(out), "travel": travel})["truth"]

    def test_limbs_point_where_they_did(self):
        for style, suffix in (("mixamo", "fbx"), ("unreal", "glb"), ("bvh", "bvh")):
            path, truth = self.source(style, suffix)
            rig = convert.load(path)
            self.assertEqual(len(rig["clips"][0]["frames"]), 61, "2 seconds at 24 frames a second are 61 of the game's")
            motion, _ = convert.convert(rig, rig["clips"][0])
            for row in truth:
                world = pose.world(pose.at(motion.tracks, round(row["second"] * 30)))
                for a, b in LIMBS:
                    for side in "LR":
                        if f"{side}.{b}" not in row["joints"]:
                            continue
                        was = [q - p for p, q in zip(row["joints"][f"{side}.{a}"], row["joints"][f"{side}.{b}"])]
                        was = (-was[0], -was[1], was[2])  # its front is -Y, the ped's is +Y
                        now = [q - p for p, q in zip(*(world[index()[f"SKEL_{side}_{PED[x]}"]][0] for x in (a, b)))]
                        cos = sum(x * y for x, y in zip(was, now)) / math.hypot(*was) / math.hypot(*now)
                        self.assertLess(math.degrees(math.acos(max(-1.0, min(1.0, cos)))), 1.0, (style, row["second"], side, a, b))

    def test_from_file_to_resource(self):
        path, _ = self.source("mixamo", "fbx", travel=1.0)
        res = self.dir / "my_dances"
        out = run("anim", "convert", path, "--dict", "me@dances_01", "--out", res, "--loop", "--move", code=0)
        clip = out["clips"][0]
        self.assertEqual((clip["clip"], clip["loops"], clip["body"]), ("mixamo", True, "whole"))
        self.assertAlmostEqual(clip["travels_m"], 0.95, delta=0.1)  # the taller source is scaled to the ped
        self.assertTrue(Path(out["look_at"][0]).is_file())
        self.assertEqual(run("check", res, code=0)["errors"], 0)
        self.assertIn("there already", run("anim", "convert", path, "--dict", "me@dances_01", "--out", res, code=2)["error"])

    def test_bad_input(self):
        path, _ = self.source("bvh", "bvh")
        for args, word in ((["--dict", "Me@X"], "no good name"), ([], "--dict"), (["--dict", "me@x", "--from", "2", "--to", "1"], "--from"),
                           (["--dict", "me@x", "--map", "L.hand"], "no ="), (["--dict", "me@x", "--armature", "nope"], "nope"), (["--dict", "me@x", "--clip", "nope"], "nope")):
            self.assertIn(word, run("anim", "convert", path, "--out", self.dir / "r", *args, code=2)["error"])
        self.assertIn("--out", run("anim", "convert", path, "--dict", "me@x", code=2)["error"])
        self.assertIn("cannot read", run("anim", "convert", self.write("a.txt", "x"), "--dict", "me@x", "--out", self.dir / "r", code=2)["error"])
        self.assertFalse((self.dir / "r").exists())


class Finding(Temp):
    def test_words_people_use(self):
        for words, part in {"lean wall": "leaning", "sitting": "sit", "drink coffee": "coffee", "cuffing someone": "arrest", "hands up": "handsup", "shake hands": "handshake", "smoking": "smoking",
                            "phone": "cellphone", "cpr": "cpr", "sweep": "janitor", "dance": "dance", "give money": "givetake", "carry box": "box_carry"}.items():
            got = run("anim", "play", *words.split(), code=0)
            self.assertIn(part, f"{got['dict']} {got['clip']}".lower(), words)
        self.assertIn("next", run("anim", "play", "zzzqq", code=2))
        run("anim", "play", code=2)
        self.assertEqual(run("anim", "play", "sit", "--once", "--hold", code=2)["_exit"], 2)
        self.assertIn("hand", run("anim", "play", "sit", "--prop", "prop_cs_burger_01:foot", code=2)["error"])
        self.assertGreater(run("anim", "list", "gym", code=0)["total"], 3)
        run("anim", "list", "zzzqq", code=2)

    def test_options_change_the_flag(self):
        for args, flag in (([], 1), (["--walk"], 49), (["--once"], 0), (["--hold", "--walk"], 50)):
            self.assertEqual(run("anim", "play", "lean", "wall", *args, code=0)["flag"], flag)

    def test_entries_for_emote_menus(self):
        got = run("anim", "play", "coffee", "--as", "rpemotes", code=0)["entry"]
        self.assertIn("PropEmotes", got)
        self.assertIn("onFootFlag = 49", got)
        got = run("anim", "play", "handshake", "--as", "dpemotes", code=0)["entry"]
        self.assertIn("DP.Shared", got)
        self.assertIn("SyncOffsetFront", got)

    def test_the_action_table_is_true(self):
        """Every dictionary, clip, prop and scenario of the bundled table exists in the lists of the game."""
        try:
            table = data.table("anims")
        except ForgeError:
            table = None
        if not table:
            self.skipTest("fivemforge setup gamedata")
        game = {row[0]: set(row[1]) for row in table.rows}
        scenarios = {row[0] for row in data.table("scenarios").rows}
        for a in code.actions():
            for play in (a, a.get("partner", a)):
                self.assertIn(play["clip"], game.get(play["dict"], ()), play["dict"])
            self.assertIn(a.get("scenario", "WORLD_HUMAN_SMOKING"), scenarios)

    @needs("sim")
    def test_the_code_works(self):
        spec = """
            local RESOURCE = 'emo'
            describe('the emote', function()
                it('plays, ends and leaves nothing behind', function()
                    local sim = Sim.new()
                    local ann = sim:join('Ann')
                    local function props() return #sim:entities('object') end
                    ann:command('emote')
                    sim:advance(1500)
                    expect(ann:entity().anim.name):is('CLIP')
                    expect(props()):is(PROPS)
                    ann:command('emote')
                    sim:advance(500)
                    expect(ann:entity().anim):is(nil)
                    expect(props()):is(0)

                    ann:command('emote')
                    sim:advance(1500)
                    ann:entity().anim = nil -- something else took over
                    sim:advance(1000)
                    expect(props()):is(0)
                    ann:command('emote')
                    sim:advance(1500)
                    sim:stop(RESOURCE)
                    expect(props()):is(0)
                end)
            end)
        """
        for words in (["coffee"], ["lean", "wall"], ["hands", "up"], ["bow"]):
            got = run("anim", "play", *words, code=0)
            res = self.resource("emo", {"client.lua": got["code"], "tests/emo_spec.lua": spec.replace("CLIP", got["clip"]).replace("PROPS", "1" if "prop" in got else "0")})
            self.assertEqual(run("check", res)["findings"], [], words)
            self.assertEqual(run("test", res)["failed"], 0, words)


@needs("sim", "libs")
class Emotes(Temp):
    def test_every_choice_passes(self):
        for n, choice in enumerate((["format=own", "menu=nui"], ["format=own", "menu=ox"], ["format=rpemotes"])):
            run("new", "emotes", f"emotes_{n}", "--in", self.dir, *[x for c in choice for x in ("--set", c)], code=0)
            self.assertEqual(run("check", self.dir / f"emotes_{n}", "--edition", "both")["findings"], [], choice)
            result = run("test", self.dir / f"emotes_{n}")
            self.assertEqual(result["failed"], 0, (choice, result))

    @needs("browser")
    def test_the_menu_page(self):
        run("new", "emotes", "emotes", "--in", self.dir, code=0)
        result = run("ui", self.dir / "emotes")
        self.assertEqual((result["ok"], [f for f in result["findings"] if f["level"] != "info"]), (True, []))


if __name__ == "__main__":
    unittest.main()
