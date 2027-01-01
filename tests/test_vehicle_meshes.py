"""Meshes on their way to a vehicle: vertex colours, numbers on unnamed parts, a car of named boxes."""

import json
import struct
import unittest
from pathlib import Path

from support import Temp, needs, run
from test_vehicle_shape import FACES, obj


def glb(file: Path, boxes: list[tuple], materials: list[dict], colours: bool, images: dict | None = None, bone: bool = False) -> Path:
    """A binary glTF with one box per object: (low, high, material); with a vertex colour on every corner when asked."""
    blob, views, accessors, meshes, nodes = b"", [], [], [], []

    def add(raw: bytes, count: int, kind: str, component: int, **more) -> int:
        nonlocal blob
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(raw)})
        blob += raw + b"\0" * (-len(raw) % 4)
        accessors.append({"bufferView": len(views) - 1, "componentType": component, "count": count, "type": kind, **more})
        return len(accessors) - 1

    for i, (a, b, material) in enumerate(boxes):
        points = [(x, z, -y) for x in (a[0], b[0]) for y in (a[1], b[1]) for z in (a[2], b[2])]
        low, high = ([f(p[k] for p in points) for k in range(3)] for f in (min, max))
        attributes = {"POSITION": add(b"".join(struct.pack("<3f", *p) for p in points), 8, "VEC3", 5126, min=low, max=high)}
        if colours:
            attributes["COLOR_0"] = add(struct.pack("<4f", 1, 1, 1, 1) * 8, 8, "VEC4", 5126)
        corners = [f[k] for f in FACES for k in (0, 1, 2, 0, 2, 3)]
        meshes.append(
            {
                "primitives": [
                    {
                        "attributes": attributes,
                        "indices": add(struct.pack(f"<{len(corners)}H", *corners), len(corners), "SCALAR", 5123),
                        "material": material,
                    }
                ]
            }
        )
        nodes.append({"mesh": i, "name": f"Object_{i + 2}"})
    if bone:
        nodes[0]["skin"] = 0
        nodes.append({"name": "root"})
    shown = []
    for name, raw in (images or {}).items():
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(raw)})
        blob += raw + b"\0" * (-len(raw) % 4)
        shown.append({"name": name, "mimeType": "image/png", "bufferView": len(views) - 1})
    text = json.dumps(
        {
            "asset": {"version": "2.0"},
            "scene": 0,
            "scenes": [{"nodes": list(range(len(nodes)))}],
            "nodes": nodes,
            "meshes": meshes,
            "materials": materials,
            **({"images": shown, "textures": [{"source": i} for i in range(len(shown))]} if shown else {}),
            **({"skins": [{"joints": [len(nodes) - 1]}]} if bone else {}),
            "accessors": accessors,
            "bufferViews": views,
            "buffers": [{"byteLength": len(blob)}],
        }
    ).encode()
    text += b" " * (-len(text) % 4)
    file.write_bytes(
        struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(blob))
        + struct.pack("<II", len(text), 0x4E4F534A)
        + text
        + struct.pack("<II", len(blob), 0x004E4942)
        + blob
    )
    return file


