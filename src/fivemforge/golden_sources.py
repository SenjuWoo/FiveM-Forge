"""What the golden samples are made from, drawn in code: a crate, a vest, a pistol, a picture, a bell, somebody who waves.

No game file and no file of somebody else is in it.
"""
from __future__ import annotations

import math
import wave
from pathlib import Path

from .util import write_text

def obj(path: Path, parts: dict[str, tuple[list, list, list]], texture: Path) -> Path:
    """A Wavefront file of {name: (points, uvs, faces)}, with y upwards; faces count from 0 and turn counter-clockwise."""
    rows, base = [f"mtllib {path.stem}.mtl"], 1
    for name, (points, uvs, faces) in parts.items():
        rows += [f"o {name}", "usemtl paint"]
        rows += [f"v {x:.5f} {y:.5f} {z:.5f}" for x, y, z in points] + [f"vt {u:.5f} {v:.5f}" for u, v in uvs]
        rows += ["f " + " ".join(f"{i + base}/{i + base}" for i in f) for f in faces]
        base += len(points)
    write_text(path, "\n".join(rows) + "\n")
    write_text(path.with_suffix(".mtl"), f"newmtl paint\nKd 1 1 1\nmap_Kd {texture.name}\n")
    return path


def boxes(*boxes) -> tuple[list, list, list]:
    points, uvs, faces = [], [], []
    for lo, hi in boxes:
        c = [[(lo, hi)[i >> a & 1][a] for a in range(3)] for i in range(8)]
        for f in ((4, 5, 7, 6), (1, 0, 2, 3), (5, 1, 3, 7), (0, 4, 6, 2), (6, 7, 3, 2), (0, 1, 5, 4)):  # every side with the whole picture, upright
            faces.append([len(points) + i for i in range(4)])
            points += [c[i] for i in f]
            uvs += [(0, 0), (1, 0), (1, 1), (0, 1)]
    return points, uvs, faces


def girdle(rings: list[tuple], sides: int = 12) -> tuple[list, list, list]:
    """An open tube of rings (height, radius to the side, radius to the front); the picture is on the front and again on the back."""
    points, uvs, faces = [], [], []
    for back in (0, 1):
        for height, side, front in rings:
            for s in range(sides + 1):
                a = math.pi * (s / sides - 0.5 + back)
                points.append((side * math.sin(a), height, front * math.cos(a)))
                uvs.append(((1 + math.sin(a) * (1 - 2 * back)) / 2, (height - rings[0][0]) / (rings[-1][0] - rings[0][0])))
        for r in range(len(rings) - 1):
            for s in range(sides):
                a = (back * len(rings) + r) * (sides + 1) + s
                faces.append([a, a + 1, a + sides + 2, a + sides + 1])
    return points, uvs, faces


def picture(path: Path, colour: tuple, clear: bool = False) -> Path:
    """An arrow that points up on a frame: a turned or mirrored picture is seen at once. It leans to the right for that."""
    from .clothing import images

    size = 256
    img = images.blank(size, size, (*colour, 0 if clear else 255))
    ink = (20, 20, 20) if clear else (245, 245, 235)
    for y in range(size):
        for x in range(size):
            head = 40 <= y < 128 and abs(x - 128) <= (y - 40) * 0.8
            foot = 128 <= y < 216 and (108 <= x < 148 or y >= 186 and 148 <= x < 190)
            if head or foot or not clear and min(x, y, size - 1 - x, size - 1 - y) < 10:
                img.blend(x, y, ink, 1.0)
                if clear:
                    img.data[(y * size + x) * 4 + 3] = 255
    path.parent.mkdir(parents=True, exist_ok=True)
    return img.save(path)


def _sound(path: Path, seconds: float, wave_at) -> Path:
    """A mono file; `wave_at` gives the value from -1 to 1 at a moment."""
    rate = 32000
    frames = b"".join(int(max(-1.0, min(1.0, wave_at(i / rate))) * 20000).to_bytes(2, "little", signed=True) for i in range(int(rate * seconds)))
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames)
    return path


