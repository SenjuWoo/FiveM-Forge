"""Tuning parts for the real tuning menu: `vehicle part` builds them for a car and offers them in its kit, `vehicle kit` shows and thins out a kit.

add(res, None, "spoiler", [Path("ducktail.glb")], around)          # one choice per model
add(res, None, "spoiler", [], around, make=["wing"])               # drawn by the forge on this car
listing(res, None)
take(res, None, ["viper_spoiler_1"])

A part is a small model of its own, <car>_<slot>_<n>.yft. The kit in carcols.meta says in which menu it stands, on which bone of the car it hangs and
which bones it hides; carvariations.meta says which kit the car has.
"""

from __future__ import annotations

import difflib
import re
import shutil
import tempfile
from collections import Counter
from pathlib import Path

from .. import data as tables
from .. import rage, vanilla
from ..resources import Resource
from ..util import ForgeError, read_text, write_text
from . import data, edit, metas, model, packs, reshape
from .convert import MESHES
from .fleet import Fleet, Item

MOST = 255  # parts a kit can hold
# what the forge can draw itself -> the slot it belongs to
MAKE = {
    "lip": "spoiler",
    "wing": "spoiler",
    "race_wing": "spoiler",
    "splitter": "bumper_f",
    "skirts": "skirts",
    "rollcage": "rollcage",
    "roofrack": "roof",
}
WORDS = {
    "spoiler": "wing",
    "ducktail": "lip",
    "gt_wing": "race_wing",
    "racewing": "race_wing",
    "skirt": "skirts",
    "cage": "rollcage",
    "roof_rack": "roofrack",
}


def slot(word: str) -> dict:
    """A row of `fivemforge data vehicle-slots` from its word, another word for it, VMT_SPOILER or the number of the mod type."""
    t = tables.table("vehicle-slots")
    rows = [dict(zip(t.columns, r)) for r in t.rows]
    want = re.sub(r"[\s-]+", "_", word.strip().lower())
    known = {}
    for r in rows:
        for n in (
            r["slot"],
            r["type"].lower(),
            r["type"][4:].lower(),
            str(r["id"]),
            r["label"].lower().replace(" ", "_"),
            *r["also"].replace("-", "_").split(),
        ):
            known.setdefault(n, r)
    if want not in known:
        near = list(dict.fromkeys(known[n]["slot"] for n in difflib.get_close_matches(want, known, 4, 0.6)))
        raise ForgeError(
            f"no tuning slot is called {word!r}",
            f"did you mean {', '.join(near)}?" if near else "use one of these: " + ", ".join(r["slot"] for r in rows),
            next="fivemforge data vehicle-slots",
        )
    return known[want]


def drawn(word: str) -> str:
    want = re.sub(r"[\s-]+", "_", word.strip().lower())
    want = WORDS.get(want, want)
    if want not in MAKE:
        raise ForgeError(
            f"the forge cannot draw a {word!r}", f"it draws {', '.join(MAKE)}; for anything else name a model file (.glb, .fbx, .obj, .blend)"
        )
    return want


# ---- the kit of a car --------------------------------------------------------------------------------------------------------------------


def _variation(fleet: Fleet, name: str) -> Item:
    rows = fleet.variations.get(name)
    if not rows:
        raise ForgeError(
            f"{name} has no carvariations entry", "its tuning kit is named there: add one, or make the resource again with fivemforge vehicle new"
        )
    return rows[-1]


def kit_of(fleet: Fleet, name: str) -> tuple[Item, metas.Node | None, Item | None]:
    """(entry in carvariations, the element that names the kit, the kit when it lies in this resource)"""
    look = _variation(fleet, name)
    refs = [k for k in look.item.items("kits") if k.value]
    for ref in refs:
        own = next((k for k in reversed(fleet.kits) if k.name.lower() == ref.value.lower()), None)
        if own:
            return look, ref, own
    return look, next((r for r in refs if not r.value.startswith("0_")), refs[0] if refs else None), None


def game_kit(name: str) -> dict | None:
    """The kit of a car of the game, out of the installed game: a copy of that car keeps its own parts next to the new ones."""
    if not vanilla.ready():
        return None
    found = None
    for scan in sorted((vanilla._cache() / "scans").glob("*.gz")):
        for row in vanilla._rows(scan):
            if row[0] == "m" and row[1].lower().endswith("carcols.meta") and name.lower() in row[2].lower():
                for kit in metas.parse(row[2].encode("utf-8")).items("Kits"):
                    if kit.text_of("kitName").lower() == name.lower():
                        found = metas.obj(kit)[1]
    return found


