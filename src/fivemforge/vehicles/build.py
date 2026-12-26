"""`vehicle new`: one add-on vehicle resource from whatever there is.

    make("viper", None, Wish(like="sultan"))                  # the generated car
    make("viper", Path("viper.glb"), Wish(like="sultan"))     # a mesh, through Blender
    make("viper", Path("sent/viper.yft"), Wish(like=...))     # finished model files
    make("viper", Path("dlc.rpf"), Wish())                    # a single-player add-on: archive, zip or folder; its own metas count

What the source does not say comes from the game vehicle named by --like: layout, camera, plates, colours, handling. Nothing is invented.
"""

from __future__ import annotations

import re
import shutil
import struct
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .. import lint, rage
from ..assets import editions
from ..resources import Resource, find_resources, is_resource
from ..util import ForgeError, joaat
from . import convert, data, edit, handling, metas, model, packs
from .fleet import Fleet, is_sound, surroundings, texture_names

ARCHIVES = (".rpf", ".zip", ".oiv")
AUDIO = {"151": "AUDIO_GAMEDATA", "54": "AUDIO_SOUNDDATA", "15": "AUDIO_DYNAMIXDATA", "10": "AUDIO_SYNTHDATA"}  # the number in x.dat151.rel
WHEEL_SCALE = 0.76  # wheelScale / tyre radius: the median of the game's cars
EXAMPLES = (
    "sultan (sports saloon), adder (super), dominator (muscle), baller2 (SUV), rebel (pickup), burrito3 (van), mule (truck), "
    "bati (motorbike), maverick (helicopter), dinghy (boat)"
)


@dataclass
class Wish:
    like: str | None = None
    label: str | None = None
    make: str | None = None
    vclass: str | None = None
    edition: str = "legacy"
    force: bool = False
    spawn: bool = False
    tune: dict = field(default_factory=dict)  # the arguments of handling.tune
    mesh: dict = field(default_factory=dict)  # the options of convert.build
    picture: Path | None = None


# ---- the source --------------------------------------------------------------------------------------------------------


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


# ---- metas from the game vehicle --------------------------------------------------------------------------------------


def key_of(name: str, taken: set[str]) -> str:
    """A text key of at most 11 characters that is not one of the game's."""
    plain = re.sub(r"[^A-Z0-9_]", "", name.upper()) or "CAR"
    for i in range(100):
        tail = str(i) if i else ""
        key = plain[: 11 - len(tail)] + tail
        if key not in taken and key not in data.label_keys():
            return key
    raise ForgeError(f"no free name key for {name}", "use another model name")


def describe(part: packs.Part, base: str) -> None:
    """vehicles.meta item of a model that came without one."""
    row = data.model(base)
    part.init = {
        **{k: v for k, v in row.items() if k not in data.EXTRA},
        "modelName": part.name,
        "txdName": part.name,
        "handlingId": part.name.upper(),
        "gameName": "",
        "vehicleMakeName": "",
        "audioNameHash": row.get("audioNameHash") or base,
        "rewards": "",
    }
    part.parents = [(row["txdParent"], part.name)] if row.get("txdParent") else []


def flag(init: dict, name: str, on: bool) -> None:
    words = [w for w in init.get("flags", "").split() if w != name]
    init["flags"] = " ".join([*words, name] if on else words)


def colours(base: str, liveries: int = 0) -> list[dict]:
    rows = data.base()["variations"].get(base, {}).get("colors") or ["0 0 0 156 0 0", "111 111 0 156 0 0", "27 27 0 156 0 0", "64 64 0 156 0 0"]
    return [{"indices#char": c, "liveries": [{"=": "false"}] * max(8, min(liveries, 30))} for c in rows]


def variation(part: packs.Part, base: str, liveries: int, sirens: bool) -> None:
    row = data.base()["variations"].get(base, {})
    kit = packs.DEFAULT_KIT.get(part.init["type"], "0_default_modkit")
    plates = [p.rsplit("|", 1) for p in row.get("plates") or ["Standard White|100"]]
    part.variation = {
        "modelName": part.name,
        "colors": colours(base, liveries),
        "kits": [kit],
        "windowsWithExposedEdges": "",
        "plateProbabilities": {"Probabilities": [{"Name": n.title(), "Value=": v} for n, v in plates]}
        if row.get("plates") or not row
        else {"Probabilities": []},
        "lightSettings=": str(row.get("light", 1)),
        "sirenSettings=": str(row.get("siren", 0) if sirens else 0),
    }


