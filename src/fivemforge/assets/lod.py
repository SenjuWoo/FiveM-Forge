"""Generate missing medium/low/very_low LODs and/or cap high LOD triangles on .ydr models via headless Blender/Sollumz."""
from __future__ import annotations

import math
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .. import blend, rage
from ..util import ForgeError, joaat
from . import inspect, mib


LEVELS = {"high": "High", "medium": "Med", "low": "Low", "very_low": "Vlow"}  # name -> ending of the XML fields
TAGS = dict(zip(LEVELS, rage.LEVELS))


def _distances(xml: Path, old: list[str], levels: list[str]) -> dict:
    """Up to how many metres each level is drawn. In the game's files the last level always ends at 9998 and the ones before it where the
    author said. Those stay, and a new level gets its place among them. A model that had one level gets the steps of `map prop`."""
    from ..maps.props import lod_distance

    text = xml.read_bytes().decode("utf-8")
    was = {n: float(re.search(rf'<LodDist{end} value="([^"]+)"', text)[1]) for n, end in LEVELS.items()}
    now = [was[n] for n in levels]
    if len(levels) < 2 or levels == old and all(0 < a < b for a, b in zip(now, now[1:])):
        return dict(zip(levels, now))
    ends = [was[n] for n in old]
    if len(old) > 1 and all(0 < a < b for a, b in zip(ends, ends[1:])):
        set_ = {n: was[n] for n in old[:-1]} | {levels[-1]: was[old[-1]]}
        now = []
        for k, n in enumerate(levels):
            if n not in set_:
                after = next(set_[m] for m in levels[k + 1:] if m in set_)
                far = now[-1] * 2.2  # as far apart as in the game's files
                set_[n] = float(round(far if far < 0.9 * after else math.sqrt(now[-1] * after), 1))
            now.append(set_[n])
    else:
        lo, hi = ([float(x) for x in re.search(rf'<BoundingBox{e} x="([^"]+)" y="([^"]+)" z="([^"]+)"', text).groups()] for e in ("Min", "Max"))
        far = lod_distance(math.dist(lo, hi))
        steps = {2: (0.35,), 3: (0.25, 0.55), 4: (0.2, 0.4, 0.7)}[len(levels)]
        now = [*(float(round(far * s)) for s in steps), 9998.0]
    for n, v in zip(levels, now):
        text = re.sub(rf'(<LodDist{LEVELS[n]} value=")[^"]+', rf"\g<1>{v:g}", text, count=1)
    xml.write_bytes(text.encode("utf-8"))
    return dict(zip(levels, now))


def _preset(name: str) -> int:
    return int(name[5:], 16) if name.lower().startswith("hash_") else joaat(name)


def _graft(old: Path, new: Path, levels: list[str], out: Path) -> bool:
    """The file as it was, with nothing but these levels from Blender's export. False when the materials of both do not match."""
    a, b = (ET.fromstring(p.read_bytes()) for p in (old, new))

    def shaders(root) -> list:  # by sampler: the order of the parameters is another one in a file that was for Enhanced
        return [(_preset(s.findtext("FileName") or ""), {p.get("name").lower(): name.lower() for p in s.findall("Parameters/Item")
                                                         if p.get("type") == "Texture" and (name := p.findtext("Name"))},
                 {(p.get("name").lower(), k, round(float(v), 2)) for p in s.findall("Parameters/Item") if p.get("type") == "Vector" for k, v in p.items() if k in "xyzw"})
                for s in root.findall("ShaderGroup/Shaders/Item")]

    def same(x, y) -> bool:  # some files of the game leave the preset empty
        return x[1] == y[1] and (x[0] == y[0] or not x[0])
    was, now, place = shaders(a), shaders(b), {}
    for i, s in enumerate(now):
        like = [k for k, w in enumerate(was) if same(w, s)]
        # several with the same pictures: the one with the same numbers; materials nothing uses any more are missing in `now`
        place[i] = i if i in like and len(was) == len(now) else min(like, key=lambda k: len(was[k][2] ^ s[2]), default=None)
    order = [f"DrawableModels{n}" for n in rage.LEVELS]
    for level in levels:
        tag = f"DrawableModels{TAGS[level]}"
        fresh = b.find(tag)
        if fresh is None:
            return False
        for i in fresh.iter("ShaderIndex"):
            to = place.get(int(i.get("value")))
            if to is None:
                return False
            i.set("value", str(to))
        for gone in a.findall(tag):
            a.remove(gone)
        before = {"ShaderGroup", "Skeleton", "Joints", *order[: order.index(tag)]}
        a.insert(max((n + 1 for n, e in enumerate(a) if e.tag in before), default=len(a)), fresh)
    out.write_bytes(ET.tostring(a, encoding="utf-8", xml_declaration=True))
    return True


