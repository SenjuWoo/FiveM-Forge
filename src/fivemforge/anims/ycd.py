"""Clip dictionaries (.ycd): what is in one, and writing one.

A dictionary holds clips; a clip plays a stretch of one animation, or of several at once (body, fingers, face). An animation
is a table: one track per bone and kind, one value per frame. Measured on Rockstar's files:

- the duration is (frames - 1) / rate, with 30 frames a second for bodies;
- a rotation replaces the bone's own rotation relative to its parent, it is not added to it;
- `Unk0` is the kind of value: 0 position, 1 rotation, 2 one number;
- long animations are cut into blocks of `SequenceFrameLimit` frames, and each block repeats the first frame of the next;
- flag 16 (`Unknown10`) stands for a mover: tracks 5 and 6 carry the whole ped through the world.
"""
from __future__ import annotations

import math
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from .. import rage
from ..clothing import skeleton
from ..util import ForgeError, joaat, write_text

FPS = 30
BLOCK = 255
POSITION, ROTATION, SCALE, MOVER, MOVER_ROTATION = 0, 1, 2, 5, 6
U_ROW, V_ROW = 17, 18  # the two rows that move a texture over a model
KIND = {POSITION: 0, ROTATION: 1, SCALE: 0, MOVER: 0, MOVER_ROTATION: 1, U_ROW: 0, V_ROW: 0}
STEP = {0: 1 / 4096, 1: 1 / 8192}  # the finest difference a value keeps: a quarter of a millimetre, a hundredth of a degree
FINE = 1 / 131072  # for textures: a hundredth of a pixel


@dataclass
class Motion:
    """One animation. tracks: (bone tag, track) -> one value per frame, or a list with a single value that never changes."""
    frames: int
    seconds: float
    tracks: dict = field(default_factory=dict)

    def at(self, key: tuple, frame: int):
        values = self.tracks[key]
        return values[min(frame, len(values) - 1)]


@dataclass
class Clip:
    name: str
    parts: list  # (Motion, start, end, rate)

    @property
    def seconds(self) -> float:
        return max((end - start) / (rate or 1) for _, start, end, rate in self.parts)

    def tracks(self, track: int) -> set:
        return {bone for motion, *_ in self.parts for bone, t in motion.tracks if t == track}

    def pose(self, second: float) -> dict:
        """(bone tag, track) -> value at a time of the clip."""
        out = {}
        for motion, start, end, rate in self.parts:
            t = min(start + second * (rate or 1), end)
            frame = round(t / motion.seconds * (motion.frames - 1)) if motion.seconds else 0
            out.update({key: motion.at(key, frame) for key in motion.tracks if key[1] in KIND})
        return out


# ---- reading ---------------------------------------------------------------------------------------------------------------

def _get(node, tag: str, default: float = 0.0) -> float:
    e = node.find(tag)
    return float(e.get("value")) if e is not None and e.get("value") else default


def _text(node, tag: str) -> str:
    return (node.findtext(tag) or "").strip()


def _numbers(node, tag: str) -> list[float]:
    return [float(x) for x in _text(node, tag).split()]


def _values(channels, frames: int) -> list[tuple]:
    """One tuple per frame out of the channels of a track. CachedQuaternion1 stands for the part of a rotation that is left
    out because it follows from the others; next to CachedQuaternion2 all four are there."""
    columns, missing = [], None
    for c in channels:
        kind = c.find("Type").get("value")
        if kind in ("StaticVector3", "StaticQuaternion"):
            e = c.find("Value")
            columns += [[float(e.get(k))] for k in "xyzw" if e.get(k) is not None]
        elif kind == "CachedQuaternion1":
            missing = int(_get(c, "QuatIndex"))
        elif kind == "CachedQuaternion2":
            continue
        elif kind == "StaticFloat":
            columns.append([_get(c, "Value")])
        elif kind == "IndirectQuantizeFloat":
            table = _numbers(c, "Values")
            columns.append([table[int(i)] for i in _numbers(c, "Frames")])
        else:
            columns.append(_numbers(c, "Values"))
    if missing is None and all(len(c) == 1 for c in columns):
        return [tuple(c[0] for c in columns)]
    rows = []
    for f in range(frames):
        row = [c[min(f, len(c) - 1)] for c in columns]
        if missing is not None:
            row.insert(missing, math.sqrt(max(0.0, 1 - sum(v * v for v in row))))
        rows.append(tuple(row))
    return rows


