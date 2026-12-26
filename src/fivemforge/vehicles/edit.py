"""Changes to vehicle resources that exist: liveries, siren lights, ids. Metas are edited in place, so comments and layout stay.

liveries(res, "mycar", [Path("police.png")])
lights(res, "mycar", "double", ["red", "blue"], 500)
ids(resources)                       # every kit, siren and light id with its users and conflicts
ids(resources, apply=True)           # give the conflicting ones free ids
"""

from __future__ import annotations

import difflib
import re
import shutil
import tempfile
from pathlib import Path

from .. import rage
from ..assets import images
from ..resources import Resource, glob_regex
from ..util import ForgeError, read_text, write_text
from . import data, livery, metas, model, packs, siren
from .fleet import Fleet, Item

MOST_LIVERIES = 30
SERVICE = {"FLAG_LAW_ENFORCEMENT", "FLAG_EMERGENCY_SERVICE"}


def pick(res: Resource, name: str | None) -> tuple[Fleet, Item]:
    """The car that is meant; a resource with one car needs no name."""
    fleet = Fleet([res])
    if fleet.broken:
        _, rel, e = fleet.broken[0]
        raise ForgeError(f"{rel}: {e}", e.fix)
    names = [c.name.lower() for c in fleet.cars]
    if not names:
        raise ForgeError(f"{res.name} has no vehicle", "a vehicle resource has a vehicles.meta with an <InitDatas> item")
    if name is None and len(set(names)) > 1:
        raise ForgeError(f"{res.name} has {len(names)} vehicles", f"say which with --car: {', '.join(names[:12])}")
    if name is not None and name.lower() not in names:
        near = difflib.get_close_matches(name.lower(), names, 3, 0.5)
        raise ForgeError(f"{res.name} has no vehicle {name!r}", f"closest: {', '.join(near)}" if near else f"it has {', '.join(names[:12])}")
    return fleet, next(c for c in reversed(fleet.cars) if name is None or c.name.lower() == name.lower())


def file_of(fleet: Fleet, name: str, need: bool = True) -> Path | None:
    """The Legacy copy of a streamed file, checked for being readable."""
    rows = [p for r, p in fleet.stream.get(name.lower(), []) if p.relative_to(r.path).parts[0].lower() == "stream"]
    if not rows:
        if need:
            raise ForgeError(f"{name} is not in stream/", "the vehicle is not complete: fivemforge vehicle check <resource>")
        return None
    head = rage.header(rows[0])
    if "edition" not in head:
        raise ForgeError(
            f"{name} is {head['kind']}", "only the author of an escrowed file can change it" if "escrow" in head["kind"] else "export it again"
        )
    return rows[0]


def set_flags(car: Item, add: set[str]) -> list[str]:
    node = car.item.get("flags")
    have = node.value.split() if node else []
    new = sorted(add - set(have))
    if new and node:
        car.meta.set(node, " ".join([*have, *new]))
    elif new:
        car.meta.insert_after(car.item.kids[-1], metas.render("flags", " ".join(new)))
    return new


def twin_note(res: Resource) -> list[str]:
    return (
        [f"stream_enhanced/ is now older than stream/: fivemforge asset convert {packs.quoted(res.path)} --to enhanced --force"]
        if (res.path / "stream_enhanced").is_dir()
        else []
    )


# ---- liveries ----------------------------------------------------------------------------------------------------------