def complete(part: packs.Part, base: str | None, built: dict | None) -> list[str]:
    """Fill what the source did not have. Returns notes."""
    notes = []
    if not part.init:
        if not base:
            raise ForgeError(
                f"which game vehicle should {part.name} behave like?",
                f"add --like with a similar one, for example {EXAMPLES}",
                next="fivemforge data vehicles sport",
            )
        describe(part, base)
    init = part.init
    base = base or next((m for m in (part.name, init.get("audioNameHash", "").lower()) if m in data.models()), None) or typical(init)
    if init["handlingId"].upper() not in part.handling:
        own = init["handlingId"].upper()
        like = own if own in data.handlings() else data.model(base)["handlingId"].upper()
        if own not in data.handlings() or init["modelName"].upper() != own:
            init["handlingId"] = own = part.name.upper()
        part.handling[own] = {**data.handling(like), "handlingName": own}
        if like != own:
            notes.append(f"handling starts as a copy of {like}")
    yft = part.files.get(f"stream/{part.name}.yft")
    if yft is None:
        raise ForgeError(
            f"{part.name}.yft is not there",
            f"the source has {', '.join(sorted(k.split('/')[-1] for k in part.files)) or 'no model files'}; the file has to be called like modelName",
        )
    if f"stream/{part.name}_hi.yft" not in part.files:
        part.files[f"stream/{part.name}_hi.yft"] = yft
        notes.append(f"{part.name}_hi.yft is a copy of {part.name}.yft: there was none, and the game wants both")
    ytd = part.files.get(f"stream/{init['txdName']}.ytd")
    signs = texture_names(ytd, r"\w+_sign_\d+") or [] if ytd else []
    if built or signs:
        flag(init, "FLAG_HAS_LIVERY", bool(signs))
    m = model.read(yft) if rage.probe()["ready"] else None
    if part.variation is None:
        variation(part, base, len(signs), bool(m and sum(bool(re.fullmatch(r"siren\d+", b)) for b in m.bones) > 1))
    if built:
        front, rear = built["wheel"]["radius"], built["wheel"]["rear_radius"]
        init["wheelScale="], init["wheelScaleRear="] = (metas.fmt(round(r * WHEEL_SCALE, 4)) for r in (front, rear))
        part.parents = [("vehshare", part.name)]
        flag(init, "FLAG_NO_BOOT", "boot" not in built["parts"])
        flag(init, "FLAG_HAS_INTERIOR_EXTRAS", False)
    return notes


def typical(init: dict) -> str:
    """A game vehicle of the same type and class, for values nobody gave."""
    same = [m for m in data.models() if data.model(m)["type"] == init.get("type")]
    close = [m for m in same if data.model(m)["vehicleClass"] == init.get("vehicleClass") and not data.model(m).get("dlc")]
    return (close or same or ["sultan"])[0]


def dress(part: packs.Part, wish: Wish, single: bool, taken: set[str]) -> None:
    """Names players see, class, tuning."""
    init = part.init
    key = init.get("gameName", "")
    if (
        single
        and wish.label
        or not key
        or key.upper() in data.label_keys()
        and part.name not in data.models()
        and key.upper() not in map(str.upper, part.texts)
    ):
        text = (wish.label if single else None) or part.texts.pop(key, None) or part.name.replace("_", " ").title()
        init["gameName"] = key = key_of(part.name, taken)
        part.texts[key] = text
    elif key.upper() not in map(str.upper, part.texts) and key.upper() not in data.label_keys():
        part.texts[key] = part.name.replace("_", " ").title()
    taken.add(key.upper())
    if wish.make:
        vanilla = {data.model(m)["make"].lower(): data.model(m)["vehicleMakeName"] for m in data.models() if data.model(m)["make"]}
        mark = vanilla.get(wish.make.lower()) or key_of(wish.make, set())
        init["vehicleMakeName"] = mark
        if wish.make.lower() not in vanilla:
            part.texts[mark] = wish.make
    if wish.vclass:
        init["vehicleClass"] = data.class_name(wish.vclass)
    if any(wish.tune.values()):
        own = init["handlingId"].upper()
        e = handling.Entry(part.handling[own])
        handling.tune(e, **wish.tune)
        part.handling[own] = e.row


