"""Between a 3D model and the game: build a car's yft, _hi and ytd through Blender, prove what was written, draw it, edit texture dictionaries.

look = inspect("car.glb", {...})                    # what each object would become, nothing is written
made = build("car.glb", "mycar", stream, {...})     # file None = the generated car
picture(yft, "mycar.png")
"""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

from .. import blend, pictures, rage
from ..maps.drawable import Texture, dictionary_xml
from ..util import ForgeError, write_text
from . import data, model

MESHES = (".glb", ".gltf", ".fbx", ".obj", ".ply", ".stl", ".blend")
OPTIONS = ("kind", "forward", "up", "length", "parts", "paint", "paint2", "dials", "triangles", "texture", "directx", "lightbar", "plan")
KINDS = {
    "VEHICLE_TYPE_CAR": "car",
    "VEHICLE_TYPE_BIKE": "bike",
    "VEHICLE_TYPE_TRAILER": "trailer",
    "VEHICLE_TYPE_BOAT": "boat",
}  # that a mesh can become


def _job(file, name: str, out: Path, options: dict, **more) -> dict:
    if file is not None:
        file = Path(file)
        if not file.is_file():
            raise ForgeError(f"no file {file}", "check the path")
        if file.suffix.lower() not in MESHES:
            raise ForgeError(f"{file.name}: not a mesh the forge reads", f"use {', '.join(MESHES)}, or a finished .yft")
    texture, triangles = options.get("texture") or 1024, options.get("triangles") or 120000
    if texture not in (256, 512, 1024, 2048):
        raise ForgeError(
            f"texture size {texture}: use 256, 512, 1024 or 2048", "1024 is right for most cars; the game keeps the whole dictionary in memory"
        )
    if not 2000 <= triangles <= 400000:
        raise ForgeError(f"triangles {triangles}: use 2000 to 400000", "the game's own cars have 40000 to 150000 at close range")
    try:
        return blend.run(
            "vehicle_build.py",
            {
                **{k: v for k, v in options.items() if k in OPTIONS and v},
                "file": str(file.resolve()) if file else None,
                "name": name,
                "out": str(out),
                "skeletons": data.table("skeleton")["kinds"],
                "look": data.table("look"),
                "dials": data.dials(options.get("dials")),
                "plan": data.plan(options.get("plan")) if file is None else None,
                "texture": texture,
                "triangles": triangles,
                **more,
            },
            timeout=1800,
        )
    except ForgeError as e:
        m = re.fullmatch(
            r"vehicle_build\.py: ValueError: (.*)", str(e), re.S
        )  # what the builder says about the input; anything else is a bug and keeps its trace
        if not m:
            raise
        what, dot, rest = m[1].partition(". ")
        raise ForgeError(what, rest or "see what the file has: fivemforge vehicle model <file>") from None


def inspect(file, options: dict | None = None) -> dict:
    with tempfile.TemporaryDirectory(prefix="forge-car-") as td:
        return _job(file, "car", Path(td), options or {}, inspect=True)


def numbered(file, target: Path, options: dict | None = None, force: bool = False) -> dict:
    """A picture with a number on every part of the model, and what the forge takes each of them for."""
    target = picture_file(Path(target), force)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="forge-car-") as td:
        out = _job(file, "car", Path(td), options or {}, pieces=str(target.resolve()))
    pictures.sign(target)
    return out


def encoding(name: str, row: dict) -> str:
    """The format of a texture Blender wrote. What the game draws into itself (gauges) has to be uncompressed: the client refuses it otherwise."""
    if name.lower().startswith("script_rt_"):
        return "RGBA"
    return "BC5" if row["normal"] else "BC3" if row["alpha"] else "BC1"


def to_bin(xml: Path, out: Path, tex=None) -> None:
    r = rage.to_bin(xml, out, **({"tex": tex} if tex else {}))
    if r.get("not_imported"):
        raise ForgeError(f"{out.name}: fields were lost: {', '.join(map(str, r['not_imported'][:6]))}", "report it: a forge bug", code=3)