def _motion(node) -> Motion:
    ids = [(int(_get(b, "BoneId")), int(_get(b, "Track"))) for b in node.find("BoneIds")]
    limit = int(_get(node, "SequenceFrameLimit")) or BLOCK
    out = Motion(int(_get(node, "FrameCount")), _get(node, "Duration"))
    blocks = list(node.find("Sequences"))
    for n, key in enumerate(ids):
        values: list = []
        for block in blocks:
            tracks = block.find("SequenceData")
            if n < len(tracks):
                frames = int(_get(block, "FrameCount"))
                part = _values(tracks[n].find("Channels"), frames)
                values += part if len(blocks) == 1 else (part * frames if len(part) == 1 else part)[:None if block is blocks[-1] else limit]
        out.tracks[key] = values
    return out


def from_xml(path) -> list[Clip]:
    root = ET.parse(path).getroot()
    motions = {_text(a, "Hash"): _motion(a) for a in root.find("Animations") if a.find("BoneIds") is not None}
    clips = []
    for c in root.find("Clips"):
        parts = [c] if c.find("AnimationHash") is not None else list(c.find("Animations") if c.find("Animations") is not None else [])
        found = [(motions[_text(p, "AnimationHash")], _get(p, "StartTime"), _get(p, "EndTime"), _get(p, "Rate", 1.0)) for p in parts if _text(p, "AnimationHash") in motions]
        if found:
            clips.append(Clip(_text(c, "Hash"), found))
    return clips


def read(path) -> list[Clip]:
    path = Path(path)
    if path.name.lower().endswith(".xml"):
        return from_xml(path)
    if path.suffix.lower() != ".ycd":
        raise ForgeError(f"{path.name} is not a clip dictionary", "give a .ycd file")
    with tempfile.TemporaryDirectory(prefix="forge-") as tmp:
        out = Path(tmp) / (path.name + ".xml")
        rage.to_xml(path, out)
        return from_xml(out)


# ---- writing ---------------------------------------------------------------------------------------------------------------

def _steady(values: list[tuple]) -> list[tuple]:
    """q and -q are the same rotation; neighbours need the same sign, or the frames between them spin through the world."""
    out = [values[0]]
    for q in values[1:]:
        out.append(q if sum(a * b for a, b in zip(q, out[-1])) >= 0 else tuple(-v for v in q))
    return out


def _channel(values: list[float], step: float) -> str:
    low, high = min(values), max(values)
    if high - low < step / 2:
        return f'<Item><Type value="StaticFloat" /><Value value="{(low + high) / 2:.7g}" /></Item>'
    return f'<Item><Type value="QuantizeFloat" /><Quantum value="{step:.9g}" /><Offset value="{low:.7g}" /><Values>{" ".join(f"{v:.7g}" for v in values)}</Values></Item>'


def _track(values: list[tuple], kind: int, step: float) -> str:
    if len(values) == 1:
        at = " ".join(f'{axis}="{v:.7g}"' for axis, v in zip("xyzw", values[0]))
        body = f'<Item><Type value="{("StaticVector3", "StaticQuaternion")[kind]}" /><Value {at} /></Item>'
    else:
        body = "".join(_channel(list(column), step) for column in zip(*values))
    return f"<Item><Channels>{body}</Channels></Item>"


def _animation(name: str, motion: Motion, signature: int, thing: bool = False) -> str:
    keys = sorted(motion.tracks, key=lambda k: (k[1], k[0]))
    ids = "".join(f'<Item><BoneId value="{bone}" /><Track value="{t}" /><Unk0 value="{KIND[t]}" /></Item>' for bone, t in keys)
    tracks = {k: _steady(v) if KIND[k[1]] == 1 else v for k, v in motion.tracks.items()}
    blocks = []
    for start in range(0, max(motion.frames - 1, 1), BLOCK):
        count = min(BLOCK + 1, motion.frames - start)
        rows = "".join(_track(tracks[k] if len(tracks[k]) == 1 else tracks[k][start:start + count], KIND[k[1]],
                              FINE if k[1] in (U_ROW, V_ROW) else STEP[KIND[k[1]]]) for k in keys)
        blocks.append(f'<Item><Hash>hash_00000000</Hash><FrameCount value="{count}" /><SequenceData>{rows}</SequenceData></Item>')
    mover = any(t in (MOVER, MOVER_ROTATION) for _, t in keys)
    return (f'<Item><Hash>{name}</Hash><Unknown10 value="{1 if thing else 16 if mover else 0}" /><FrameCount value="{motion.frames}" /><SequenceFrameLimit value="{BLOCK}" />'
            f'<Duration value="{motion.seconds:.7g}" /><Unknown1C>hash_{signature:08X}</Unknown1C><BoneIds>{ids}</BoneIds><Sequences>{"".join(blocks)}</Sequences></Item>')


