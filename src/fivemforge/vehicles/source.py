"""What `vehicle new` starts from: finished model files next to each other, an archive, a single-player pack, a resource.

parts, left = gather(Path("dlc.rpf"), room)        # one packs.Part per car, and what belongs to none of them
left["audio"], left["files"], left["not_taken"]
"""

from __future__ import annotations

import re
import shutil
import struct
from pathlib import Path

from .. import rage, vanilla
from ..resources import Resource, find_resources, is_resource
from ..util import ForgeError, joaat
from . import packs
from .fleet import Fleet

ARCHIVES = (".rpf", ".zip", ".oiv")
AUDIO = {"151": "AUDIO_GAMEDATA", "54": "AUDIO_SOUNDDATA", "15": "AUDIO_DYNAMIXDATA", "10": "AUDIO_SYNTHDATA"}  # the number in x.dat151.rel


def from_game(name: str, room: Path) -> Path:
    """The model files of a car of the installed game, as if somebody had sent them. Nothing of the game comes with the forge."""
    if not vanilla.ready():
        raise ForgeError(
            f"{name} is a car of the game, and the forge has not looked into the installed game yet",
            "it reads the archives of your own GTA V once",
            next="fivemforge setup gamedata",
        )
    wanted = [(f"{name}{x}", kind) for x, kind in (("", "yft"), ("_hi", "yft"), ("", "ytd"), ("+hi", "ytd"))]
    at = {f"{n}.{kind}": row["at"] for n, kind in wanted if (row := vanilla.file(n, kind))}
    if f"{name}.yft" not in at:
        raise ForgeError(f"the installed game has no {name}.yft", "a newer car needs a game that is up to date")
    from ..place import fetch  # the maps come with it, and only this needs them

    got = fetch(list(at.values()))
    room.mkdir(parents=True, exist_ok=True)
    for file, place in at.items():
        shutil.copyfile(got[place], room / file)
    return room / f"{name}.yft"


def unpacked(source: Path, room: Path) -> Path:
    """A folder with loose files: archives are extracted, binary metas become text."""
    if source.is_file():
        folder = room / "source"
        if source.suffix.lower() == ".rpf":
            rage.extract_archive(source, folder)
        else:
            shutil.unpack_archive(source, folder, "zip")
        source = folder
    for i, rpf in enumerate(sorted(source.rglob("*.rpf"))):
        if rpf.is_file():
            rage.extract_archive(rpf, room / f"rpf{i}")
            if source != room / "source":  # somebody's own folder stays as it is
                shutil.copytree(source, room / "source", ignore=shutil.ignore_patterns("*.rpf"))
                source = room / "source"
            shutil.copytree(room / f"rpf{i}", source / f"rpf{i}" / rpf.stem, dirs_exist_ok=True)
    binary = [p for p in source.rglob("*.ymt") if p.stem.lower().startswith(("carcols", "carvariations", "vehicles", "handling"))]
    if binary:
        words = {p.stem.lower() for p in source.rglob("*.yft")}
        for p in source.rglob("*.meta"):
            words |= set(re.findall(r">([^<>\s]{2,64})<", p.read_text("utf-8", "replace")))
        names = room / "names.txt"
        names.write_text("\n".join(sorted(words)), "utf-8")
        if room not in source.parents:
            shutil.copytree(source, room / "source")
            binary, source = [room / "source" / p.relative_to(source) for p in binary], room / "source"
        for p in binary:
            rage.to_xml(p, p.with_suffix(".meta") if not p.with_suffix(".meta").exists() else p.with_name(p.stem + "_ymt.meta"), names=names)
    return source


def gxt2(folder: Path) -> dict[int, str]:
    """{hash: text} of the text tables of a single-player pack."""
    out: dict[int, str] = {}
    for path in folder.rglob("*.gxt2"):
        d = path.read_bytes()
        if d[:4] != b"2TXG":
            continue
        for i in range(struct.unpack_from("<I", d, 4)[0]):
            key, at = struct.unpack_from("<II", d, 8 + i * 8)
            out[key] = d[at : d.index(b"\0", at)].decode("utf-8", "replace")
    return out


def sounds(folder: Path) -> packs.Audio:
    """The engine sounds of a single-player pack: .rel files by their number, wave packs as folders that keep the archive's name."""
    out = packs.Audio()
    for path in sorted(p for p in folder.rglob("*") if p.suffix.lower() in (".rel", ".awc") and p.is_file()):
        rel, pack = re.fullmatch(r"(.+\.dat)(\d+)\.rel", path.name.lower()), path.parent.name.lower().removesuffix(".rpf")
        if rel and rel[2] in AUDIO:
            out.files[f"audio/{path.name.lower()}"] = path
            line = f"data_file '{AUDIO[rel[2]]}' 'audio/{rel[1]}'"
        elif path.suffix.lower() == ".awc":
            out.files[f"audio/sfx/{pack}/{path.name.lower()}"] = path
            line = f"data_file 'AUDIO_WAVEPACK' 'audio/sfx/{pack}'"
        else:
            continue
        out.lines += [line] if line not in out.lines else []
    return out


