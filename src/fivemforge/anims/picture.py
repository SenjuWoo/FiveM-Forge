"""A strip of moments of a clip: a jointed figure with the ped's proportions, from the front and from its right side.

The left arm and leg are blue, the right ones orange, so that a mirrored or twisted conversion shows.
"""
from __future__ import annotations

import math
from pathlib import Path

from ..clothing.images import Image
from ..clothing.skeleton import chain, index, inverse, rotate, turn
from .pose import BIND, GROUND, UP, world
from .ycd import Clip

BODY, LEFT, RIGHT, GREY = (214, 208, 196), (92, 158, 232), (236, 146, 74), (54, 59, 67)
CELL = (150, 230)
FLOOR = 14  # pixels below the ground line
VIEWS = (28, 90)  # degrees the figure is turned to its left
LIMBS = [("SKEL_Pelvis", "SKEL_Spine2", 0.125, BODY), ("SKEL_Spine2", "SKEL_Neck_1", 0.12, BODY), ("SKEL_Neck_1", "SKEL_Head", 0.055, BODY)]
for _s, _c in (("L", LEFT), ("R", RIGHT)):
    LIMBS += [(f"SKEL_{_s}_{a}", f"SKEL_{_s}_{b}", r, _c) for a, b, r in (
        ("UpperArm", "Forearm", 0.052), ("Forearm", "Hand", 0.04), ("Hand", "Finger20", 0.038), ("Finger20", "Finger22", 0.02), ("Finger10", "Finger12", 0.016),
        ("Finger00", "Finger02", 0.016), ("Thigh", "Calf", 0.078), ("Calf", "Foot", 0.055), ("Foot", "Toe0", 0.045))]


def _capsule(img: Image, depth: list, a: tuple, b: tuple, radius: float, colour: tuple, scale: float) -> None:
    """Points are (right, up, towards the viewer) in metres; shaded as if lit from above the viewer's left shoulder."""
    w, h = img.width, img.height
    ax, ay, bx, by = w / 2 + a[0] * scale, h - FLOOR - (a[1] - GROUND) * scale, w / 2 + b[0] * scale, h - FLOOR - (b[1] - GROUND) * scale
    r = radius * scale
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy or 1e-9
    for y in range(max(0, int(min(ay, by) - r)), min(h, int(max(ay, by) + r) + 2)):
        for x in range(max(0, int(min(ax, bx) - r)), min(w, int(max(ax, bx) + r) + 2)):
            t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / length))
            ox, oy = x - ax - dx * t, y - ay - dy * t
            left = r * r - ox * ox - oy * oy
            if left <= 0:
                continue
            out = math.sqrt(left)
            z = (a[2] + (b[2] - a[2]) * t) * scale + out
            at = y * w + x
            if z <= depth[at]:
                continue
            depth[at] = z
            light = 0.42 + 0.58 * max(0.0, (-0.45 * ox - 0.55 * oy + 0.7 * out) / r)
            img.data[at * 4:at * 4 + 3] = bytes(min(255, int(c * light)) for c in colour)


def _seen(pose: dict, view: float) -> list[tuple]:
    """The parts of the figure as the viewer sees them: two ends (right, up, towards the viewer), radius, colour."""
    name, bones, spin = index(), world(pose), turn(UP, view)

    def eye(p: tuple) -> tuple:
        x, y, z = rotate(spin, p)
        return -x, z, y  # the viewer stands in front of the ped, so its left hand is on the right
    parts = [(eye(bones[name[a]][0]), eye(bones[name[b]][0]), radius, colour) for a, b, radius, colour in LIMBS]
    head, tilt = bones[name["SKEL_Head"]]
    skull = rotate(chain(tilt, inverse(BIND[name["SKEL_Head"]][1])), (0.0, 0.03, 0.1))  # ten centimetres above the neck joint
    middle = eye(tuple(a + b for a, b in zip(head, skull)))
    return parts + [(middle, middle, 0.115, BODY)]


def _moment(parts: list, middle: float, scale: float) -> Image:
    w, h = CELL
    img = Image(w, h, bytearray(b"\x20\x23\x29\xff" * (w * h)))
    line = h - FLOOR
    img.data[line * w * 4:(line + 1) * w * 4] = bytes((*GREY, 255)) * w
    depth = [-1e9] * (w * h)
    for a, b, radius, colour in parts:
        _capsule(img, depth, (a[0] - middle, *a[1:]), (b[0] - middle, *b[1:]), radius, colour, scale)
    return img


def _placed(parts: list, place: tuple, heading: float, view: float) -> list:
    """The parts of a second figure, seen as `_seen` sees them, where it stands beside the first one."""
    spin, own = turn(UP, view), turn(UP, heading)
    out = []
    for *ends, radius, colour in parts:
        moved = []
        for x, up, near in ends:  # back out of the eye (made with view 0), then turned, moved and seen
            p = rotate(own, (-x, near, up))
            p = rotate(spin, tuple(a + b for a, b in zip(p, place)))
            moved.append((-p[0], p[2], p[1]))
        out.append((*moved, radius, tuple(int(c * 0.72) for c in colour)))
    return out


def strip(clip: Clip, path: Path, moments: int = 8, partner: tuple | None = None, times: list[float] | None = None) -> dict:
    """Writes the picture; returns the seconds shown from left to right. A partner is (clip, metres to the right, metres in front, heading)."""
    times = times or [clip.seconds * i / (moments - 1) for i in range(moments)]
    moments = len(times)
    drawn = _drawn(clip, times, partner)
    w, h = CELL
    sheet = Image(w * moments, h * len(drawn), bytearray(w * moments * h * len(drawn) * 4))
    for row, images in enumerate(drawn):
        for i, img in enumerate(images):
            sheet.paste(img, i * w, row * h)
    sheet.save(path)
    return {"picture": str(path), "seconds": [round(t, 2) for t in times], "rows": ["from the front", "its right side"], **({"darker": "the partner"} if partner else {})}


def frames(clip: Clip, times: list[float], partner: tuple | None = None) -> list[Image]:
    """Front and side next to each other, one picture for each time."""
    w, h = CELL
    out = []
    for pair in zip(*_drawn(clip, times, partner)):
        img = Image(w * len(pair), h, bytearray(w * len(pair) * h * 4))
        for i, part in enumerate(pair):
            img.paste(part, i * w, 0)
        out.append(img)
    return out


def _drawn(clip: Clip, times: list[float], partner: tuple | None) -> list[list[Image]]:
    """For each view the figure at each time, all in one scale."""
    w, h = CELL
    views = [[_seen(clip.pose(t), view) for t in times] for view in VIEWS]
    if partner:
        other, right, front, heading = partner
        for row, view in zip(views, VIEWS):
            for i, t in enumerate(times):
                row[i] = row[i] + _placed(_seen(other.pose(t), 0), (right, front, 0.0), heading, view)
    sides = [[p[0] + sign * r for parts in view for *ends, r, _ in parts for p in ends for sign in (-1, 1)] for view in views]
    top = max(p[1] + r for view in views for parts in view for *ends, r, _ in parts for p in ends) - GROUND
    scale = min((h - FLOOR - 8) / max(top, 1.6), *((w - 8) / (max(x) - min(x)) for x in sides))
    return [[_moment(parts, (max(x) + min(x)) / 2, scale) for parts in view] for view, x in zip(views, sides)]
