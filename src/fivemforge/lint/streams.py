"""Rules for stream/ and stream_enhanced/: what the client refuses, mixes up or chokes on.

Only names, headers and the texture lists of .ytd files are read, and remembered by path, size and time, so a server with 20,000 files
is checked in seconds. What needs the inside of a model is `fivemforge asset check`.
"""

from __future__ import annotations

import os
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import budgets, packing, rage
from ..assets import TEXTURED, check, order, quoted
from ..clothing import rsc
from ..util import ForgeError, home, load_json, save_json
from . import Ctx, rule, server_checker

rule(
    "STREAM-DUPLICATE",
    "error",
    "Two files with the same name are streamed",
    "The client knows a streamed file by its name alone. Who joins gets the copy of the resource that is last in the alphabet; "
    "after a restart of one of them "
    "it is that one, so two players can see different things.",
)
rule(
    "STREAM-FILE",
    "error",
    "A file in stream/ that the client cannot use",
    "It is downloaded by every player and refused with a line in F8, or it breaks the model that needs it.",
)
rule(
    "STREAM-EDITION",
    "error",
    "A model or texture is for the other edition of the game",
    "ytd, ydr, ydd, yft and ypt differ between Legacy and Enhanced. Enhanced loads stream_enhanced/ instead of stream/, all of it.",
)
rule(
    "STREAM-SIZE",
    "warning",
    "A streamed file takes too much memory",
    "The server warns above 16 MiB for textures or geometry; above 48 it says itself that models will be missing.",
)
rule(
    "STREAM-COUNT",
    "warning",
    "The server streams almost as many files as the game can hold",
    "The list ends at 65,535 entries, once for .ytd and once for everything else. Then clients crash.",
)
rule(
    "STREAM-TEXTURE",
    "warning",
    "Textures with a wrong format or more pixels than anybody sees",
    "They fill the texture memory of every player: others turn blurry or stay away.",
)
rule(
    "STREAM-ESCROW-SIZE",
    "warning",
    "A model that would crash the client once it is escrowed",
    "Escrow adds a header. When the file ends just before a step of 512 KiB, the last read holds nothing but that header (citizenfx issue 4434).",
)
rule(
    "STREAM-MANIFEST",
    "info",
    "A map with its own models has no _manifest.ymf",
    "FiveM loads the map without it, but only the _manifest.ymf says which ytyp a ymap needs and in which order both are loaded and taken away.",
)
rule(
    "ESCROW-OPEN",
    "warning",
    "Buyers cannot edit a file they need to",
    "Escrow encrypts every .lua that escrow_ignore does not name. Settings, languages and framework bridges have to stay readable. "
    "Maps are not encrypted, but have to be named too.",
)

VERSIONS = {
    ".ytd": (13, 5),
    ".ydr": (165, 159, 154),
    ".ydd": (165, 159, 154),
    ".yft": (162, 171),
    ".ypt": (68, 71),
    ".ybn": (43,),
    ".ycd": (46,),
    ".ynv": (2,),
    ".ynd": (1,),
    ".yld": (8,),
    ".yed": (25,),
    ".ywr": (1,),
    ".yvr": (1,),
    ".yfd": (4,),
}
METAS = {".ymap", ".ytyp", ".ymt", ".ymf"}  # RSC7, PSO, RBF or XML text: all load
STREAMED = {*VERSIONS, *METAS, ".gfx", ".ysc", ".ypdb", ".mrf", ".cut"}
BELONGS = {
    ".rpf": "extract it: fivemforge asset rpf extract <file> --out <folder>, then put the game files here",
    ".meta": "metas go into files {} with a data_file line, not into stream/",
    ".awc": "sounds go into files {} with data_file 'AUDIO_WAVEPACK', not into stream/; fivemforge guide audio",
    ".xml": "convert it: fivemforge asset bin <file>",
    ".dds": "pack it: fivemforge texture make <pictures> --out <name>.ytd",
    ".png": "pack it: fivemforge texture make <pictures> --out <name>.ytd",
}
TO_EDIT = re.compile(
    r"(^|/)(config|configs|settings|locales?|lang|languages?|translations?|bridges?|frameworks?)(/|\.lua$)"
    r"|(^|[/_])(config|settings|locales?|open|editable|custom)\.lua$",
    re.I,
)
WARN = (budgets.SERVER[0], budgets.SERVER[2])  # MiB
LIST = 65535
ROWS = 3  # what a row of the cache holds; count up when facts() says more
KNOWN_FORMATS = {"DXT1": "BC1", "DXT3": "BC2", "DXT5": "BC3", "ATI1": "BC4", "ATI2": "BC5", "A8R8G8B8": "RGBA", "A8B8G8R8": "RGBA"}