# a property every clip of a prop in the game has
_THING = ("<Properties><Item><NameHash>hash_BF6A5D60</NameHash><UnkHash>hash_996C3B27</UnkHash><Attributes><Item><NameHash>hash_BF6A5D60</NameHash>"
          '<Type value="Int" /><Value value="32" /></Item></Attributes></Item></Properties>')


def to_xml(dictionary: str, motions: dict[str, Motion], things: dict[str, str] | None = None) -> str:
    """`things`: for props, {motion: the hash the game looks for}; such clips are written the way the game's own props have them."""
    if things:
        clips = [(joaat(h) if not h.startswith("hash_") else int(h[5:], 16),
                  f'<Item><Hash>{h}</Hash><Name>pack:/{n}.clip</Name><Type value="Animation" /><Unknown30 value="1" /><Tags />{_THING}'
                  f'<AnimationHash>{n}</AnimationHash><StartTime value="0" /><EndTime value="{motions[n].seconds:.7g}" /><Rate value="1" /></Item>')
                 for n, h in things.items()]
        moves = sorted((joaat(n), _animation(n, m, joaat(f"{dictionary}/{n}"), True)) for n, m in motions.items())
        return _dictionary([c for _, c in sorted(clips)], [a for _, a in moves])
    clips, animations = [], []
    for name, motion in sorted(motions.items(), key=lambda x: joaat(x[0])):
        # The game keeps poses in a cache under the signature, so it must not be the same as that of any other animation.
        animations.append((joaat(f"{name}_anim"), _animation(f"{name}_anim", motion, joaat(f"{dictionary}/{name}"))))
        clips.append(f'<Item><Hash>{name}</Hash><Name>pack:/{name}.clip</Name><Type value="Animation" /><Unknown30 value="0" /><Tags /><Properties />'
                     f'<AnimationHash>{name}_anim</AnimationHash><StartTime value="0" /><EndTime value="{motion.seconds:.7g}" /><Rate value="1" /></Item>')
    return _dictionary(clips, [a for _, a in sorted(animations)])


def _dictionary(clips: list[str], animations: list[str]) -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<ClipDictionary><Clips>' + "".join(clips) + "</Clips><Animations>" + "".join(animations)
            + "</Animations></ClipDictionary>\n")


def error(a, b) -> float:
    """The angle between two rotations in degrees."""
    x, y, z, w = skeleton.chain(skeleton.inverse(a), b)
    return math.degrees(2 * math.atan2(math.hypot(x, y, z), abs(w)))


def write(dictionary: str, motions: dict[str, Motion], out: Path) -> dict:
    """Writes the .ycd, reads it back, and returns the largest differences found: degrees and millimetres."""
    with tempfile.TemporaryDirectory(prefix="forge-") as tmp:
        source = Path(tmp) / f"{dictionary}.ycd.xml"
        write_text(source, to_xml(dictionary, motions))
        out.parent.mkdir(parents=True, exist_ok=True)
        rage.to_bin(source, out)
    return compare(motions, read(out), out.name)


def compare(motions: dict[str, Motion], clips: list[Clip], file: str) -> dict:
    """What was read back against what was meant."""
    back = {c.name: c.parts[0][0] for c in clips}
    turned = moved = 0.0
    for name, motion in motions.items():
        got = back.get(name)
        if not got or got.frames != motion.frames or set(got.tracks) != set(motion.tracks):
            raise ForgeError(f"{file}: the clip {name} did not survive the conversion",
                             "did a second run write into the same folder? Then run it again; else report it: a forge bug", code=3)
        for key in motion.tracks:
            for frame in range(motion.frames):
                a, b = motion.at(key, frame), got.at(key, frame)
                if KIND[key[1]] == 1:
                    turned = max(turned, error(a, b))
                else:
                    moved = max(moved, math.dist(a, b) * 1000)
    if turned > 0.5 or moved > 2:
        raise ForgeError(f"{file}: what was written differs by {turned:.2f} degrees and {moved:.1f} mm", "report it: a forge bug", code=3)
    return {"degrees": round(turned, 3), "mm": round(moved, 2)}
