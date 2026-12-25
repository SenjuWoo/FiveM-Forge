"""Golden samples: one small asset of every type the forge makes, built by its own commands from sources drawn here, in one resource
with the probe and a checklist. A person starts it once in the game and proves all types in one session.

Every source is made in code: no game file and no file of somebody else is in it.
"""
from __future__ import annotations

import math
import os
import re
import shutil
import tempfile
import wave
from pathlib import Path

from . import content, probe
from .registry import COMPONENTS, load
from .resources import Resource
from .util import ForgeError, replace_retry, save_json, write_text

SPOT = (-1336.0, -3044.0, 13.95)  # the tarmac of the probe
RECORD = "golden.json"

# ---- sources ------------------------------------------------------------------------------------------------------------------


def _obj(path: Path, parts: dict[str, tuple[list, list, list]], texture: Path) -> Path:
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


def _boxes(*boxes) -> tuple[list, list, list]:
    points, uvs, faces = [], [], []
    for lo, hi in boxes:
        c = [[(lo, hi)[i >> a & 1][a] for a in range(3)] for i in range(8)]
        for f in ((4, 5, 7, 6), (1, 0, 2, 3), (5, 1, 3, 7), (0, 4, 6, 2), (6, 7, 3, 2), (0, 1, 5, 4)):  # every side with the whole picture, upright
            faces.append([len(points) + i for i in range(4)])
            points += [c[i] for i in f]
            uvs += [(0, 0), (1, 0), (1, 1), (0, 1)]
    return points, uvs, faces


def _girdle(rings: list[tuple], sides: int = 12) -> tuple[list, list, list]:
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


def _picture(path: Path, colour: tuple, clear: bool = False) -> Path:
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