def facts(path: Path) -> list:
    """[kind, version, virtual bytes, physical bytes, textures of a ytd, order.unsorted] from the first bytes of a file."""
    try:
        head = rage.header(path)
        textures = (
            [[t.name, t.width, t.height, t.mips, t.format, t.bytes] for t in rsc.textures(path)]
            if head.get("version") in VERSIONS[".ytd"] and path.suffix.lower() == ".ytd"
            else []
        )
        return [head["kind"], head.get("version", 0), head.get("virtual", 0), head.get("physical", 0), textures, order.unsorted(path)]
    except (OSError, ForgeError) as e:
        return [f"damaged: {e}", 0, 0, 0, [], None]


def read(paths: list[Path]) -> dict[Path, list]:
    """facts() for many files, from the cache where size and time are the same."""
    store = home() / "cache" / "streams.json"
    try:
        old = load_json(store) if store.is_file() else {}
    except (OSError, ValueError, ForgeError):  # another command or an antivirus has it open, or it broke off: the files are read again
        old = {}
    if old.get("format") != ROWS:
        old = {"format": ROWS, "files": {}}
    rows, out, new = old["files"], {}, []
    for p in paths:
        try:
            s = os.stat(p)
        except OSError:
            continue
        key = [s.st_size, s.st_mtime_ns]
        was = rows.get(str(p))
        if was and was[:2] == key:
            out[p] = was
        else:
            new.append((p, key))
    if new:
        with ThreadPoolExecutor(8) as pool:
            for (p, key), f in zip(new, pool.map(facts, [p for p, _ in new])):
                out[p] = rows[str(p)] = key + f
        if len(rows) > 3 * len(out) + 60000:  # a large server has 30,000 files; reading them again takes minutes on a slow disk
            rows = {str(p): r for p, r in out.items()}
        try:
            save_json(store, {"format": ROWS, "files": rows})
        except OSError:
            pass  # a read-only home only costs time
    return out


def folder(res, edition: str) -> list[str]:
    """What a client of this edition streams from a resource. The server skips names that begin with a dot."""
    files = [f for f in res.files if not f.rsplit("/", 1)[-1].startswith(".")]
    twins = [f for f in files if f.startswith("stream_enhanced/")]
    return twins if edition == "enhanced" and twins else [f for f in files if f.startswith("stream/")]


@server_checker
def streams(report):
    editions = ("legacy", "enhanced") if report.edition == "both" else (report.edition,)
    mine = {r.name: Ctx(report, r) for r in report.resources}
    files = {(name, e): folder(ctx.res, e) for name, ctx in mine.items() for e in editions}
    known = read([mine[name].res.path / f for (name, _), rows in files.items() for f in rows])
    for (name, edition), rows in files.items():
        ctx = mine[name]
        single(ctx, rows, known)
        listed(ctx, rows, known)
        editions_of(ctx, edition, rows, known)
    for name, ctx in mine.items():
        rows = files[name, editions[0]]
        dependencies(ctx, rows)
        textures(ctx, rows, known)
        escrow(ctx, rows, known)
    for edition in editions:
        together(report, mine, edition)


def extension(rel: str) -> str:
    return Path(rel).suffix.lower()


