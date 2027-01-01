"""asset and texture: look into game files, convert, check, shrink and render them."""

from __future__ import annotations

import shutil
import tempfile
from collections import Counter
from pathlib import Path

from .. import rage, reload
from ..assets import KNOWN, bring, check, editions, file_out, game_files, images, inspect, mib, names_file, order, quoted, show, slim, view
from ..assets import change as reform
from ..assets.export import export as out_of
from ..registry import arg, command
from ..resources import is_resource
from ..util import ForgeError, clip, home, rel

ACTIONS = {
    "info": "what is in a file or folder: memory, textures, materials, triangles, bones, collision, archetypes, entities",
    "check": "what will not load, shows wrong, falls through or costs too much",
    "view": "pictures from several sides, with wireframe and collision, without the game",
    "export": "a model as .glb with bones, weights and pictures, to change in Blender or any 3D program (--as blend, fbx or obj); --out names a new folder",
    "import": "that folder back into the game file: what you changed is new, all the rest stays as it was; import <folder> --out <file or folder>",
    "change": "a model bigger, wider, thicker, moved, turned or without a part, without a 3D program: --scale 1.2, --size-m 0.6,0.6,1, --grow 2, --remove lid",
    "convert": "a file or a whole resource for the other edition of the game (--to)",
    "script": "change the geometry of ydr and ybn files with a Python script in Blender: script <files> --run change.py --out <folder>; "
    "cut() makes an opening in a wall, box() adds one (fivemforge guide mlo-edit)",
    "optimize": "smaller textures for a resource, written as a copy",
    "lod": "add the medium and low level a .ydr model lacks (and cap the high one with --max-tris) via Blender",
    "xml": "game files as CodeWalker XML with their textures",
    "bin": "CodeWalker XML back to game files, read back and compared",
    "repack": "a ytyp, ymap, ymt, ybn or ycd that lost its RSC7 header, or a ydd or ytd whose list is not sorted, written as a file the game reads",
    "rpf": "rpf list <archive> | rpf extract <archive> --out <folder>",
}