def tone(path: Path, period: float) -> Path:
    """A siren that rises and falls once in `period` seconds, four times."""
    def at(t: float) -> float:
        return 0.8 * math.sin(2 * math.pi * 900 * t - 300 * period * math.cos(2 * math.pi * t / period))
    return _sound(path, period * 4, at)


def tune(path: Path) -> Path:
    """Eight seconds of a small melody."""
    notes = (262, 330, 392, 523, 392, 330, 294, 392, 494, 587, 494, 392, 330, 392, 523, 523)

    def at(t: float) -> float:
        n = min(int(t * 2), len(notes) - 1)
        since = t - n / 2
        return 0.6 * math.exp(-3 * since) * min(1.0, since * 100) * (math.sin(2 * math.pi * notes[n] * t) + 0.3 * math.sin(4 * math.pi * notes[n] * t))
    return _sound(path, 8.0, at)


def bell(path: Path) -> Path:
    """Two notes of 0.4 seconds, the second one higher."""
    def at(t: float) -> float:
        tone_, since = (880.0, t) if t < 0.4 else (1318.5, t - 0.4)
        return math.sin(2 * math.pi * tone_ * t) * math.exp(-6 * since) * min(1.0, since * 200)
    return _sound(path, 0.8, at)


BONES = [  # name, parent, offset in centimetres, as motion capture files have it; arms stand out sideways
    ("Hips", None, (0, 100, 0)),
    ("LowerBack", "Hips", (0, 10, 0)),
    ("Spine", "LowerBack", (0, 12, 0)),
    ("Spine1", "Spine", (0, 12, 0)),
    ("Neck", "Spine1", (0, 16, 0)),
    ("Head", "Neck", (0, 10, 2)),
    *[
        b
        for side, x in (("Left", 1), ("Right", -1))
        for b in (
            (f"{side}Shoulder", "Spine1", (5 * x, 11, 0)),
            (f"{side}Arm", f"{side}Shoulder", (15 * x, 0, 0)),
            (f"{side}ForeArm", f"{side}Arm", (28 * x, 0, 0)),
            (f"{side}Hand", f"{side}ForeArm", (26 * x, 0, 0)),
            (f"{side}UpLeg", "Hips", (10 * x, -5, 0)),
            (f"{side}Leg", f"{side}UpLeg", (0, -43, 1)),
            (f"{side}Foot", f"{side}Leg", (0, -43, -1)),
            (f"{side}ToeBase", f"{side}Foot", (0, -7, 14)),
        )
    ],
]


def wave_bvh(path: Path) -> Path:
    """Somebody who raises the right hand and waves twice, in two seconds."""
    def block(name: str, depth: int) -> list[str]:
        pad = "\t" * depth
        offset = " ".join(map(str, next(b[2] for b in BONES if b[0] == name)))
        channels = "6 Xposition Yposition Zposition Zrotation Xrotation Yrotation" if depth == 0 else "3 Zrotation Xrotation Yrotation"
        inner = [row for b in BONES if b[1] == name for row in block(b[0], depth + 1)]
        order.append(name)
        return [f"{pad}{'JOINT' if depth else 'ROOT'} {name}", pad + "{", f"{pad}\tOFFSET {offset}", f"{pad}\tCHANNELS {channels}",
                *(inner or [f"{pad}\tEnd Site", pad + "\t{", f"{pad}\t\tOFFSET 0 5 5", pad + "\t}"]), pad + "}"]

    def names(name: str) -> list[str]:
        return [name] + [n for b in BONES if b[1] == name for n in names(b[0])]

    order: list[str] = []
    tree, frames = block("Hips", 0), []
    for i in range(61):
        t = i / 60
        up = min(1.0, t / 0.2, (1 - t) / 0.2)
        turn = {"LeftArm": -78.0, "RightArm": 78.0 - 100.0 * up, "RightForeArm": up * (-70.0 + 25.0 * math.sin(2 * math.pi * 2 * t))}
        frames.append(" ".join(["0 100 0"] + [f"{turn.get(n, 0.0):.3f} 0 0" for n in names("Hips")]))
    write_text(path, "\n".join(["HIERARCHY", *tree, "MOTION", f"Frames: {len(frames)}", "Frame Time: 0.0333333", *frames]) + "\n")
    return path