def bodies(fleet: Fleet) -> list[str]:
    """Models that are cars of their own: not a _hi, not a tuning part."""
    names = {f[:-4] for f in fleet.stream if f.endswith(".yft") and not f.endswith("_hi.yft")}
    if len(names) < 2:
        return sorted(names)
    parts = {m.text_of("modelName").lower() for k in fleet.kits for m in [*k.item.items("visibleMods"), *k.item.items("linkMods")]}
    whole = {n for n in names - parts if f"{n}_hi.yft" in fleet.stream or f"{n}.ytd" in fleet.stream}
    return sorted(whole - {n for n in whole if any(n != o and n.startswith(o + "_") for o in whole)}) or sorted(names - parts)


def gather(source: Path, room: Path) -> tuple[list[packs.Part], dict]:
    """(parts, leftovers) of finished model files, with the metas that came along."""
    if source.suffix.lower() == ".yft":
        folder, wanted = source.parent, source.stem.lower().removesuffix("_hi")
    else:
        folder, wanted = unpacked(source, room), None
    home = None
    if is_resource(folder):
        home = Resource(folder)
        fleet = Fleet([home])
    else:
        inside = [r for r in find_resources(folder)] if wanted is None else []
        if len(inside) > 1:
            raise ForgeError(
                f"{folder.name} holds {len(inside)} resources",
                "make one out of them",
                next=f"fivemforge vehicle merge {packs.quoted(folder)} --name {folder.name.lower()}",
            )
        home = inside[0] if inside else None
        fleet = Fleet(inside, loose=False) if inside else Fleet([Resource(folder)], loose=True)
    if fleet.broken:
        _, rel, e = fleet.broken[0]
        raise ForgeError(f"{rel}: {e}", e.fix or "repair the XML")
    parts, left = packs.read(fleet)
    left["audio"] = packs.audio_of(home) if home else sounds(folder) if wanted is None else packs.Audio()
    texts = gxt2(folder)
    for p in parts:
        for key in packs.label_keys(p):
            if key.upper() not in {k.upper() for k in p.texts} and joaat(key) in texts:
                p.texts[key] = texts[joaat(key)]
    known = {p.name for p in parts}
    if wanted:
        parts = [p for p in parts if p.name == wanted]
    if not parts:
        for name in [wanted] if wanted else bodies(fleet):
            part = packs.Part(name, source=folder.name)
            for file in (f"{name}.yft", f"{name}_hi.yft", f"{name}.ytd", f"{name}+hi.ytd"):
                part.files.update(packs.streamed(fleet, file))
            parts.append(part)
    if not parts:
        some = ", ".join(sorted(fleet.stream)[:4])
        raise ForgeError(
            f"no vehicle in {source.name}",
            f"it needs at least a .yft; found {some}" if some else "it needs a .yft with its .ytd, or an .rpf that holds them",
        )
    used = {f for p in parts for f in p.files.values()}
    left["files"] = [
        f for f in left["files"] if f not in used and f.name.lower().rsplit(".", 1)[0].removesuffix("_hi").removesuffix("+hi") not in known
    ]
    if wanted:  # one file was named, so its neighbours belong to it only when they carry its name: bati_wing.yft, not bati2.yft or vehshare.ytd
        mine = [f for f in left["files"] if re.match(rf"{re.escape(wanted)}[_+]", f.name.lower())]
        left["not_taken"] = [f for f in left["files"] if f not in mine]
        left["files"] = mine
    return parts, left


def legacy(part: packs.Part, room: Path) -> list[str]:
    """Files of GTA V Enhanced in the place of the Legacy ones are converted back: stream/ holds Legacy, stream_enhanced/ the other."""
    made = []
    for target, path in list(part.files.items()):
        if target.startswith("stream/") and path.suffix.lower() in (".yft", ".ytd") and readable(path)["edition"] == "enhanced":
            part.files[target] = room / "legacy" / path.name.lower()
            rage.regen(path, part.files[target], "gen8")
            made.append(path.name)
    return [f"made for GTA V Enhanced, converted for Legacy: {', '.join(made)}; --edition both adds the Enhanced files again"] if made else []


def readable(path: Path) -> dict:
    head = rage.header(path)
    if "edition" not in head:
        raise ForgeError(
            f"{path.name} is {head['kind']}, not a file the forge can read",
            "escrowed files work only in the resource of their author, unchanged" if "escrow" in head["kind"] else "export or download it again",
        )
    return head
