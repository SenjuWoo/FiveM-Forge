"""Pictures of a model, a collision file or an MLO without the game.

The converter writes CodeWalker XML, Sollumz imports it into Blender, Blender's Workbench draws it: the same path a modeller uses, so
what is missing here is missing in the file. Light, shader effects and streaming distances are the game's own and do not show.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from .. import blend, pictures, rage
from ..maps import models
from ..resources import Resource, is_resource
from ..util import ForgeError, clip
from . import game_files, inspect, is_twin, quoted

MODELS = (".ydr", ".ydd", ".yft")


def neighbours(path: Path) -> list[Path]:
    """The game files a model can draw on: its resource, or its own folder."""
    home = next((d for d in path.parents if is_resource(d)), None)
    if home:
        return [home / f for f in Resource(home).files if is_twin(Path(f)) == is_twin(path.relative_to(home))]
    return [f for f in path.parent.iterdir() if f.is_file()]


def view(path: Path, out: Path, size: int = 640, force: bool = False) -> dict:
    if not path.exists():
        raise ForgeError(f"no such file: {path}", "check the path")
    if path.is_dir():
        _, found = game_files(path, set(MODELS) | {".ytyp", ".ybn"})
        names = [f.name for f in found][:12]
        raise ForgeError(
            f"view draws one file at a time, {path.name} is a folder",
            f"it holds {', '.join(names) or 'no model'}",
            next=f"fivemforge asset view {quoted(found[0])}" if found else "",
        )
    kind = path.name.lower().removesuffix(".xml").rpartition(".")[2]
    if "." + kind not in (*MODELS, ".ybn", ".ytyp"):
        raise ForgeError(f"view draws ydr, ydd, yft, ybn and the MLO in a ytyp, not .{kind}", "for a .ytd: fivemforge texture extract <file> --png")
    size = max(200, min(size, 1600))
    sheet = pictures.claim(out / f"{path.name.split('.')[0]}_{kind}.png", force)
    around = neighbours(path)
    with tempfile.TemporaryDirectory(prefix="forge-view-") as td:
        tmp = Path(td)
        job = _mlo(path, around) if kind == "ytyp" else {"files": [path], "collision": _collision(path, around, kind), "mlo": None}
        parts = [*job["files"], *job["collision"]]
        rows = inspect(parts)
        for part, r in zip(parts, rows):
            if not r.get("ok") or r.get("kind"):
                raise refused(r.get("error") or f"{part.name} is {r['kind']}", part)
        named = lambda f: f.name.lower().removesuffix(".xml").replace("_hi.yft", ".yft") + ".xml"  # noqa: E731  Sollumz wants the base name
        for f in [*job["files"], *job["collision"]]:
            name = named(f)
            if f.suffix.lower() == ".xml":
                (tmp / name).write_bytes(f.read_bytes())
            else:
                rage.to_xml(f, tmp / name, tex=tmp)
        textures = _textures(rows, around, tmp)
        out.mkdir(parents=True, exist_ok=True)
        r = blend.run(
            "render.py",
            {
                "folder": str(tmp),
                "files": [named(f) for f in job["files"]],
                "collision": [named(f) for f in job["collision"]],
                "mlo": job["mlo"],
                "textures": textures["files"],
                "out": str(sheet),
                "size": size,
                "columns": 4,
                "looks_back": kind == "ydr"
                or any(x["shader"].startswith("ped") for r in rows for m in r.get("models") or [] for x in m["materials"]),
            },
        )
    out_ = {"picture": pictures.sign(sheet), "tiles": r["tiles"], "columns": r["columns"], "size_m": r["size"]}
    out_ |= {k: r[k] for k in ("triangles", "entities", "note") if r.get(k)}
    if kind == "ytyp":
        out_["mlo"] = job["name"]
        if r["drawn_as_boxes"]:
            out_["drawn_as_boxes"] = clip(
                [f"{n} x{c}" if c > 1 else n for n, c in sorted(r["drawn_as_boxes"].items())], 12, "props of the game: only their size is known here"
            )
        own = [n for n in r["without_model"] if models.known(n)]
        lost = [n for n in r["without_model"] if not models.known(n)]
        if own:
            out_["not_drawn"] = f"{len(own)} models of the game itself: neither their mesh nor their size is known here"
        if lost:
            out_["model_missing"] = clip(lost, 12, "neither in this resource nor in the game")
    missing = sorted(set(textures["missing"]))
    if missing:
        out_["textures_not_found"] = clip(missing, 12, "they come from the game or another resource; those surfaces are plain grey")
    notes = [w for w in r.get("blender_warnings", []) if "texture" not in w.lower()]
    if notes:
        out_["sollumz_says"] = notes[:5]
    out_["not_shown"] = "light, shader effects, streaming distance: only the game shows them"
    if kind == "yft":
        out_["not_shown"] += ". A car has one wheel here, the game puts it in every place: fivemforge vehicle model <resource> --picture car.png"
    out_["next"] = "open the picture and look at every tile"
    return out_


def refused(why: str, path) -> ForgeError:
    fix = "it was made for Red Dead Redemption 2: get the GTA V version" if "RSC8" in why else "asset check says more about the file"
    return ForgeError(why, fix, next=f"fivemforge asset check {quoted(path)}")


def _collision(path: Path, around: list[Path], kind: str) -> list[Path]:
    """A .ybn with the model's name, when the collision is not embedded."""
    if kind == "ybn":
        return []
    return [f for f in around if f.suffix.lower() == ".ybn" and f.stem.lower() == path.name.split(".")[0].lower()][:1]


