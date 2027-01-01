"""Packed characters, their variation files and the pictures drawn from the finished assets."""
import json
import struct
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

from support import Temp, needs, run
from test_weapons import glb

from fivemforge import pictures, rage, vanilla
from fivemforge.clothing import peds, rig, rsc, ymt
from fivemforge.util import joaat


def actor(path, *, split=False):
    # One textured GLB object in a T-pose. Y up, soles at 0. Each side has a distinct hand.
    pieces = {
        "torso": [((-0.17, 0.78, -0.10), (0.17, 1.50, 0.10)),
                  ((-0.11, 1.49, -0.09), (0.11, 1.81, 0.12)),
                  ((-0.04, 1.60, 0.11), (0.04, 1.67, 0.17))],
        "limbs": [((-0.15, 0.0, -0.08), (-0.03, 0.81, 0.12)), ((0.03, 0.0, -0.08), (0.15, 0.81, 0.12)),
                  ((0.16, 1.39, -0.09), (0.86, 1.52, 0.04)), ((-0.86, 1.39, -0.09), (-0.16, 1.52, 0.04))],
    }
    return glb(path, pieces if split else {"actor": sum(pieces.values(), [])})


class Input(Temp):
    def build(self, mesh, *args):
        return run("ped", "from", mesh, "--name", "demo_actor", "--gender", "male", "--out", self.dir / "actor", *args, code=2)

    def test_reports_unusable_assets_before_requiring_the_game(self):
        bad = self.build(self.write("broken.glb", "not a GLB"))
        self.assertIn("glb", bad["error"].lower())
        split = self.build(actor(self.dir / "split.glb", split=True))
        self.assertIn("2 mesh", split["error"])
        self.assertIn("join", split["fix"].lower())
        mesh = actor(self.dir / "large.glb")
        data = mesh.read_bytes()
        size = struct.unpack_from("<I", data, 12)[0]
        doc = json.loads(data[20:20 + size])
        doc["accessors"][doc["meshes"][0]["primitives"][0]["indices"]]["count"] = 30_000_000
        chunk = json.dumps(doc).encode()
        chunk += b" " * (-len(chunk) % 4)
        tail = data[20 + size:]
        mesh.write_bytes(struct.pack("<4sIII4s", b"glTF", 2, 20 + len(chunk) + len(tail), len(chunk), b"JSON") + chunk + tail)
        self.assertIn("triangles", self.build(mesh)["error"])
        self.assertFalse((self.dir / "actor").exists())

    def test_protects_user_files_and_rejects_invalid_transforms(self):
        mesh = actor(self.dir / "actor.glb")
        for key, value in [("--scale", "nan"), ("--scale", "0"), ("--move", "0,inf,0"), ("--turn", "north"), ("--size", "700")]:
            with self.subTest(key=key, value=value):
                self.assertIn(key, self.build(mesh, key, value)["error"])
        keep = self.write("actor/notes.txt", "mine")
        self.assertIn("--force", self.build(mesh)["fix"])
        self.assertEqual(keep.read_text(), "mine")

    def test_no_game_names_next_step(self):
        with patch.object(vanilla, "ready", return_value=False):
            self.assertEqual(self.build(actor(self.dir / "m.glb"))["next"], "fivemforge vanilla index")

    def test_payload_only_does_not_touch_the_game(self):
        source = self.write("look.json", '{"gender":"female","components":[{"slot":"tops","collection":"custom_f","localIndex":3}]}')
        out = self.dir / "payload"
        with patch.object(vanilla, "ready", side_effect=AssertionError("needs no game")):
            got = run("ped", "compose", source, "--out", out, "--payload-only", code=0)
        self.assertNotIn("preview", got)
        self.assertTrue((out / "apply.lua").is_file())
        data = json.loads((out / "appearance.json").read_text())
        self.assertEqual(next(c["localIndex"] for c in data["components"] if c["collection"] == "custom_f"), 3)
        self.assertIn("--bake", run("ped", "compose", source, "--out", out, "--payload-only", "--bake", "test_actor", code=2)["error"])

    def test_creation_actions_are_discoverable(self):
        docs = json.dumps([run("capabilities", "ped", *action, code=0) for action in ((), ("from",), ("head",), ("compose",))])
        for word in ("--weights-from", "--bake", "--payload-only", "ped from", "ped head", "ped compose"):
            self.assertIn(word, docs)


