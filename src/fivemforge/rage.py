"""RAGE assets from Python: the `rage` converter (dotnet/rage on CodeWalker.Core) and texconv for textures.

Assets are written as CodeWalker XML and converted, never as raw binary:

    from .. import rage
    rage.to_bin(xml, out)                 # .ytyp .ymap .ymt .ytd .ydr .ydd .yft .ybn .ycd .awc .rel ...; name it <asset>.<ext>.xml
    rage.to_xml(binary, out)              # edition is read from the file
    rage.regen(src, dst, "gen9")          # Legacy -> Enhanced
    rage.dds(png, folder, fmt="BC7")      # texture encoder with the right mip count
    rage.inspect([file, ...])             # textures, materials, LODs, bones, collision, entities: one answer per file
    rage.set_textures(ytd, out, folder)   # replace or add textures without touching anything else in the file
    rage.batch([["regen", a, b, "--to", "gen9"], ...])   # hundreds of files in a few processes; failures are answers, not exceptions

Every call returns the converter's JSON and raises ForgeError when it reports a failure. `not_imported` in a to_bin result
names XML fields that vanished: treat it as an error in the XML.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shutil
import struct
import tempfile
import xml.etree.ElementTree as ET
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import toolchain
from .util import ROOT, ForgeError, config, download, github_tar, home, offline, read_text, run_proc, shell_word, tail, tools_dir, which, write_bytes

CODEWALKER = ("dexyfex/CodeWalker", "485d56bec00262ed7fa472261cce7bbc6202b96e")  # no licence grant: built here, never shipped
TEXCONV = ("https://github.com/microsoft/DirectXTex/releases/download/dec2026/texconv.exe",
           "0b45ededa2cd2ef99e90bdbbc4c201ed96e1cf6497ce188c8a6aedca91f7fa3c")

# format name -> (DXGI name for texconv, D3D name CodeWalker writes, bits per pixel)
FORMATS = {"BC1": ("BC1_UNORM", "D3DFMT_DXT1", 4), "BC3": ("BC3_UNORM", "D3DFMT_DXT5", 8), "BC4": ("BC4_UNORM", "D3DFMT_ATI1", 4),
           "BC5": ("BC5_UNORM", "D3DFMT_ATI2", 8), "BC7": ("BC7_UNORM", "D3DFMT_BC7", 8), "RGBA": ("B8G8R8A8_UNORM", "D3DFMT_A8R8G8B8", 32)}


# ---- the converter ----------------------------------------------------------------------------------

def _dir() -> Path:
    return tools_dir() / "rage"


def _source() -> Path:
    return ROOT / "dotnet" / "rage"


def stamp() -> str:
    h = hashlib.sha256(repr(CODEWALKER).encode())
    for f in sorted(x for x in _source().iterdir() if x.is_file()):
        h.update(f.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


def built() -> str:
    """What the installed converter was built from: results of another build are not comparable."""
    mark = _dir() / "stamp"
    return mark.read_text(encoding="utf-8") if mark.is_file() else ""


def probe() -> dict:
    dll, mark = _dir() / "rage.dll", _dir() / "stamp"
    if not dll.is_file():
        return {"ready": False, "fix": "fivemforge setup rage"}
    if _source().is_dir() and mark.is_file() and mark.read_text(encoding="utf-8") != stamp():
        return {"ready": True, "path": str(dll), "version": "older than this checkout", "fix": "fivemforge setup rage"}
    return {"ready": True, "path": str(dll), "version": f"CodeWalker {CODEWALKER[1][:8]}"}


def _sdk() -> tuple[str, str]:
    found = toolchain.sdk()
    if not found:
        raise ForgeError("the .NET SDK (8 or newer) is not on this PC", "the forge brings it, without installing it into the system", next="fivemforge setup rage")
    return found[0], "net10.0" if found[1] >= 10 else f"net{found[1]}.0"


def install(**_) -> dict:
    if not _source().is_dir():
        raise ForgeError("the converter source is not here", "run the forge from its checkout")
    dotnet, tfm = _sdk()
    core = github_tar(*CODEWALKER, home() / "cache" / "codewalker") / "CodeWalker.Core" / "CodeWalker.Core.csproj"
    build = home() / "cache" / "rage-build"  # obj/ must not land in the checkout, and must not be redirected by a property
    if build.exists():
        shutil.rmtree(build)
    shutil.copytree(_source(), build, ignore=shutil.ignore_patterns("bin", "obj"))
    r = run_proc([dotnet, "publish", build / "rage.csproj", "-c", "Release", "-nologo", "-v", "q", "-o", _dir(),
                  f"-p:CodeWalkerCore={core}", f"-p:ForgeTfm={tfm}", *([f"-p:RestoreSources={build}"] if offline() else [])], timeout=900,
                 env={"DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_NOLOGO": "1", "DOTNET_CLI_USE_MSBUILD_SERVER": "0", "MSBUILDDISABLENODEREUSE": "1",
                      "UseSharedCompilation": "false"})     # nothing of it stays in memory and keeps its folder locked
    if r["code"] != 0:
        raise ForgeError("the converter did not build", "\n".join(tail(r["stdout"] + r["stderr"], 12)))
    got = call("hash", "adder")
    if got["adder"]["hash"] != 0xB779A091:
        raise ForgeError("the converter was built but answers wrongly", "fivemforge setup rage --force")
    write_bytes(_dir() / "stamp", stamp().encode())
    return {"built": str(_dir() / "rage.dll"), "framework": tfm}


def _program() -> list:
    dll = _dir() / "rage.dll"
    if not dll.is_file():
        raise ForgeError("the asset converter is not built yet", "build it once (about 20 seconds)", next="fivemforge setup rage")
    return [which("dotnet") or "dotnet", dll]


def call(*args, timeout: float = 300) -> dict:
    r = run_proc([*_program(), *args], timeout=timeout)
    try:
        out = json.loads(r["stdout"])
    except ValueError:
        said = " ".join(tail(r["stderr"] or r["stdout"], 3)) or r["code"]
        raise ForgeError(f"the converter failed: {said}", "check the input file; fivemforge asset info <file>") from None
    if isinstance(out, dict) and out.get("ok") is False:
        what = Path(str(args[1])).name if len(args) > 1 else args[0]
        raise ForgeError(f"{what}: {out['error']}", "fix the input and run it again; fivemforge guide assets")
    return out


def batch(jobs, timeout: float = 1800, names=None) -> list[dict]:
    """Many calls in a few processes: one answer per job, in order. A failed job answers {"ok": False, "error": ...} instead of
    raising, and a file that takes the converter down with it costs its own answer only. names: a text file with one known name per line."""
    jobs = [[str(x) for x in j] for j in jobs]
    program = _program()
    answers: list[dict] = [{}] * len(jobs)

    def lane(ids: list[int]) -> None:
        silent = 0
        while ids:
            r = run_proc([*program, "batch", *_opts(names=names)], input="".join(json.dumps(jobs[i]) + "\n" for i in ids), timeout=timeout)
            done = 0
            for line in r["stdout"].split("\n"):
                try:
                    answers[ids[done]] = json.loads(line)
                except (ValueError, IndexError):
                    break
                done += 1
            ids, silent = ids[done:], 0 if done else silent + 1
            if ids:
                if silent > 2:
                    why = " ".join(tail(r["stderr"], 3)) or "fivemforge doctor"
                    raise ForgeError("the converter does not run", why, next="fivemforge setup rage --force")
                why = f"gave no answer within {timeout:.0f} s" if r["timed_out"] else "crashed on this file"
                answers[ids[0]] = {"ok": False, "error": f"the converter {why}"}
                ids = ids[1:]
    lanes = max(1, min(4, os.cpu_count() or 1, len(jobs) // 12))
    with ThreadPoolExecutor(lanes) as pool:
        list(pool.map(lane, [list(range(k, len(jobs), lanes)) for k in range(lanes)] if jobs else []))
    return answers


def _opts(tex=None, names=None, gen9=False) -> list:
    return [*(["--tex", tex] if tex else []), *(["--names", names] if names else []), *(["--gen9"] if gen9 else [])]


def info(path) -> dict:
    return call("info", path)


# Fields that a file keeps as the hash of a name. The game hashes lower-case letters, the converter hashes what stands there: a name
# typed as My_Crate would never be found. Fields that keep the text itself (names of rooms, textures, bones) are not listed.
_META = {
    "name", "Name", "archetypeName", "assetName", "textureDictionary", "clipDictionary", "drawableDictionary", "physicsDictionary",
    "physicsDictionaries", "defaultEntitySets", "dependencies", "parent", "timecycleName", "secondaryTimecycleName", "carModel", "popGroup",
    "audioHash", "expressionDictionaryName", "expressionName", "creatureMetadataName", "StartImapFile", "EndImapFile", "PtFxAssetName",
    "ImapLink", "dlcName", "audioId", "pedXml_audioID", "pedXml_audioID2", "spawnType", "pedType", "group", "interior", "requiredImap",
    "imapName", "itypName", "itypDepArray", "Bounds", "ScenarioType", "TypeNames", "PedModelSetNames", "VehicleModelSetNames", "GroupNames",
    "InteriorNames", "RequiredIMapNames",
}
HASHED = dict.fromkeys((".ytyp", ".ymap", ".ymt", ".ymf"), _META) | {".ycd": {"Hash", "AnimationHash", "NameHash"}, ".ydd": {"Name"}}


def lower_names(text: str, kind: str) -> str:
    """The XML with every name that becomes a hash in lower case. In sound files (.rel) that is every name, elsewhere the fields above."""
    if kind == ".rel":
        parts = re.split(r"(<(ContainerPaths|Shape|ExplicitSpawn|RadioName)>.*?</\2>)", text, flags=re.S)  # these four stay text
        names = r">[^<]*[A-Z][^<]*(?=<)|(?<=<Item name=\")[^\"]*"
        return "".join(re.sub(names, lambda m: m[0].lower(), p) if i % 3 == 0 else p if i % 3 == 1 else "" for i, p in enumerate(parts))
    fields = HASHED.get(kind)
    if not fields or not re.search(r"<(?:%s|Item)>\s*(?!hash_)[^<]*[A-Z]" % "|".join(sorted(fields)), text):
        return text
    try:
        root = ET.fromstring(text.lstrip("\ufeff").encode("utf-8"))
    except ET.ParseError:
        return text  # the converter says where it is broken

    def walk(e, box):  # box: the nearest element around that is no Item
        box = box if e.tag == "Item" else e.tag
        for child in e:
            stays = box in ("rooms", "block") and child.tag == "name" or kind == ".ydd" and box != "DrawableDictionary"
            if (child.tag in fields and not stays) or (child.tag == "Item" and e.tag in fields):
                child.text = (child.text or "").lower()
            walk(child, box)
    walk(root, "")
    return ET.tostring(root, encoding="unicode", xml_declaration=True)


LOCKS = re.compile(r"\s*<(?:WholeFileEncrypt|SingleChannelEncrypt|MultiChannelEncrypt) value=\"\w+\"\s*/>")


def to_bin(xml, out, tex=None, gen9: bool = False) -> dict:
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    xml = Path(xml)
    kind = Path(xml.name.lower().removesuffix(".xml").removesuffix(".pso").removesuffix(".rbf")).suffix
    text = read_text(xml) if xml.is_file() and (kind in HASHED or kind in (".rel", ".awc")) else ""
    # A sound bank of the game says that it was encrypted. The converter would need the keys to write it so again, and the game plays an open one.
    lower = lower_names(LOCKS.sub("", text), kind)
    if lower == text:
        return _without_doubles(xml, call("to-bin", xml, out, *_opts(tex, gen9=gen9)))
    with tempfile.TemporaryDirectory(prefix="forge-names-") as td:
        copy = Path(td) / xml.name
        copy.write_text(lower, encoding="utf-8")
        return _without_doubles(copy, call("to-bin", copy, out, *_opts(tex or xml.resolve().parent, gen9=gen9)))


def _without_doubles(xml: Path, answer: dict) -> dict:
    """Two equal surfaces in the list of a collision come back as one, and each triangle keeps its surface. That is no loss."""
    rows = {}
    for x in answer.get("not_imported") or ():
        if m := re.match(r"(.*Bounds.*)/Materials/Item\[(\d+)\]/", x):
            rows.setdefault(m[1], {}).setdefault(int(m[2]), []).append(x)
    if not rows:
        return answer
    root, fine = ET.fromstring(Path(xml).read_bytes()), set()
    for path, items in rows.items():
        at = root
        for name, n in re.findall(r"/(\w+)(?:\[(\d+)\])?", path):
            at = at.findall(name)[int(n or 0)]
        kinds = [tuple((c.tag, c.get("value"), (c.text or "").strip()) for c in m) for m in at.findall("Materials/Item")]
        if len(items) <= len(kinds) - len(set(kinds)):
            fine.update(x for texts in items.values() for x in texts)
    return answer | {"not_imported": [x for x in answer["not_imported"] if x not in fine]}


LEVELS = {"High": "High", "Medium": "Med", "Low": "Low", "VeryLow": "Vlow"}  # DrawableModels... -> Flags..., LodDist...


def draw_masks(xml) -> bool:
    """Flags<level> of every model in the file: one bit for each render bucket (solid, glass, decal, cutout ...) the level uses.
    So it stands in every file of the game; Sollumz writes the number of models there. True when something was wrong."""
    text = read_text(Path(xml))
    root = ET.fromstring(text.lstrip("\ufeff").encode("utf-8"))

    def buckets(e) -> list[int]:
        return [int(s.find("RenderBucket").get("value")) for s in e.findall("ShaderGroup/Shaders/Item")]
    shared = next((b for e in root.iter() if (b := buckets(e))), [])  # the parts of a fragment use the shaders of the whole
    models, was = [e for e in root.iter() if e.find("FlagsHigh") is not None], text
    for level, short in LEVELS.items():
        want = []
        for e in models:
            own, mask = buckets(e) or shared, 0
            for i in e.findall(f"DrawableModels{level}/Item/Geometries/Item/ShaderIndex"):
                mask |= 1 << own[int(i.get("value"))] if int(i.get("value")) < len(own) else 0
            want.append(mask)
        if len(re.findall(rf"<Flags{short} value=", text)) == len(want):
            line = iter(want)
            text = re.sub(rf'(<Flags{short} value=")[^"]*', lambda m: f"{m[1]}{next(line)}", text)
    if text != was:
        Path(xml).write_bytes(text.encode("utf-8"))
    return text != was


def to_xml(binary, out, tex=None, names=None) -> dict:
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    return call("to-xml", binary, out, *_opts(tex, names))


def regen(src, dst, to: str) -> dict:
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    return call("regen", src, dst, "--to", to)


def plain_bounds(xml) -> None:
    """Sollumz writes a CompositeTransform into a bound that stands alone; only the children of a composite have one."""
    text = Path(xml).read_bytes().decode("utf-8")
    root = ET.fromstring(text)
    bounds = root.find("Bounds") if root.tag != "Bounds" else root
    lone = bounds.find("CompositeTransform") if bounds is not None else None
    if lone is not None and [float(x) for x in lone.text.split()] == [float(i % 5 == 0) for i in range(16)]:
        bounds.remove(lone)
        Path(xml).write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))


def legacy_copies(files, folder) -> list[Path]:
    """Blender and the XML know the models of Legacy only: an Enhanced file comes back as a Legacy copy in `folder`, others as they are.
    What was made of it goes through `like` at the end."""
    out = []
    for i, f in enumerate(map(Path, files)):
        if header(f).get("edition") == "enhanced":
            copy = Path(folder) / str(i) / f.name
            regen(f, copy, "gen8")
            f = copy
        out.append(f)
    return out


def like(original, made) -> None:
    """Turns the file just made into one for the edition of the original."""
    if header(original).get("edition") == "enhanced":
        made = Path(made)
        legacy = made.with_name(f"{made.stem}.gen8{made.suffix}")
        made.replace(legacy)
        regen(legacy, made, "gen9")
        legacy.unlink()


def inspect(files, names=None) -> list[dict]:
    """What is inside each file. Unreadable files answer {"ok": False, "error"}. Hashes that names does not solve read hash_XXXXXXXX."""
    return batch([["inspect", f] for f in files], names=names)


def get_textures(path, out_dir, only=()) -> dict:
    """The textures of a ytd, ydr, ydd, yft or ypt as DDS files."""
    return call("tex-get", path, out_dir, *(["--only", "|".join(only)] if only else []))


def set_textures(src, out, dds_dir=None, drop=(), gen9: bool = False) -> dict:
    """Replace the textures named like the DDS files in dds_dir, add new ones (ytd only), drop others (ytd only).
    src None makes a new ytd. The model and the textures that are not named stay what they were."""
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    return call("tex-set", src or "-", out, *(["--dds", dds_dir] if dds_dir else []), *(["--drop", "|".join(drop)] if drop else []),
                *(["--gen9"] if gen9 else []))


def _archive(verb: str, path, *args) -> dict:
    from .vanilla import found
    game = config().get("gta") or found()
    try:
        return call(verb, path, *args, *(["--game", game] if game else []), timeout=1800)
    except ForgeError as e:
        if "encrypted" not in str(e) and "game folder" not in str(e):
            raise
        raise ForgeError(str(e), "archives of the game itself need the keys of your own copy: "
                                 "they are read from GTA5.exe when needed and kept nowhere",
                         next="fivemforge config gta=<your Grand Theft Auto V folder>") from None


def list_archive(path, match: str | None = None) -> dict:
    """The files of an RPF7 archive, nested archives included. Encrypted ones need `fivemforge config gta=<folder>`."""
    r = _archive("rpf-list", path, *(["--match", match] if match else []))
    if match and not r["count"]:
        raise nothing_like(path, match)
    return r


def nothing_like(path, match: str) -> ForgeError:
    """No file for a pattern: which names come close."""
    names = [e["path"] for e in _archive("rpf-list", path)["entries"]]
    want = re.sub(r"[*?|]+", " ", match.lower()).replace("\\", "/").split("/")[-1].split()
    last = {n.rsplit("/", 1)[-1].lower(): n for n in reversed(names)}
    near = [n for n in names if all(w in n.lower() for w in want)] if want else []
    near = near or [last[x] for x in difflib.get_close_matches(" ".join(want), last, 5, 0.5)]
    folder = " A * stays in its folder: ** goes through all of them." if "/" in match else ""
    return ForgeError(f"nothing in {Path(path).name} matches {match}", (f"near it: {', '.join(near[:5])}." if near else f"it has {len(names)} files.") + folder,
                      next=f"fivemforge asset rpf list {shell_word(path)}")


def extract_archive(path, out_dir, match: str | None = None, xml: bool = False) -> dict:
    return _archive("rpf-get", path, out_dir, *(["--match", match] if match else []), *(["--xml", "1"] if xml else []))


# ---- the file header, without the converter ----------------------------------------------------------

GEN9 = {5, 71, 154, 159, 171}
VERSIONS = {2: "meta", 13: "ytd", 5: "ytd", 165: "ydr/ydd", 159: "ydr/ydd", 154: "ydr/ydd", 162: "yft", 171: "yft", 43: "ybn", 46: "ycd",
            68: "ypt", 71: "ypt", 1: "ynd", 4: "yfd", 8: "yld", 25: "yed"}
KINDS = {b"RSC7": "resource", b"PSIN": "PSO meta", b"RBF0": "RBF meta", b"GXT2": "gxt2 text", b"2TXG": "gxt2 text", b"ADAT": "awc audio",
         b"TADA": "awc audio", b"FXAP": "escrowed (encrypted)", b"7FPR": "RPF archive", b"RSC8": "RDR2 resource", b"vers": "Git LFS pointer"}


def page_bytes(flags: int) -> int:
    """Memory a resource segment takes in the game, from its header flags."""
    base = 0x2000 << (flags & 0xF)
    counts = ((flags >> 4 & 1, 16), (flags >> 5 & 3, 8), (flags >> 7 & 15, 4), (flags >> 11 & 63, 2), (flags >> 17 & 127, 1))
    return int(sum(n * m for n, m in counts) * base + (flags >> 24 & 1) * base / 2 + (flags >> 25 & 1) * base / 4
               + (flags >> 26 & 1) * base / 8 + (flags >> 27 & 1) * base / 16)


BARE = "resource without its RSC7 header"
SEGMENT_VERSIONS = {".ytyp": 2, ".ymap": 2, ".ymt": 2, ".ybn": 43, ".ycd": 46}  # files that keep everything in one segment


def unwrapped(data: bytes) -> bytes:
    """The content of a resource that lost its RSC7 header, and maybe its compression. Empty for anything else."""
    try:
        inflated = zlib.decompressobj(-15).decompress(data)
    except zlib.error:
        inflated = b""
    for body in (data, inflated):
        if len(body) >= 16 and body[4:8] == b"\1\0\0\0" and body[11] >> 4 == 5:
            return body
    return b""


def put_header(src, out) -> dict:
    """Write a file of SEGMENT_VERSIONS again that lost its header: nothing has to be guessed. What the converter reads in the result
    must be what it reads in the source."""
    src, out = Path(src), Path(out)
    kind = src.suffix.lower()
    body = unwrapped(src.read_bytes())
    version = SEGMENT_VERSIONS.get(kind)
    if not body or not version:
        raise ForgeError(f"{src.name} is no map, type, collision or animation file without a header" if version else
                         f"a {kind[1:]} has two parts, and only its header says where the second one starts",
                         "export or download the file again, as a resource with its header")
    pages = next(n for n in range(16) if 0x2000 << n >= len(body))  # one page that holds everything
    with tempfile.TemporaryDirectory(prefix="forge-header-") as td:
        whole, again = Path(td) / src.name, Path(td) / "again.xml"
        squeeze = zlib.compressobj(9, zlib.DEFLATED, -15)
        whole.write_bytes(struct.pack("<4sIII", b"RSC7", version, version >> 4 << 28 | 1 << 17 | pages, (version & 15) << 28)
                          + squeeze.compress(body.ljust(0x2000 << pages, b"\0")) + squeeze.flush())
        to_xml(whole, Path(td) / f"{src.name}.xml")
        made = to_bin(Path(td) / f"{src.name}.xml", Path(td) / "made" / src.name)
        to_xml(Path(td) / "made" / src.name, again)
        before, after = (read_text(p).splitlines() for p in (Path(td) / f"{src.name}.xml", again))
        if kind == ".ybn":  # the converter sorts the triangles of a mesh into a new search tree
            before, after = sorted(before), sorted(after)
        if made["not_imported"] or before != after:
            raise ForgeError(f"{src.name}: what was read back is not what the file holds", "export or download it again, with its header")
        write_bytes(out, (Path(td) / "made" / src.name).read_bytes())
    return made


def header(path) -> dict:
    """{kind, version?, edition?, virtual?, physical?}: cheap enough for every file of a server."""
    with open(path, "rb", buffering=0) as f:  # a buffer would fetch 128 KiB of each file
        d = f.read(64)
        kind = KINDS.get(d[:4]) or ("xml text" if d.lstrip(b"\xef\xbb\xbf \r\n\t").startswith(b"<") else
                                    BARE if unwrapped(d + f.read(4096)) else "unknown")
    if kind != "resource" or len(d) < 16:
        return {"kind": kind}
    version, system, graphics = struct.unpack("<III", d[4:16])
    return {"kind": VERSIONS.get(version, "resource"), "version": version, "edition": "enhanced" if version in GEN9 else "legacy",
            "virtual": page_bytes(system), "physical": page_bytes(graphics)}


# ---- textures ----------------------------------------------------------------------------------------

def texconv_probe() -> dict:
    p = which("texconv")
    if p and os.name == "nt" and not Path(p).is_relative_to(tools_dir()) and not (config().get("tools") or {}).get("texconv"):
        p = None  # another toolkit's copy on PATH is not ours to rely on
    return {"ready": True, "path": p} if p else {"ready": False, "fix": "fivemforge setup texconv"}


def texconv_install(**_) -> dict:
    if os.name != "nt":
        raise ForgeError("texconv is a Windows program",
                         "build DirectXTex's texconv for this system and set `fivemforge config tools.texconv=<path>`")
    return download(TEXCONV[0], tools_dir() / "texconv" / "texconv.exe", TEXCONV[1])


def mip_count(width: int, height: int) -> int:
    """What retail files use: the chain stops when the short side is 4."""
    return max(1, min(width, height).bit_length() - 2)


def dds_size(path) -> tuple[int, int, int]:
    with open(path, "rb") as f:
        d = f.read(32)
    if d[:4] != b"DDS ":
        raise ForgeError(f"{Path(path).name} is not a DDS file", "convert it: fivemforge texture make <image> --out <folder>")
    h, w = struct.unpack("<II", d[12:20])
    return w, h, max(1, struct.unpack("<I", d[28:32])[0])


def dds(image, out_dir, fmt: str = "BC7", size: tuple[int, int] | None = None, name: str | None = None, mips: bool = True, dither: bool = False, data: bool = False) -> Path:
    """Encode an image (png, tga, jpg, dds) as <out_dir>/<name>.dds: power-of-two size, linear format, retail mip count. dither: grey of a BC3 gets no tint of green. data: alpha is a value (a shine map) and takes no colour away."""
    exe = which("texconv")
    if not exe:
        raise ForgeError("the texture encoder is missing", "fivemforge setup texconv", next="fivemforge setup texconv")
    if fmt.upper() not in FORMATS:
        raise ForgeError(f"no texture format {fmt!r}", f"choose from {', '.join(FORMATS)}")
    image, out_dir = Path(image), Path(out_dir)
    if not image.is_file():
        raise ForgeError(f"no image {image}", "check the path")
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = (name or image.stem).lower()
    dxgi = FORMATS[fmt.upper()][0]
    with tempfile.TemporaryDirectory(prefix="forge-tex-") as td:
        out = Path(td) / "out"  # texconv does not create it
        out.mkdir()
        src = Path(td) / f"{stem}{image.suffix.lower()}"
        shutil.copyfile(image, src)
        dims = ["-w", size[0], "-h", size[1]] if size else ["-pow2"]

        def encode(levels: int) -> Path:
            for kernel in ("FANT", "CUBIC"):  # FANT is best for shrinking but refuses 16-bit input
                # --ignore-srgb: a PNG tagged sRGB would otherwise be converted to linear light and come out dark
                r = run_proc([exe, "-nologo", "-y", "--ignore-srgb", *dims, "-if", kernel, "-f", dxgi, *(["-bc", "d"] if dither and fmt.upper() == "BC3" else []), *(["-sepalpha"] if data else []), "-m", levels, "-o", out, src], timeout=300)
                made = next(out.glob("*.dds"), None)
                if r["code"] == 0 and made:
                    break
            else:
                raise ForgeError(f"{image.name}: texture encoding failed", " ".join(tail(r["stdout"] + r["stderr"], 3)))
            return made
        made = encode(1)
        if mips:
            w, h, _ = dds_size(made)
            made = encode(mip_count(w, h))
        dest = out_dir / f"{stem}.dds"
        write_bytes(dest, made.read_bytes())
    return dest