def new_kit(name: str, number: int) -> dict:
    stats = [
        {"identifier": word, "modifier=": str(value), "audioApply=": "1.0", "weight=": str(weight), "type": kind}
        for kind, value, weight, word in data.table("kit")["stat_mods"]
    ]
    return {
        "kitName": f"{number}_{name}_modkit",
        "id=": str(number),
        "kitType": "MKT_SPECIAL",
        "visibleMods": [],
        "linkMods": "",
        "statMods": stats,
        "slotNames": "",
        "liveryNames": "",
    }


def entry(name: str, label: str, row: dict, bone: str, solid: str, hide: list[str]) -> dict:
    return {
        "modelName": name,
        "modShopLabel": label,
        "linkedModels": "",
        "turnOffBones": hide or "",
        "type": row["type"],
        "bone": bone,
        "collisionBone": solid,
        "cameraPos": "VMCP_DEFAULT",  # every part of the game has this one
        "audioApply=": "1.0",
        "weight=": "20",
        "turnOffExtra=": "false",
        "disableBonnetCamera=": "false",
        "allowBonnetSlide=": "true",
    }


def offer(res: Resource, name: str, rows: list[dict], around: Fleet) -> tuple[str, list[str]]:
    """Put entries into the car's kit; a car with the plain kit of the game gets one of its own. -> (kit, notes)"""
    fleet, notes = Fleet([res]), []
    look, ref, own = kit_of(fleet, name)
    if own:
        have = own.item.items("visibleMods")
        if len(have) + len(rows) > MOST:
            raise ForgeError(
                f"{own.name} would hold {len(have) + len(rows)} parts",
                f"a kit holds {MOST}: take some out with fivemforge vehicle kit {packs.quoted(res.path)} --remove <part>",
            )
        others = {
            v.name.lower()
            for vs in fleet.variations.values()
            for v in vs
            if v.name.lower() != name and own.name.lower() in {k.value.lower() for k in v.item.items("kits")}
        }
        if others:
            notes.append(f"{', '.join(sorted(others))} uses the same kit and offers these parts, too")
        text = "\n".join(metas.render("Item", r, 4) for r in rows)
        field = own.item.get("visibleMods")
        if have:
            own.meta.replace(have[-1].end, have[-1].end, "\n" + text)
        elif field is not None:
            own.meta.replace(field.start, field.end, f"<visibleMods>\n{text}\n      </visibleMods>")
        else:
            own.meta.insert_after(own.item.kids[-1], metas.render("visibleMods", rows))
        own.meta.save()
        return own.name, notes
    old = ref.value if ref is not None else ""
    ids = packs.Ids(edit._both(fleet, around))
    foreign = old and not old.startswith("0_")
    copied = game_kit(old) if foreign else None
    if foreign:
        notes.append(
            f"the parts of the game's {old} are offered beside the new ones"
            if copied
            else f"the parts of {old} are no longer offered: the car has a kit of its own now"
        )
    kit = new_kit(name, ids.kit(f"{name}_modkit"))
    if copied:
        kit = {**copied, "kitName": kit["kitName"], "id=": kit["id="]}
    kit["visibleMods"] = [*(kit.get("visibleMods") or []), *rows]
    carcols = next((m for _, _, m in reversed(fleet.metas) if m.kind == "carcols"), None)
    if carcols:
        edit._append(carcols, "Kits", kit)
        carcols.save()
    else:
        where = str(Path(look.file).with_name("carcols.meta").as_posix())
        if (res.path / where).exists():
            raise ForgeError(f"{where} exists but is not loaded by the manifest", f"add data_file 'CARCOLS_FILE' '{where}' first")
        write_text(res.path / where, metas.document("CVehicleModelInfoVarGlobal", {"Kits": [kit]}))
        edit.declare(res, "carcols", where)
    field = look.item.get("kits")
    if ref is not None:
        look.meta.set(ref, kit["kitName"])
    elif field is not None:
        look.meta.replace(field.start, field.end, metas.render("kits", [kit["kitName"]]).strip())
    else:
        look.meta.insert_after(look.item.kids[-1], metas.render("kits", [kit["kitName"]]))
    look.meta.save()
    return kit["kitName"], notes


