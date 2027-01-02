"""Golden samples: one small asset of every type the forge makes, built by its own commands, in one resource with the probe and a
checklist. A person starts it once in the game and proves all types in one session.

The sources are drawn in golden_sources.py. Only `seamless` needs the game: it opens a wall of the game the person has, on their PC.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import tempfile
from pathlib import Path

from . import __version__, content, probe
from . import golden_sources as draw
from .registry import COMPONENTS, load
from .resources import Resource
from .util import ForgeError, load_json, replace_retry, save_json, write_text

SPOT = (-1336.0, -3044.0, 13.95)  # the tarmac of the probe
RECORD = "golden.json"

# ---- the samples ----------------------------------------------------------------------------------------------------------------


def _forge(*argv) -> dict:
    """One command of the forge, in this process."""
    from .cli import parse

    c, call = parse([str(x) for x in argv])
    result = c.fn(call)
    if not result.get("ok", True):
        raise ForgeError(f"fivemforge {' '.join(map(str, argv[:2]))} made something that does not pass its own check: "
                         + str(result.get("findings") or result)[:300])
    return result


def _car(d: Path, src: Path, name: str) -> Path:
    if not (d / "car").exists():
        _forge("vehicle", "new", f"{name}_car", "--like", "blista", "--label", "Golden Car", "--out", d)
        replace_retry(d / f"{name}_car", d / "car")
    return d / "car"


def _parts(d: Path, src: Path, name: str) -> Path:
    _forge("vehicle", "part", _car(d, src, name), "--generate", "wing,skirts")
    return d / "car"


def _siren(d: Path, src: Path, name: str) -> Path:
    _forge("audio", "siren", _car(d, src, name), draw.tone(src / "slow.wav", 0.8), draw.tone(src / "fast.wav", 0.25))
    return d / "car"


def _radio(d: Path, src: Path, name: str) -> Path:
    _forge("audio", "radio", "new", d / "radio", draw.tune(src / "music" / "golden_tune.wav"), "--label", "Golden FM")
    return d / "radio"


def _map(d: Path, src: Path, name: str) -> Path:
    draw.obj(src / "crate.obj", {"crate": draw.boxes(((-0.5, 0, -0.5), (0.5, 1, 0.5)))}, draw.picture(src / "crate.png", (150, 100, 50)))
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


def _write_interior(src: Path, name: str) -> None:
    save_json(src / "interior.json", {
        "name": f"{name}_house", "at": [SPOT[0] - 30, SPOT[1] - 4, SPOT[2] + 0.05], "heading": 0, "height": 3,
        "materials": {"wall": "plaster #8a9a86", "floor": "wood_floor"},
        "rooms": {"front": {"at": [0, 0], "size": [6, 6]}, "back": {"at": [6, 0], "size": [5, 6], "wall": "brick"}},
        "openings": [{"type": "door", "from": "front", "to": "outside", "side": "south"}, {"type": "arch", "from": "front", "to": "back"},
                     {"type": "window", "from": "back", "to": "outside", "side": "south"}]})


def _interior(d: Path, src: Path, name: str) -> Path:
    _write_interior(src, name)
    _forge("map", "mlo", src / "interior.json", "--out", d / "map")
    return d / "map"  # one resource has one _manifest.ymf, and the map commands keep it together


def _seamless(d: Path, src: Path, name: str) -> Path:
    """A shop behind a wall of the game in the south of the city."""
    wall = _forge("map", "open", *OPENED, "--name", f"{name}_open", "--edition", "legacy", "--out", d / "map")["wall"]
    (x, y, z), turn = wall["at"], math.radians(wall["door_looks"])
    step = [(x - math.sin(turn) * far, y + math.cos(turn) * far, z + 1.0) for far in (1.8, -1.8)]       # before the door and behind it
    save_json(src / DOORS, {f"{name}_open": [[round(v, 3) for v in p] for p in step]})
    return d / "map"


def _instanced(d: Path, src: Path, name: str) -> Path:
    if not (src / "interior.json").is_file():
        _write_interior(src, name)
    room = src / "room.json"
    save_json(room, {**json.loads((src / "interior.json").read_text(encoding="utf-8")), "name": f"{name}_room"})
    _forge("map", "place", room, SPOT[0], SPOT[1] - 31, SPOT[2], "--instance", "--name", f"{name}_room", "--edition", "legacy", "--out", d / "map")
    return d / "map"


def _clothing(d: Path, src: Path, name: str) -> Path:
    vest = draw.girdle([(0.98, 0.165, 0.145), (1.08, 0.16, 0.14), (1.18, 0.165, 0.145), (1.28, 0.17, 0.15), (1.34, 0.165, 0.15)])
    draw.obj(src / "vest.obj", {"vest": vest}, draw.picture(src / "vest.png", (40, 90, 160)))
    for ped in ("male", "female"):
        _forge("clothing", "model", src / "vest.obj", "--slot", "vests", "--ped", ped, "--move", "0,0,-0.04", "--out", d / "loose", "--no-picture")
    _forge("clothing", "build", d / "loose", "--name", f"{name}_wear", "--out", d / "clothing")
    return d / "clothing"


def _tattoo(d: Path, src: Path, name: str) -> Path:
    _forge(
        "tattoo", "build", draw.picture(src / "arrow@chest.png", (20, 20, 20), clear=True), "--name", f"{name}_ink", "--out", d / "tattoo", "--no-picture"
    )
    return d / "tattoo"


def _weapon(d: Path, src: Path, name: str) -> Path:
    gun = {
        "slide": draw.boxes(
            ((-0.012, 0.0, -0.12), (0.012, 0.03, 0.09)),
            ((-0.003, 0.03, -0.115), (0.003, 0.036, -0.105)),
            ((-0.008, 0.03, 0.075), (0.008, 0.036, 0.085)),
        ),
        "grip": draw.boxes(((-0.012, -0.1, 0.04), (0.012, 0.0, 0.085)), ((-0.006, -0.03, -0.01), (0.006, -0.024, 0.04))),
    }
    draw.obj(src / "gun.obj", gun, draw.picture(src / "gun.png", (200, 160, 40)))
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
    _forge("audio", "sounds", draw.bell(src / "bell.wav"), "--out", d / f"{name}_audio")
    replace_retry(d / f"{name}_audio", d / "sound")
    return d / "sound"


def _anim(d: Path, src: Path, name: str) -> Path:
    _forge("anim", "convert", draw.wave_bvh(src / "wave.bvh"), "--dict", f"{name}@anims", "--out", d / "anim")
    return d / "anim"


# type: (builder, components it needs, what it proves)
PARTS = {
    "map": (_map, ("rage", "blender", "texconv"), "a crate that falls and can be pushed, and a map that places three"),
    "car": (_car, ("rage", "blender", "texconv"), "a vehicle with model, handling, colours and name"),
    "parts": (_parts, ("rage", "blender", "texconv"), "a wing and skirts of that car in the tuning menu"),
    "siren": (_siren, ("rage", "blender", "texconv", "ffmpeg"), "two siren tones of that car"),
    "interior": (_interior, ("rage", "blender", "texconv"), "two rooms, a door, a passage and a window"),
    "seamless": (_seamless, ("rage", "blender", "texconv", "gamedata"), "a shop behind a wall of the game, entered on foot from the street"),
    "instanced": (_instanced, ("rage", "blender", "texconv"), "the same rooms under the map, as an instance"),
    "clothing": (_clothing, ("rage", "blender", "texconv"), "a vest for the male and the female ped in an own collection"),
    "tattoo": (_tattoo, ("rage", "texconv"), "a tattoo on the chest"),
    "weapon": (_weapon, ("rage", "blender", "texconv"), "a pistol with an own model"),
    "sound": (_sound, ("rage", "ffmpeg"), "a bell in an own sound bank"),
    "radio": (_radio, ("rage", "ffmpeg"), "a station on the radio wheel"),
    "anim": (_anim, ("rage", "blender"), "an animation from a motion capture file"),
    "page": (None, (), "a page over the game, which also takes the pictures"),
}
OPENED = (465.2, -1879.4, 26)                   # before a blank wall that `map open` can cut
DOORS = "doors.json"
NOT_MADE = {
    "effect": "the forge changes particle effects and draws none: fivemforge particle copy, then fivemforge probe make on that resource",
    "ped": "the forge packs peds and models none: fivemforge ped new, then fivemforge probe make on that resource",
}
ENHANCED = dict.fromkeys(("interior", "seamless", "instanced"), "a new interior crashes the client of FiveM for GTAV Enhanced (github.com/citizenfx/rfc/discussions/457)")
# the texts of a car and a weapon, the bank of a siren, the stations of a radio; the other scripts of the parts have nothing to do here
KEEP = re.compile(r"(^|/)(names|sirenbank)\.lua$|^data/radio\.lua$")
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
        keep = [e.value for e in m.meta.get("client_script", []) if KEEP.search(e.value) or part == "radio"]
        scripts += [moved(v) for v in keep]
        is_map = is_map or bool(m.meta.get("this_is_a_map"))
        used = [
            f
            for f in Resource(folder).files
            if f.startswith("stream/") or f == SAYS or f in keep or f.endswith((".meta", ".xml", ".rel", ".awc", ".ymt", ".dat"))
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
            f"1. On a test server with up to 10 slots: copy this folder to `resources/`, add `ensure {name}`, join.",
            f"   Or without a server and a key, for what lies in `stream/`: copy it to `FiveM.app/usermaps/resources/{name}`, start "
            f"`FiveM.exe +set moo 31337`, wait for the menu, press F8, type `localGame {name}`.",
        ]
    else:
        ways = [f"1. On a test server for GTAV Enhanced with up to 10 slots: copy this folder to `resources/`, add `ensure {name}`, join."]
    rows = [
        f"- [ ] {e['kind']} `{e['name']}`" + (f" ({'male' if '_m_' in e['model'] else 'female'})" if e.get("model") else "") + f": {e['look']}"
        for e in asked
    ]
    return "\n".join(
        [
            "# Fifteen minutes in the game",
            "",
            *ways,
            f"2. Hands off for about five minutes: the probe loads {len(entries)} assets one after another, measures them and, on a test server, "
            "takes a picture of each. The text at the top says which. It walks, drives and listens to the radio by itself.",
            "3. Then it shows them one by one. Answer with **Y** or **N**. **Delete** ends the questions, "
            "`/probe look` asks them again, `/probe` does everything again.",
            f"4. On the PC: `fivemforge probe read --out report` (without a server), or `fivemforge probe read <server>/resources/{name} --out report`. "
            "That writes a page with everything, and from then on the forge says which kinds of assets it has seen working.",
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


def _name(out: Path, only: list[str] | None, force: bool) -> str:
    """The prefix of every model, when the folder and the wishes are good."""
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
    return name


def _make_all(only: list[str] | None, edition: str, d: Path, name: str, parts: dict, left: dict) -> None:
    for part, (make, needs, _) in PARTS.items():
        if only and part not in only:
            continue
        missing = [c for c in needs if not COMPONENTS[c].probe().get("ready")]
        if edition == "enhanced" and part in ENHANCED:
            left[part] = ENHANCED[part]
        elif make is None:
            continue
        elif missing:
            left[part] = f"needs fivemforge setup {' '.join(missing)}"
        else:
            try:
                parts[part] = make(d / "made", d / "src", name)
            except (ForgeError, OSError) as e:
                left[part] = f"was not built: {e}"


def build(out, only: list[str] | None = None, edition: str = "legacy", force: bool = False) -> dict:
    out = Path(out)
    name = _name(out, only, force)
    load()
    if only and set(only) & {"parts", "siren"}:
        only = ["car", *only]
    left, parts = {} if only else dict(NOT_MADE), {}
    before = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="forge-golden-") as tmp:
        d = Path(tmp).resolve()
        (d / "src").mkdir()
        os.chdir(d)  # some commands put a picture for the eye into the current folder
        try:
            _make_all(only, edition, d, name, parts, left)
        finally:
            os.chdir(before)
        if not parts and only != ["page"]:
            raise ForgeError(
                "not one sample could be built", "; ".join(f"{k}: {v}" for k, v in left.items() if k in PARTS)[:600], next="fivemforge doctor"
            )
        done = d / "done" / out.resolve().name
        _join(list(dict.fromkeys(parts.values())), done)
        if edition == "enhanced":
            _forge("asset", "convert", done, "--to", "enhanced")
        entries, notes = probe.assets(Resource(done))
        doors = load_json(d / "src" / DOORS) if (d / "src" / DOORS).is_file() else {}
        for e in entries:
            if e["name"] in doors:
                e["through"] = doors[e["name"]]
        if not only or "page" in only:
            entries.append({"kind": "page", "name": done.name, "look": probe.LOOK["page"]})
            parts["page"] = done
        probe.add(done, entries, {"what": "golden", "forge": __version__, "edition": edition})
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