@needs("rage", "texconv", "blender")
@unittest.skipUnless(vanilla.ready(), "fivemforge vanilla index")
class Packed(Temp):
    def check_resource(self, out, name):
        self.assertFalse(any("^" in f.name for f in out.rglob("*")))
        self.assertEqual(run("ped", "check", out, code=0)["findings"]["total"], 0)
        ped = peds.find(list((out / "stream").iterdir()))[0]
        self.assertEqual(ped.name, name)
        self.assertFalse(ped.streamed)
        self.assertEqual(peds.variation(ped)[2], [])
        return ped

    def sheet(self, where):
        self.assertTrue(pictures.ours(where))
        w, h, _ = pictures.read_png(where.read_bytes())
        self.assertGreaterEqual(min(w, h), 900)

    def head(self, ped):
        """The skeleton of the .yft stands in the head as well, and nowhere else."""
        parts = {d.hash: d for d in rsc.drawables(ped.files[".ydd"])}
        self.assertEqual([h for h, d in parts.items() if d.skeleton], [joaat("head_000_r")])
        xml = self.dir / "read" / "a.ydd.xml"
        rage.to_xml(ped.files[".ydd"], xml)
        inside = next(s for s in ET.parse(xml).getroot().iterfind("Item/Skeleton"))
        self.assertEqual("".join(ET.tostring(inside, encoding="unicode").split()), "".join(rig.of(ped.files[".yft"]).split()))
        return parts

    def test_t_pose_pack_round_trips(self):
        out = self.dir / "actor"
        got = run("ped", "from", actor(self.dir / "actor.glb"), "--name", "demo_actor", "--gender", "male",
                  "--format", "bc3", "--out", out, code=0)
        self.assertEqual(Path(got["resource"]), out)
        self.assertEqual(got["pose"], "t")
        self.assertGreaterEqual(got["bones"], 6)
        self.assertEqual(got["kind"], "packed")
        self.sheet(Path(got["preview"]))
        ped = self.check_resource(out, "demo_actor")
        rows = ymt.read_variation(ped.files[".ymt"]).components
        self.assertEqual(set(rows), {0, 3})
        self.assertEqual((rows[0][0].textures[0][0], rows[0][0].mask & 16), (1, 16))
        self.assertEqual({t.name for t in rsc.textures(ped.files[".ytd"])}, {"uppr_diff_000_a_uni", "head_diff_000_a_whi"})
        self.assertIn(rsc.textures(ped.files[".ytd"])[0].format, ("DXT5", "BC3"))
        parts = self.head(ped)
        self.assertEqual(set(parts), {joaat("uppr_000_u"), joaat("head_000_r")})
        d = parts[joaat("uppr_000_u")]
        self.assertEqual({t.name for t in d.textures}, {"uppr_normal_000", "uppr_spec_000"})
        self.assertGreater(min(t.width for t in d.textures), 0)
        self.assertEqual(set(d.lods), {"high", "medium", "low"})
        for meshes in d.lods.values():
            for g in meshes:
                self.assertTrue(all(sum(row) == 255 for row in g.vertices().columns["BlendWeights"]))

    def test_compose_bakes_only_the_selected_parts_and_props(self):
        source = self.write("look.json", json.dumps({
            "gender": "female", "components": [{"slot": "tops", "collection": "female_heist", "localIndex": 2}],
            "props": [{"slot": "hat", "collection": "", "localIndex": 0}],
            "hair": {"localIndex": 2, "color": 4}, "skin": 3,
        }))
        out = self.dir / "my look"
        got = run("ped", "compose", source, "--out", out, "--bake", "demo_look", code=0)
        self.sheet(Path(got["preview"]))
        self.assertTrue((out / "appearance.json").is_file())
        ped = self.check_resource(out / "demo_look", "demo_look")
        self.assertTrue(ped.props)
        self.head(ped)
        slots, props, _ = peds.variation(ped)
        self.assertEqual(props, {"p_head": 1})
        self.assertTrue(all(slots[s] == 1 for s in ("head", "uppr", "feet", "lowr", "hair", "jbib")))