def names(res: Resource, texts: dict[str, str]) -> str:
    """The words the tuning menu shows, in the file that names the vehicle."""
    file = res.path / "client" / "names.lua"
    if file.is_file() and packs.only_names(file):
        lines = "".join(f"AddTextEntry({packs.lua_text(k)}, {packs.lua_text(v)})\n" for k, v in texts.items())
        write_text(file, read_text(file).rstrip("\n") + "\n" + lines)
        return "client/names.lua"
    rel = "client/part_names.lua"
    file = res.path / rel
    if file.is_file():
        texts = {**Fleet([res]).labels[0], **texts}
    write_text(file, packs.names_lua(texts))
    if rel not in Resource(res.path).client_files():
        text = read_text(res.manifest_path).rstrip("\n") + f"\n\nclient_script '{rel}'\n"
        write_text(res.manifest_path, text.replace("\n", metas.newline(res.manifest_path.read_bytes())))
    return rel


# ---- add ------------------------------------------------------------------------------------------------------------------------------------


def _bones(car: model.Model, row: dict, bone: str | None, hide: list[str] | None) -> tuple[str, str, list[str]]:
    """(bone the part hangs on, bone of its collision, bones it hides)"""
    can = {b.lower() for b in data.table("schema")["enums"]["CVehicleModVisible__eVehicleModBone"]}
    have = [b for b in car.bones if b in can]
    if bone and bone.lower() not in have:
        near = difflib.get_close_matches(bone.lower(), have, 4, 0.5)
        raise ForgeError(
            f"a part cannot hang on {bone!r} of this car", f"closest: {', '.join(near)}" if near else f"use one of {', '.join(sorted(have)[:20])}"
        )
    usual = [b for b in (row["bone"], *row["also_on"].split()) if b in have and not b.startswith("misc_") and b != "bobble_head"]
    on = bone.lower() if bone else usual[0] if usual else "chassis"
    solid = row["collision_bone"] if row["collision_bone"] in have and not row["collision_bone"].startswith("mod_col") else "chassis"
    if hide is None:
        side = {"wing_l": ["wing_lf"], "wing_r": ["wing_rf"]}.get(row["slot"])
        hide = [b for b in side or row["hides"].split() if b in have and not b.startswith(("extra_", "headlight"))]
        if row["slot"] == "bonnet":  # the boot is the bonnet of a car with its engine in the rear
            hide = [b for b in hide if b == on]
        if row["slot"] in ("door_l", "door_r", "arch_cover"):
            hide = []
    elif lost := [b for b in hide if b.lower() not in have]:
        near = difflib.get_close_matches(lost[0].lower(), have, 4, 0.5)
        raise ForgeError(
            f"this car has no part {lost[0]!r} to hide",
            f"closest: {', '.join(near)}" if near else "see its bones: fivemforge vehicle model <resource> --full",
        )
    return on, solid, [b.lower() for b in hide]


def by_slot(make: list[str]) -> list[list[str]]:
    """What the forge shall draw, one list for each slot."""
    rows: dict[str, list[str]] = {}
    for word in make:
        rows.setdefault(MAKE[drawn(word)], []).append(word)
    return list(rows.values())


def _items(res: Resource, row: dict, files: list[Path], make: list[str], at: list[float] | None, mesh: dict) -> list[dict]:
    if odd := [m for m in make if MAKE[m] != row["slot"]]:
        raise ForgeError(
            f"{odd[0]} belongs into the slot {MAKE[odd[0]]}, not {row['slot']}", "leave --slot out: the forge knows where the parts it draws belong"
        )
    if row["slot"] == "livery":
        raise ForgeError(
            "a livery is a picture, not a model",
            "add pictures as liveries of the car",
            next=f"fivemforge vehicle livery {packs.quoted(res.path)} <image>",
        )
    for f in files:
        if not f.is_file():
            raise ForgeError(f"no file {f}", "check the path; quote it when it has spaces")
        if f.suffix.lower() not in MESHES:
            raise ForgeError(f"{f.name}: not a model the forge reads", f"use {', '.join(MESHES)}")
    items = [{**mesh, "file": str(f.resolve()), "at": at} for f in files] + [{"make": m} for m in make]
    if not items:
        raise ForgeError("no part to add", f"name a model file, or let the forge draw one: --generate {'|'.join(MAKE)}")
    return items