def single(ctx, rows, known):
    """Files the client refuses, whatever else is there."""
    odd, redm, asked = defaultdict(list), [], ctx.res.client_files()
    for rel in rows:
        ext, row = extension(rel), known.get(ctx.res.path / rel)
        if not row:
            continue
        size, kind, version = row[0], row[2], row[3]
        if not size:
            ctx.report("STREAM-FILE", rel, 0, "the file is empty", "export or download it again")
        elif "LFS" in kind:
            ctx.report(
                "STREAM-FILE", rel, 0, "this is a Git LFS pointer, not the file", "run `git lfs pull` in the repository, or download the release"
            )
        elif ext not in STREAMED:
            if rel not in asked:  # sounds in stream/audio that `files` lists load from there
                odd[ext].append(rel)
        elif kind.startswith("damaged"):
            ctx.report("STREAM-FILE", rel, 0, kind, "export or download it again")
        elif kind == "RDR2 resource":
            redm.append(rel)
        elif kind == rage.BARE and ext in rage.SEGMENT_VERSIONS:
            ctx.report("STREAM-FILE", rel, 0, "an unpacked file: the header RSC7 is missing, so the client refuses it",
                       f"fivemforge asset repack {quoted(ctx.res.path / rel)} --force")
        elif ext in VERSIONS and "escrow" not in kind:
            if kind == "xml text":
                ctx.report(
                    "STREAM-FILE",
                    rel,
                    0,
                    f"XML text under the name of a binary {ext[1:]}",
                    f"name it {Path(rel).name}.xml, then: fivemforge asset bin {rel}.xml",
                )
            elif not version:
                ctx.report(
                    "STREAM-FILE",
                    rel,
                    0,
                    f"not a compiled {ext[1:]}: the header RSC7 is missing, so the client refuses it",
                    "export or download it again",
                )
            elif version not in VERSIONS[ext]:
                ctx.report("STREAM-FILE", rel, 0, f"called {ext[1:]}, but holds {kind}", "give it its real extension, or export the right file")
        for part, n in (("textures", row[5]), ("geometry", row[4])):
            if n > WARN[0] * 1048576 and ext in STREAMED:
                ctx.report(
                    "STREAM-SIZE",
                    rel,
                    0,
                    f"{n / 1048576:.0f} MiB of {part}"
                    + (", the size at which models go missing" if n > WARN[1] * 1048576 else "")
                    + f"; {budgets.usual('prop_textures' if part == 'textures' else 'prop', 'mib')}",
                    f"fivemforge asset optimize {quoted(ctx.res.path)}" if part == "textures" else "fewer triangles, or split the model",
                    "error" if n > WARN[1] * 1048576 else None,
                )
    if redm:
        ctx.report(
            "STREAM-FILE",
            redm[0],
            0,
            f"made for Red Dead Redemption 2, GTA V never loads them: {check.some([Path(f).name for f in redm])}",
            "get the GTA V version",
        )
    for ext, some in odd.items():
        what = f"{len(some)} files" if len(some) > 1 else Path(some[0]).name
        ctx.report(
            "STREAM-FILE",
            some[0],
            0,
            f"{what} with {ext or 'no extension'}: nothing the client can stream",
            BELONGS.get(ext, "move it out of stream/"),
            None if ext in BELONGS or not ext else "info",
        )
    names = defaultdict(list)
    for rel in rows:
        names[rel.rsplit("/", 1)[-1].lower()].append(rel)
    for same in names.values():
        if len(same) > 1:
            ctx.report(
                "STREAM-DUPLICATE", same[1], 0, f"the same name as {same[0]}: folders do not count, only one of them is sent", "rename or remove one"
            )


def listed(ctx, rows, known):
    """Models and textures that are in a file and that the game does not find there."""
    for rel in rows:
        if (row := known.get(ctx.res.path / rel)) and row[7]:
            ctx.report("STREAM-FILE", rel, 0, order.says(rel, row[7]), f"fivemforge asset repack {quoted(ctx.res.path / rel)} --force")


