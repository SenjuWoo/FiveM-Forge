"""Which number every piece of clothing has on a server: the game's collections first, then the packs in the order they start.

A pack may keep its models, its .ymt and its thumbnails in three resources. Numbers count through all collections of a ped, so one
pack that is not read right moves everything behind it: such ranges are marked `uncertain`, and packs server.cfg does not start are
listed apart and counted nowhere.
"""
from __future__ import annotations

import re
import struct
from collections import defaultdict
from pathlib import Path

from .. import pictures
from ..server import scope
from ..util import ForgeError, fitting
from . import names, numbers, work, ymt

_THUMB = re.compile(r"^([mf])_([cp])(\d+)_(.+)_(\d+)\.(webp|png|jpg|jpeg)$", re.I)
_YMT = re.compile(r"^(mp_[mf]_freemode_01)_(?:p_)?(.+?)$", re.I)
BASE = ("", "base", "freemode")


def _slot(word: str) -> str:
    slot = names.find_slot(word)
    if not slot:
        raise ForgeError(f"no clothing slot {word!r}", "examples: jbib, lowr, feet, berd, task, p_head; or tops, trousers, shoes, masks, hats")
    return slot


def _thumbs(s: scope.Scope, given: str | None) -> tuple[dict, list[str]]:
    """(m or f, is a prop, slot id, collection, local number) -> picture."""
    named = given or (s.profile.get("catalog") or {}).get("thumbs")
    if named:
        folder = Path(given) if given else s.server / str(named)
        if not folder.is_dir():
            raise ForgeError(f"no thumbnails folder {folder}", "--thumbs <folder>" if given else '"catalog": {"thumbs": ...} in .fivemforge.json names it')
        roots = [folder]
    else:
        roots = [d for r in s.resources for rel in ("web/thumbs", "html/thumbs", "thumbs") if (d := r.path / rel).is_dir()]
    index: dict = {}
    for root in roots:
        for p in sorted(root.iterdir()):
            m = _THUMB.match(p.name)
            if m:
                index.setdefault((m[1].lower(), m[2].lower() == "p", int(m[3]), m[4].lower(), int(m[5])), p)
    return index, [str(r) for r in roots]


def _streamed(resources: list) -> dict:
    """(ped, collection) -> the models and textures that carry its name, in whatever resource they are."""
    out: dict = {}
    for res in resources:
        locked = (res.path / ".fxap").is_file()
        for rel in res.files:
            if not rel.lower().endswith((".ydd", ".ytd")):
                continue
            item = names.parse(Path(rel).stem)
            if not item or not item.owner:
                continue
            ped, collection, _ = names.split_owner(item.owner)
            if not collection:
                continue
            entry = out.setdefault((ped, collection.lower()), {
                "resources": [], "encrypted": False, "slots": defaultdict(lambda: {"models": {}, "textures": defaultdict(set), "raced": set()})})
            if res.name not in entry["resources"]:
                entry["resources"].append(res.name)
            entry["encrypted"] |= locked
            slot = entry["slots"][item.slot]
            if item.kind == "texture":
                slot["textures"][item.number].add(res.path / rel)
            elif item.alternate == 0:
                slot["models"][item.number] = res.path / rel
            if item.raced:
                slot["raced"].add(item.number)
    return out


def _registered(res) -> list[tuple[str, str]]:
    """(ped, collection) in the order of its SHOP_PED_APPAREL_META_FILE lines."""
    out = []
    try:
        lines = res.manifest.meta.get("data_file", [])
    except ForgeError:
        return out
    for e in lines:
        if e.value.upper() != "SHOP_PED_APPAREL_META_FILE" or not isinstance(e.extra, str):
            continue
        for rel in res.expand(e.extra):
            stem = Path(rel).stem
            try:
                stem = ymt.read_shop(res.path / rel).full or stem
            except (ForgeError, OSError):
                pass  # escrowed or broken: its name says the same
            m = _YMT.match(stem)
            if m:
                out.append((m[1].lower(), m[2].lower()))
    return out