@needs("blender", "rage")
class Meshes(Temp):
    def test_vertex_colours_hide_no_paint_and_no_glass(self):
        """The importer puts a mix between a colour and its socket as soon as the mesh has vertex colours; the car came out grey, without glass."""
        boxes = [
            ((-0.9, -2.2, 0.3), (0.9, 2.2, 0.9), 0),
            ((-0.7, -1, 1.35), (0.7, 0.6, 1.4), 0),
            ((-0.7, 0.6, 0.9), (0.7, 0.65, 1.35), 1),
            *(((x - 0.1, y - 0.33, 0), (x + 0.1, y + 0.33, 0.66), 2) for x in (-0.85, 0.85) for y in (-1.4, 1.4)),
        ]
        def plain(colour, **more):
            return {"pbrMetallicRoughness": {"baseColorFactor": colour}, **more}
        materials = [
            plain([0.7, 0.02, 0.02, 1], name="mat_0"),
            plain([0.1, 0.1, 0.1, 0.3], name="mat_1", alphaMode="BLEND"),
            plain([0.02, 0.02, 0.02, 1], name="mat_2"),
        ]
        seen, wheels = [], ",".join(f"Object_{i}=wheel" for i in (5, 6, 7, 8))
        for colours in (False, True):
            r = run("vehicle", "model", glb(self.dir / f"car{colours:d}.glb", boxes, materials, colours), "--parts", wheels, code=0)
            seen.append({k: r[k] for k in ("materials", "parts", "decided") if k in r})
            self.assertIn("mat_1", r["materials"].get("glass", ""), r["materials"])
            self.assertIn("mat_0", r["materials"].get("paint", ""), r["materials"])
        self.assertEqual(seen[0], seen[1])

    def test_numbered_picture(self):
        """Also of a model whose wheels nobody can find: the numbers are there to name them."""
        file = obj(
            self.dir / "car.obj",
            {f"Object_{i}": ((-0.9 + i, -2, 0.3), (-0.2 + i, 2, 1.2)) for i in range(2)}
            | {f"W{i}": ((x, y - 0.3, 0), (x + 0.2, y + 0.3, 0.6)) for i, (x, y) in enumerate(((-0.9, 1.3), (0.7, 1.3), (-0.9, -1.3), (0.7, -1.3)))},
        )
        r = run("vehicle", "model", file, "--picture", self.dir / "parts.png", code=0)
        self.assertEqual((self.dir / "parts.png").read_bytes()[1:4], b"PNG")
        self.assertEqual(r["pieces"]["total"], 6, r)
        self.assertIn('"#', r["next"][0])

    def test_a_mesh_of_plain_boxes(self):
        """Not a car, but every object is named: parts go where their names say."""
        names = {
            "Body": ((-1, -2.2, 0.3), (1, 2.2, 1.2)),
            "Door_FL": ((-1.02, 0, 0.4), (-1, 1, 1.1)),
            "Hood": ((-0.8, 1.2, 1.2), (0.8, 2.2, 1.25)),
            "siren1": ((-0.4, 0, 1.2), (-0.2, 0.1, 1.3)),
            "siren2": ((0.2, 0, 1.2), (0.4, 0.1, 1.3)),
            "extra_3": ((-0.5, -2.3, 0.5), (0.5, -2.2, 0.6)),
            **{
                f"Wheel_{n}": ((x - 0.1, y - 0.33, 0), (x + 0.1, y + 0.33, 0.66))
                for n, x, y in (("FL", -0.9, 1.4), ("FR", 0.9, 1.4), ("RL", -0.9, -1.4), ("RR", 0.9, -1.4))
            },
        }
        lines, count = [], 0
        for name, (a, b) in names.items():
            corners = [(x, z, -y) for x in (a[0], b[0]) for y in (a[1], b[1]) for z in (a[2], b[2])]  # obj has Y up
            lines += [f"o {name}", *(f"v {x} {y} {z}" for x, y, z in corners)]
            lines += [
                "f " + " ".join(str(count + i) for i in f)
                for f in ((1, 2, 4, 3), (5, 7, 8, 6), (1, 5, 6, 2), (3, 4, 8, 7), (1, 3, 7, 5), (2, 6, 8, 4))
            ]
            count += 8
        mesh = self.dir / "box.obj"
        mesh.write_text("\n".join(lines) + "\n", "utf-8")
        r = run("vehicle", "model", mesh, code=0)
        self.assertFalse(r["written"])
        for part in ("door_dside_f", "bonnet", "siren1", "siren2", "extra_3", "wheel_lf", "wheel_rr"):
            self.assertIn(part, r["parts"])
        run("vehicle", "new", "abc_box", mesh, code=2)
        run("vehicle", "new", "abc_box", mesh, "--like", "police3", "--out", self.dir / "resources", code=0)
        r = run("vehicle", "siren", self.dir / "resources/abc_box", "--pattern", "triple", "--colors", "red,blue", code=0)
        self.assertEqual({k: v.split()[1] for k, v in r["lamps"].items()}, {"siren1": "red", "siren2": "blue"})
        self.assertEqual(run("vehicle", "check", self.dir / "resources/abc_box", code=0)["errors"], 0)


if __name__ == "__main__":
    unittest.main()
