"""Whole jobs on packs: build, merge with a table of moved numbers, split, replacement packs, changing one item."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

from .. import rage
from ..util import ForgeError, replace_retry, save_json, write_text
from . import names, numbers, pack, ymt
from .pack import Collection, Found, Item

REMAP = "remap.json"
ABOUT = (
    "Old place -> new place of every item, as runs of consecutive local indexes: from collection, slot, first index, count, to "
    "collection, first index there."
)


def out_folder(out, inputs: list, force: bool) -> Path:
    if not out:
        raise ForgeError("where should the resource go?", "add --out resources/<name>")
    pack.check_out(Path(out), inputs, force)
    return Path(out)


def pack_name(name: str | None, out: Path) -> str:
    return pack.check_name(name or pack.last_build(out).get("pack") or re.sub(r"[^a-z0-9]+", "_", out.name.lower()).strip("_"))


def report(collections: list[Collection], edition: str = "legacy") -> list[dict]:
    """Per collection: what it holds and the first global number of each slot when this is the only custom pack."""
    out, start = [], {ped: numbers.totals(ped, edition) for ped in names.PEDS.values()}
    for c in collections:
        row = {
            "collection": c.name,
            "ped": c.ped,
            "drawables": c.count(),
            "textures": sum(len(i.textures) for items in c.items.values() for i in items),
        }
        if c.ped in start and not numbers.official(c.ped, c.name):
            row["first_global"] = {s: start[c.ped].get(s, 0) for s in row["drawables"]}
            for s, n in row["drawables"].items():
                start[c.ped][s] = start[c.ped].get(s, 0) + n
        out.append(row)
    return out


def usable(found: Found) -> None:
    """Refuse files that cannot be moved into another pack."""
    bad: dict[str, list] = {}
    for f in [*(f for _, i in found.items for f in (i.model, *i.textures, *i.alternates.values()) if f), *found.replacements]:
        if f.suffix.lower() in (".ydd", ".ytd"):
            h = rage.header(f)
            kind = h["kind"] if "version" not in h else "enhanced" if h["edition"] == "enhanced" else ""
            if kind:
                bad.setdefault(kind, []).append(f.name)
    for kind, files in bad.items():
        some = f"{len(files)} files, for example {files[0]}, "
        if kind.startswith("escrowed"):
            raise ForgeError(
                some + "are protected by Asset Escrow",
                "keep escrowed packs as they are; they are tied to their names and cannot be moved into another collection",
            )
        if kind == "enhanced":
            raise ForgeError(
                some + "are GTA V Enhanced files",
                "use the Legacy version of the pack and add --edition both, or convert its files first: fivemforge asset convert <folder> "
                "--to legacy --out <folder>",
            )
        raise ForgeError(
            some + f"are no game files but: {kind}", "git lfs pull" if "LFS" in kind else "copy the files again; fivemforge clothing check lists them"
        )


def merge(folders: list, out: Path, name: str, edition: str, fmt: str = "auto", force: bool = False) -> dict:
    found = pack.read(*folders)
    if not found.collections:
        raise ForgeError("no clothing collection in these folders", "pass resources with a <ped>_<collection>.ymt")
    seen: dict = {}
    for c in found.collections:
        key = (c.ped, c.name)
        if key in seen:
            raise ForgeError(
                f"{c.name} is in {seen[key].folder.name} and in {c.folder.name}", "only one of them works on a server; leave the other out"
            )
        seen[key] = c
    usable(found)
    kept = [c for c in found.collections if numbers.official(c.ped, c.name)]
    old = [c for c in found.collections if c not in kept]
    mine, _ = pack.keep_numbers([(c.ped, i) for c in old for items in c.items.values() for i in items], out, name, force)
    new = pack.arrange(mine, name)
    extra = list(found.replacements)
    for c in kept:  # changes to a collection of the game stay what they are
        extra += [c.ymt, *(f for items in c.items.values() for i in items for f in (i.model, *i.textures, *i.alternates.values(), i.cloth) if f)]
    got = pack.write(new, out, name, edition, fmt, extra)
    save_json(out / REMAP, {"about": ABOUT, "rows": remap(places(old), new)}, indent=1)
    left = sum(c.shop.entries for c in found.collections if c.shop)
    notes = [*found.notes, *got["notes"]]
    if left:
        notes.append(f"{left} shop entries (prices, labels, forced pieces) are not carried over; most clothing scripts never read them")
    if found.other:
        notes.append(f"not merged: {len(found.other)} other files, for example {found.other[0]}")
    if kept:
        notes.append(f"kept as changes to the game's own collections: {', '.join(c.name for c in kept)}")
    return {
        "collections": report(new, edition),
        "before": len(found.collections),
        "files": got["files"],
        "moved": len(mine),
        "replacements": len(extra),
        "notes": notes,
    }


def places(collections: list[Collection]) -> list:
    return [(c.ped, c.name, slot, i, item) for c in collections for slot, items in c.items.items() for i, item in enumerate(items)]


def remap(old: list, new: list[Collection]) -> list[dict]:
    """[(ped, collection, slot, number, item)] and the new collections -> rows of the table."""
    where, rows = pack.positions(new), []
    for ped, name, slot, i, item in old:
        if id(item) not in where:
            continue
        to, _, at = where[id(item)]
        last = rows[-1] if rows else None
        if (
            last
            and (last["ped"], last["from"], last["slot"], last["to"]) == (ped, name, slot, to.name)
            and last["first"] + last["count"] == i
            and last["at"] + last["count"] == at
        ):
            last["count"] += 1
        else:
            rows.append({"ped": ped, "from": name, "slot": slot, "first": i, "count": 1, "to": to.name, "at": at})
    return rows


def split(folder, out: Path, name: str, by: str, edition: str, force: bool) -> list[dict]:
    """Several resources from one: by ped, by slot, or by number of items."""
    found = pack.read(folder)
    if not found.items:
        raise ForgeError(f"no clothing collection in {folder}", "pass a resource with a <ped>_<collection>.ymt")
    usable(found)
    groups: dict[str, list] = {}
    for i, (ped, item) in enumerate(found.items):
        if by == "ped":
            key = "male" if ped == names.PEDS["m"] else "female" if ped == names.PEDS["f"] else ped
        elif by == "slot":
            key = item.slot
        elif by.isdigit() and int(by) > 0:
            key = str(i // int(by) + 1)
        else:
            raise ForgeError(f"--by {by}: unknown", "ped, slot or a number of items per resource")
        groups.setdefault(key, []).append((ped, item))
    if len(groups) == 1:
        raise ForgeError(f"everything falls into one part ({next(iter(groups))})", "choose another --by")
    parts = [(f"{name}_{key}", items) for key, items in sorted(groups.items(), key=lambda g: (g[0] == "female", int(g[0]) if g[0].isdigit() else 0))]
    for part, _ in parts:
        pack.check_name(part)
        pack.check_out(out / part, [folder], force)
    done, moved, old = [], [], places(found.collections)
    for part, items in parts:
        cols = pack.arrange(items, part)
        pack.write(cols, out / part, part, edition, extra=found.replacements if not done else ())
        moved += remap(old, cols)
        done.append({"resource": str(out / part), "collections": report(cols, edition)})
    save_json(out / f"{name}_{REMAP}", {"about": ABOUT, "rows": moved}, indent=1)
    return done


# ---- replacing items of the game -----------------------------------------------------------------------------------------------


def target(text: str, edition: str = "legacy", build: int = numbers.NEWEST) -> tuple[str, str, dict]:
    """'m/jbib_003', 'm/jbib 312' (global), 'f/mp_f_2023_02/lowr_004' -> (ped, slot, official item)"""
    m = re.fullmatch(r"\s*(m|f|male|female)\s*/\s*(?:([a-z0-9_]+)\s*/\s*)?([a-z_]+?)([_ ])(\d{1,4})(?:_[ur])?\s*", text.lower())
    slot = names.find_slot(m[3]) if m else None
    if not slot:
        raise ForgeError(
            f"{text!r} names no item of the game",
            'm/jbib_003 (an item of the base game), m/mp_m_2023_02/jbib_004 (of a DLC) or "m/jbib 312" (the number in a clothing menu)',
        )
    ped, number = names.PEDS[names.PED_WORD[m[1]]], int(m[5])
    if m[2] or m[4] == "_":
        return ped, slot, numbers.to_global(ped, m[2] or "", slot, number, edition, build)
    return ped, slot, numbers.to_local(ped, slot, number, edition, build)


def replace(source, where: str, out: Path, name: str, edition: str) -> dict:
    """Stream-only resource that shows other files in place of an item of the game."""
    ped, slot, item = target(where, edition)
    source = Path(source)
    found = pack.scan(source if source.is_dir() else source.parent, ped, slot)
    items = [i for _, i in found.items if source.is_dir() or i.label.lower() == source.name.lower()]
    if len(items) != 1:
        raise ForgeError(f"{len(items)} models in {source}, and one item is replaced", "pass the .ydd itself")
    new, notes = items[0], []
    usable(Found(items=[(ped, new)]))
    prefix = f"{names.owner(ped, item['collection'], slot)}^"
    have, room = len(new.textures), item["textures"]
    if have > room:
        notes.append(
            f"the item of the game has {room} textures; {have - room} more cannot be selected and are left out. Build an add-on item to have more"
        )
    if have < room:
        notes.append(
            f"textures {names.LETTERS[have]} to {names.LETTERS[room - 1]} stay the game's own and will not fit another model; add your own for them"
        )
    if item["skin"] != new.raced:
        notes.append(
            "the item of the game shows skin (_r), so the ped's skin texture is used for it"
            if item["skin"]
            else "the item of the game is an _u item, so skin on this model keeps one colour"
        )
    with pack.staged(out) as folder:
        stream = folder / "stream"
        jobs = [("copy", new.model, stream / item["model"])]
        for i, t in enumerate(new.textures[:room]):
            n = names.texture(slot, item["local"], i, item["skin"])
            jobs.append(("copy" if t.suffix.lower() == ".ytd" else "ytd", t, stream / f"{prefix}{n}.ytd", n, "auto"))
        pack.run_jobs(jobs)
        if edition in ("enhanced", "both"):
            pack.enhance(stream, folder / "stream_enhanced")
        write_text(folder / "fxmanifest.lua", pack.manifest(name, [], edition))
        save_json(
            folder / pack.MARK,
            {"about": "Replaces an item of the game. Not needed by the server.", "replaces": {"ped": ped, "slot": slot, **item}},
            indent=1,
        )
    return {"replaces": {"ped": ped, "slot": slot, **item}, "files": [j[2].name for j in jobs][:8], "notes": notes}


# ---- one item of a finished pack -------------------------------------------------------------------------------------------------


def find(found: Found, text: str) -> tuple[Collection, str, int, Item]:
    """'m/jbib_003' or 'street_m/jbib_003'"""
    m = re.fullmatch(r"(?:([a-z0-9_]+)/)?([a-z_]+?)[_ ](\d{1,3})", text.lower().strip())
    slot = names.find_slot(m[2]) if m else None
    if not slot:
        raise ForgeError(f"{text!r} is no item", "collection/slot_number, for example street_m/jbib_003")
    word = m[1] or ""
    hits = [c for c in found.collections if not word or c.name == word or c.ped == names.PEDS.get(names.PED_WORD.get(word, ""), "")]
    hits = [c for c in hits if int(m[3]) < len(c.items.get(slot, ()))]
    if len(hits) != 1:
        have = ", ".join(f"{c.name} ({len(c.items.get(slot, ()))} {slot})" for c in found.collections[:6])
        raise ForgeError(f"{len(hits)} items match {text!r}", f"the pack holds: {have}")
    return hits[0], slot, int(m[3]), hits[0].items[slot][int(m[3])]


def add_textures(folder: Path, item: tuple, new: list[Path], force: bool) -> list[str]:
    """Write further textures of an item into the pack itself: files, variation file and items.json; nothing else changes."""
    c, slot, number, it = item
    folder, have = Path(folder), len(it.textures)
    index = pack.last_build(folder)
    if not index and not force:
        raise ForgeError(
            f"{folder} was not made by the forge, and its variation file would be rewritten",
            "add --force to do it, or --out <folder> to write loose images",
        )
    if not (folder / "stream").is_dir() and (folder / "stream_enhanced").is_dir():
        raise ForgeError("this pack holds Enhanced files only", "add the textures to its source folder and build again")
    if have + len(new) > pack.TEXTURES:
        raise ForgeError(
            f"{slot}_{number:03d} has {have} textures and the format holds {pack.TEXTURES}", "put the rest on a second item with the same model"
        )
    owner, home = names.owner(c.ped, c.name, slot), (it.model or c.ymt).parent
    stems = [names.texture(slot, number, have + i, it.raced) for i in range(len(new))]
    made = [f"{owner}^{n}.ytd" for n in stems]
    with tempfile.TemporaryDirectory(prefix=".forge-", dir=folder) as td:  # all encoded before the pack changes
        pack.run_jobs([("ytd", t, Path(td) / f, n, "auto") for t, f, n in zip(new, made, stems)])
        for f in made:
            replace_retry(Path(td) / f, home / f)
    row = it.row
    more = [(*row.textures[-1][:2], have + i, *row.textures[-1][3:]) if isinstance(row, ymt.Prop) else row.textures[-1] for i in range(len(new))]
    row.textures = [*row.textures, *more]
    it.textures += [home / f for f in made]
    ymt.write(ymt.variation_xml(pack.variation(c)), c.ymt)
    if index:
        index["collections"][c.name]["items"][slot][number]["textures"] += [f"+{f}" for f in made]
        save_json(folder / pack.MARK, index, indent=1)
    if (folder / "stream_enhanced").is_dir():
        pack.enhance(folder / "stream", folder / "stream_enhanced")
    return made
