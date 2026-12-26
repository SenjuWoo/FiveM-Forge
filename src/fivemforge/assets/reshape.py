"""Change the geometry of models and collisions with a script, in Blender without a window: open, run, export, compare."""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from .. import blend, rage
from ..util import ForgeError
from . import inspect

KINDS = (".ydr", ".ybn")


def _facts(r: dict) -> dict:
    """What a change of shape must not lose without a word."""
    out: dict = {}
    for m in r.get("models") or []:
        out |= {"materials": sorted(x["shader"] for x in m["materials"]), "lights": len(m["lights"]),
                "bones": m["bones"] if isinstance(m["bones"], int) else len(m["bones"] or []),
                "textures": sorted({t.lower() for x in m["materials"] for t in x["textures"].values() if t}), "levels": sorted(m["lods"]),
                "triangles": {k: v["triangles"] for k, v in m["lods"].items()}, "own_collision": bool(m["collision"])}
    c = r.get("collision")
    if c:
        out |= {"polygons": c["polygons"], "surfaces": sorted(map(str, c["materials"]))}
    return out


def places(files: list[Path]) -> tuple[dict, list[str]]:
    """Where the interior beside the files puts each model, so that a script can count in the coordinates of the interior."""
    from ..maps import geo, meta
    spots: dict[int, list] = {}
    for p in sorted({t for f in files for t in f.parent.glob("*.ytyp")}):
        try:
            m = meta.load(p)
        except ForgeError:
            continue  # locked or damaged: the models then keep their own origin
        for a in m["archetypes"]:
            for e in a.get("entities", []) if a["_type"] == "CMloArchetypeDef" else []:
                spots.setdefault(meta.name_hash(e["archetypeName"]), []).append((e["position"], geo.world(e["rotation"]), e["scaleXY"], e["scaleZ"]))
    out, notes = {}, []
    for f in files:
        rows = spots.get(meta.name_hash(f.stem.lower()), []) if f.suffix.lower() == ".ydr" else []
        if len(rows) == 1:
            out[f"{f.name}.xml"] = rows[0]
        elif rows:
            notes.append(f"{f.name} stands in {len(rows)} places: its coordinates are its own, and a change shows in all of them")
    return out, notes


def run(paths, script, out, force: bool = False) -> dict:
    files: list[Path] = []
    for p in map(Path, paths):
        found = [p] if p.is_file() else sorted(f for f in p.rglob("*") if f.suffix.lower() in KINDS and "stream_enhanced" not in f.parts)
        files += [f for f in found if f not in files]
    if not files or any(f.suffix.lower() not in KINDS or not f.is_file() for f in files):
        raise ForgeError("asset script opens .ydr and .ybn files", "name the files, or a folder that holds them")
    names = [f.name.lower() for f in files]
    if twice := next((n for n in names if names.count(n) > 1), ""):
        raise ForgeError(f"{twice} is there twice, and both would be written to the same place", "name one of the two folders")
    script, out = Path(script), Path(out)
    if not script.is_file():
        raise ForgeError(f"no script {script}", "a Python file, for example: cut([3.9, 1, 0], [4.3, 2.1, 2.2])", next="fivemforge guide mlo-edit")
    for f in files:
        if (out / f.name).exists() and not force:
            raise ForgeError(f"{out / f.name} exists already", "another --out, or --force; keep a backup or a git commit")
    before = inspect(files)
    spots, notes = places(files)
    for f, r in zip(files, before):
        if not r.get("ok") or r.get("kind"):
            raise ForgeError(f"{f.name}: {r.get('error') or r['kind']}", "a locked or damaged file cannot be opened")
    with tempfile.TemporaryDirectory(prefix="forge-shape-") as td:
        tmp = Path(td)
        (tmp / "in").mkdir()
        for f, plain in zip(files, rage.legacy_copies(files, tmp / "gen8")):
            rage.to_xml(plain, tmp / "in" / f"{f.name}.xml", tex=tmp / "in")
        answer = blend.run("reshape.py", {"folder": str(tmp / "in"), "files": [f"{f.name}.xml" for f in files], "script": str(script.resolve()),
                                          "places": spots, "out": str(tmp / "out")})
        made = []
        for f in files:
            xml = tmp / "out" / f"{f.name}.xml"
            if not xml.is_file():
                raise ForgeError(f"Sollumz did not export {f.name}", "; ".join(answer.get("blender_warnings", [])[:4]) or "did the script delete it?")
            if f.suffix.lower() == ".ydr":
                rage.draw_masks(xml)
                rage.plain_bounds(xml)
            r = rage.to_bin(xml, tmp / "new" / f.name, tex=tmp / "in")
            if r.get("not_imported"):
                raise ForgeError(f"{f.name}: the converter ignored {r['not_imported'][:3]}", "nothing was written")
            rage.like(f, tmp / "new" / f.name)
            made.append(tmp / "new" / f.name)
        rows = []
        for f, old, new in zip(files, before, inspect(made)):
            a, b = _facts(old), _facts(new)
            row = {"file": f.name, **{k: b[k] if a.get(k) == b[k] else [a.get(k), b[k]] for k in ("triangles", "polygons") if k in b}}
            other = {k: [a[k], b.get(k)] for k in a if k not in ("triangles", "polygons") and a[k] != b.get(k)}
            rows.append(row | ({"also_changed": other} if other else {}))
            if old.get("models") and any(abs(p - q) > 0.02 for x, y in zip(old["models"][0]["box"], new["models"][0]["box"]) for p, q in zip(x, y)):
                notes.append(f"{f.name} has another size now: tell the ytyp with map edit, "
                             f'{{"do": "fit", "model": "{f.stem.lower()}"}}, or it vanishes at the edge of the screen')
        out.mkdir(parents=True, exist_ok=True)
        for f in made:
            shutil.copyfile(f, out / f.name)
    warnings = [w for w in answer.get("blender_warnings", []) if "texture" not in w.lower()]
    return {"out": str(out), "files": rows, "script_said": answer["said"], **({"notes": notes} if notes else {}),
            **({"sollumz_says": warnings[:5]} if warnings else {}),
            "read_as": "[before, after] where something changed"}
