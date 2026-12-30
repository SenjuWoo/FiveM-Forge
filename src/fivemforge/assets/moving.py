"""Props that move by themselves or on a word of a script, and textures that run.

    make("fan.glb", "abc_fan", out, "spin", parts=["blades"], rpm=60)

How the game does it, measured on its own files:
- the model has a bone for every piece that moves; the vertices of a piece are counted from its bone and hang on it whole;
- a clip dictionary holds a clip whose hash is that of the model. The archetype names the dictionary and has flag 512 (an animation) and
  524288 (starts by itself);
- a texture runs through a clip of its own: hash of the model + 1 + number of the material, tracks 17 and 18 on bone 0. They are the first two
  rows of the matrix that turns (u, v, 1) into the place in the picture. Its flag is 1024.
"""

from __future__ import annotations

import math
import tempfile
from dataclasses import replace
from pathlib import Path

from .. import blend, pictures
from ..anims import ycd
from ..clothing import skeleton as turns
from ..maps import drawable, meta, props
from ..maps.meta import num
from ..maps.package import Out, clean_name
from ..util import ForgeError, joaat
from ..weapons.model import _skeleton as skeleton_xml
from . import quoted

ANIMATED, RUNNING, STARTS = 512, 1024, 524288
STILL = (0.0, 0.0, 0.0, 1.0)
AXES = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}
SIDES = {"left": (0, 0), "right": (0, 1), "front": (1, 0), "back": (1, 1), "bottom": (2, 0), "top": (2, 1)}
# what the shaders without a moving texture are replaced by
RUNS = {"normal_spec": "normal", "normal_spec_cutout": "normal_cutout", "normal_spec_alpha": "normal_alpha", "emissivenight": "emissive",
        "emissivenight_alpha": "emissive_alpha", "cutout_fence": "cutout"}
GLOW = " (glow)"  # blender/prop.py calls the shining layer of a material so
SIGNATURE = [16777216, 3447038934, 3954666521, 3970366744]


# ---- the ways things move ---------------------------------------------------------------------------------------------------------


def _turned(axis: tuple, degrees: float) -> tuple:
    s = math.sin(math.radians(degrees) / 2)
    return (*(a * s for a in axis), math.cos(math.radians(degrees) / 2))


def spin(rpm: float) -> tuple[int, float, list]:
    """Frames, seconds and the share of a full turn at each frame. A turn is cut into frames so that no step is above 30 degrees."""
    seconds = 60 / abs(rpm)
    count = max(12, round(seconds * ycd.FPS))
    if count > 1800:
        raise ForgeError(f"--rpm {rpm:g}: a turn would take {seconds:.0f} seconds", "0.5 turns a minute is the slowest, a clock is better turned by a script")
    return count + 1, seconds, [math.copysign(i / count, rpm) for i in range(count + 1)]


def eased(seconds: float) -> tuple[int, list]:
    """Starts and stops softly, as a hand or a motor moves a door."""
    count = max(2, round(seconds * ycd.FPS))
    return count + 1, [(1 - math.cos(math.pi * i / count)) / 2 for i in range(count + 1)]


def scroll(right: float, up: float) -> tuple[int, float, dict]:
    """The picture runs right and up, in picture widths and heights a second. The clip ends where the picture repeats."""
    speeds = [abs(v) for v in (right, up) if v]
    if not speeds:
        raise ForgeError("--speed 0,0 does not move", "pictures a second to the right and up, for example --speed 0.2,0")
    if max(speeds) > 15:
        raise ForgeError(f"--speed {right:g},{up:g} is a flicker", "above 15 pictures a second the eye sees no direction any more")
    times = [k / speeds[0] for k in range(1, 2000) if k / speeds[0] <= 120]
    seconds = next((t for t in times if t >= 1 and all(abs(t * v - round(t * v)) < 0.002 for v in speeds)), None)
    if seconds is None:
        raise ForgeError(f"--speed {right:g},{up:g} does not come back to its start within two minutes", "use speeds of the same step, for example 0.2,0.1")
    count = min(250, max(2, round(seconds * ycd.FPS)))
    along = [seconds * i / count for i in range(count + 1)]
    return count + 1, seconds, {ycd.U_ROW: [(1.0, 0.0, -right * t) for t in along], ycd.V_ROW: [(0.0, 1.0, up * t) for t in along]}