@command(
    "asset",
    "Game files (ydr yft ydd ytd ybn ytyp ymap ycd awc rpf ...): look inside, check, view, convert, optimize, XML",
    "assets",
    args=[
        arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
        arg("path", nargs="+", help="file, folder or resource (for rpf: list or extract, then the archive)"),
        arg("--out", metavar="PATH", help="where results go"),
        arg("--run", metavar="FILE", help="script: the Python file"),
        arg("--to", choices=["enhanced", "legacy"], help="convert: the edition to make"),
        arg("--edition", choices=["legacy", "enhanced"], default="legacy", help="bin: which edition the file is for (default legacy)"),
        arg("--tex", metavar="DIR", help="bin: folder that holds <asset name>/*.dds (default: next to the XML)"),
        arg("--allow", action="append", default=[], metavar="FIELD", help="bin: XML field that may get lost; repeat it"),
        arg("--match", metavar="GLOB", help='rpf: only these files, e.g. "*.ytd|x64/levels/**"'),
        arg("--xml", action="store_true", help="rpf extract: also write XML"),
        arg("--max", type=int, default=2048, metavar="PX", help="optimize: longest texture side (default 2048)"),
        arg("--med", type=float, default=0.5, metavar="R", help="lod: medium LOD triangle ratio (default 0.5)"),
        arg("--low", type=float, default=0.2, metavar="R", help="lod: low LOD triangle ratio (default 0.2)"),
        arg("--vlow", type=float, default=0.0, metavar="R", help="lod: very_low LOD ratio (0 skips, default 0)"),
        arg("--max-tris", type=int, default=0, metavar="N", help="lod: cap the high LOD of a model at N triangles first"),
        arg("--size", type=int, default=640, metavar="PX", help="view: side of one picture (default 640)"),
        arg("--as", dest="kind", choices=["glb", "blend", "fbx", "obj"], default="glb", help="export: kind of file (default glb)"),
        arg("--lods", action="store_true", help="export: the levels for a distance too, to change them by hand"),
        arg("--keep-levels", action="store_true", help="import: leave the levels for a distance as they were"),
        arg("--scale", metavar="N[,N,N]", help="change: 1.2, or wide,deep,high"),
        arg("--size-m", metavar="N[,N,N]", help="change: the size it should have, in metres; one number is the longest side, 0 keeps a side"),
        arg("--move", metavar="X,Y,Z", help="change: metres"),
        arg("--turn", type=float, default=0.0, metavar="DEG", help="change: around the upright axis"),
        arg("--mirror", action="store_true", help="change: left becomes right"),
        arg("--grow", type=float, default=0.0, metavar="MM", help="change: thicker all around, in millimetres; negative is thinner"),
        arg("--only", action="append", default=[], metavar="PART", help="change: this part alone, by texture or bone name; repeat it"),
        arg("--remove", action="append", default=[], metavar="PART", help="change: take this part out; repeat it"),
        arg("--full", action="store_true", help="info: everything the converter knows"),
        arg("--limit", type=int, default=15, metavar="N", help="rows to print (default 15)"),
        arg("--force", action="store_true", help="replace files that exist"),
    ],
    examples=[
        "fivemforge asset info stream/crate.ydr",
        "fivemforge asset check resources/[maps]/bar",
        "fivemforge asset view stream/crate.ydr",
        "fivemforge asset export stream/crate.ydr --out crate_edit",
        "fivemforge asset import crate_edit --out stream/crate.ydr --force",
        "fivemforge asset change stream/crate.ydr --scale 1.5 --out stream2",
        "fivemforge asset convert resources/[maps]/bar --to enhanced",
        "fivemforge asset optimize resources/[cars]/pack --max 1024",
        'fivemforge asset rpf extract dlc.rpf --match "*.yft|*.ytd|*.meta" --out unpacked',
    ],
    notes="Needs `fivemforge setup rage`; view and script also need `setup blender`. Archives of the game itself open with the keys of the GTA V on this PC; `fivemforge "
    "config gta=<folder>` when it is not found by itself.",
)
def asset(a) -> dict:
    sides(a)
    if a.action == "rpf":
        return archive(a)
    if a.action not in ("info", "check", "xml", "bin", "repack", "script") and len(a.path) > 1:
        raise ForgeError(f"{a.action} takes one path, got {len(a.path)}", "quote a path that contains spaces")
    return {
        "info": info,
        "check": deep_check,
        "xml": to_xml,
        "bin": to_bin,
        "repack": repack,
        "view": render,
        "export": lambda a: out_of(a.path[0], a.out, a.kind, a.lods, a.force),
        "import": lambda a: bring.bring(a.path[0], a.out, a.force, a.keep_levels),
        "change": lambda a: reform.change(a.path[0], a.out, a.scale, a.size_m, a.move, a.turn, a.mirror, a.grow, a.only, a.remove, a.force),
        "convert": convert,
        "script": reshaped,
        "optimize": lambda a: slim.optimize(a.path[0], a.out, a.max, a.force, a.limit) | reload.note_of(a.path[0]),
        "lod": _lod,
    }[a.action](a)


def sides(a) -> None:
    if not 16 <= a.max <= 16384:
        raise ForgeError(f"--max {a.max} is no texture size", "a power of two from 16 to 16384; 1024 is right for most things")
    if not 100 <= getattr(a, "size", 640) <= 2000:
        raise ForgeError(f"--size {a.size} is out of range", "100 to 2000 pixels per picture")


def collect(paths, kinds=KNOWN) -> tuple[Path, list[Path]]:
    if len(paths) == 1:
        root, files = game_files(paths[0], kinds)
    else:
        root, files = Path.cwd(), [f for p in paths for f in game_files(p, kinds)[1]]
    if not files:
        raise ForgeError(f"no game files in {paths[0]}", "game files are ydr, yft, ydd, ytd, ybn, ytyp, ymap, ycd, awc and the like")
    return root, files


def info(a) -> dict:
    root, files = collect(a.path)
    if len(files) > 1:
        return show.many(files, root, inspect(files), a.limit)
    if files[0].suffix.lower() in images.EXTENSIONS:
        return texture_info(files[0], a)
    if files[0].suffix.lower() == ".rpf":
        return archive_rows(rage.list_archive(files[0]), a.limit)
    row = inspect(files)[0]
    if not row.get("ok"):
        raise ForgeError(f"{files[0].name}: {row['error']}", "export or download it again; fivemforge guide assets")
    if files[0].suffix.lower() == ".ycd" and not a.full:
        from .anims import clips_of
        return show.one(row, a.limit) | clips_of(files[0], a.limit)
    if row.get("kind") == "unknown" and files[0].suffix.lower() not in KNOWN:
        raise ForgeError(f"{files[0].name} is no game file", "game files are ydr, yft, ydd, ytd, ybn, ytyp, ymap, ycd, awc and the like")
    if row.get("kind") == "unknown":
        return {"ok": False, "file": row["file"], "kib": round(row["bytes"] / 1024, 1), **headless(files[0])}
    return row if a.full else show.one(row, a.limit)