def editions_of(ctx, edition, rows, known):
    wrong = [
        rel
        for rel in rows
        if extension(rel) in TEXTURED
        and (row := known.get(ctx.res.path / rel))
        and row[3] in VERSIONS[extension(rel)]
        and ("enhanced" if row[3] in rage.GEN9 else "legacy") != edition
    ]
    twins = [f for f in ctx.res.files if f.startswith("stream_enhanced/")]
    convert = f"fivemforge asset convert {quoted(ctx.res.path)} --to enhanced"
    if wrong:
        where = f"{Path(wrong[0]).name}" + (f" and {len(wrong) - 1} more" if len(wrong) > 1 else "")
        if edition == "legacy":
            ctx.report(
                "STREAM-EDITION",
                wrong[0],
                0,
                f"{where}: made for Enhanced, Legacy cannot load it",
                "put it into stream_enhanced/; for Legacy: " + convert.replace("to enhanced", "to legacy") + " --out <folder>",
            )
        else:
            ctx.report(
                "STREAM-EDITION",
                wrong[0],
                0,
                f"{where}: made for Legacy" + ("" if twins else ", and there is no stream_enhanced/: Enhanced shows none of it"),
                convert,
            )
    if edition == "enhanced" and twins:
        have = {f.rsplit("/", 1)[-1].lower() for f in twins}
        lost = [f for f in ctx.res.files if f.startswith("stream/") and f.rsplit("/", 1)[-1].lower() not in have and extension(f) in STREAMED]
        if lost:
            ctx.report(
                "STREAM-EDITION",
                lost[0],
                0,
                f"{len(lost)} files of stream/ are missing in stream_enhanced/, the only folder Enhanced looks into: "
                f"{check.some([Path(f).name for f in lost])}",
                convert,
            )
    if edition == "legacy" and twins and not rows:
        ctx.report(
            "STREAM-EDITION",
            twins[0],
            0,
            "only stream_enhanced/ is here: nothing is streamed on Legacy",
            convert.replace("to enhanced", "to legacy"),
            "warning",
        )


def textures(ctx, rows, known):
    cars = {Path(f).stem.lower() for f in rows if extension(f) == ".yft"}
    faults, large, waste = defaultdict(list), [], 0
    for rel in rows:
        row = known.get(ctx.res.path / rel)
        for name, w, h, mips, fmt, size in row[6] if row else ():
            form = KNOWN_FORMATS.get(fmt, "none" if fmt.startswith("unknown") else fmt)
            for fault in check.faults({"name": name, "width": w, "height": h, "mips": mips, "format": form}, False):
                faults[fault].append((rel, name, w, h, size))
            cap = 512 if form == "RGBA" else 1024
            if Path(rel).stem.lower() in cars and mips > 1 and max(w, h) > cap and not check.script_rt(name):
                large.append((rel, name, w, h, size))
                waste += size * (1 - (cap / max(w, h)) ** 2)

    def tell(found, text, fix, level=None):
        files = {rel for rel, *_ in found}
        first = f"{found[0][1]} {found[0][2]}x{found[0][3]}"
        ctx.report(
            "STREAM-TEXTURE",
            found[0][0],
            0,
            f"{len(found)} texture{'s' if len(found) > 1 else ''}" + (f" in {len(files)} files" if len(files) > 1 else "") + f" {text}, e.g. {first}",
            fix,
            level,
        )

    if faults["no format"]:
        tell(faults["no format"], "without a format the game knows: black", "fivemforge texture set <file> <image with the same name>", "error")
    if faults["render target"]:
        tell(
            faults["render target"],
            "drawn to by scripts (script_rt_) but compressed: the client refuses that",
            "fivemforge texture set <file> <image with the same name> --format RGBA",
            "error",
        )
    slim = f"fivemforge asset optimize {quoted(ctx.res.path)}"
    if faults["uncompressed"] and sum(f[4] for f in faults["uncompressed"]) > 4 << 20:
        tell(faults["uncompressed"], f"uncompressed, {sum(f[4] for f in faults['uncompressed']) / 1048576:.0f} MiB where a quarter would do", slim)
    if faults["huge"]:
        tell(faults["huge"], "larger than anything in the game", slim)
    if waste > 4 << 20:
        tell(
            large,
            f"of vehicles are shown at 1024 at most (512 uncompressed) with the default client settings: {waste / 1048576:.0f} MiB nobody sees",
            slim + " --max 1024",
            "warning" if waste > 32 << 20 else "info",
        )


def dependencies(ctx, rows):
    """_manifest.ymf: missing beside a map with its own types, or there twice."""
    names = [Path(f).name.lower() for f in rows]
    maps, listed = [f for f in rows if extension(f) == ".ymap"], names.count("_manifest.ymf")
    if maps and not listed and any(n.endswith(".ytyp") for n in names):
        ctx.report(
            "STREAM-MANIFEST",
            maps[0],
            0,
            "the resource has a ymap and a ytyp and no _manifest.ymf that connects them",
            "`fivemforge map build` and `map mlo` write one; for a finished map CodeWalker makes one from the files",
        )