def film(columns: int, rows: int, fps: float, count: int = 0) -> tuple[int, float, dict]:
    """A sheet of pictures shown one after the other, row by row."""
    count = count or columns * rows
    if not (1 <= columns <= 64 and 1 <= rows <= 64 and 2 <= count <= columns * rows):
        raise ForgeError(f"--sheet {columns}x{rows} with {count} pictures does not work", "columns x rows of the sheet, at least two pictures")
    if not 0.2 <= fps <= 30:
        raise ForgeError(f"--fps {fps:g}", "0.2 to 30 pictures a second")
    held = max(1, round(ycd.FPS / fps))
    if count * held > 3600:
        raise ForgeError("the film is longer than two minutes", "fewer pictures or a higher --fps; long videos belong on a screen page: fivemforge guide textures#a-screen-in-the-world")
    at = [i // held for i in range(count * held)] + [count - 1]
    return len(at), (len(at) - 1) / ycd.FPS, {ycd.U_ROW: [(1 / columns, 0.0, i % columns / columns) for i in at],
                                              ycd.V_ROW: [(0.0, 1 / rows, i // columns / rows) for i in at]}


# ---- the model --------------------------------------------------------------------------------------------------------------------


def _tag(name: str) -> int:
    """The number a bone is known by: the game's own way to make it out of the name."""
    h = 0
    for c in name.upper().encode("ascii", "replace"):
        h = (h << 4) + c
        x = h & 0xF0000000
        h = ((h ^ (x >> 24)) if x else h) & ~x & 0xFFFFFFFF
    return h % 0xFE8F + 0x170


class Piece:
    """What stands still (no bone) or one moving thing: its model by itself, its bone and its way."""

    def __init__(self, row: dict, model, notes: list, names: dict):
        self.name, self.box, self.pivot, self.way = row["name"], row["box"], tuple(row["pivot"]), None
        self.moves, self.model, self.notes, self.materials = row.get("moves", False), model, notes, names

    def at(self, i: int) -> tuple:
        """Place, turn and size at a frame."""
        return self.way[i] if self.way else (self.pivot, STILL, (1.0, 1.0, 1.0))

    def swept(self) -> list[tuple]:
        """The corners of its box in every place it comes to."""
        corners = [(x, y, z) for x in (self.box[0][0], self.box[1][0]) for y in (self.box[0][1], self.box[1][1]) for z in (self.box[0][2], self.box[1][2])]
        out = list(corners)
        for i in range(0, len(self.way or ()), 3):
            p, q, s = self.at(i)
            out += [tuple(a + b for a, b in zip(p, turns.rotate(q, tuple((c - v) * k for c, v, k in zip(corner, self.pivot, s))))) for corner in corners]
        return out


def _one_texture_each(pieces: list, folder: Path) -> tuple[list, dict]:
    """The same picture on two pieces is stored once. Returns the textures and what each name became."""
    seen, out, renamed = {}, [], {}
    folder.mkdir(parents=True, exist_ok=True)
    for p in pieces:
        for t in p.model.textures:
            raw = t.path.read_bytes()
            if raw not in seen:
                seen[raw] = t.name
                (folder / t.path.name).write_bytes(raw)
                out.append(drawable.Texture(t.name, folder / t.path.name))
            renamed[t.name] = seen[raw]
    return out, renamed


def _shared(mesh, renamed: dict, back: tuple, runs: set):
    """A mesh with the common texture names, counted from the bone; materials that run get a shader that can."""
    out = drawable.Mesh()
    for shader, (verts, tris, _) in mesh.parts.items():
        s = replace(shader, textures=tuple((k, renamed.get(v, v)) for k, v in shader.textures))
        rows = [(tuple(a - b for a, b in zip(v[0], back)), *v[1:]) for v in verts] if any(back) else verts
        if shader in runs and s.name in RUNS:
            maps, keep = dict(s.textures), RUNS[s.name]
            wanted = drawable._FAMILIES[drawable.SHADERS[keep][0]]
            s = drawable.Shader.of(keep, {k: maps[k] for k in wanted[0]}, {k: v for k, v in s.values if k in wanted[1]})
        if s in out.parts:
            old, more, _ = out.parts[s]
            more.extend(tuple(i + len(old) for i in t) for t in tris)
            old.extend(rows)
        else:
            out.parts[s] = (list(rows), list(tris), {})
    return out


def _xml(name: str, pieces: list, textures: list, renamed: dict, far: float, runs: set, box: tuple) -> tuple[str, list]:
    """The drawable with one model per piece and level, and the list of its materials in the order of the file."""
    levels = [n for n in drawable.LODS if any(n in p.model.lods for p in pieces)]
    whole = drawable.Drawable(name, textures=textures, collision=[c for p in pieces if p.model.collision for c in p.model.collision])
    rows = {}
    for n in levels:
        for i, p in enumerate(pieces):
            have = [x for x in drawable.LODS if x in p.model.lods]
            source = p.model.lods[n if n in have else have[-1]]
            mesh = rows[n, i] = _shared(source, renamed, p.pivot if p.moves else (0, 0, 0), runs)
            for s, (verts, tris, _) in mesh.parts.items():
                whole.mesh(n).parts.setdefault(s, ([], [], {}))[0].extend(verts)
                whole.mesh(n).parts[s][1].extend(tris)
    steps = {2: (0.35,), 3: (0.25, 0.55), 4: (0.2, 0.4, 0.7)}.get(len(levels), ())
    whole.distances = {n: round(far * share) if share else 9998 for n, share in zip(levels, (*steps, None))}
    shaders = list(dict.fromkeys(s for m in whole.lods.values() for s in m.parts))
    text = whole.to_xml()
    bones = [[name, 0, -1, 0, 0, 0, *STILL, True]]
    bones += [[_bone(p, i), _tag(_bone(p, i)), 0, *(round(v, 6) for v in p.pivot), *STILL, True] for i, p in enumerate(pieces) if p.moves]
    for n in levels:
        start = text.index(f"<DrawableModels{n}>")
        end = text.index(f"</DrawableModels{n}>")
        models, bone = [], 0
        for i, p in enumerate(pieces):
            bone += p.moves
            geometries = [drawable._geometry(shaders.index(s), s, v, t) for s, (verts, tris, _) in rows[n, i].parts.items()
                          for v, t in drawable._split(verts, tris) if t]
            models.append(f'<Item>\n<RenderMask value="255"/>\n<Flags value="0"/>\n<HasSkin value="0"/>\n<BoneIndex value="{bone if p.moves else 0}"/>\n'
                          '<Unknown1 value="0"/>\n<Geometries>\n' + "".join(geometries) + "</Geometries>\n</Item>\n")
        text = text[:start] + f"<DrawableModels{n}>\n" + "".join(models) + text[end:]
    if len(bones) > 1:
        at = text.index("<DrawableModelsHigh>")
        text = text[:at] + skeleton_xml(bones, SIGNATURE) + text[at:]
    mid = [(a + b) / 2 for a, b in zip(*box)]
    for tag, v in (("BoundingSphereCenter", mid), ("BoundingBoxMin", box[0]), ("BoundingBoxMax", box[1])):
        start = text.index(f"<{tag} ")
        text = text[:start] + f'<{tag} x="{num(v[0])}" y="{num(v[1])}" z="{num(v[2])}"/>' + text[text.index("/>", start) + 2:]
    start = text.index("<BoundingSphereRadius ")
    return text[:start] + f'<BoundingSphereRadius value="{num(math.dist(mid, box[1]))}"/>' + text[text.index("/>", start) + 2:], shaders


def _bone(p: Piece, i: int) -> str:
    return "".join(c if c.isalnum() else "_" for c in p.name)[:32].strip("_") + (f"_{i}" if i else "") or f"part_{i}"


# ---- everything together ----------------------------------------------------------------------------------------------------------


def _pieces(source: Path, name: str, work: Path, kind: str, parts: list, o: dict) -> tuple[list[Piece], float, list]:
    if kind in ("scroll", "film"):
        model = props.model_of(source, name, work, o)
        lo, hi = model.box
        return [Piece({"name": name, "box": [lo, hi], "pivot": (0, 0, 0)}, model.drawable, model.notes, model.materials)], 0.0, []
    got = blend.run("moving_parts.py", {"file": str(source.resolve()), "out": str(work / "pieces"), "parts": parts,
                                        **{k: o[k] for k in ("scale", "height", "turn", "origin")}})
    if got.get("unknown"):
        raise ForgeError(f"nothing in {source.name} is called {', '.join(got['unknown'])}", f"--part takes one of: {', '.join(got['names'][:30])}")
    if got.get("still"):
        raise ForgeError(f"nothing in {source.name} moves", f"name the part and how: it holds {', '.join(got['names'][:20])}",
                         next=f"fivemforge prop spin {quoted(source)} --part {quoted(got['names'][0])} --out resources/{name}")
    rows = got["pieces"]
    if not any(r["moves"] for r in rows):
        raise ForgeError(f"the animation in {source.name} moves nothing that can be seen", "check in the 3D program that the objects themselves move",
                         next=f"fivemforge prop spin {quoted(source)} --part <object> --out resources/{name}")
    if len(rows) > 24:
        raise ForgeError(f"{len(rows)} pieces move on their own ways", "24 are the limit here: join what moves together")
    share = {**o, "scale": 1.0, "height": None, "turn": 0.0, "origin": "keep", "triangles": max(200, o["triangles"] // len(rows))}
    out = []
    for i, r in enumerate(rows):
        model = props.model_of(work / "pieces" / r["file"], f"{name}_{i}" if i else name, work, share)
        out.append(Piece(r, model.drawable, model.notes, model.materials))
        if r["way"]:
            out[-1].way = [tuple(map(tuple, step)) for step in r["way"]]
    return out, got["seconds"], got["notes"]


def _hinge(p: Piece, side: str) -> tuple:
    """The point a lid or a door leaf turns around: the middle of one side of its box, or of an edge such as back-bottom."""
    lo, hi = p.box
    at = [(a + b) / 2 for a, b in zip(lo, hi)]
    for word in side.lower().replace("+", "-").split("-"):
        if word not in SIDES:
            raise ForgeError(f"--hinge {side}", "a side of the part or an edge: " + ", ".join(SIDES) + ", or two of them such as back-bottom")
        axis, end = SIDES[word]
        at[axis] = (lo, hi)[end][axis]
    return tuple(at)


def _axis(text: str) -> tuple:
    sign, letter = (-1, text[1:]) if text.startswith("-") else (1, text)
    if letter.lower() not in AXES:
        raise ForgeError(f"--axis {text}", "x (left to right), y (front to back) or z (upwards); -x turns the other way")
    return tuple(sign * v for v in AXES[letter.lower()])


def _opens(p: Piece, letter: str) -> tuple:
    """The way round in which a lid goes up; a leaf that stands may go either way."""
    turn = AXES[letter]
    middle = [(a + b) / 2 - c for a, b, c in zip(*p.box, p.pivot)]
    return tuple(-v for v in turn) if turns.rotate(_turned(turn, 30), middle)[2] < middle[2] - 1e-6 else turn


def _length_of(p: Piece) -> list:
    return [b - a for a, b in zip(*p.box)]


def _tracks(pieces: list[Piece], frames: int) -> dict:
    out = {(0, ycd.POSITION): [(0.0, 0.0, 0.0)], (0, ycd.ROTATION): [STILL]}
    for i, p in enumerate(pieces):
        if not p.moves:
            continue
        tag, steps = _tag(_bone(p, i)), [p.at(k) for k in range(frames)]
        out[tag, ycd.POSITION] = _short([s[0] for s in steps], 1e-5)
        out[tag, ycd.ROTATION] = _short([s[1] for s in steps], 1e-6)
        if any(abs(v - 1) > 0.01 for s in steps for v in s[2]):
            out[tag, ycd.SCALE] = [s[2] for s in steps]
    return out


def _short(values: list, near: float) -> list:
    """One value when it never changes."""
    return values[:1] if all(abs(a - b) <= near for v in values for a, b in zip(v, values[0])) else values


def make(source, name: str, out, kind: str, *, parts=(), axis: str = "", rpm: float = 30.0, hinge: str = "", angle: float = 90.0, slide: tuple | None = None,
         seconds: float = 1.2, speed: tuple = (0.0, 0.0), sheet: tuple = (), fps: float = 12.0, edition: str = "both", force: bool = False,
         picture: bool = True, keep_xml=None, **opts) -> dict:
    """kind: animate (the file knows), spin, open (clips open and close for a script), scroll and film (the picture runs)."""
    source, name = Path(source), clean_name(name)
    if not source.is_file():
        raise ForgeError(f"no file {source}", "a mesh: " + ", ".join(props.FORMATS))
    o = props.options(opts, f"prop {kind}")
    pack = Out(out, name, edition, keep_xml, force)
    clips, flags, running, notes = {}, props.build.AMBIENT, [], []
    with tempfile.TemporaryDirectory(prefix="forge-moving-") as td:
        work = Path(td)
        pieces, long, said = _pieces(source, name, work, kind, list(parts), o)
        notes += said
        movers = [p for p in pieces if p.moves]
        runs: set = set()
        if kind in ("scroll", "film"):
            table = pieces[0].materials
            named = [m for m in table if not m.endswith(GLOW) and "plain colours (" not in m]
            wanted = [p.lower() for p in parts] or (named if len(named) == 1 else [])
            if not named:
                raise ForgeError(f"{source.name} has no material with a picture", "a picture that runs has to be there first: give the surface a texture")
            if not wanted or any(w not in named for w in wanted):
                raise ForgeError(f"which material of {source.name} runs?", "--part takes one of: " + ", ".join(named[:30]))
            runs = {table[w] for w in [*wanted, *(w + GLOW for w in wanted)] if w in table}  # what shines lies above it and runs along
            frames, long, rows = scroll(*speed) if kind == "scroll" else film(*sheet[:2], fps, *sheet[2:])
            if any(s.name in RUNS for s in runs):
                notes.append("a running picture has no gloss map in the game's shaders: it was left out")
            flags |= props.build.STATIC | RUNNING | STARTS
        else:
            flags |= props.build.DYNAMIC | ANIMATED | (0 if kind == "open" else STARTS)
            frames = max((len(p.way) for p in pieces if p.way), default=0)
        for p in movers if kind == "spin" else ():
            long_side = _length_of(p)
            turn = _axis(axis) if axis else _axis("xyz"[long_side.index(min(long_side))])  # a wheel is flat along its axle
            p.pivot = tuple((a + b) / 2 for a, b in zip(*p.box))
            frames, long, share = spin(rpm)
            p.way = [(p.pivot, _turned(turn, 360 * s), (1.0, 1.0, 1.0)) for s in share]
        for p in movers if kind == "open" else ():
            frames, share = eased(seconds)
            long = (frames - 1) / ycd.FPS
            if slide:
                p.pivot = tuple((a + b) / 2 for a, b in zip(*p.box))
                p.way = [(tuple(a + b * s for a, b in zip(p.pivot, slide)), STILL, (1.0, 1.0, 1.0)) for s in share]
            else:
                tall = _length_of(p)[2] > 0.6 * max(_length_of(p))
                p.pivot = _hinge(p, hinge or ("left" if tall else "back-bottom"))
                turn = _axis(axis) if axis else _opens(p, "z" if tall else "y" if (hinge or "back").split("-")[0] in ("left", "right") else "x")
                p.way = [(p.pivot, _turned(turn, angle * s), (1.0, 1.0, 1.0)) for s in share]
        loose = [p for p in movers if kind in ("open", "animate")]
        if len(movers) < len(pieces):
            for p in loose:
                p.model.collision = []
        points = [c for p in pieces for c in p.swept()]
        box = tuple(min(c[k] for c in points) for k in range(3)), tuple(max(c[k] for c in points) for k in range(3))
        far = o["lod"] or props.lod_distance(math.dist(*box))
        textures, renamed = _one_texture_each(pieces, work / "all" / name)
        text, shaders = _xml(name, pieces, textures, renamed, far, runs, box)
        if kind in ("scroll", "film"):
            left = {replace(s, textures=tuple((k, renamed.get(v, v)) for k, v in s.textures)).textures[0] for s in runs}
            running = [i for i, s in enumerate(shaders) if s.textures and s.textures[0] in left]
            for i in running:
                clips[f"{name}_uv_{i}"] = (ycd.Motion(frames, long, {(0, t): _short(v, 1e-7) for t, v in rows.items()}), f"hash_{joaat(name) + 1 + i & 0xFFFFFFFF:08X}")
        elif kind == "open":
            there = _tracks(pieces, frames)
            clips["open"] = (ycd.Motion(frames, long, there), "open")
            clips["close"] = (ycd.Motion(frames, long, {k: v[::-1] for k, v in there.items()}), "close")
        else:
            clips[name] = (ycd.Motion(frames, long, _tracks(pieces, frames)), name)
        a = props.build.archetype(name, *box, far, flags=flags, physics=name if any(p.model.collision for p in pieces) else "", clipDictionary=name)
        pack.add(f"{name}.ydr", text, work / "all")
        pack.add(f"{name}.ycd", ycd.to_xml(name, {k: m for k, (m, _) in clips.items()}, {k: h for k, (_, h) in clips.items()}))
        pack.add(f"{name}.ytyp", meta.to_xml(meta.new("CMapTypes", name=name, archetypes=[a])))
        pack.ityps.append(name)
        pack.starters[f"client/{name}.lua"] = _try(name, kind)
        pack.client.append(f"client/{name}.lua")
        result = pack.write()
        back = ycd.compare({h: m for m, h in clips.values()}, ycd.read(Path(out) / "stream" / f"{name}.ycd"), f"{name}.ycd")
        shown = {}
        if picture:
            at = pictures.claim(Path(out) / ".forge" / f"{name}.png", True)
            shown = _picture(source, pieces, frames, rows if running else None, [k for k in parts], work, at, o)
    if loose and len(movers) < len(pieces):
        notes.append("the moving part has no collision, because the collision of a model stands still: players can walk through it"
                     + (". A door that has to block is a door of the game: fivemforge guide interiors#doors" if kind == "open" else ""))
    notes += [n for p in pieces for n in p.notes]
    return {
        "model": name,
        "moves": {"scroll": "the picture on " + ", ".join(parts or pieces[0].materials), "film": "the picture on " + ", ".join(parts or pieces[0].materials)}.get(
            kind, [p.name for p in movers]),
        "clip": {"dictionary": name, "clips": list(clips), "seconds": round(long, 2), "starts": "by a script" if kind == "open" else "by itself"},
        "size": [round(b - a, 2) for a, b in zip(*box)],
        "read_back": back,
        **result,
        **shown,
        **({"code": _code(name)} if kind == "open" else {}),
        **({"notes": list(dict.fromkeys(notes))} if notes else {}),
    }


def _picture(source: Path, pieces: list, frames: int, rows: dict | None, parts: list, work: Path, out: Path, o: dict) -> dict:
    moments = [round(i * (frames - 1) / 7) for i in range(8)]
    job = [{"file": str((source if rows else work / "pieces" / f"piece{i}.glb").resolve()), "pivot": p.pivot, "at": [p.at(k) for k in moments] if p.moves else None}
           for i, p in enumerate(pieces)]
    uv = [[_at(rows[ycd.U_ROW], k), _at(rows[ycd.V_ROW], k)] for k in moments] if rows else None
    blend.run("moving_view.py", {"pieces": job, "uv": uv, "materials": [p.lower() for p in parts], "out": str(out.resolve()), "size": 420})
    if not out.is_file():
        raise ForgeError("Blender drew no picture", "fivemforge doctor")
    return {"look_at": pictures.sign(out), "picture_shows": "8 moments from the first frame to the last, always from the same place"}


def _at(values: list, i: int):
    return values[min(i, len(values) - 1)]


def _code(name: str) -> str:
    return (f"RequestAnimDict('{name}'); wait until HasAnimDictLoaded('{name}'); "
            f"PlayEntityAnim(entity, 'open', '{name}', 1000.0, false, true, false, 0.0, 0)  -- and 'close'")


def _try(name: str, kind: str) -> str:
    """A command to look at it in the game."""
    if kind != "open":
        return f"""-- /{name} puts the prop in front of you, only for you, and takes it away again. It moves by itself. Delete this file when you do not need it.
local prop

RegisterCommand('{name}', function()
    if prop then
        DeleteEntity(prop)
        prop = nil
        return
    end
    local model = `{name}`
    RequestModel(model)
    local stop = GetGameTimer() + 5000
    while not HasModelLoaded(model) do
        if GetGameTimer() > stop then return print('{name} did not load') end
        Wait(0)
    end
    local at = GetOffsetFromEntityInWorldCoords(PlayerPedId(), 0.0, 2.0, 0.0)
    prop = CreateObject(model, at.x, at.y, at.z, false, false, false)
    PlaceObjectOnGroundProperly(prop)
    FreezeEntityPosition(prop, true)
    SetModelAsNoLongerNeeded(model)
end, false)

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() and prop then DeleteEntity(prop) end
end)
"""
    return f"""-- /{name} puts the prop in front of you, only for you; once more opens it, once more closes it. Delete this file when you do not need it.
local prop, open

local function load(ask, ready, what)
    ask(what)
    local stop = GetGameTimer() + 5000
    while not ready(what) do
        if GetGameTimer() > stop then return false end
        Wait(0)
    end
    return true
end

RegisterCommand('{name}', function()
    if not load(RequestAnimDict, HasAnimDictLoaded, '{name}') then return print('{name}: the clips did not load') end
    if prop then
        open = not open
        PlayEntityAnim(prop, open and 'open' or 'close', '{name}', 1000.0, false, true, false, 0.0, 0)
        return
    end
    if not load(RequestModel, HasModelLoaded, `{name}`) then return print('{name} did not load') end
    local at = GetOffsetFromEntityInWorldCoords(PlayerPedId(), 0.0, 2.0, 0.0)
    prop = CreateObject(`{name}`, at.x, at.y, at.z, false, false, false)
    PlaceObjectOnGroundProperly(prop)
    FreezeEntityPosition(prop, true)
    SetModelAsNoLongerNeeded(`{name}`)
end, false)

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() and prop then DeleteEntity(prop) end
end)
"""