def headless(path: Path) -> dict:
    """What a file with the name of a game file is, when the converter does not know it."""
    if rage.header(path)["kind"] != rage.BARE:
        return {"kind": f"unknown: the content is no {path.suffix.lower()[1:]}", "fix": "export or download it again",
                "next": "fivemforge guide assets"}
    out = {"kind": "an unpacked resource: the 16 bytes that start with RSC7 are missing, so the client refuses it"}
    if path.suffix.lower() in rage.SEGMENT_VERSIONS:
        return out | {"fix": "asset repack puts the header back and compares", "next": f"fivemforge asset repack {quoted(path)} --force"}
    return out | {"fix": "export it again as a resource with its header: only that header says where the textures or the vertices start",
                  "next": "fivemforge guide assets"}


def repack(a) -> dict:
    root, files = collect(a.path)
    lost = [f for f in files if rage.header(f)["kind"] == rage.BARE or order.unsorted(f)]
    if not lost:
        raise ForgeError(f"{files[0].name if len(files) == 1 else root.name}: no file without its header or with an unsorted list", "nothing to do",
                         next=f"fivemforge asset check {quoted(a.path[0])}")
    out = Path(a.out).resolve() if a.out else None
    if not out and not a.force:
        raise ForgeError(f"{lost[0].name} would be replaced", "--force replaces it, --out <folder> writes a copy",
                         next=f"fivemforge asset repack {quoted(a.path[0])} --force")
    explicit = [Path(p) for p in a.path]
    flat = bool(out and len(explicit) > 1 and all(p.is_file() for p in explicit)
                and len({f.name for f in lost}) == len(lost))
    good, bad = [], []
    for f in lost:
        dst = out / (f.name if flat else rel(f, root)) if out else f
        try:
            (order.put_right if order.unsorted(f) else rage.put_header)(f, dst)
            good.append(str(dst))
        except ForgeError as e:
            bad.append({"file": rel(f, root), "error": str(e), "fix": e.fix})
    return {"ok": not bad, "written": clip(good, a.limit), **({"left": clip(bad, a.limit)} if bad else {}),
            "checked": "read back: every field is what the file held before", **reload.note_of(*good),
            "next": f"fivemforge asset check {quoted(good[0] if good else files[0])}"}


def deep_check(a) -> dict:
    root, files = collect(a.path)
    files = [f for f in files if f.suffix.lower() != ".rpf"]
    answers = inspect(files)
    found = check.check(root, files, answers)
    n = Counter(f["level"] for f in found)
    out = {
        "ok": not n["error"],
        "files": len(files),
        "errors": n["error"],
        "warnings": n["warning"],
        "infos": n["info"],
        "findings": found[: a.limit],
    }
    if len(found) > a.limit:
        out["more"] = f"{len(found) - a.limit} more: --limit {len(found)}"
    out["not_checked"] = "how it looks and feels in the game" + (
        "" if is_resource(root) else "; names, duplicates and data_file lines: fivemforge check <resource>"
    )
    out["next"] = (
        f"fivemforge asset view {quoted(files[0])}"
        if len(files) == 1 and not n["error"]
        else f"fivemforge check {quoted(root)}"
        if is_resource(root)
        else "fivemforge asset view <model>"
    )
    return out


def convert(a) -> dict:
    if not a.to:
        raise ForgeError("say for which edition", "--to enhanced, or --to legacy", next=f"fivemforge asset convert {quoted(a.path[0])} --to enhanced")
    return editions.convert(a.path[0], a.to, a.out, a.force, a.limit) | reload.note_of(a.path[0], edition=a.to)


def render(a) -> dict:
    path = Path(a.path[0]).resolve()
    return view.view(path, Path(a.out).resolve() if a.out else home() / "views" / path.stem, a.size, a.force or not a.out)


# ---- XML ---------------------------------------------------------------------------------------------------------------


