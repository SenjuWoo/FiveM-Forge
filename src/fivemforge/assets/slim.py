"""Smaller textures for a whole resource, in a copy.

What is changed: sides above the limit or not a power of two, uncompressed pixels, BC3 and BC7 without any transparency, missing mips
of textures inside models. What is only reported: the same picture stored in several files. script_rt_* is never touched, and a
texture is replaced only when the result is smaller or fixes a fault.
"""

from __future__ import annotations

import shutil
import tempfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import rage
from ..util import ForgeError, clip, rel, save_json
from . import TEXTURED, check, editions, file_out, game_files, images, inspect, is_twin, mib, mips

VEHICLE = 1024  # what a client shows of a vehicle texture by default, FiveM's str_maxVehicleTextureRes


RECORD = ".forge-optimize.json"
WHY = {"sides": "unfit sides", "no mips": "no mips", "uncompressed": "uncompressed"}


def reasons(t: dict, limit: int, in_model: bool) -> list[str]:
    """Why a texture should be written again, without having seen its pixels."""
    if check.script_rt(t["name"]) or not t["bytes"]:
        return []
    found = [WHY[f] for f in check.faults(t, in_model) if f in WHY]
    return ([f"larger than {limit}"] if max(t["width"], t["height"]) > limit else []) + found


