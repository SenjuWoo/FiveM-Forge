"""Clips opened as frames, changed, joined and mirrored. Works on own .ycd files and on clips of the game."""
from __future__ import annotations

import math
from pathlib import Path

from ..clothing.skeleton import bones, chain, index, inverse, rotate
from ..util import ForgeError
from . import pose, ycd
from .ycd import FPS, KIND, MOVER, MOVER_ROTATION, POSITION, ROTATION

STEPS = {
    "cut": ("only the part from one second to another", 2, 2, "cut 0.4 2.1"),
    "speed": ("faster above 1, slower below", 1, 1, "speed 1.3"),
    "length": ("as many seconds as this, by its speed", 1, 1, "length 2"),
    "reverse": ("backwards", 0, 0, "reverse"),
    "mirror": ("left and right change places", 0, 0, "mirror"),
    "hold": ("stays in the last pose for so many seconds more", 1, 1, "hold 1.5"),
    "repeat": ("so many times one after the other", 1, 1, "repeat 3"),
    "loop": ("the end runs into the beginning", 0, 0, "loop"),
}
LOWER = ("Pelvis", "Thigh", "Calf", "Foot", "Toe", "ROOT", "Spine_Root")
LONGEST = 120.0


def parse(text: str | None) -> list[tuple[str, list[float]]]:
    out = []
    for part in (text or "").replace(",", ";").split(";"):
        words = part.split()
        if not words:
            continue
        name = words[0].lower()
        if name not in STEPS:
            raise ForgeError(f"no step {name!r} for an animation", f"steps: {', '.join(STEPS)}; separate them with ;", next="fivemforge anim --help")
        about, least, most, example = STEPS[name]
        try:
            values = [float(w) for w in words[1:]]
        except ValueError:
            values = None
        if values is None or not least <= len(values) <= most or any(not math.isfinite(v) or v < 0 for v in values):
            raise ForgeError(f"{part.strip()!r} is not complete", f"{name}: {about}, for example: {example}")
        out.append((name, values))
    return out


# ---- opening ----------------------------------------------------------------------------------------------------------------

def _file(where: str) -> tuple[str, list[ycd.Clip]]:
    if where.lower().endswith(".ycd"):
        path = Path(where)
        if not path.is_file():
            raise ForgeError(f"no such file: {path}", "a .ycd, or dictionary:clip of the game", next="fivemforge anim list")
        return path.name[:-4], ycd.read(path)
    from .. import place
    path = place.extract("ycd", [where]).get(where)
    if not path:
        raise ForgeError(f"the game has no dictionary {where}", "find one by words", next=f"fivemforge data anims {where.split('@')[0]}")
    return where, ycd.read(path)


def opened(what: str) -> tuple[str, ycd.Clip]:
    """(dictionary, clip) for file.ycd, file.ycd:clip, dictionary:clip."""
    head, colon, clip = what.rpartition(":")
    if not colon or len(head) == 1:  # C:\folder\file.ycd
        head, clip = what, ""
    name, clips = _file(head)
    named = {c.name.lower(): c for c in clips}
    if clip:
        if clip.lower() not in named:
            raise ForgeError(f"{name} has no clip {clip}", f"clips: {', '.join(c.name for c in clips[:20])}")
        return name, named[clip.lower()]
    if len(clips) != 1:
        raise ForgeError(f"{name} has {len(clips)} clips", f"say which: {what}:{clips[0].name if clips else 'name'}; there are {', '.join(c.name for c in clips[:20])}")
    return name, clips[0]


def frames(clip: ycd.Clip) -> dict:
    """The tracks of a clip, thirty values a second; the parts of the game's clips that are no body (faces, unknown tracks) stay behind."""
    if not clip.tracks(ROTATION):
        raise ForgeError(f"{clip.name} moves no body", "take a clip of the body, not of the face or a camera")
    if clip.seconds > LONGEST:
        raise ForgeError(f"{clip.name} lasts {clip.seconds:.0f} seconds", f"at most {LONGEST:.0f}")
    n = max(2, round(clip.seconds * FPS) + 1)
    known = {tag for _, tag, *_ in bones()}
    out: dict = {}
    for i in range(n):
        for key, v in clip.pose(clip.seconds * i / (n - 1)).items():
            if key[0] in known and key[1] in (POSITION, ROTATION, MOVER, MOVER_ROTATION):
                out.setdefault(key, []).append(v)
    return {k: v for k, v in out.items() if len(v) == n}


# ---- changing ---------------------------------------------------------------------------------------------------------------

def count(tracks: dict) -> int:
    return max(len(v) for v in tracks.values())


def full(tracks: dict) -> dict:
    n = count(tracks)
    return {k: v if len(v) == n else [v[0]] * n for k, v in tracks.items()}


def _between(key: tuple, a, b, w: float):
    return pose.slerp(a, b, w) if KIND[key[1]] == 1 else pose._lerp(a, b, w)


def _resampled(tracks: dict, at: list[float]) -> dict:
    """Values at positions between the frames."""
    n = count(tracks)
    out = {}
    for k, v in tracks.items():
        row = []
        for x in at:
            i = min(int(x), n - 2)
            row.append(_between(k, v[i], v[i + 1], x - i))
        out[k] = row
    return out


def _spread(tracks: dict, first: float, last: float, seconds: float) -> dict:
    n = max(2, round(seconds * FPS) + 1)
    return _resampled(tracks, [first + (last - first) * i / (n - 1) for i in range(n)])