def liveries(res: Resource, name: str | None, pictures: list[Path], template: Path | None = None, size: int = 1024) -> dict:
    """Add pictures as liveries. A car whose paint has no livery layer gets one first. `template` alone changes nothing."""
    fleet, car = pick(res, name)
    name, txd = car.name.lower(), (car.text("txdName") or car.name).lower()
    main, close = file_of(fleet, f"{name}.yft"), file_of(fleet, f"{name}_hi.yft", False)
    ytd = file_of(fleet, f"{txd}.ytd")
    for p in pictures:
        if not p.is_file():
            raise ForgeError(f"no file {p}", "check the path")
    before = model.liveries(model.read(main), model.textures(ytd))
    out: dict = {"vehicle": name}
    with tempfile.TemporaryDirectory(prefix="forge-livery-") as t:
        td = Path(t)
        work = [shutil.copy2(f, td / f.name) for f in (main, close) if f]
        work = [Path(f) for f in work]
        fresh = before["sampler"] is None
        prefix = f"{name}_sign_" if fresh else before["prefix"]
        if fresh:
            layer = livery.add_layer(work, prefix + "1")
            out["layer"] = f"new on {', '.join(layer['files'])}: the paint had none"
        have = 0 if fresh else before["count"]
        if have + len(pictures) > MOST_LIVERIES:
            raise ForgeError(f"{have + len(pictures)} liveries: the game shows {MOST_LIVERIES}", "leave some out, or use a second model")
        if template:
            if template.suffix.lower() != ".png":
                raise ForgeError(f"{template.name}: the template is a .png", f"--template {template.stem or name}.png")
            out |= livery.template(work[0], template)
        if not pictures:
            out["changed"] = False
            out["next"] = f"paint on it (clear pixels show the car's own colour), then: fivemforge vehicle livery {packs.quoted(res.path)} <image>"
            return out
        added, notes = {}, []
        for i, p in enumerate(pictures, have + 1):
            _, plan = images.encode(p, td / "dds", f"{prefix}{i}", most=size)
            added[f"{prefix}{i}"] = {"from": p.name, "size": f"{plan.width}x{plan.height}", "format": plan.format}
            if fresh and plan.was[0] != plan.was[1]:
                notes.append(f"{p.name} is {plan.was[0]}x{plan.was[1]}: the template is square, so it is stretched")
        rage.set_textures(ytd, td / ytd.name, td / "dds")
        old, new = model.textures(ytd), model.textures(td / ytd.name)
        after = model.liveries(model.read(work[0]), new)
        if (set(old) | set(added)) - set(new) or after["count"] != have + len(pictures) or not after["sampler"]:
            raise ForgeError(f"{ytd.name}: the liveries did not read back", "report it: a forge bug", code=3)
        for f, target in zip([*work, td / ytd.name], [*[x for x in (main, close) if x], ytd]):
            shutil.copyfile(f, target)
    if set_flags(car, {"FLAG_HAS_LIVERY"}):
        car.meta.save()
        out["flag"] = "FLAG_HAS_LIVERY set in " + car.file
    out |= {
        "changed": True,
        "added": added,
        "liveries": after["count"],
        "use": f"SetVehicleLivery(vehicle, n) with n from 0 to {after['count'] - 1}; the texture {prefix}1 is number 0",
    }
    if notes := notes + twin_note(res):
        out["notes"] = notes
    return out


# ---- siren lights --------------------------------------------------------------------------------------------------------