# ---- the resource ------------------------------------------------------------------------------------------------------------


def model_name(name: str) -> str:
    low = name.lower()
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", low):
        raise ForgeError(f"{name!r} cannot be a vehicle name", "a to z, 0 to 9 and _, starting with a letter; players see --label")
    if low in data.models():
        raise ForgeError(
            f"{low} is a vehicle of the game",
            f"an add-on needs its own name, for example {low}x; the game's car changes with: fivemforge vehicle handling {low} ... --out <resource>",
        )
    return low


def make(name: str, source: Path | None, wish: Wish, dest: Path) -> dict:
    name = model_name(name)
    packs.prepare(dest, wish.force)
    if source is not None and not source.exists():
        raise ForgeError(f"no file or folder {source}", "check the path; quote it when it has spaces")
    if (
        source is not None
        and source.resolve() in (dest.resolve(), *dest.resolve().parents)
        and source.is_dir()
        and source.resolve() == dest.resolve()
    ):
        raise ForgeError("source and result are the same folder", "choose another --out or name")
    base = data.find(wish.like) if wish.like else None
    built, left = None, {}
    with tempfile.TemporaryDirectory(prefix="forge-vehicle-") as t:
        room = Path(t)
        if source is None or source.is_file() and source.suffix.lower() in convert.MESHES:
            if source and not base:
                raise ForgeError(
                    "which game vehicle should it behave like?", f"add --like with a similar one: {EXAMPLES}", next="fivemforge data vehicles sport"
                )
            base = base or "asea"
            if data.model(base)["type"] != "VEHICLE_TYPE_CAR":
                raise ForgeError(
                    f"{base} is no car: the forge builds cars with four wheels from a mesh",
                    "bikes, boats, aircraft and trailers need a skeleton made by hand: fivemforge guide vehicle-model",
                )
            bar = source is None and (data.class_name(wish.vclass) if wish.vclass else data.model(base)["vehicleClass"]) == "VC_EMERGENCY"
            built = convert.build(source, name, room / "built", {**wish.mesh, "lightbar": bar})
            part = packs.Part(name, files={f"stream/{f}": room / "built" / f for f in built["files"]})
            parts = [part]
        elif source.is_file() and source.suffix.lower() not in (".yft", *ARCHIVES):
            raise ForgeError(
                f"{source.name}: not a vehicle source", f"use {', '.join(convert.MESHES)}, a .yft, {', '.join(ARCHIVES)} or a folder with them"
            )
        else:
            parts, left = gather(source, room)
            guess = parts[0].name if len(parts) == 1 and parts[0].name in data.models() else None
            base = base or guess
        single = len(parts) == 1
        notes = []
        for p in parts:
            notes += legacy(p, room)
            notes += complete(p, base or (p.name if p.init is None and p.name in data.models() else None), built)
        if single and parts[0].name != name:
            notes.append(f"renamed from {parts[0].name}")
            parts[0].rename(name)
        elif not single:
            for p in parts:
                if p.name in data.models():
                    p.rename(p.name + "x")
                    notes.append(f"{p.name[:-1]} is a game vehicle: its add-on version is called {p.name}")
        taken: set[str] = set()
        for p in parts:
            dress(p, wish, single, taken)
        around = Fleet(surroundings([Resource(dest)]))
        twins = [p.name for p in parts if any(c.name.lower() == p.name for c in around.cars)]
        if twins:
            where = next(c for c in around.cars if c.name.lower() == twins[0])
            raise ForgeError(f"{twins[0]} exists already on this server, in {where.res.name}", "choose another name")
        changed = packs.settle(parts, packs.Ids(around, wish.edition))
        audio = left.get("audio")
        for p in parts:
            sound = p.init.get("audioNameHash") or p.name
            if not is_sound(sound, audio.files.values() if audio else ()) and not around.has_audio(sound):
                other = base or typical(p.init)
                p.init["audioNameHash"] = data.model(other).get("audioNameHash") or other
                notes.append(f"{p.name}: no engine sound called {sound} came with it, it sounds like {p.init['audioNameHash']} now")
        files = {}
        if single:  # tuning parts whose kit meta is gone, interior dictionaries: they belong to the only car
            files = {
                f"stream/{'mods/' if f.suffix.lower() == '.yft' else ''}{f.name.lower()}": f
                for f in left.get("files", [])
                if f.suffix.lower() in (".yft", ".ytd", ".ydr", ".ycd")
            }
        title = parts[0].texts.get(parts[0].init["gameName"], name) if single else f"{len(parts)} vehicles"
        cars = list(parts)
        common = packs.share(parts) if not single else None
        out = packs.write(
            dest,
            title,
            [*parts, *([common] if common else [])],
            extra_files=files,
            audio=audio if audio and audio.files else None,
            server_files={"server/spawn.lua": spawn_lua([p.name for p in cars], cars)} if wish.spawn else None,
        )
        if out["removed"]:
            notes.append(f"left from the earlier version and removed: {', '.join(out['removed'])}")
        if built and bar:
            lit = edit.lights(Resource(dest), name, "double", ["red", "blue"], 600, around)
            built["decided"]["emergency lights"] = (
                f"{len(lit['lamps'])} lamps, siren setting {lit['siren_id']}; another pattern: fivemforge vehicle siren {packs.quoted(dest)} --pattern triple"
            )
    return report(dest, cars, out, built, changed, notes, left, wish)