def add(
    res: Resource,
    name: str | None,
    word: str | None,
    files: list[Path],
    around: Fleet,
    make: list[str] = (),
    labels: list[str] = (),
    bone: str | None = None,
    hide: list[str] | None = None,
    at: list[float] | None = None,
    mesh: dict | None = None,
) -> dict:
    """`hide` None = what parts of this slot usually hide, when the new part is about as large as the old one."""
    make = [drawn(w) for w in make]
    if not word and not make:
        raise ForgeError("which menu should the part stand in?", "add --slot, for example --slot spoiler", next="fivemforge data vehicle-slots")
    row = slot(word or MAKE[make[0]])
    items = _items(res, row, files, make, at, mesh or {})
    fleet, car = edit.pick(res, name)
    name = car.name.lower()
    yft = reshape.Files(edit.file_of(fleet, f"{name}.yft"))
    ytd = edit.file_of(fleet, f"{(car.text('txdName') or name).lower()}.ytd", False) or yft.main.with_name(f"{name}.ytd")
    _variation(fleet, name)
    on, solid, off = _bones(model.read(yft.main), row, bone, hide)
    taken = {k.lower().removesuffix(".yft") for k in fleet.stream} | {
        p.text_of("modelName").lower() for k in fleet.kits for p in k.item.items("visibleMods")
    }
    free = (n for i in range(1, 1000) if (n := f"{name}_{row['slot']}_{i}") not in taken)
    for item in items:
        item["name"] = next(free)
    with tempfile.TemporaryDirectory(prefix="forge-part-") as t:
        room = Path(t)
        reshape.unpack(yft, room / "in")
        job = {"folder": str(room / "in"), "name": name, "out": str(room / "made"), "texture": (mesh or {}).get("texture") or 1024}
        said = reshape.ask("vehicle_part.py", {**job, "slot": row["slot"], "bone": on, "hide": off, "items": items})
        for item in items:
            xml, new = room / "made" / f"{item['name']}.yft.xml", room / "new" / f"{item['name']}.yft"
            if not xml.is_file():
                raise ForgeError(
                    f"Sollumz did not write {item['name']}", "; ".join(said.get("blender_warnings", [])[:4]) or "report it: a forge bug", code=3
                )
            reshape.pack(xml, new, None, yft.main)
            back = model.read(new)
            if [b.lower() for b in back.bones] != [item["name"]] or not back.children:
                raise ForgeError(f"{item['name']} did not read back with its bone and its collision", "report it: a forge bug", code=3)
        if said["textures"]:
            reshape.add_textures(ytd if ytd.is_file() else None, room / "new" / ytd.name, said["textures"], room / "made")
            shutil.copyfile(room / "new" / ytd.name, ytd)
        folder = yft.main.parent / "mods"
        folder.mkdir(exist_ok=True)
        for item in items:
            shutil.copyfile(room / "new" / f"{item['name']}.yft", folder / f"{item['name']}.yft")
    texts, rows, shown = {}, [], []
    for i, (p, item) in enumerate(zip(said["parts"], items)):
        plain = f"{row['label']} {p['name'].rsplit('_', 1)[1]}"
        text = labels[i] if i < len(labels) else item["make"].replace("_", " ").capitalize() if item.get("make") else plain
        key = re.sub(r"\W", "", p["name"]).upper()
        texts[key] = text
        gone = off if p["replaces"] or hide is not None else []
        rows.append(entry(p["name"], key, row, on, solid, gone))
        shown.append(
            {
                "name": p["name"],
                "label": text,
                "slot": row["slot"],
                "mod_type": row["id"],
                "bone": on,
                "where": p["where"],
                "size_m": p["size"],
                "triangles": p["triangles"],
                "hides": gone,
            }
        )
    kit, notes = offer(res, name, rows, around)
    file = names(res, texts)
    prove(res, name, [r["modelName"] for r in rows])
    return {
        "vehicle": name,
        "parts": shown,
        "kit": kit,
        "labels": file,
        "notes": [*notes, *said["notes"]],
        "script": "SetVehicleModKit(vehicle, 0), then SetVehicleMod(vehicle, <mod_type>, n, false); n counts from 0 in every slot, -1 takes the part off",
    }


def prove(res: Resource, name: str, parts: list[str]) -> None:
    """Read everything again the way the game does: car, kit, part, file."""
    fleet = Fleet([Resource(res.path)])
    own = kit_of(fleet, name)[2]
    have = [p.text_of("modelName").lower() for p in own.item.items("visibleMods")] if own else []
    if lost := [p for p in parts if p.lower() not in have or f"{p.lower()}.yft" not in fleet.stream]:
        raise ForgeError(f"{', '.join(lost)} did not arrive in the kit of {name}", "nothing was kept; report it: a forge bug", code=3)