def lights(res: Resource, name: str | None, pattern: str, colours: list[str], bpm: int, around: Fleet, wigwag: bool = True) -> dict:
    """Write a siren setting for the car's lamps into carcols.meta and point the car at it."""
    fleet, car = pick(res, name)
    name = car.name.lower()
    bones = siren.lamps(model.read(file_of(fleet, f"{name}.yft")).bones)
    rows = fleet.variations.get(name)
    if not rows:
        raise ForgeError(f"{name} has no carvariations entry", "sirens hang on it: add one, or make the resource again with fivemforge vehicle new")
    look = rows[-1]
    now = look.text("sirenSettings")
    own = next((s for s in reversed(fleet.sirens) if str(s.id) == now), None)
    shared = own and any(v[-1].text("sirenSettings") == now for n, v in {**fleet.variations, **around.variations}.items() if n != name)
    if own and shared:
        own = None  # another car keeps the old lights
    number = own.id if own else packs.Ids(_both(fleet, around)).small("sirens")
    row = siren.settings(f"{name} {pattern}", bones, pattern, colours, number, bpm, wigwag)
    metas_changed = {look.meta.path: look.meta}
    if own:
        own.meta.replace(own.item.start, own.item.end, metas.render("Item", row).strip())
        metas_changed[own.meta.path] = own.meta
        where = own.file
    else:
        carcols = next(((rel, m) for _, rel, m in reversed(fleet.metas) if m.kind == "carcols"), None)
        if carcols:
            where, meta = carcols
            _append(meta, "Sirens", row)
            metas_changed[meta.path] = meta
        else:
            where = str(Path(car.file).with_name("carcols.meta").as_posix())
            if (res.path / where).exists():
                raise ForgeError(f"{where} exists but is not loaded by the manifest", f"add data_file 'CARCOLS_FILE' '{where}' first")
            write_text(res.path / where, metas.document("CVehicleModelInfoVarGlobal", {"Sirens": [row]}))
            declare(res, "carcols", where)
    node = look.item.get("sirenSettings")
    if node is not None:
        look.meta.set(node, str(number))
    else:
        look.meta.insert_after(look.item.kids[-1], metas.render("sirenSettings=", str(number)))
    flagged = set_flags(car, {"FLAG_EMERGENCY_SERVICE"}) if not SERVICE & set(car.text("flags").split()) else []
    if flagged:
        metas_changed[car.meta.path] = car.meta
    for m in metas_changed.values():
        m.save()
    step = 60 / bpm
    return {
        "vehicle": name,
        "siren_id": number,
        "file": where,
        "pattern": pattern,
        "round_seconds": round(32 * step, 2),
        "lamps": siren.strip(row),
        "headlights": "flash left and right in turn" if wigwag else "unchanged",
        **({"flag": f"{flagged[0]} set in {car.file}: it switches the siren on"} if flagged else {}),
        "changed": sorted({str(p.relative_to(res.path).as_posix()) for p in metas_changed} | {where}),
    }


def _both(a: Fleet, b: Fleet) -> Fleet:
    out = Fleet([])
    out.kits, out.sirens, out.lights = a.kits + b.kits, a.sirens + b.sirens, a.lights + b.lights
    return out


def _append(meta: metas.Meta, group: str, row: dict) -> None:
    """Add an item to a list of a meta, whatever that list looks like now."""
    field = meta.root.get(group)
    text = metas.render("Item", row, 2)
    if field is None:
        close = meta.raw.rindex(b"</", meta.root.start, meta.root.end)
        meta.replace(close, close, f"  <{group}>\n{text}\n  </{group}>\n")
    elif field.kids:
        meta.replace(field.kids[-1].end, field.kids[-1].end, "\n" + text)
    else:
        meta.replace(field.start, field.end, f"<{group}>\n{text}\n  </{group}>")


def declare(res: Resource, kind: str, rel: str) -> None:
    """Make the manifest load a meta."""
    sent = any(glob_regex(v).fullmatch(rel) for v in res.manifest.values("file"))
    lines = [f"data_file '{metas.FILE_TYPE[kind]}' '{rel}'"] if sent else [f"file '{rel}'", f"data_file '{metas.FILE_TYPE[kind]}' '{rel}'"]
    text = read_text(res.manifest_path).rstrip("\n") + "\n\n" + "\n".join(lines) + "\n"
    write_text(res.manifest_path, text.replace("\n", metas.newline(res.manifest_path.read_bytes())))


# ---- ids ---------------------------------------------------------------------------------------------------------------------