def report(dest: Path, cars: list[packs.Part], out: dict, built, changed, notes, left, wish: Wish) -> dict:
    res = Resource(dest)
    row = {"path": str(dest)}
    rows = []
    for p in cars:
        e = handling.Entry(
            p.handling[p.init["handlingId"].upper()] if p.init["handlingId"].upper() in p.handling else data.handling(p.init["handlingId"])
        )
        rows.append(
            {
                "model": p.name,
                "label": p.texts.get(p.init["gameName"], p.init["gameName"]),
                "class": p.init["vehicleClass"][3:].lower(),
                **({k: v for k, v in handling.performance(e).items() if v} if handling.kind_of(e) in ("car", "bike") else {}),
                "sound": p.init.get("audioNameHash") or p.name,
            }
        )
    row |= {"vehicle": rows[0]} if len(rows) == 1 else {"vehicles": rows[:25], **({"more": len(rows) - 25} if len(rows) > 25 else {})}
    row["files"] = {"metas": out["metas"], "model_files": out["model_files"]}
    if built:
        row["model"] = {**built["decided"], **built["read_back"]}
        notes += built.get("notes", [])
    if changed:
        row["new_ids"] = changed
    if wish.edition != "legacy" and any((dest / "stream").rglob("*")):
        twin = editions.convert(dest, "enhanced", force=True)
        row["enhanced"] = {k: twin[k] for k in ("converted", "copied", "failed") if k in twin}
    lint.load()
    found = lint.run([res], surroundings([Resource(dest)]), wish.edition, dest).findings
    problems = [f"{f['level']} {f['rule']}: {f['message']}" + (f" ({f['fix']})" if f.get("fix") else "") for f in found if f["level"] != "info"]
    if rage.probe()["ready"]:
        for p in cars[:12]:
            problems += [f"{x['level']} {p.name}: {x['problem']} ({x['fix']})" for x in inspected(res, p.init, p.parents) if x["level"] != "info"]
    if problems:
        row["problems"] = problems[:15]
    builds = {b for p in cars if wish.like and (b := data.min_build(data.find(wish.like)))}
    if builds:
        notes.append(f"{data.find(wish.like)} came with a game update: the server needs `sv_enforceGameBuild {max(builds)}` or newer")
    if left.get("files") and len(cars) > 1:
        notes.append(f"not taken over, no car uses them: {', '.join(f.name for f in left['files'][:8])}")
    if notes:
        row["notes"] = list(dict.fromkeys(notes))
    if wish.picture:
        row["picture"] = str(convert.picture(next(dest.glob(f"stream/**/{cars[0].name}.yft")), wish.picture, force=True))  # asked before the work
    ensure = f"ensure {dest.name}"
    row["next"] = [
        f"fivemforge check {packs.quoted(dest)}",
        f"{ensure} in server.cfg, then in the server console: car {cars[0].name} <player id>" if wish.spawn else f"{ensure} in server.cfg",
    ]
    return row