def astray(res: Resource, name: str, most: int = 40) -> tuple[list[dict], int]:
    """Parts of the car's kit that hang beside it: modelled where they sit on the car, while the game counts from the bone. -> (findings, opened)"""
    fleet = Fleet([res])
    own = kit_of(fleet, name)[2]
    file = fleet.stream.get(f"{name.lower()}.yft")
    if own is None or not file:
        return [], 0
    rows = [(p.text_of("modelName").lower(), p.text_of("bone").lower()) for p in own.item.items("visibleMods")]
    rows = [(n, b, fleet.stream[f"{n}.yft"][0][1]) for n, b in rows if f"{n}.yft" in fleet.stream][:most]
    if not rows:
        return [], 0
    car, out = model.read(file[0][1]), []
    with tempfile.TemporaryDirectory(prefix="forge-kit-") as td:
        xml = [Path(td) / f"{i}.xml" for i in range(len(rows))]
        rage.batch([["to-xml", f, x] for (_, _, f), x in zip(rows, xml)])
        for (part, bone, _), x in zip(rows, xml):
            box = model.extent(x) if x.is_file() else None
            if not box:
                continue
            at = car.bones.get(bone, {"pos": (0, 0, 0)})["pos"]
            gap = max(max(car.box[0][k] - box[1][k] - at[k], box[0][k] + at[k] - car.box[1][k]) for k in range(3))
            if gap > 0.4:
                home = (
                    f"it was modelled where it sits on the car; move it by {' '.join(f'{-v:g}' for v in at)}"
                    if any(abs(v) > 0.3 for v in at)
                    else "move it onto the car"
                )
                out.append(
                    {
                        "level": "warning",
                        "part": part,
                        "problem": f"{part} hangs {gap:.1f} m beside the car: a part is placed from its bone {bone}",
                        "fix": f"{home}, or build it with fivemforge vehicle part",
                    }
                )
    return out, len(rows)


# ---- list and take out ------------------------------------------------------------------------------------------------------------------------


def listing(res: Resource, name: str | None) -> dict:
    fleet, car = edit.pick(res, name)
    name = car.name.lower()
    _, ref, own = kit_of(fleet, name)
    if own is None:
        plain = ref is None or ref.value.startswith("0_")
        return {
            "vehicle": name,
            "kit": ref.value if ref is not None else None,
            "parts": 0,
            "note": "the plain kit of the game: engine, brakes, gearbox, armour, horns, no parts of its own"
            if plain
            else "a kit of the game or of another resource",
            "next": f"fivemforge vehicle part {packs.quoted(res.path)} --generate wing",
        }
    known, texts = {r[1]: r for r in tables.table("vehicle-slots").rows}, {k.upper(): v for k, v in fleet.labels[0].items()}
    slots: dict[str, list] = {}
    for p in own.item.items("visibleMods"):
        kind, part = p.text_of("type"), p.text_of("modelName")
        off = [b.value for b in p.items("turnOffBones") if b.value]
        row = {
            "n": len(slots.get(kind, [])),
            "name": part,
            "label": texts.get(p.text_of("modShopLabel").upper(), p.text_of("modShopLabel")),
            "bone": p.text_of("bone"),
            **({"hides": off} if off else {}),
            **({} if f"{part.lower()}.yft" in fleet.stream else {"file": "not in this resource"}),
        }
        slots.setdefault(kind, []).append(row)
    return {
        "vehicle": name,
        "kit": own.name,
        "id": own.id,
        "file": own.file,
        "parts": sum(map(len, slots.values())),
        "slots": {f"{known[k][2] if k in known else k} ({known[k][0] if k in known else '?'})": v for k, v in slots.items()},
        "upgrades": dict(Counter(s.text_of("type")[4:].lower() for s in own.item.items("statMods"))),
        "script": "SetVehicleModKit(vehicle, 0), then SetVehicleMod(vehicle, <number in brackets>, <n>, false)",
    }


def take(res: Resource, name: str | None, parts: list[str]) -> dict:
    fleet, car = edit.pick(res, name)
    own = kit_of(fleet, car.name.lower())[2]
    have = {p.text_of("modelName").lower(): p for p in own.item.items("visibleMods")} if own else {}
    parts = list(dict.fromkeys(p.lower().removesuffix(".yft") for p in parts))
    for p in parts:
        if p not in have:
            near = difflib.get_close_matches(p, have, 3, 0.4)
            raise ForgeError(
                f"{car.name} has no part {p!r}",
                f"closest: {', '.join(near)}" if near else f"see its parts: fivemforge vehicle kit {packs.quoted(res.path)}",
            )
        own.meta.remove(have[p])
    own.meta.save()
    used = {x.text_of("modelName").lower() for k in Fleet([Resource(res.path)]).kits for x in k.item.items("visibleMods")}
    gone = []
    for p in parts:
        for _, file in fleet.stream.get(f"{p}.yft", []) if p not in used else []:
            file.unlink()
            gone.append(file.relative_to(res.path).as_posix())
    return {"vehicle": car.name.lower(), "kit": own.name, "removed": parts, "files_removed": gone, "parts_left": len(have) - len(parts)}
