"""Legacy <-> Enhanced for whole resources.

FiveM for GTA V Enhanced loads stream_enhanced/ instead of stream/, all of it: a file that is missing there is missing in the game.
So the twin folder gets every file, converted where the editions differ (ytd ydr ydd yft ypt) and copied where they do not, and a
file that could not be converted is a hole the answer names.

The folder remembers in .forge.json what was made from what: a second run converts only what changed, removes what lost its source,
and leaves files alone that came from somewhere else.
"""

from __future__ import annotations

import shutil
from collections import Counter
from pathlib import Path

from .. import rage
from ..resources import is_resource
from ..util import ForgeError, clip, load_json, save_json, sha256
from . import TEXTURED, file_out, quoted

FOLDERS = {"legacy": "stream", "enhanced": "stream_enhanced"}
RECORD = ".forge.json"
USELESS = ("escrowed (encrypted)", "RDR2 resource", "Git LFS pointer")


def places(target, to: str, out) -> tuple[Path, Path]:
    """(source, destination), both files or both folders."""
    p = Path(target).resolve()
    other = "enhanced" if to == "legacy" else "legacy"
    if p.is_file():
        twin = [FOLDERS[to] if x == FOLDERS[other] else x for x in p.parts]
        return p, file_out(out, p) if out else Path(*twin) if list(p.parts) != twin else p.parent / to / p.name
    if not p.is_dir():
        raise ForgeError(f"no such file or folder: {target}", "check the path")
    if not is_resource(p):
        if p.name == FOLDERS[other] and not out:
            return p, p.parent / FOLDERS[to]
        if not out:
            raise ForgeError(f"{p.name} is not a resource: say where the converted files go", "add --out <folder>")
        return p, Path(out).resolve()
    source = p / FOLDERS[other]
    if not source.is_dir() and to == "legacy" and (p / "stream").is_dir():  # Enhanced files that were put into stream/
        if not out:
            raise ForgeError("this resource has its files in stream/, where the Legacy ones would go too", "add --out <folder> for the Legacy files")
        source = p / "stream"
    if not source.is_dir():
        raise ForgeError(
            f"{p.name} has no {FOLDERS[other]}/ folder: nothing to convert", "scripts, metas, sounds and NUI are the same on both editions"
        )
    return source, Path(out).resolve() if out else p / FOLDERS[to]


def convert(target, to: str, out=None, force: bool = False, limit: int = 12) -> dict:
    source, dest = places(target, to, out)
    if source.is_file():
        return _file(source, dest, to, force)
    names = [
        f.relative_to(source).as_posix()
        for f in sorted(source.rglob("*"))
        if f.is_file() and not any(x.startswith(".") for x in f.relative_to(source).parts)
    ]
    if not names:
        raise ForgeError(f"{source.name}/ is empty", "put the files there first")
    record = load_json(dest / RECORD) if (dest / RECORD).is_file() else {}
    same_tool = record.get("converter") == rage.built()
    known, now = record.get("files", {}), {}
    jobs, copied, kept, failed, fresh = [], 0, [], [], 0
    for name in names:
        src, dst = source / name, dest / name
        before = sha256(src)
        was = known.get(name)
        if dst.is_file() and not force and (not was or sha256(dst) != was[1]):
            kept.append(name)
            continue
        if was and dst.is_file() and was[0] == before and same_tool:
            now[name] = was
            fresh += 1
            continue
        head = rage.header(src)
        if head["kind"] in USELESS or src.suffix.lower() in TEXTURED and "edition" not in head:
            failed.append(
                {
                    "file": name,
                    "why": f"it is {head['kind']}" + (": escrowed files exist only as their author made them" if "escrow" in head["kind"] else ""),
                }
            )
        elif src.suffix.lower() not in TEXTURED or head["edition"] == to:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            copied += 1
            now[name] = [before, before]
        else:
            jobs.append((name, before))
    answers = rage.batch([["regen", source / n, dest / n, "--to", "gen9" if to == "enhanced" else "gen8"] for n, _ in jobs]) if jobs else []
    lost, notes, done = Counter(), Counter(), 0
    for (name, before), a in zip(jobs, answers):
        if not a.get("ok"):
            failed.append({"file": name, "why": a["error"], "fix": advice(a["error"])})
            continue
        done += 1
        now[name] = [before, sha256(dest / name)]
        lost.update({x.split("/Parameters/")[-1].split("/")[0].split("@")[0] for x in a["lost"] if "/Parameters/" in x})
        notes.update(a["warnings"])
    removed = [n for n, was in known.items() if n not in names and (dest / n).is_file() and sha256(dest / n) == was[1]]
    for n in removed:
        (dest / n).unlink()
    for f in failed:  # an older conversion of a file that no longer converts would hide the hole
        was = known.get(f["file"])
        if was and (dest / f["file"]).is_file() and sha256(dest / f["file"]) == was[1]:
            (dest / f["file"]).unlink()
    if now:
        save_json(
            dest / RECORD,
            {"note": f"made from {source.name}/ by fivemforge asset convert --to {to}", "converter": rage.built(), "files": now},
            indent=1,
        )
    out_ = {"ok": not failed, "from": str(source), "to": str(dest), "converted": done, "copied": copied}
    out_ |= {k: v for k, v in {"unchanged": fresh, "removed": len(removed)}.items() if v}
    if failed:
        out_["failed"] = clip(failed, limit)
        out_["note"] = f"these files are missing in {dest.name}/, and the game does not fall back to the other folder"
    if kept:
        out_["kept"] = clip(kept, limit) | {"why": "they were there and the forge did not make them; --force replaces them"}
    if lost:
        out_["dropped_material_values"] = {"names": dict(lost.most_common(8)), "why": f"the {to} shaders have no such value (number of files each)"}
    if notes:
        out_["warnings"] = [n for n, _ in notes.most_common(5)]
    out_["next"] = (
        f"fivemforge check {quoted(source.parent)} --edition {'both' if not out else to}" if not failed else "fivemforge guide enhanced-assets"
    )
    return out_


def _file(src: Path, dst: Path, to: str, force: bool) -> dict:
    head = rage.header(src)
    if src.suffix.lower() not in TEXTURED:
        return {"file": str(src), "note": f"a {src.suffix} is the same on both editions; nothing to convert"}
    if head.get("edition") == to:
        return {"file": str(src), "note": f"it is already for {to}"}
    if "edition" not in head:
        raise ForgeError(f"{src.name} is {head['kind']}, not a game resource", "asset check says more", next=f"fivemforge asset check {quoted(src)}")
    if dst.exists() and not force:
        raise ForgeError(f"{dst} exists already", "--force replaces it, --out <file> writes elsewhere")
    a = rage.regen(src, dst, "gen9" if to == "enhanced" else "gen8")
    return {
        "file": str(dst),
        "edition": to,
        **({"dropped": clip(a["lost"], 10)} if a["lost"] else {}),
        **({"mips_trimmed": a["mips_trimmed"]} if a["mips_trimmed"] else {}),
        **({"warnings": a["warnings"][:5]} if a["warnings"] else {}),
        "next": f"fivemforge asset check {quoted(dst)}",
    }


def advice(error: str) -> str:
    if "power of two" in error:
        return "fivemforge asset optimize <resource> gives them proper sides; convert its copy"
    if "geometry" in error or "layout" in error:
        return "export the model again for this edition with Sollumz (szio writes both), or use Alchemist by Cfx.re"
    return "fivemforge asset check <file>; if the file is sound, Alchemist by Cfx.re is the other converter"
