"""Create a character, head or freemode appearance. Build and inspect it before publishing any files."""
from __future__ import annotations

import json
import math
import re
import shutil
import struct
import tempfile
from pathlib import Path

from .. import reload, vanilla
from ..util import ForgeError, replace_retry, save_json
from . import appearance, model, pack, ped_catalog

GUIDE = "fivemforge guide ped-create"
MAX_TRIANGLES = 250_000  # input budget, before the clothing importer generates the game LODs


def _glb(path: Path) -> None:
    """Reject multi-object and oversized input before starting Blender. Check the imported scene again there."""
    if path.suffix.lower() != ".glb":
        raise ForgeError("ped from needs a .glb", "export a single standing mesh as binary glTF with textures embedded", next=GUIDE)
    try:
        with path.open("rb") as f:
            magic, version, size, length, kind = struct.unpack("<4sIII4s", f.read(20))
            if (magic, version, kind) != (b"glTF", 2, b"JSON") or size != path.stat().st_size or length > min(size - 20, 16_777_216):
                raise ValueError("invalid GLB 2 header or oversized metadata")
            doc = json.loads(f.read(length))
        instances = [node["mesh"] for node in doc["nodes"] if "mesh" in node]
        if len(instances) != 1:
            raise ForgeError(f"{len(instances)} mesh objects in {path.name}", "join the body into a single mesh in Blender and export it again")
        for entry in [*doc.get("buffers", []), *doc.get("images", [])]:
            if "uri" in entry and not entry["uri"].startswith("data:"):
                raise ForgeError("the GLB references an external file", "embed buffers and textures in one binary glTF")
        triangles = 0
        for prim in doc["meshes"][instances[0]]["primitives"]:
            accessor = prim["indices"] if "indices" in prim else prim["attributes"]["POSITION"]
            count = doc["accessors"][accessor]["count"]
            if type(count) is not int or count < 3 or prim.get("mode", 4) not in (4, 5, 6):
                raise ValueError("expected triangle faces")
            triangles += count // 3 if prim.get("mode", 4) == 4 else count - 2
        if not triangles:
            raise ValueError("empty mesh")
    except (OSError, AttributeError, KeyError, IndexError, TypeError, ValueError, struct.error, RecursionError) as e:
        raise ForgeError(f"cannot read GLB {path.name}: {e}", "export a single textured mesh as binary glTF 2.0", next=GUIDE) from None
    if triangles > MAX_TRIANGLES:
        raise ForgeError(f"{triangles:,} triangles in {path.name}", f"reduce to {MAX_TRIANGLES:,} or fewer before import, preserving the UVs")


def _name(name: str | None) -> str:
    if not name or not re.fullmatch(r"[a-z][a-z0-9_]{1,40}", name) or name.endswith("_p") or re.fullmatch(r"con|prn|nul|aux|(?:com|lpt)[1-9]", name):
        raise ForgeError("choose a model name", "use 2 to 41 lowercase letters, numbers or underscores, starting with a letter, not ending in _p")
    if ped_catalog.is_known_ped(name) or (vanilla.ready() and vanilla.file(name, "yft")):
        raise ForgeError(f"{name} is already a game model", "choose a unique add-on name so it does not replace an existing model")
    return name


def _options(a) -> dict:
    try:
        move = tuple(float(x) for x in a.move.split(",")) if a.move else (0.0, 0.0, 0.0)
        if len(move) != 3 or not all(math.isfinite(v) for v in move):
            raise ValueError
    except ValueError:
        raise ForgeError("invalid --move", "give three finite metre offsets, for example --move 0,0,-0.02") from None
    if not math.isfinite(a.scale) or a.scale <= 0:
        raise ForgeError("invalid --scale", "use a positive finite multiplier")
    size = a.size if a.size is not None else 1024
    if size < 4 or size > 2048 or size & (size - 1):
        raise ForgeError("invalid --size", "use a power of two from 4 to 2048")
    model.turns(a.turn)
    reference = Path(a.weights_from) if a.weights_from else None
    if reference and (not reference.is_file() or reference.suffix.lower() != ".ydd"):
        raise ForgeError(f"invalid --weights-from {reference}", "supply a skinned freemode .ydd")
    return dict(scale=a.scale, move=move, turn=a.turn, weights_from=reference, size=size,
                fmt=a.format.upper() if a.format != "auto" else "auto")