def _textures(rows: list[dict], around: list[Path], tmp: Path) -> dict:
    """Every picture the materials name: embedded ones are in tmp already, others come out of the .ytd files next to the model."""
    wanted = {t.lower() for r in rows for m in r.get("models") or [] for x in m["materials"] for t in x["external"]}
    ytds = [f for f in around if f.suffix.lower() == ".ytd"]
    if wanted and ytds:
        for f, r in zip(ytds, inspect(ytds)):
            here = [t["name"] for t in r.get("textures") or [] if (t["name"] or "").lower() in wanted]
            if here:
                rage.get_textures(f, tmp / "shared", here)
                wanted -= {t.lower() for t in here}
    files = {f.stem.lower(): str(f) for f in tmp.rglob("*.dds")}
    return {"files": files, "missing": wanted}


def _mlo(path: Path, around: list[Path]) -> dict:
    row = inspect([path], around)[0]
    if not row.get("ok"):
        raise refused(f"{path.name}: {row['error']}", path)
    x = next((x for x in row.get("archetypes") or [] if x["rooms"] is not None), None)
    if not x:
        names = [a["name"] for a in row.get("archetypes") or []]
        raise ForgeError(f"{path.name} describes no interior", f"it lists {', '.join(names[:8])}: view their .ydr or .yft")
    by_name = {f.stem.lower(): f for f in around if f.suffix.lower() in (".ydr", ".yft")}
    entities, files = [], {}
    for e in [*x["entities"], *(e for s in x["entity_sets"] or [] for e in s["entities"])]:
        name = e["archetype"].lower()
        known = models.find(name)
        entities.append(
            {
                "name": e["archetype"],
                "position": e["position"],
                "rotation": e["rotation"],
                "scale": e["scale"],
                "box": [known["lo"], known["hi"]] if known else None,
            }
        )
        if name in by_name:
            files[name] = by_name[name]
    rooms = []
    for i, r in enumerate(x["rooms"]):
        points = [x["entities"][k]["position"] for k in r["objects"] if k < len(x["entities"])] + [
            c[:3] for p in x["portals"] if i in (p["from"], p["to"]) for c in p["corners"]
        ]
        if i and points:
            rooms.append({"name": r["name"], "box": _space(r["box"], points)})
    physics = (x["physics_dictionary"] or x["name"]).lower()
    solid = [f for f in around if f.suffix.lower() == ".ybn" and f.stem.lower() == physics][:1]
    return {
        "name": x["name"],
        "files": list(files.values()),
        "collision": solid,
        "mlo": {"entities": entities, "rooms": rooms, "portals": x["portals"]},
    }


def _space(box: list, points: list) -> list:
    """Where a room is. Its box in the file is often useless, in the game's own interiors too: then its entities and portals tell."""
    inside = sum(all(lo - 0.5 <= v <= hi + 0.5 for v, lo, hi in zip(p, *box)) for p in points)
    return box if inside * 4 >= len(points) * 3 else [[min(v) for v in zip(*points)], [max(v) for v in zip(*points)]]