def _described(res, rel: str) -> tuple | None:
    """((ped, collection), {slot: textures per item, "12r" = shows skin} or None when it cannot be read) of a .ymt."""
    m = _YMT.match(Path(rel).stem)
    if not m:
        return None
    ped, collection = m[1].lower(), m[2].lower()
    if numbers.official(ped, collection):
        return None
    try:
        v = ymt.read_variation(res.path / rel)
    except (ForgeError, OSError, ValueError, struct.error, IndexError):
        return (ped, collection), None
    slots = {names.COMPONENTS[i]: [f"{len(r.textures)}{'r' if r.raced else ''}" for r in rows]
             for i, rows in v.components.items() if rows and i < len(names.COMPONENTS)}
    slots |= {names.PROPS[i]: [str(len(r.textures)) for r in rows] for i, rows in v.props.items() if rows and i < len(names.PROPS)}
    return (ped, collection), slots


def _guessed(files: dict) -> dict:
    out = {}
    for slot, d in files["slots"].items():
        count = max([*d["models"], *d["textures"]], default=-1) + 1
        if count:
            out[slot] = [f"{len(d['textures'].get(i, ()))}{'r' if i in d['raced'] else ''}" for i in range(count)]
    return out


def scan(server_path, *, edition: str = "legacy", build: int | None = None, thumbs: str | None = None) -> dict:
    """Every collection of both freemode peds with the numbers its items have."""
    s = scope.of(server_path)
    build = s.build_for(build) or numbers.NEWEST
    running = s.started if s.has_cfg else sorted(s.resources, key=lambda r: r.name.lower())
    paths = {r.path for r in running}
    files = _streamed(running)
    index, folders = _thumbs(s, thumbs)

    collections: dict[str, list[dict]] = {ped: [] for ped in names.PEDS.values()}
    offsets: dict[tuple[str, str], int] = {}
    doubt: dict[str, str] = {}
    for ped in collections:
        for name, slots in numbers.loaded(ped, edition, build):
            _push(collections, offsets, ped, name, slots, official=True, meta_resource="game")

    done: set = set()
    for res in running:
        described = dict(filter(None, (_described(res, f) for f in res.files if f.lower().endswith(".ymt"))))
        # Without a line that registers it, a collection still counts here, behind those that have one: `clothing check` reports it.
        keys = [k for k in dict.fromkeys([*_registered(res), *described]) if k[0] in collections and k not in done and not numbers.official(*k)]
        for ped, name in keys:
            slots, own = described.get((ped, name)), files.get((ped, name))
            if slots is None and own is None:
                doubt.setdefault(ped, f"{res.name} registers {name}, and neither a readable .ymt nor its files say how much it holds")
                continue
            done.add((ped, name))
            row = _push(collections, offsets, ped, name, slots or _guessed(own), meta_resource=res.name, files=own, doubt=doubt.get(ped))
            if slots is None:
                row["counted_from"] = "file names: the .ymt cannot be read"
    notes = []
    for (ped, name), own in files.items():
        if ped not in collections or (ped, name) in done or numbers.official(ped, name):
            continue
        if re.match(r"mp_[mf]_", name):  # Rockstar's way to name one
            notes.append(f"{', '.join(own['resources'])}: files for {name}, a name of the game that adds no items; not counted")
        else:
            row = _push(collections, offsets, ped, name, _guessed(own), meta_resource="", files=own, doubt=doubt.get(ped))
            row["counted_from"] = "file names: no resource holds its .ymt, so its place in the order is a guess"

    notes += doubt.values()
    if not s.has_cfg:
        notes.append("no server.cfg here: the packs are counted in alphabetical order; give the server folder for the real one")
    return {
        "server": str(s.server), "build": build, "edition": edition, "collections": collections, "assets": files, "thumbs": index,
        "thumb_dirs": folders, "totals": {f"{ped}:{slot}": n for (ped, slot), n in sorted(offsets.items())}, "notes": notes,
        "not_started": sorted({r.name for r in s.resources if r.path not in paths and any(_YMT.match(Path(f).stem) for f in r.files if f.endswith(".ymt"))}),
    }