def mirrored(tracks: dict) -> dict:
    """Left and right change places: every bone takes what its opposite does, seen in a mirror that stands between them."""
    table, names = bones(), index()
    tracks, n = full(tracks), count(tracks)
    tags = {tag: name for name, tag, *_ in table}

    def other(name: str) -> str:
        return name.replace("_L_", "_?_").replace("_R_", "_L_").replace("_?_", "_R_")
    pairs = [names[other(name)] if other(name) in names else i for i, (name, *_) in enumerate(table)]
    moving = {(names[other(tags[tag])], t) for tag, t in tracks if t in (POSITION, ROTATION) and tag in tags and other(tags[tag]) in names}
    out: dict = {(table[i][1], t): [] for i, t in moving}
    for f in range(n):
        world = pose.world({k: v[f] for k, v in tracks.items()})
        turned, placed = [], []
        for i in range(len(table)):
            place, spin = world[pairs[i]]
            x, y, z, w = chain(spin, inverse(pose.BIND[pairs[i]][1]))
            turned.append(chain((x, -y, -z, w), pose.BIND[i][1]))
            placed.append((-place[0], place[1], place[2]))
        for i, t in moving:
            tag, parent = table[i][1], table[i][2]
            if t == ROTATION:
                out[(tag, t)].append(turned[i] if parent < 0 else chain(inverse(turned[parent]), turned[i]))
            else:
                out[(tag, t)].append(placed[i] if parent < 0 else rotate(inverse(turned[parent]), pose._minus(placed[i], placed[parent])))
    for k, v in tracks.items():
        if k[1] == MOVER:
            out[k] = [(-p[0], *p[1:]) for p in v]
        elif k[1] == MOVER_ROTATION:
            out[k] = [(q[0], -q[1], -q[2], q[3]) for q in v]
    return out


def joined(a: dict, b: dict, mix: int = 6) -> dict:
    """One after the other, the last frames of the first blended into the first ones of the second."""
    a, b = full(a), full(b)
    n, m = count(a), count(b)
    mix = min(mix, n // 2, m // 2)
    out = {}
    for k in set(a) | set(b):
        if k not in a or k not in b:
            if k[1] in (MOVER, MOVER_ROTATION):
                continue
            rest = _rest(k)
            if rest is None:
                continue
        va, vb = a.get(k) or [_rest(k)] * n, b.get(k) or [_rest(k)] * m
        if k[1] in (MOVER, MOVER_ROTATION):
            continue  # two ways across the ground do not add up by themselves: the ped stays on the spot
        out[k] = va[:n - mix] + [_between(k, va[n - mix + i], vb[i], (i + 1) / (mix + 1)) for i in range(mix)] + vb[mix:]
    return out


def _rest(key: tuple):
    i = next((i for i, (_, tag, *_) in enumerate(bones()) if tag == key[0]), None)
    return None if i is None or key[1] not in (POSITION, ROTATION) else pose.LOCAL[i][key[1]]


def combined(lower: dict, upper: dict) -> dict:
    """The body above the hips from one clip, hips and legs from the other. The longer one gives the length, the other repeats."""
    lower, upper = full(lower), full(upper)
    names = {tag: name for name, tag, *_ in bones()}
    n = max(count(lower), count(upper))

    def part(tracks: dict, below: bool) -> dict:
        own = count(tracks) - 1

        def value(k: tuple, v: list, i: int):
            if n - 1 <= own:
                return v[i]
            if k[1] == MOVER:  # a walk goes on from where the last round ended
                return tuple(a + (e - s) * (i // own) for a, s, e in zip(v[i % own], v[0], v[-1]))
            return v[i % own]
        return {k: [value(k, v, i) for i in range(n)] for k, v in tracks.items()
                if (any(w in names.get(k[0], "") for w in LOWER) or k[1] in (MOVER, MOVER_ROTATION)) == below}
    return {**part(upper, False), **part(lower, True)}


def apply(tracks: dict, steps: list[tuple[str, list[float]]]) -> tuple[dict, dict]:
    said: dict = {}
    tracks = full(tracks)
    for name, values in steps:
        n = count(tracks)
        long = (n - 1) / FPS
        if name == "cut":
            a, b = values[0], min(values[1], long)
            if b - a < 0.1:
                raise ForgeError(f"cut {values[0]:g} {values[1]:g} leaves nothing", f"the clip lasts {long:.2f} s at this point")
            tracks = _spread(tracks, a * FPS, b * FPS, b - a)
        elif name in ("speed", "length"):
            seconds = values[0] if name == "length" else long / values[0] if values[0] else 0
            if not 0.1 <= seconds <= LONGEST:
                raise ForgeError(f"{name} {values[0]:g} makes a clip of {seconds:.2f} s", f"from 0.1 to {LONGEST:.0f} s")
            tracks = _spread(tracks, 0, n - 1, seconds)
        elif name == "reverse":
            tracks = {k: v[::-1] for k, v in tracks.items()}
        elif name == "mirror":
            tracks = mirrored(tracks)
        elif name == "hold":
            tracks = {k: v + [v[-1]] * round(min(values[0], LONGEST) * FPS) for k, v in tracks.items()}
        elif name == "repeat":
            times = max(1, round(values[0]))
            if long * times > LONGEST:
                raise ForgeError(f"repeat {times} makes {long * times:.0f} s", f"at most {LONGEST:.0f}; flag 1 repeats a clip in the game")
            tracks = {k: v[:-1] * times + v[-1:] for k, v in tracks.items()}
        elif name == "loop":
            said.update(pose.loop(tracks))
    if (count(tracks) - 1) / FPS > LONGEST + 0.01:
        raise ForgeError(f"the clip would last {(count(tracks) - 1) / FPS:.0f} s", f"at most {LONGEST:.0f}; flag 2 stays in the last pose in the game, flag 1 repeats")
    return tracks, said