def reshaped(a) -> dict:
    from ..assets import reshape

    if not a.run or not a.out:
        raise ForgeError("asset script needs --run <script.py> and --out <folder>", ACTIONS["script"], next="fivemforge guide mlo-edit")
    r = reshape.run(a.path, a.run, a.out, a.force)
    return {"ok": True, **r, "not_tested": "loading in the game", "next": f"fivemforge asset view {quoted(Path(a.out) / r['files'][0]['file'])}"}


def _lod(a) -> dict:
    from ..assets import lod

    if not a.out:
        raise ForgeError("asset lod needs --out <folder>", ACTIONS["lod"], next=f"fivemforge asset lod {quoted(a.path[0])} --out <folder>")
    return lod.build_lods(
        a.path[0],
        a.out,
        med=a.med,
        low=a.low,
        vlow=a.vlow,
        max_tris=a.max_tris,
        force=a.force,
    ) | reload.note_of(a.path[0])


def to_xml(a) -> dict:
    root, files = collect(a.path)
    out = Path(a.out).resolve() if a.out else home() / "xml" / (files[0].stem if len(files) == 1 else root.name)
    with tempfile.TemporaryDirectory(prefix="forge-names-") as td:
        names = names_file(td, files)
        rows, jobs = [], []
        for f in files:
            kind = rage.header(f)["kind"]
            folder = out / rel(f.parent, root)
            folder.mkdir(parents=True, exist_ok=True)
            if kind == "xml text":
                shutil.copyfile(f, folder / (f.name + ("" if f.suffix.lower() == ".xml" else ".xml")))
                rows.append({"file": rel(f, root), "xml": str(folder / (f.name + ".xml")), "note": "was XML already"})
            else:
                jobs.append((f, folder / (f.name + ".xml")))
        for (f, x), r in zip(jobs, rage.batch([["to-xml", f, x, "--tex", x.parent] for f, x in jobs], names=names)):
            rows.append({"file": rel(f, root), **({"xml": r.get("output") or str(x)} if r.get("ok") else {"error": r["error"]})})
    bad = [r for r in rows if "error" in r]
    good = [r for r in rows if "error" not in r]
    return {
        "ok": bool(good),
        "folder": str(out),
        "written": len(good),
        "files": clip([Path(r["xml"]).name for r in good], a.limit),
        **({"failed": clip(bad, a.limit)} if bad else {}),
        "textures": "in folders named like the file, as .dds",
        "next": f"change it, then: fivemforge asset bin {quoted(good[0]['xml'])} --out <file>" if good else "fivemforge guide assets",
    }


def to_bin(a) -> dict:
    sources = []
    for p in map(Path, a.path):
        found = sorted(p.rglob("*.xml")) if p.is_dir() else [p]
        sources += [f for f in found if len(f.suffixes) > 1]
        if p.is_file() and len(p.suffixes) < 2:
            raise ForgeError(f"{p.name}: the name must say what it becomes", "name it <asset>.<type>.xml, e.g. crate.ydr.xml or my_types.ytyp.xml")
        if not p.exists():
            raise ForgeError(f"no such file: {p}", "check the path")
    if not sources:
        raise ForgeError(f"no <asset>.<type>.xml in {a.path[0]}", "fivemforge asset xml <file> writes such files")
    out = Path(a.out).resolve() if a.out else None
    folder = out is not None and (len(sources) > 1 or out.is_dir() or not out.suffix)
    rows, wrong = [], []
    for src in sources:
        name = src.name[:-4]
        for part in (".pso", ".rbf"):
            name = name.removesuffix(part)
        dst = out / name if folder else out or src.with_name(name)
        if dst.exists() and not a.force:
            raise ForgeError(f"{dst} exists already", "--force replaces it, --out <file> writes elsewhere")
        with tempfile.TemporaryDirectory(prefix="forge-bin-") as td:
            made = Path(td) / name
            r = rage.to_bin(src, made, tex=a.tex, gen9=a.edition == "enhanced")
            lost = [x for x in r["not_imported"] if not any(f.lower() in x.lower() for f in a.allow)]
            if lost:
                wrong.append({"file": src.name, "lost": clip(lost, a.limit)})
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(made, dst)
        rows.append({"file": str(dst), "kib": round(dst.stat().st_size / 1024, 1), **({"warnings": r["warnings"][:5]} if r["warnings"] else {})})
    out_ = {"ok": not wrong, "written": clip(rows, a.limit), **reload.note_of(*(r["file"] for r in rows))}
    if wrong:
        out_ |= {
            "not_written": clip(wrong, a.limit),
            "why": "these XML fields did not reach the game file: a misspelt or misplaced name is skipped in silence",
            "fix": "compare the name with an export of a working file (fivemforge asset xml), or --allow <field> when it may go",
        }
    elif len(rows) == 1:
        out_["next"] = f"fivemforge asset check {quoted(rows[0]['file'])}"
    return out_