def _push(collections, offsets, ped, name, slots, *, official=False, meta_resource="", files=None, doubt=None) -> dict:
    ranges = {}
    for slot, items in slots.items():
        if items:
            first = offsets.get((ped, slot), 0)
            ranges[slot] = {"first": first, "last": first + len(items) - 1, "count": len(items), "items": items}
            offsets[ped, slot] = first + len(items)
    row = {"collection": name, "official": official, "meta_resource": meta_resource, "asset_resources": files["resources"] if files else [],
           "encrypted": bool(files and files["encrypted"]), "slots": ranges}
    if doubt:
        row["uncertain"] = doubt
    collections[ped].append(row)
    return row


def _thumb(got: dict, ped: str, slot: str, collection: str, local: int) -> Path | None:
    short = "m" if ped == names.PEDS["m"] else "f"
    return got["thumbs"].get((short, names.is_prop(slot), names.slot_id(slot), collection.lower() or "base", local))


def resolve_id(text: str, *, server=None, edition: str = "legacy", build: int | None = None, thumbs: str | None = None) -> dict:
    """Global clothing number <-> collection and local number; with `server` through its own packs too."""
    m = re.fullmatch(r"\s*(m|f|male|female)\s*/\s*(?:([a-z0-9_-]+)\s*/\s*)?([a-z_]+?)([_ ])(\d{1,5})(?:_[ur])?\s*", text.lower())
    slot = names.find_slot(m[3]) if m else None
    if not slot:
        raise ForgeError(f"{text!r} is not a clothing id",
                         'use "m/jbib 450" (the number in a menu), "m/mycol/jbib_012" (collection and local number) or "m/jbib_003" (base game)')
    ped, number = names.PEDS[names.PED_WORD[m[1]]], int(m[5])
    wanted = None if m[4] == " " and not m[2] else "" if (m[2] or "") in BASE else m[2]
    head = {"ped": ped, "slot": slot, "slot_id": names.slot_id(slot), "is_prop": names.is_prop(slot)}
    if not server:
        build = build or numbers.NEWEST
        where = f"{m[1]}/{slot} {number}" if wanted is None else f"{m[1]}/{wanted + '/' if wanted else ''}{slot}_{number:03d}"
        return {**head, "build": build, "edition": edition, "global": number, **work.target(where, edition, build)[2]}

    got = scan(server, edition=edition, build=build, thumbs=thumbs)
    word = "male" if ped == names.PEDS["m"] else "female"
    look = f'fivemforge clothing catalog "{server}" --ped {word} --slot {slot}'
    for col in got["collections"][ped]:
        r = col["slots"].get(slot)
        if wanted is not None and col["collection"].lower() == wanted:
            if not r or number >= r["count"]:
                raise ForgeError(f"{col['collection'] or 'the base game'} has {r['count'] if r else 0} {slot} items, numbered from 0", "a lower number", next=look)
            local = number
            break
        if wanted is None and r and r["first"] <= number <= r["last"]:
            local = number - r["first"]
            break
    else:
        total = got["totals"].get(f"{ped}:{slot}", 0)
        raise ForgeError(f"{text}: this server has no such item (build {got['build']}, {total} {slot} items for {word})",
                         next((f"{n} is not started by server.cfg" for n in got["not_started"] if wanted and wanted in n.lower()), "see what it has"), next=look)

    item = r["items"][local]
    own = got["assets"].get((ped, col["collection"].lower()))
    model = own["slots"][slot]["models"].get(local) if own and slot in own["slots"] else None
    skin = item.endswith("r")
    owner = names.owner(ped, col["collection"], slot)
    thumb = _thumb(got, ped, slot, col["collection"], local)
    return {
        **head,
        "global": r["first"] + local,
        "collection": col["collection"] or "base",
        "local": local,
        "textures": int(item.rstrip("r")),
        "skin": skin,
        **{k: col[k] for k in ("official", "meta_resource", "asset_resources", "encrypted", "counted_from", "uncertain") if k in col},
        "model": model.name if model else f"{owner}^{names.model(slot, local, skin)}.ydd",
        **({"model_path": str(model)} if model else {}),
        **({"thumbnail": str(thumb)} if thumb else {}),
        "build": got["build"],
        "edition": edition,
        **({"notes": got["notes"]} if got["notes"] and not col["official"] else {}),
    }