def build(file, name: str, stream: Path, options: dict | None = None) -> dict:
    """Write <name>.yft, <name>_hi.yft and <name>.ytd into `stream`, read them back and compare with what Blender made."""
    with tempfile.TemporaryDirectory(prefix="forge-car-") as t:
        td = Path(t)
        made = _job(file, name, td, options or {})
        wanted = {f"{name}.yft.xml", f"{name}_hi.yft.xml"}
        if not wanted <= set(made["files"]):
            raise ForgeError(
                f"{name}: Sollumz did not export {', '.join(sorted(wanted - set(made['files'])))}",
                "\n".join(made.get("blender_warnings", [])) or "report it: a forge bug",
                code=3,
            )
        dds = []
        for tex, row in sorted(made["textures"].items()):
            dds.append(Texture(tex, rage.dds(td / row["file"], td / name, fmt=encoding(tex, row), name=tex)))
        write_text(td / f"{name}.ytd.xml", dictionary_xml(dds))
        stream.mkdir(parents=True, exist_ok=True)
        to_bin(td / f"{name}.ytd.xml", stream / f"{name}.ytd")
        for x in sorted(wanted):
            rage.draw_masks(td / x)
            to_bin(td / x, stream / x.removesuffix(".xml"))
    main, close = model.read(stream / f"{name}.yft"), model.read(stream / f"{name}_hi.yft")
    ytd = model.textures(stream / f"{name}.ytd")
    differs = compare(made, main, close, ytd)
    if differs:
        raise ForgeError(f"{name}: the files read back differently from what was built: {'; '.join(differs[:5])}", "report it: a forge bug", code=3)
    out = {
        "files": [f"{name}.yft", f"{name}_hi.yft", f"{name}.ytd"],
        "decided": made["decided"],
        "parts": made["parts"],
        "wheel": made.get("wheel"),
        "dials": data.dials(options["dials"])["style"] if "gauges" in made["decided"] else None,
        "read_back": {"bones": len(main.bones), "physics_parts": len(main.children), "triangles": made["lods"], "textures": len(ytd), "same": True},
        "outline": made["outline"],
    }
    if thin := made.get("thinned"):
        more = thin.pop("whole_with")
        out["read_back"]["thinned"] = {**thin, "nothing_lost_with": f"--triangles {more}"} if more <= 400000 else thin
    log = [w for w in made.get("blender_warnings", []) if "PyMateria" not in w]
    if made["notes"] or log:
        out["notes"] = made["notes"] + log[:5]
    return out


def compare(made: dict, main: model.Model, close: model.Model, ytd: dict) -> list[str]:
    out = []
    if len(main.bones) != made["bones"]:
        out.append(f"{len(main.bones)} bones instead of {made['bones']}")
    for lod, count in made["lods"].items():
        got = (close.lods.get("high") if lod == "hi" else main.lods.get({"very_low": "verylow"}.get(lod, lod)) or main.lods.get(lod)) or {}
        if abs(got.get("triangles", 0) - count) > max(4, count * 0.01):
            out.append(f"{lod}: {got.get('triangles', 0)} triangles instead of {count}")
    lost = set(made["textures"]) - set(ytd)
    if lost:
        out.append(f"textures missing: {', '.join(sorted(lost))}")
    if not main.glass and any(p.startswith(("window_", "windscreen")) for p in made["parts"]):
        out.append("no breakable window")
    bare = [s["name"] for s in main.shaders if not any(k.lower().startswith(("diffuse", "platebg")) for k in s["textures"])]
    if bare:
        out.append(f"materials without a texture: {', '.join(bare)}")
    if main.lost_colour:
        out.append("vertex colours are missing")
    return out


def picture_file(target: Path, force: bool = False) -> Path:
    if target.suffix.lower() != ".png":
        raise ForgeError(f"{target.name}: the picture is a .png", f"--picture {target.stem or 'car'}.png")
    return pictures.claim(target, force)


def picture(
    yft: Path, target: Path, livery: str = "", force: bool = False, parts: list[tuple[Path, str]] = (), hide: list[str] = (), ytd: Path | None = None
) -> Path:
    """Draw a vehicle from its binary files: what is in the picture is what the game gets. `livery` = texture to show instead of the first,
    `parts` = tuning parts with the bone each hangs on, `hide` = the bones they switch off."""
    yft, target = Path(yft), picture_file(Path(target), force)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="forge-view-") as t:
        td = Path(t)
        name = yft.stem
        for x in (yft, yft.with_name(f"{name}_hi.yft")):
            if x.is_file():
                rage.to_xml(x, td / f"{x.name}.xml", tex=td)
        for part, _ in parts:
            rage.to_xml(part, td / f"{part.name}.xml", tex=td)
        ytd = ytd or yft.with_name(f"{name}.ytd")
        for folder in (td / name, td / f"{name}_hi", *(td / p.stem for p, _ in parts)) if ytd.is_file() else ():  # where Sollumz looks for textures
            rage.get_textures(ytd, folder)
            shown = re.sub(r"[0-9]+$", "1", livery)
            if livery != shown:
                shutil.copyfile(folder / f"{livery}.dds", folder / f"{shown}.dds")
        job = {"folder": str(td), "name": name, "picture": str(target.resolve()), "hide": list(hide)}
        blend.run("vehicle_view.py", {**job, "parts": [[p.stem, bone] for p, bone in parts]})
    if target.is_file():
        pictures.sign(target)
    return target


def add_textures(ytd: Path, images: dict[str, Path], fmt: str = "BC1", size: tuple[int, int] | None = None) -> dict:
    """Put images into a dictionary (made when it does not exist), everything else in it stays, read it back."""
    with tempfile.TemporaryDirectory(prefix="forge-ytd-") as t:
        td, fresh = Path(t), Path(t) / ytd.name
        for name, image in images.items():
            rage.dds(image, td / "dds", fmt=fmt, size=size, name=name)
        before = set(model.textures(ytd)) if ytd.is_file() else set()
        rage.set_textures(ytd if ytd.is_file() else None, fresh, td / "dds")
        got = model.textures(fresh)
        lost = (before | set(images)) - set(got)
        if lost:
            raise ForgeError(f"{ytd.name}: textures were lost: {', '.join(sorted(lost)[:6])}", "report it: a forge bug", code=3)
        ytd.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(fresh, ytd)
    return got