# ---- archives ------------------------------------------------------------------------------------------------------------


def archive_rows(r: dict, limit: int) -> dict:
    rows = [f"{e['path']} {round(e['bytes'] / 1024, 1)} KiB" for e in r["entries"]]
    out = {
        "ok": not r["problems"],
        "archive": r["archive"],
        "encryption": r["encryption"],
        "files": r["count"],
        "mib": mib(r["total_bytes"]),
        "types": r["types"],
        "entries": clip(rows, max(limit, 40) if len(rows) < 60 else limit, 'narrow it with --match "*.yft", or raise --limit'),
    }
    if r["nested"]:
        out["nested_archives"] = clip([n["path"] for n in r["nested"]], limit if limit > 15 else 10, "--limit 200")
    if r["problems"]:
        out["problems"] = clip(r["problems"], limit if limit > 15 else 5, "--limit 200")
    return out


def archive(a) -> dict:
    verbs = {"list": 2, "extract": 2}
    if a.path[0] not in verbs or len(a.path) != 2:
        raise ForgeError(
            "rpf needs a verb and one archive", "list <file.rpf>, or extract <file.rpf> --out <folder>", next="fivemforge asset rpf list <file.rpf>"
        )
    verb, file = a.path[0], Path(a.path[1])
    if not file.is_file():
        raise ForgeError(f"no such archive: {file}", "check the path")
    if verb == "list":
        return archive_rows(rage.list_archive(file, a.match), a.limit)
    if not a.out:
        raise ForgeError("say where the files go", "add --out <folder>")
    out = Path(a.out).resolve()
    if out.exists() and any(out.iterdir()) and not a.force:
        raise ForgeError(f"{out} is not empty", "choose a new folder, or --force to write into it")
    r = rage.extract_archive(file, out, a.match, a.xml)
    if not r["count"] and not r["failed"]:
        raise rage.nothing_like(file, a.match) if a.match else ForgeError(f"{file.name} is empty", "download it again")
    result = {
        "ok": not r["failed"],
        "folder": str(out),
        "written": r["count"],
        "types": dict(Counter(Path(w["path"]).suffix.lower() for w in r["written"]).most_common()),
        "files": clip([w["path"] for w in r["written"]], a.limit),
    }
    if r["failed"]:
        result["failed"] = clip(r["failed"], a.limit)
    if any(w["path"].lower().endswith((".yft", ".ydr", ".ydd", ".ytd")) for w in r["written"]):
        result["next"] = "copy the game files into the stream/ folder of a resource, then fivemforge check <resource>"
    return result


# ---- textures --------------------------------------------------------------------------------------------------------------

TEXTURE_ACTIONS = {
    "info": "a picture (which format it would get and why) or the textures of a ytd, ydr, ydd, yft",
    "make": "pictures or a folder of them as .dds, or as one new .ytd (--out)",
    "set": "replace textures of a ytd or model by pictures with the same name; a ytd also takes new ones",
    "remove": "take textures out of a ytd, by name",
    "extract": "textures of a file as .dds, or --png",
}