def catalog_summary(server_path, *, ped: str | None = None, slot: str | None = None, pack: str | None = None, edition: str = "legacy",
                    build: int | None = None, thumbs: str | None = None, out=None, item_range: str | None = None, full: bool = False,
                    force: bool = False) -> dict:
    """All collections of a server with their numbers, or with `out` a numbered sheet of one slot."""
    peds = [names.PEDS[names.PED_WORD[ped]]] if ped else list(names.PEDS.values())
    slot = _slot(slot) if slot else None
    if out and not (ped and slot):
        raise ForgeError("a sheet needs --ped male|female and --slot <slot>",
                         "example: fivemforge clothing catalog . --ped male --slot jbib --range 0-23 --out tops.png")
    if item_range and not out:
        raise ForgeError("--range picks the items of a sheet", "add --out <picture.png>")
    target = pictures.place(out, "clothing_sheet.png", force) if out else None
    got = scan(server_path, edition=edition, build=build, thumbs=thumbs)

    def wanted(col) -> bool:
        return not pack or pack.lower() in (col["collection"] or "base").lower()

    if target:
        return _sheet(got, peds[0], slot, [c for c in got["collections"][peds[0]] if wanted(c)], pack, item_range, target, server_path)
    rows = []
    for p in peds:
        for col in got["collections"][p]:
            if not wanted(col) or (col["official"] and not pack) or (slot and slot not in col["slots"]):
                continue
            rows.append({
                "ped": "m" if p == names.PEDS["m"] else "f",
                **{k: v for k, v in col.items() if k != "slots"},
                "collection": col["collection"] or "base",
                "ranges": {s: f"{r['first']}-{r['last']}" + (f" ({r['count']})" if slot else "") for s, r in col["slots"].items() if not slot or s == slot},
            })
    if pack and not rows:
        raise ForgeError(f"no collection with {pack!r} in its name" + (f" and {slot} items" if slot else ""), "see them all without --pack",
                         next=f'fivemforge clothing catalog "{server_path}"')
    shown = rows if full else rows[:fitting(rows, None, 20, 4500)]
    return {
        "ok": True,
        "build": got["build"],
        "edition": edition,
        "custom_collections": sum(not r["official"] for r in rows),
        "thumb_dirs": got["thumb_dirs"][:4],
        "thumbnails_indexed": len(got["thumbs"]),
        "totals": {k: n for k, n in got["totals"].items() if k.split(":")[0] in peds and (not slot or k.endswith(f":{slot}"))},
        "collections": shown,
        **({"not_shown": f"{len(rows) - len(shown)} more: --full"} if len(rows) > len(shown) else {}),
        **({"not_started": got["not_started"][:20]} if got["not_started"] else {}),
        **({"notes": got["notes"]} if got["notes"] else {}),
    }


def _sheet(got, ped, slot, collections, pack, item_range, target, server_path) -> dict:
    items = []
    for col in collections:
        r = col["slots"].get(slot)
        own = got["assets"].get((ped, col["collection"].lower()))
        textures = own["slots"][slot]["textures"] if own and slot in own["slots"] else {}
        for local in range(r["count"] if r else 0):
            name = col["collection"] or "base"
            items.append({
                "number": r["first"] + local, "label": f"#{r['first'] + local}", "sub": f"{name}/{local}",
                "picture": _thumb(got, ped, slot, col["collection"], local) or next(iter(sorted(textures.get(local, ()))), None),
            })
    low, high = pictures.part(item_range, len(items))
    chosen = items[low:high]
    read = pictures.sheet(chosen, target, f"{ped} {slot}" + (f" [{pack}]" if pack else "") + f" ({low}-{high - 1} of {len(items)})", 6, 192, 2)
    there = sum(1 for x in chosen if x["picture"])
    return {
        "ok": True,
        "sheet": str(target),
        "ped": ped,
        "slot": slot,
        "shown": len(chosen),
        "total": len(items),
        "with_preview": read,
        **({"unreadable": there - read} if there > read else {}),
        **({"notes": got["notes"]} if got["notes"] else {}),
        "next": f'fivemforge clothing id "{"m" if ped == names.PEDS["m"] else "f"}/{slot} {chosen[0]["number"]}" --server "{server_path}"',
    }