def inspected(res: Resource, init: dict, parents=()) -> list[dict]:
    """problems() of a car in a resource, from its files."""
    name, txd = init["modelName"].lower(), init.get("txdName", "").lower()
    files = {p.name.lower(): p for p in res.path.rglob("*.y??") if p.relative_to(res.path).parts[0].lower() == "stream"}

    def opened(file, how):
        p = files.get(file)
        return how(p) if p and "edition" in rage.header(p) else None

    m = opened(f"{name}.yft", model.read)
    if m is None:
        return []
    chain = {child: parent for parent, child in parents}
    up, at = [], txd
    while at in chain and len(up) < 8:
        at = chain[at]
        up.append(at)
    more = set()
    for x in up:
        more |= set(opened(f"{x}.ytd", model.textures) or ())
    return model.problems(
        m,
        init["type"],
        init["vehicleClass"],
        opened(f"{name}_hi.yft", model.read),
        opened(f"{txd}.ytd", model.textures),
        opened(f"{txd}+hi.ytd", model.textures),
        up,
        more,
    )


def spawn_lua(names: list[str], cars: list[packs.Part]) -> str:
    kinds = {
        "VEHICLE_TYPE_CAR": "automobile",
        "VEHICLE_TYPE_QUADBIKE": "automobile",
        "VEHICLE_TYPE_BIKE": "bike",
        "VEHICLE_TYPE_BICYCLE": "bike",
        "VEHICLE_TYPE_BOAT": "boat",
        "VEHICLE_TYPE_HELI": "heli",
        "VEHICLE_TYPE_PLANE": "plane",
        "VEHICLE_TYPE_SUBMARINE": "submarine",
        "VEHICLE_TYPE_TRAILER": "trailer",
        "VEHICLE_TYPE_TRAIN": "train",
    }
    rows = "\n".join(f"    {p.name} = '{kinds.get(p.init['type'], 'automobile')}'," for p in cars)
    return f"""-- For testing: `car <model>` puts you into a vehicle of this resource, `car <model> <player id>` works from the server console.
-- In the game it needs the permission: add_ace group.admin command.car allow
local MODELS = {{
{rows}
}}
local spawned = {{}} -- [player] = vehicle

local function remove(player)
    local vehicle = spawned[player]
    spawned[player] = nil
    if vehicle and DoesEntityExist(vehicle) then DeleteEntity(vehicle) end
end

RegisterCommand('car', function(source, args)
    local model = (args[1] or '{names[0]}'):lower()
    local player = source > 0 and source or tonumber(args[2])
    if not MODELS[model] or not player or not DoesPlayerExist(player) then
        return print('usage: car <model> <player id>')
    end
    local ped = GetPlayerPed(player)
    if ped == 0 then return end
    local pos, heading = GetEntityCoords(ped), GetEntityHeading(ped)
    remove(player)
    local vehicle = CreateVehicleServerSetter(joaat(model), MODELS[model], pos.x, pos.y, pos.z + 0.5, heading)
    spawned[player] = vehicle
    local tries = 0
    while not DoesEntityExist(vehicle) and tries < 100 do
        tries = tries + 1
        Wait(50)
    end
    if spawned[player] ~= vehicle or not DoesEntityExist(vehicle) then return end
    if MODELS[model] ~= 'trailer' then TaskWarpPedIntoVehicle(ped, vehicle, -1) end
end, true)

AddEventHandler('playerDropped', function() remove(source) end)

AddEventHandler('onResourceStop', function(name)
    if name ~= GetCurrentResourceName() then return end
    for player in pairs(spawned) do remove(player) end
end)
"""