def ids(resources: list[Resource], apply: bool = False, edition: str = "legacy") -> dict:
    """Every kit, siren and light id of a server: who uses it and which clash. The first owner keeps an id, the others move."""
    fleet = Fleet(resources)
    base = data.base()
    free = packs.Ids(fleet, edition)
    rows, changes, touched = [], [], {}
    limit = 65535 if edition == "legacy" else 1023
    vanilla_kits = {int(k): v.lower() for k, v in base["kits"].items()}
    owners: dict = {}

    def touch(item: Item) -> metas.Meta:
        return touched.setdefault(item.meta.path, item.meta)

    names: dict[str, Item] = {}
    for k in fleet.kits:
        users = sorted(
            n
            for n, vs in fleet.variations.items()
            for v in vs
            if v.res is k.res and k.name.lower() in {x.value.lower() for x in v.item.items("kits")}
        )
        problem = (
            "no id"
            if k.id is None
            else f"id outside 0 to {limit}"
            if not 0 <= k.id <= limit
            else f"the game's {base['kits'][str(k.id)]} has this id"
            if vanilla_kits.get(k.id, k.name.lower()) != k.name.lower() and k.name not in base["names"]["kit"]
            else f"{owners[k.id].name} in {owners[k.id].res.name} has it too"
            if k.id in owners
            else f"{names[k.name.lower()].res.name} has a kit with this name too"
            if k.name.lower() in names
            else ""
        )
        rows.append({"what": "kit", "id": k.id, "name": k.name, "resource": k.res.name, "cars": users, "problem": problem})
        if not problem:
            owners[k.id] = names[k.name.lower()] = k
            continue
        new = free.kit(k.name)
        free.kits[new] = k.name.lower()
        title = f"{new}_{re.sub(r'^[0-9]+_', '', k.name) or 'modkit'}"
        changes.append({"kit": k.name, "resource": k.res.name, "id": f"{k.id} -> {new}", "name": title})
        id_, called = k.item.get("id"), k.item.get("kitName")
        if id_ is not None:
            touch(k).set(id_, str(new))
        elif called is not None:
            touch(k).insert_after(called, f'<id value="{new}" />')
        if called is not None:
            touch(k).set(called, title)
        elif id_ is not None:
            touch(k).insert_after(id_, f"<kitName>{title}</kitName>")
        else:
            changes.pop()  # an empty entry: nothing in it to give an id to
        alone = sum(x.name.lower() == k.name.lower() for x in fleet.kits) == 1
        for vs in fleet.variations.values():
            for v in vs:
                for ref in v.item.items("kits"):
                    if ref.value.lower() == k.name.lower() and (alone or v.res is k.res):
                        touch(v).set(ref, title)
    for what, field, items in (("sirens", "sirenSettings", fleet.sirens), ("lights", "lightSettings", fleet.lights)):
        vanilla = {int(i): v["name"] if isinstance(v, dict) else v for i, v in base[what].items()}
        first: dict[int, Item] = {}
        for i, s in enumerate(items):
            mine = [v for vs in fleet.variations.values() for v in vs if v.res is s.res and v.text(field) == str(s.id)]
            later = any(x.res is s.res and x.id == s.id for x in items[i + 1 :])  # inside one resource the last file wins
            over = s.id in vanilla and vanilla[s.id].lower() != s.name.lower()
            problem = (
                "no usable id"
                if s.id is None or not 0 < s.id < 255
                else f"{first[s.id].name} in {first[s.id].res.name} has it too"
                if s.id in first
                else "a later file of this resource uses the id again"
                if later
                else f"it replaces the game's {vanilla[s.id]}"
                if over
                else ""
            )
            rows.append(
                {
                    "what": what[:-1],
                    "id": s.id,
                    "name": s.name,
                    "resource": s.res.name,
                    "cars": sorted(v.name.lower() for v in mine),
                    "problem": problem,
                }
            )
            if not problem or over and not mine and s.id not in first and not later:  # nobody here uses it: replacing the game's lights is the point
                if s.id is not None:
                    first.setdefault(s.id, s)
                continue
            new = free.small(what)
            getattr(free, what)[new] = s.name.lower()
            changes.append({what[:-1]: s.name, "resource": s.res.name, "id": f"{s.id} -> {new}"})
            touch(s).set(s.item.get("id"), str(new))
            if not later:
                for v in mine:
                    touch(v).set(v.item.get(field), str(new))
    if apply:
        for m in touched.values():
            m.result()  # all or nothing: a clash of edits shows before the first file is written
        for m in touched.values():
            m.save()
        left = ids([Resource(r.path) for r in resources], False, edition)["conflicts"]
        if left:
            raise ForgeError(f"{len(left)} ids still clash after the change: {left[0]['name']}", "report it: a forge bug", code=3)
    return {
        "ids": rows,
        "conflicts": [r for r in rows if r["problem"] and not (r["problem"].startswith("it replaces") and not r["cars"])],
        "changes": changes,
        "files": sorted(str(p) for p in touched),
    }