def _bell(path: Path) -> Path:
    """Two notes of 0.4 seconds, the second one higher."""
    rate, frames = 32000, bytearray()
    for i in range(int(rate * 0.8)):
        t = i / rate
        tone, since = (880.0, t) if t < 0.4 else (1318.5, t - 0.4)
        v = math.sin(2 * math.pi * tone * t) * math.exp(-6 * since) * min(1.0, since * 200)
        frames += int(v * 20000).to_bytes(2, "little", signed=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return path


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


def _wave_bvh(path: Path) -> Path:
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


# ---- the samples ----------------------------------------------------------------------------------------------------------------


def _forge(*argv) -> dict:
    """One command of the forge, in this process."""
    from .cli import build_parser

    a = build_parser().parse_args([str(x) for x in argv])
    result = a._fn(a)
    if not result.get("ok", True):
        raise ForgeError(f"fivemforge {' '.join(map(str, argv[:2]))} made something that does not pass its own check: "
                         + str(result.get("findings") or result)[:300])
    return result


def _car(d: Path, src: Path, name: str) -> Path:
    _forge("vehicle", "new", f"{name}_car", "--like", "blista", "--label", "Golden Car", "--out", d)
    replace_retry(d / f"{name}_car", d / "car")
    return d / "car"


def _map(d: Path, src: Path, name: str) -> Path:
    _obj(src / "crate.obj", {"crate": _boxes(((-0.5, 0, -0.5), (0.5, 1, 0.5)))}, _picture(src / "crate.png", (150, 100, 50)))
    out, x, y, z = d / "map", *SPOT
    _forge(
        "map",
        "prop",
        src / "crate.obj",
        "--name",
        f"{name}_crate",
        "--dynamic",
        "--material",
        "WOOD_SOLID_MEDIUM",
        "--edition",
        "legacy",
        "--out",
        out,
    )
    save_json(
        src / "map.json",
        {"name": f"{name}_map", "objects": [{"model": f"{name}_crate", "at": [x + 12 + 2 * i, y + 10, z], "heading": 30 * i} for i in range(3)]},
    )
    _forge("map", "build", src / "map.json", "--edition", "legacy", "--out", out)
    return out


def _interior(d: Path, src: Path, name: str) -> Path:
    save_json(src / "interior.json", {
        "name": f"{name}_house", "at": [SPOT[0] - 30, SPOT[1] - 4, SPOT[2] + 0.05], "heading": 0, "height": 3,
        "materials": {"wall": "plaster #8a9a86", "floor": "wood_floor"},
        "rooms": {"front": {"at": [0, 0], "size": [6, 6]}, "back": {"at": [6, 0], "size": [5, 6], "wall": "brick"}},
        "openings": [{"type": "door", "from": "front", "to": "outside", "side": "south"}, {"type": "arch", "from": "front", "to": "back"},
                     {"type": "window", "from": "back", "to": "outside", "side": "south"}]})
    _forge("map", "mlo", src / "interior.json", "--out", d / "map")
    return d / "map"  # one resource has one _manifest.ymf, and the map commands keep it together


def _clothing(d: Path, src: Path, name: str) -> Path:
    vest = _girdle([(0.98, 0.165, 0.145), (1.08, 0.16, 0.14), (1.18, 0.165, 0.145), (1.28, 0.17, 0.15), (1.34, 0.165, 0.15)])
    _obj(src / "vest.obj", {"vest": vest}, _picture(src / "vest.png", (40, 90, 160)))
    for ped in ("male", "female"):
        _forge("clothing", "model", src / "vest.obj", "--slot", "vests", "--ped", ped, "--move", "0,0,-0.04", "--out", d / "loose", "--no-picture")
    _forge("clothing", "build", d / "loose", "--name", f"{name}_wear", "--out", d / "clothing")
    return d / "clothing"


def _tattoo(d: Path, src: Path, name: str) -> Path:
    _forge(
        "tattoo", "build", _picture(src / "arrow@chest.png", (20, 20, 20), clear=True), "--name", f"{name}_ink", "--out", d / "tattoo", "--no-picture"
    )
    return d / "tattoo"


def _weapon(d: Path, src: Path, name: str) -> Path:
    gun = {
        "slide": _boxes(
            ((-0.012, 0.0, -0.12), (0.012, 0.03, 0.09)),
            ((-0.003, 0.03, -0.115), (0.003, 0.036, -0.105)),
            ((-0.008, 0.03, 0.075), (0.008, 0.036, 0.085)),
        ),
        "grip": _boxes(((-0.012, -0.1, 0.04), (0.012, 0.0, 0.085)), ((-0.006, -0.03, -0.01), (0.006, -0.024, 0.04))),
    }
    _obj(src / "gun.obj", gun, _picture(src / "gun.png", (200, 160, 40)))
    _forge(
        "weapon",
        "new",
        f"WEAPON_{name.upper()}",
        "--like",
        "pistol",
        "--label",
        "Golden Gun",
        "--model",
        src / "gun.obj",
        "--name",
        "weapon",
        "--out",
        d,
    )
    return d / "weapon"


def _sound(d: Path, src: Path, name: str) -> Path:
    _forge("audio", "sounds", _bell(src / "bell.wav"), "--out", d / f"{name}_audio")
    replace_retry(d / f"{name}_audio", d / "sound")
    return d / "sound"


def _anim(d: Path, src: Path, name: str) -> Path:
    _forge("anim", "convert", _wave_bvh(src / "wave.bvh"), "--dict", f"{name}@anims", "--out", d / "anim")
    return d / "anim"


# type: (builder, components it needs, what it proves)
PARTS = {
    "map": (_map, ("rage", "blender", "texconv"), "a prop with collision and a map that places it"),
    "car": (_car, ("rage", "blender", "texconv"), "a vehicle with model, handling, colours and name"),
    "interior": (_interior, ("rage", "blender", "texconv"), "two rooms, a door, a passage and a window"),
    "clothing": (_clothing, ("rage", "blender", "texconv"), "a vest for the male and the female ped in an own collection"),
    "tattoo": (_tattoo, ("rage", "texconv"), "a tattoo on the chest"),
    "weapon": (_weapon, ("rage", "blender", "texconv"), "a pistol with an own model"),
    "sound": (_sound, ("rage", "ffmpeg"), "a bell in an own sound bank"),
    "anim": (_anim, ("rage", "blender"), "an animation from a motion capture file"),
}
NOT_MADE = {
    "effect": "the forge changes particle effects and draws none: fivemforge particle copy, then fivemforge probe make on that resource",
    "ped": "the forge packs peds and models none: fivemforge ped new, then fivemforge probe make on that resource",
}
ENHANCED = {"interior": "a new interior crashes the client of FiveM for GTAV Enhanced (github.com/citizenfx/rfc/discussions/457)"}
KEEP = re.compile(r"(^|/)names\.lua$")  # the texts of a car and a weapon; the other scripts of the parts have nothing to do here
SAYS = "data/sounds.lua"  # the names of the sounds in words, the binary holds only their hashes; the probe's list is made from it


def _join(folders: list[Path], out: Path) -> None:
    """All parts in one resource: stream/ flat, everything else below the name of its part."""
    seen: dict[str, str] = {}
    files, data, scripts, is_map = [], [], [], False
    for folder in folders:
        part, m = folder.name, Resource(folder).manifest

        def moved(path: str, part=part) -> str:
            return path if path.startswith("stream/") else f"{part}/{path}"

        listed = [e.value for e in m.meta.get("file", [])]
        files += [moved(f) for f in listed if not f.startswith("stream/") or f.endswith(".ytyp")]
        data += [(e.value, moved(e.extra)) for e in m.meta.get("data_file", []) if isinstance(e.extra, str)]
        scripts += [moved(e.value) for e in m.meta.get("client_script", []) if KEEP.search(e.value)]
        is_map = is_map or bool(m.meta.get("this_is_a_map"))
        used = [
            f
            for f in Resource(folder).files
            if f.startswith("stream/") or f == SAYS or KEEP.search(f) or f.endswith((".meta", ".xml", ".rel", ".awc", ".ymt", ".dat"))
        ]
        for f in used:
            to = moved(f)
            if f.startswith("stream/"):
                to = f"stream/{Path(f).name}"
                if to.lower() in seen:
                    raise ForgeError(f"{seen[to.lower()]} and {part} both stream {Path(f).name}", "a forge bug: report it")
                seen[to.lower()] = part
            (out / to).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(folder / f, out / to)
    rows = [
        "fx_version 'cerulean'",
        "game 'gta5'",
        "",
        "description 'One small asset of every type, to prove in the game that they load'",
        "version '1.0.0'",
        "",
    ]
    rows += ["this_is_a_map 'yes'", ""] if is_map else []
    rows += [f"client_script {content.lua(s)}" for s in scripts] + ["", "files {", *[f"    {content.lua(f)}," for f in dict.fromkeys(files)], "}", ""]
    rows += [f"data_file {content.lua(k)} {content.lua(v)}" for k, v in dict.fromkeys(data)]
    write_text(out / "fxmanifest.lua", re.sub(r"\n{3,}", "\n\n", "\n".join(rows)) + "\n")


def checklist(out: Path, entries: list[dict], left: dict, edition: str) -> str:
    name = out.resolve().name
    asked = [e for e in entries if e.get("look")]
    if edition == "legacy":
        ways = [
            f"1. Copy this folder to `FiveM.app/usermaps/resources/{name}`. Start FiveM, press F8, type `localGame {name}`. "
            "No server and no key are needed.",
            f"   Or on a test server with up to 10 slots: copy it to `resources/`, add `ensure {name}`, join.",
        ]
    else:
        ways = [f"1. On a test server for GTAV Enhanced with up to 10 slots: copy this folder to `resources/`, add `ensure {name}`, join."]
    rows = [
        f"- [ ] {e['kind']} `{e['name']}`" + (f" ({'male' if '_m_' in e['model'] else 'female'})" if e.get("model") else "") + f": {e['look']}"
        for e in asked
    ]
    return "\n".join(
        [
            "# Ten minutes in the game",
            "",
            *ways,
            f"2. Hands off for about two minutes: the probe loads {len(entries)} assets one after another and measures them. "
            "The text at the top says which.",
            "3. Then it shows them one by one. Answer with **Y** or **N**. **Delete** ends the questions, "
            "`/probe look` asks them again, `/probe` does everything again.",
            f"4. On the PC: `fivemforge probe read` (without a server), or `fivemforge probe read <server>/resources/{name}/result.json`.",
            "",
            "If the game crashes, step 4 names the asset it happened at.",
            "",
            "## What to look for",
            "",
            *rows,
            "",
            *(["## Not in here", "", *[f"- {k}: {v}" for k, v in left.items()], ""] if left else []),
            "Once is not proof of everything: do it again after a restart of the game (files from the cache) and on the other edition.",
            "",
        ]
    )


def build(out, only: list[str] | None = None, edition: str = "legacy", force: bool = False) -> dict:
    out = Path(out)
    name = re.sub(r"[^a-z0-9]+", "_", out.resolve().name.lower()).strip("_")
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,19}", name):
        raise ForgeError(
            f"{out.name} cannot be the name of the samples",
            "3 to 20 characters: a-z, 0-9 and _, beginning with a letter; every model gets it as its prefix",
        )
    unknown = [x for x in only or () if x not in PARTS]
    if unknown:
        raise ForgeError(f"there is no sample {', '.join(unknown)}", f"there are {', '.join(PARTS)}")
    if out.exists() and any(out.iterdir()):
        if not (out / RECORD).is_file():
            raise ForgeError(f"{out} is not empty", "choose another folder")
        if not force:
            raise ForgeError(
                f"{out} holds the samples already",
                "--force builds them again; a result.json in there is lost",
                next=f"fivemforge probe read {out.as_posix()}",
            )
    load()
    left, parts = {} if only else dict(NOT_MADE), {}
    before = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="forge-golden-") as tmp:
        d = Path(tmp).resolve()
        (d / "src").mkdir()
        os.chdir(d)  # some commands put a picture for the eye into the current folder
        try:
            for part, (make, needs, _) in PARTS.items():
                if only and part not in only:
                    continue
                missing = [c for c in needs if not COMPONENTS[c].probe().get("ready")]
                if edition == "enhanced" and part in ENHANCED:
                    left[part] = ENHANCED[part]
                elif missing:
                    left[part] = f"needs fivemforge setup {' '.join(missing)}"
                else:
                    try:
                        parts[part] = make(d / "made", d / "src", name)
                    except ForgeError as e:
                        left[part] = f"was not built: {e}"
        finally:
            os.chdir(before)
        if not parts:
            raise ForgeError(
                "not one sample could be built", "; ".join(f"{k}: {v}" for k, v in left.items() if k in PARTS)[:600], next="fivemforge doctor"
            )
        done = d / "done" / out.resolve().name
        _join(list(dict.fromkeys(parts.values())), done)
        if edition == "enhanced":
            _forge("asset", "convert", done, "--to", "enhanced")
        entries, notes = probe.assets(Resource(done))
        probe.add(done, entries)
        write_text(done / "CHECKLIST.md", checklist(out, entries, left, edition))
        save_json(
            done / RECORD, {"about": "written by fivemforge probe golden", "edition": edition, "parts": list(parts), "left_out": left}, indent=1
        )
        if out.exists():
            shutil.rmtree(out)
        shutil.copytree(done, out)
    return {"resource": str(out), "samples": {k: PARTS[k][2] for k in parts}, "assets": probe.count(entries),
            **({"left_out": left} if left else {}), **({"notes": notes[:6]} if notes else {}),
            "checklist": str(out / "CHECKLIST.md"), "do": probe.steps(out)[0 if edition == "legacy" else 1:]}