def optimize(target, out, most: int = 2048, force: bool = False, limit: int = 15) -> dict:
    root, paths = game_files(target, TEXTURED)
    src = Path(target).resolve()
    if not paths:
        raise ForgeError(f"no textures below {src.name}", "ytd, ydr, ydd, yft and ypt files hold textures")
    dest = (file_out(out, src) if src.is_file() else Path(out).resolve()) if out else src.with_name(src.stem + "-optimized" + (src.suffix if src.is_file() else ""))
    if dest == src or (src.is_dir() and dest.is_relative_to(src)):
        raise ForgeError("the smaller files go into a copy, outside the original", "choose another --out")
    if dest.exists() and not force:
        raise ForgeError(f"{dest} exists already", "--force replaces it, --out <folder> writes elsewhere")
    if dest.is_dir() and any(dest.iterdir()) and not (dest / RECORD).is_file():
        raise ForgeError(f"{dest} was not made by this command, so it is not replaced", "choose a new folder with --out")
    made = (src / "stream_enhanced" / editions.RECORD).is_file()  # our own twin folder: made again from the smaller files at the end
    if made:
        paths = [p for p in paths if not is_twin(p)]
    answers = inspect(paths)
    unread = [
        {"file": rel(p, root), "why": a.get("error") or a.get("kind")} for p, a in zip(paths, answers) if not a.get("ok") or "textures" not in a
    ]
    rows = [(p, a) for p, a in zip(paths, answers) if a.get("ok") and a.get("textures")]
    cars = {p.stem.lower() for p in paths if p.suffix.lower() == ".yft"}
    in_models = {
        t.lower()
        for _, a in rows + [(p, a) for p, a in zip(paths, answers) if a.get("ok")]
        for m in a.get("models") or []
        for x in m["materials"]
        for t in x["external"]
    }
    jobs = []
    for p, a in rows:
        cap = min(most, VEHICLE) if p.suffix.lower() == ".ytd" and p.stem.lower() in cars else most
        for t in a["textures"]:
            why = reasons(t, cap, a["type"] != "ytd" or t["name"].lower() in in_models)
            maybe = t["format"] in ("BC3", "BC7") and t["width"] * t["height"] >= 256 * 256 and not check.script_rt(t["name"])
            if why or maybe:
                jobs.append((p, t, why, cap))
    changed, before, after = defaultdict(list), 0, 0
    with tempfile.TemporaryDirectory(prefix="forge-slim-") as td:
        tmp = Path(td)
        by_file = defaultdict(list)
        for j in jobs:
            by_file[j[0]].append(j)
        folders = {p: tmp / str(i) for i, p in enumerate(by_file)}
        got = rage.batch([["tex-get", p, folders[p] / "in", "--only", "|".join(t["name"] for _, t, _, _ in js)] for p, js in by_file.items()])
        files = {(p, r["texture"]["name"]): Path(r["file"]) for p, g in zip(by_file, got) if g.get("ok") for r in g["textures"]}
        unread += [{"file": rel(p, root), "why": g["error"]} for p, g in zip(by_file, got) if not g.get("ok")]

        def work(job):
            p, t, why, cap = job
            file = files.get((p, t["name"]))
            if not file:
                return None
            img = images.load(file)
            new = images.plan(file, img, t["name"], "auto", cap)
            named = t["name"].lower().endswith(images.NORMAL) and t["format"][:2] == "BC"
            if named or t["format"] in ("BC1", "BC5", "BC4") or (t["format"] in ("BC3", "BC7") and (not img.opaque or new.format == "BC5")):
                new.format = t["format"]  # only its size or mips are wrong
            if t["format"] == "BC7" and new.format == "BC1" and not why:
                return None  # somebody paid for BC7 quality on purpose
            why = why + (["transparency is never used"] if t["format"] == "BC3" and new.format == "BC1" else [])
            if not why or (new.bytes >= t["bytes"] and not {"no mips", "unfit sides"} & set(why)):
                return None
            size = (new.width, new.height) if (new.width, new.height) != (img.width, img.height) else None
            made = size and new.format == t["format"] and mips.cut(file, folders[p] / "out", size, file.stem) \
                or rage.dds(file, folders[p] / "out", fmt=new.format, size=size, name=file.stem, dither=not named,
                           data=bool(images.SHINE.search(t["name"].lower())))
            return p, t, new, why, made

        with ThreadPoolExecutor(4) as pool:
            results = [r for r in pool.map(work, jobs) if r]
        if results and src.is_file():
            dest.parent.mkdir(parents=True, exist_ok=True)
        elif results:
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(src, dest, ignore=shutil.ignore_patterns(".git", "node_modules", RECORD))
            save_json(dest / RECORD, {"note": f"copy of {src.name} with smaller textures, made by fivemforge asset optimize"})
        for p, t, new, why, _ in results:
            changed[p].append(f"{t['name']} {t['width']}x{t['height']} {t['format']} -> {new.width}x{new.height} {new.format}: {', '.join(why)}")
        order = list(changed)
        done = rage.batch([["tex-set", p, dest if src.is_file() else dest / p.relative_to(root), "--dds", folders[p] / "out"] for p in order])
    problems = [{"file": rel(p, root), "why": r["error"]} for p, r in zip(order, done) if not r.get("ok")]
    good = [(p, r) for p, r in zip(order, done) if r.get("ok")]
    here = [p for p, _ in rows if not is_twin(p)] or [p for p, _ in rows]  # a client loads one of the two folders
    size = {p: a["physical_bytes"] + a["virtual_bytes"] for p, a in rows if p in here}
    before = sum(size.values())
    after = before - sum(size[p] - r["info"]["virtual_bytes"] - r["info"]["physical_bytes"] for p, r in good if p in size)
    out_ = {
        "ok": not problems,
        "from": str(src),
        "to": str(dest) if good else None,
        "textures_seen": sum(len(a["textures"]) for _, a in rows),
        "memory_mib": {"before": mib(before), "after": mib(after), "saved": mib(before - after)},
        "changed": clip([{"file": rel(p, root), "textures": changed[p]} for p, _ in good], limit, "--limit 200 lists all"),
    }
    same = duplicates(rows, root)
    if same:
        out_["stored_more_than_once"] = clip(same, limit if limit > 15 else 6, "--limit 200") | {
            "wasted_mib": mib(sum(d["wasted_bytes"] for d in same)),
            "fix": "put the picture into one .ytd that all of them use (textureDictionary in the ytyp), instead of embedding it",
        }
        for d in same:
            del d["wasted_bytes"]
    if unread:
        out_["not_checked"] = clip(unread, limit if limit > 15 else 8, "--limit 200")
    if problems:
        out_["failed"] = clip(problems, limit if limit > 15 else 8, "--limit 200")
    if made and good:
        twin = editions.convert(dest, "enhanced")
        out_["enhanced"] = {k: twin[k] for k in ("converted", "unchanged", "failed") if k in twin}
    if good:
        out_["next"] = "look at the copy before you use it: fivemforge asset view <model>"
    elif not problems:
        out_["note"] = "nothing to gain: sizes, formats and mips are fine"
    return out_


def duplicates(rows, root: Path) -> list[dict]:
    """The same pixels in more than one file. Legacy and Enhanced twins do not count."""
    where = defaultdict(list)
    for p, a in rows:
        for t in a["textures"]:
            if t["bytes"] >= 16384:
                where[(t["pixels"], is_twin(p))].append((p, t))
    out = []
    for hits in where.values():
        if len({p for p, _ in hits}) > 1:
            t = hits[0][1]
            files = sorted({rel(p, root) for p, _ in hits})
            out.append(
                {
                    "texture": f"{t['name']} {t['width']}x{t['height']} {t['format']}",
                    "files": files[:6] + ([f"... {len(files) - 6} more"] if len(files) > 6 else []),
                    "wasted_bytes": t["bytes"] * (len(hits) - 1),
                }
            )
    return sorted(out, key=lambda d: -d["wasted_bytes"])