@command(
    "texture",
    "Pictures (png tga jpg psd dds) to game textures and back: new .ytd, replace, add, remove, extract, with memory before and after",
    "assets",
    args=[
        arg("action", choices=list(TEXTURE_ACTIONS), help="; ".join(f"{k}: {v}" for k, v in TEXTURE_ACTIONS.items())),
        arg(
            "path",
            nargs="+",
            help="make: pictures or folders. set: the game file, then pictures or folders. remove, extract: the game file, then texture names",
        ),
        arg("--out", metavar="PATH", help="make: a folder, or a new .ytd. set, remove: write to this file instead. extract: folder for the pictures"),
        arg("--format", default="auto", metavar="F", help="auto (default), BC1, BC3, BC4, BC5, BC7, RGBA"),
        arg("--max", type=int, default=2048, metavar="PX", help="longest side (default 2048; vehicles show 1024, clothing is 512 in the game)"),
        arg("--name", help="texture name when there is one picture (default: its file name)"),
        arg("--opengl", action="store_true", help="make, set: the normal maps among the pictures have green up; the game wants it down"),
        arg("--no-mips", action="store_true", help="no smaller copies: right for UI sprites, wrong for models"),
        arg("--edition", choices=["legacy", "enhanced"], default="legacy", help="make: which edition a new .ytd is for (default legacy)"),
        arg("--png", action="store_true", help="extract: PNG instead of DDS"),
        arg("--limit", type=int, default=20, metavar="N", help="rows to print (default 20)"),
        arg("--force", action="store_true", help="replace files that exist, set and remove: change the file itself"),
    ],
    examples=[
        "fivemforge texture make art/ --out stream/my_signs.ytd",
        "fivemforge texture set stream/car.ytd livery.png --force",
        "fivemforge texture extract stream/crate.ydr --png --out art",
        "fivemforge texture info poster.psd",
    ],
    notes="Formats follow the pixels: BC1 opaque, BC3 transparent, BC5 normal maps, uncompressed script_rt_*. "
    "Needs `fivemforge setup texconv` and `setup rage`.",
)
def texture(a) -> dict:
    sides(a)
    first = Path(a.path[0])
    if not first.exists():
        raise ForgeError(f"no such file or folder: {first}", "check the path")
    if a.action == "info":
        return texture_info(first, a)
    if a.action == "make":
        return texture_make(a)
    if first.suffix.lower() == ".dds" or first.suffix.lower() in images.EXTENSIONS:
        raise ForgeError(f"{first.name} is a picture, {a.action} works on a game file", "fivemforge texture make <pictures> --out <file.ytd>")
    if a.action == "extract":
        return texture_extract(first, a)
    out = file_out(a.out, first) if a.out else first.resolve()
    if out.exists() and not a.force:
        raise ForgeError(f"{out.name} would be changed", "--force changes it, --out <file> writes a new one")
    before = rage.header(first)
    with tempfile.TemporaryDirectory(prefix="forge-tex-") as td:
        if a.action == "remove":
            if len(a.path) < 2:
                raise ForgeError(
                    "say which textures", "fivemforge texture remove <file.ytd> <name> ...", next=f"fivemforge texture info {quoted(first)}"
                )
            rows, r = [], rage.set_textures(first, Path(td) / first.name, drop=a.path[1:])
        else:
            rows = [p.row() for p in encode_all(a.path[1:], Path(td) / "dds", a)]
            r = rage.set_textures(first, Path(td) / first.name, Path(td) / "dds")
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(td) / first.name, out)
    return {
        "file": str(out),
        **{k: r[k] for k in ("replaced", "added", "dropped") if r[k]},
        **({"textures": rows} if rows else {}),
        "memory_mib": {
            "before": mib(before.get("virtual", 0) + before.get("physical", 0)),
            "after": mib(r["info"]["virtual_bytes"] + r["info"]["physical_bytes"]),
        },
        **reload.note_of(out),
        "next": f"fivemforge asset view {quoted(out)}" if out.suffix.lower() != ".ytd" else f"fivemforge texture info {quoted(out)}",
    }


def pictures(paths) -> list[Path]:
    out = []
    for p in map(Path, paths):
        if p.is_dir():
            out += sorted(f for f in p.iterdir() if f.suffix.lower() in images.EXTENSIONS)
        else:
            out.append(p)
    if not out:
        raise ForgeError("no pictures given", f"pass files or a folder with {', '.join(sorted(images.EXTENSIONS))}")
    return out


def encode_all(paths, folder: Path, a) -> list[images.Plan]:
    files = pictures(paths)
    if a.name and len(files) > 1:
        raise ForgeError("--name fits one picture only", "rename the files instead")
    twice = [n for n, c in Counter((a.name or f.stem).lower() for f in files).items() if c > 1]
    if twice:
        raise ForgeError(f"two pictures would be called {twice[0]}", "a texture is known by its name alone: rename one")
    turned = {f for f in files if images.is_normal_map(images.load(f))} if a.opengl else set()
    if a.opengl and not turned:
        raise ForgeError("--opengl turns the green channel of normal maps, and none of these pictures is one", "leave it out")
    return [images.encode(f, folder, a.name or "", a.format, a.max, False if a.no_mips else None, f in turned)[1] for f in files]