def _collect_ydr(target) -> list[Path]:
    p = Path(target)
    if p.is_file():
        if p.suffix.lower() != ".ydr":
            raise ForgeError(f"{p.name}: asset lod works on .ydr files", "pass a .ydr file or folder containing .ydr files")
        return [p]
    if not p.is_dir():
        raise ForgeError(f"no such file or folder: {p}", "check the path")
    files = sorted(f for f in p.rglob("*.ydr") if "stream_enhanced" not in f.parts)
    if not files:
        raise ForgeError(f"no .ydr files in {p}", "pass a .ydr file or folder containing .ydr files")
    return files


def build_lods(
    target,
    out,
    *,
    med: float = 0.5,
    low: float = 0.2,
    vlow: float = 0.0,
    max_tris: int = 0,
    force: bool = False,
) -> dict:
    if not (0.0 <= med <= 1.0 and 0.0 <= low <= 1.0 and 0.0 <= vlow <= 1.0):
        raise ForgeError("LOD ratios must be between 0.0 and 1.0", "example: --med 0.5 --low 0.2 --vlow 0.08")
    if max_tris < 0:
        raise ForgeError("--max-tris cannot be negative", "omit --max-tris or pass a positive integer like 7000")
    files = _collect_ydr(target)
    out_dir = Path(out).resolve()
    src = Path(target).resolve()
    if out_dir == src or (src.is_dir() and out_dir.is_relative_to(src)):
        raise ForgeError("LOD outputs must go outside the source folder", "choose another --out folder")
    for f in files:
        if (out_dir / f.name).exists() and not force:
            raise ForgeError(f"{out_dir / f.name} already exists", "use --force or another --out folder")

    before = inspect(files)
    usable = []
    skipped = []
    for f, info in zip(files, before):
        if not info.get("ok") or info.get("kind"):
            skipped.append({"file": f.name, "why": info.get("error") or info.get("kind") or "unreadable"})
        else:
            usable.append((f, info))
    if not usable:
        raise ForgeError("no readable .ydr files to optimize", "escrowed or damaged files cannot be decimated")

    with tempfile.TemporaryDirectory(prefix="forge-lod-") as td:
        tmp = Path(td)
        in_dir, xml_out, bin_out = tmp / "in", tmp / "out", tmp / "bin"
        in_dir.mkdir()
        bin_out.mkdir()
        for (f, _), plain in zip(usable, rage.legacy_copies([f for f, _ in usable], tmp / "gen8")):
            rage.to_xml(plain, in_dir / f"{f.name}.xml", tex=in_dir)
        answer = blend.run(
            "lod_build.py",
            {
                "folder": str(in_dir),
                "files": [f"{f.name}.xml" for f, _ in usable],
                "out": str(xml_out),
                "med": med,
                "low": low,
                "vlow": vlow,
                "max_tris": max_tris,
                "force": force,
            },
        )
        made, drawn_to = [], {}
        for f, info in usable:
            xml, did = xml_out / f"{f.name}.xml", answer["summary"].get(f.name) or {}
            try:
                if did.get("error") or not xml.is_file():
                    raise ForgeError(did.get("error") or "Sollumz did not export it: " + "; ".join(answer.get("blender_warnings", [])[:4]))
                levels = did["lods_replaced"] + did["lods_added"]
                if not levels:  # nothing to do: the very same file
                    shutil.copyfile(f, bin_out / f.name)
                    at = ET.fromstring((in_dir / f"{f.name}.xml").read_bytes())
                    drawn_to[f.name] = {n: float(at.find(f"LodDist{LEVELS[n]}").get("value")) for n in did["after"]}
                else:
                    if not _graft(in_dir / f"{f.name}.xml", xml, levels, xml):
                        raise ForgeError("the materials came back from Blender as others, so the new levels cannot be put into the file")
                    rage.draw_masks(xml)
                    drawn_to[f.name] = _distances(xml, list(did["before"]), [n for n in LEVELS if n in did["after"]])
                    r = rage.to_bin(xml, bin_out / f.name, tex=in_dir)
                    if r.get("not_imported"):
                        raise ForgeError(f"the converter dropped {r['not_imported'][:3]}")
                    rage.like(f, bin_out / f.name)
                made.append((f, info, bin_out / f.name))
            except ForgeError as e:
                skipped.append({"file": f.name, "why": str(e)})
        if not made:
            raise ForgeError(f"nothing written: {skipped[-1]['file']}: {skipped[-1]['why']}", "check the model in Blender; `fivemforge asset check` names damage")

        after = inspect([m[2] for m in made])
        out_dir.mkdir(parents=True, exist_ok=True)
        rows = []
        for (f, old_info, new_path), new_info in zip(made, after):
            dst = out_dir / f.name
            shutil.copyfile(new_path, dst)
            old_m = (old_info.get("models") or [{}])[0]
            new_m = (new_info.get("models") or [{}])[0]
            did = answer["summary"][f.name]
            tris = {k: v["triangles"] for k, v in (new_m.get("lods") or {}).items()}
            heavy = [b for a, b in zip(tris, list(tris)[1:]) if tris[a] and tris[b] > 0.85 * tris[a] and b in did["lods_added"] + did["lods_replaced"]]
            rows.append({
                "file": f.name,
                "triangles_before": {k: v["triangles"] for k, v in (old_m.get("lods") or {}).items()},
                "triangles_after": tris,
                "drawn_up_to_m": drawn_to[f.name],
                "memory_mib_before": mib(old_info.get("virtual_bytes", 0) + old_info.get("physical_bytes", 0)),
                "memory_mib_after": mib(new_info.get("virtual_bytes", 0) + new_info.get("physical_bytes", 0)),
                "lods_added": did["lods_added"],
                **{k: v for k in ("lods_replaced", "not_needed", "kept_whole") if (v := did[k])},
                **({"little_gained": heavy} if heavy else {}),
                **({"thin_after_max_tris": did["thin"]} if did["thin"] else {}),
                **({"above_max_tris": tris["high"]} if max_tris and tris.get("high", 0) > 1.01 * max_tris else {}),
                "collision_kept": bool(new_m.get("collision")) == bool(old_m.get("collision")),
            })
    first_out = str(out_dir / rows[0]["file"]) if rows else str(out_dir)
    q = f'"{first_out}"' if " " in first_out else first_out
    return {
        "ok": True,
        "out": str(out_dir),
        "files": rows,
        **({"skipped": skipped} if skipped else {}),
        **({"not_needed_means": "the level would not be lighter than the one before it, so it was not made"}
           if any("not_needed" in r for r in rows) else {}),
        **({"kept_whole_means": "thinning would eat these materials (a hole, a lost glow or soft edge), so the level keeps them as they are"}
           if any("kept_whole" in r for r in rows) else {}),
        "not_tested": "loading and LOD switching inside a live FiveM client",
        "next": f"fivemforge asset view {q}",
    }