def _compose(a, source: Path, stage: Path) -> dict:
    if a.payload_only and a.bake:
        raise ForgeError("--payload-only and --bake cannot be combined", "drop --payload-only to resolve the files and build a ped")
    if a.payload_only:
        data, parts, notes = appearance.payload(source), [], ["No pack files, game assets or tattoo overlays were checked."]
    else:
        data, parts, notes = appearance.resolve(source)
    target, helper = stage / "appearance.json", stage / "apply.lua"
    save_json(target, data)
    shutil.copyfile(Path(__file__).with_name("apply.lua"), helper)
    result = {"model": data["model"], "appearance": str(target), "helper": str(helper), "notes": notes,
              "checked": "collection-local selections and built-in ranges", "next": [GUIDE]}
    if parts:
        from . import ped_files

        result["checked"] += ", actual selected drawables and textures"
        if a.bake:
            result["baked"] = ped_files.bake(parts, data["model"], _name(a.bake), stage / a.bake, a.edition)
            notes.append("The bake fixes the selected meshes and textures. Use the freemode payload for face blending, tints and tattoos.")
            result["next"] = result["baked"]["next"]
        result.update(ped_files.preview(parts, stage / "preview.png", data["model"]))
    return result


def _publish(stage: Path, out: Path, force: bool) -> None:
    """Swap an entire new tree, or only the corresponding generated files on an explicit rebuild."""
    if not out.exists():
        replace_retry(stage, out)
        return
    files = [p.relative_to(stage) for p in stage.rglob("*") if p.is_file()]
    for rel in files:
        dest = out / rel
        if out.resolve() not in dest.resolve().parents or dest.is_symlink() or (dest.exists() and (not force or not dest.is_file())):
            raise ForgeError(f"cannot replace {dest}", "choose a new --out folder")
    old = stage.parent / "old"
    written, moved = [], []
    try:
        for rel in files:
            dest = out / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                (old / rel).parent.mkdir(parents=True, exist_ok=True)
                replace_retry(dest, old / rel)
                moved.append(rel)
            replace_retry(stage / rel, dest)
            written.append(rel)
    except OSError:
        for rel in reversed(written):
            replace_retry(out / rel, stage / rel)
        for rel in reversed(moved):
            replace_retry(old / rel, out / rel)
        raise


def _paths(value, stage: Path, out: Path):
    if isinstance(value, dict):
        return {k: _paths(v, stage, out) for k, v in value.items()}
    if isinstance(value, list):
        return [_paths(v, stage, out) for v in value]
    return value.replace(str(stage), str(out)) if isinstance(value, str) else value


def create(a) -> dict:
    if len(a.what) != 1 or not a.out:
        raise ForgeError(f"ped {a.action} needs one input and --out <folder>", "choose a file and a separate output folder", next=GUIDE)
    source, out = Path(a.what[0]), Path(a.out)
    if not source.is_file():
        raise ForgeError(f"no file {source}", "check the path", next=GUIDE)
    if a.action != "compose" and (a.bake or a.payload_only):
        raise ForgeError("--bake and --payload-only belong to ped compose", "omit them", next=GUIDE)
    if a.edition != "legacy" and a.action != "from" and not a.bake:
        raise ForgeError("--edition applies to packed ped resources", "use ped from or ped compose --bake for a packed resource")
    if a.action == "head" and not a.ped:
        raise ForgeError("ped head needs --ped", "choose --ped male or --ped female", next=GUIDE)
    if a.action == "from" and (not a.name or a.gender not in ("male", "female")):
        raise ForgeError("ped from needs --name and --gender", "supply a unique model name and --gender male or --gender female", next=GUIDE)
    if out.is_symlink() or (out.exists() and not out.is_dir()):
        raise ForgeError(f"not an output directory: {out}", "use a separate folder")
    options = _options(a) if a.action != "compose" else {}
    inputs = [source, *([a.weights_from] if a.weights_from else [])]
    if out.resolve() in [Path.cwd().resolve(), *Path.cwd().resolve().parents]:
        raise ForgeError("output would overwrite the working directory", "use a separate --out folder")
    pack.check_out(out, inputs, a.force, ".ped-build")
    if a.action == "from":
        _glb(source)
        _name(a.name)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".forge-ped-", dir=out.parent, ignore_cleanup_errors=True) as td:
        stage = Path(td).resolve() / "new"
        stage.mkdir()
        save_json(stage / ".ped-build", {"tool": "fivemforge", "action": a.action})
        if a.action == "head":
            from . import head

            report = head.make(source, a.ped, stage, name=a.name or "custom_head", **options)
            report["next"] = [f'fivemforge ped compose "{report["spec"]}" --out look', f'fivemforge clothing check "{report["resource"]}"']
        elif a.action == "from":
            from . import ped_files

            report = ped_files.from_mesh(source, a.name, a.gender, stage, a.edition, a.pose, **options)
        else:
            report = _compose(a, source, stage)
        _publish(stage, out, a.force)
    result = _paths(report, stage, out)
    if a.action == "from" or a.bake:
        result.update(reload.note("ped", edition=a.edition))
    if a.action == "from":
        result["next"] = [*result.get("next", []), f"ensure {out.name} in server.cfg"]
    return {"ok": True, **result, "not_checked": "client loading, animation, clipping and appearance effects in the game"}