def texture_make(a) -> dict:
    if not a.out:
        raise ForgeError("say what to make", "--out <file.ytd> for a texture dictionary, --out <folder> for .dds files")
    out = Path(a.out).resolve()
    if out.suffix.lower() != ".ytd":
        if out.suffix and len(a.path) == 1 and out.suffix.lower() == ".dds":
            a.name, out = a.name or out.stem, out.parent
        elif out.suffix:
            raise ForgeError(f"cannot make a {out.suffix} file", "--out takes a folder, a .dds or a .ytd; for a model use `texture set`")
        clash = [f.stem for f in pictures(a.path) if (out / f"{(a.name or f.stem).lower()}.dds").exists()]
        if clash and not a.force:
            raise ForgeError(f"{out / (clash[0].lower() + '.dds')} exists already", "--force replaces it")
        return {"folder": str(out), "textures": clip([p.row() for p in encode_all(a.path, out, a)], a.limit)}
    if out.exists() and not a.force:
        raise ForgeError(
            f"{out.name} exists already",
            "`texture set` replaces or adds textures in it, --force makes it anew",
            next=f"fivemforge texture set {quoted(out)} <pictures> --force",
        )
    with tempfile.TemporaryDirectory(prefix="forge-tex-") as td:
        plans = encode_all(a.path, Path(td) / "dds", a)
        r = rage.set_textures(None, Path(td) / out.name, Path(td) / "dds", gen9=a.edition == "enhanced")
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(td) / out.name, out)
    return {
        "file": str(out),
        "edition": a.edition,
        "textures": clip([p.row() for p in plans], a.limit),
        "memory_mib": mib(r["info"]["virtual_bytes"] + r["info"]["physical_bytes"]),
        "use": f"put it into stream/ of a resource; in a script: RequestStreamedTextureDict('{out.stem}'), "
        f"then DrawSprite('{out.stem}', '{plans[0].name}', ...)",
    }


def texture_info(path: Path, a) -> dict:
    if path.is_dir() or path.suffix.lower() in images.EXTENSIONS:
        rows = []
        for f in pictures([path]):
            if f.suffix.lower() == ".dds":
                w, h, mips = rage.dds_size(f)
                rows.append(f"{f.name}: {w}x{h}, {mips} mips stored; as a texture: " + images.plan(f, images.load(f)).row())
            else:
                rows.append(images.plan(f, images.load(f)).row())
        return {"pictures": clip(rows, a.limit), "next": f"fivemforge texture make {quoted(path)} --out <file.ytd>"}
    row = inspect([path])[0]
    if not row.get("ok") or "textures" not in row:
        raise ForgeError(
            f"{path.name}: {row.get('error') or row.get('kind') or 'holds no textures'}", "ytd, ydr, ydd, yft and ypt files hold textures"
        )
    found = check.Checker(path.parent, [path], [row])
    found.textures(path, row)
    return {
        "file": row["file"],
        "edition": row["edition"],
        "memory_mib": mib(row["virtual_bytes"] + row["physical_bytes"]),
        "textures": clip([show.texture(t) for t in sorted(row["textures"], key=lambda t: -t["bytes"])], a.limit),
        **({"findings": clip([f["message"] for f in found.found], a.limit if a.limit > 15 else 10, "--limit 200")} if found.found else {}),
    }


def texture_extract(path: Path, a) -> dict:
    out = Path(a.out).resolve() if a.out else home() / "textures" / path.stem
    with tempfile.TemporaryDirectory(prefix="forge-tex-") as td:
        r = rage.get_textures(path, td, a.path[1:])
        out.mkdir(parents=True, exist_ok=True)
        files = []
        for row in r["textures"]:
            src = Path(row["file"])
            dst = out / (src.stem + (".png" if a.png else ".dds"))
            if dst.exists() and not a.force and a.out:
                raise ForgeError(f"{dst} exists already", "--force replaces it")
            images.load(src).save(dst) if a.png else shutil.copyfile(src, dst)
            files.append(f"{dst.name} {row['texture']['width']}x{row['texture']['height']} {row['texture']['format']}")
    return {
        "folder": str(out),
        "files": clip(files, a.limit),
        "next": f"change them, then: fivemforge texture set {quoted(path)} {quoted(out)} --force",
    }