def escrow(ctx, rows, known):
    """Only for a resource whose author is about to escrow it."""
    ignore = ctx.manifest.values("escrow_ignore")
    if not ignore or (ctx.res.path / ".fxap").is_file():
        return
    open_ = {f for g in ignore for f in ctx.res.expand(g)}
    closed = [f for f in ctx.res.files if f.endswith(".lua") and f not in open_ and TO_EDIT.search(f)]
    if closed:
        ctx.report(
            "ESCROW-OPEN",
            ctx.manifest.path.name,
            ctx.manifest.meta["escrow_ignore"][0].line,
            f"protected although buyers have to change it: {check.some(closed)}",
            "add to escrow_ignore: " + ", ".join(f"'{f}'" for f in closed[:5]),
        )
    maps = packing.open_maps([f for f in ctx.res.files if f not in open_])
    if maps:
        ctx.report(
            "ESCROW-OPEN",
            ctx.manifest.path.name,
            ctx.manifest.meta["escrow_ignore"][0].line,
            "map files are not named, and escrowed maps crashed clients at random until they were (citizenfx issue 3985)",
            "add to escrow_ignore: " + ", ".join(f"'{f}'" for f in maps),
        )
    for rel in rows:
        row = known.get(ctx.res.path / rel)
        if row and extension(rel) in (".ydr", ".ydd", ".yft") and rel not in open_ and "escrow" not in row[2] and crashes_when_escrowed(rel, row[0]):
            ctx.report(
                "STREAM-ESCROW-SIZE",
                rel,
                0,
                f"{row[0]:,} bytes: after escrow the client's last read of this file is empty and it crashes",
                "change its size a little (one more vertex, one mip less), or add it to escrow_ignore",
            )


def crashes_when_escrowed(name: str, size: int) -> bool:
    head = (300 if name.endswith(".yft") else 270) + len(name.rsplit("/", 1)[-1])
    last = (size + head - 1) // 524288 * 524288
    return last > 0 and last >= size


def together(report, mine, edition):
    """Names across all resources of the server, the checked ones and those around them."""
    seen, count = defaultdict(list), Counter()
    for res in report.others.values():
        for rel in folder(res, edition):
            ext = extension(rel)
            if ext in STREAMED:
                count["ytd" if ext == ".ytd" else "other"] += 1
                if ext not in (".ymf", ".ymap", ".ytyp", ".ybn"):  # .ymf add up; MAP-CONFLICT speaks about the others
                    seen[rel.rsplit("/", 1)[-1].lower()].append((res, rel))
    pairs = defaultdict(list)
    for base, hits in seen.items():
        owners = {r.name for r, _ in hits}
        if len(owners) > 1 and owners & set(mine):
            pairs[tuple(sorted(owners))].append((base, hits))
    for owners, rows in pairs.items():
        same = [base for base, hits in rows if identical([r.path / rel for r, rel in hits])]
        differ = [(base, hits) for base, hits in rows if base not in same]
        first = next(n for n in owners if n in mine)
        for names, level in (([b for b, _ in differ], "error"), (same, "info")):
            if names:
                rel = next(rel for base, hits in rows if base == names[0] for r, rel in hits if r.name == first)
                mine[first].report(
                    "STREAM-DUPLICATE",
                    rel,
                    0,
                    f"{' and '.join(owners)} both stream {check.some(names)}"
                    + (f"; a joining player gets the one of {max(owners, key=lambda n: n.encode())}" if level == "error" else ", the same file"),
                    "rename one with a prefix of its own (inside the ytyp or metas too), or remove it",
                    level,
                )
    for kind, n in count.items():
        if n > LIST * 0.85 and mine:
            ctx = next(iter(mine.values()))
            ctx.report(
                "STREAM-COUNT",
                "",
                0,
                f"{n:,} streamed {'.ytd files' if kind == 'ytd' else 'files besides .ytd'} on this server, the game holds {LIST:,} including its own",
                "remove resources, or merge textures and collision into fewer files",
                "error" if n > LIST else None,
            )


def identical(paths: list[Path]) -> bool:
    try:
        return len({p.stat().st_size for p in paths}) == 1 and len({p.read_bytes() for p in paths}) == 1
    except OSError:
        return False
