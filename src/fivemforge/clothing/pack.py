"""A clothing pack in memory, the ways into it and the way out.

    found = scan(folder)                  # loose .ydd, .ytd and image files, sorted into slots by name and folder
    found = read(folder)                  # every collection of one or more finished resources
    cols  = arrange(found.items, "name")  # -> [Collection], split at the limits
    write(cols, out, "name")              # resource: renamed files, .ymt, shop meta, creature metadata, alternates, manifest

Build, merge, split, info and check all sit on this. Model and texture files are copied byte for byte: the game takes the
slot from the file name, the names inside do not matter. Everything unknown in a .ymt row is carried through.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path

from .. import rage
from ..util import ForgeError, load_json, rel, replace_retry, save_json, write_text
from . import images, names, rsc, ymt
from .numbers import official

LIMIT = 255  # drawables per component, and props over all anchors, in one collection
TEXTURES = 26  # a to z
HIDE = 0x10000  # not drawn in first person
# most common value on Rockstar's own items: hats are hidden in first person and count as bulky
PROP_FLAGS = {"p_head": 65569, "p_eyes": HIDE}
SKIP_DIRS = {"node_modules", ".git", ".forge", "views"}
MARK = "items.json"  # the last build: what each number is. A new build keeps these numbers


@dataclass(eq=False)  # compared by identity: switches point at items
class Item:
    slot: str
    model: Path | None
    textures: list  # .ytd or image files in order a, b, c
    row: ymt.Row | ymt.Prop
    label: str = ""
    alternates: dict = field(default_factory=dict)  # 1 -> file
    cloth: Path | None = None
    first_person: bool = False  # alternate 1 is the first person version
    switches: list = field(default_factory=list)  # (alternate, [Item, slot name or (collection, component, anchor, index)])

    @property
    def raced(self) -> bool:
        return isinstance(self.row, ymt.Row) and self.row.raced


@dataclass
class Collection:
    ped: str
    name: str
    items: dict = field(default_factory=dict)  # slot -> [Item]
    folder: Path | None = None  # where it was read from
    ymt: Path | None = None
    variation: ymt.Variation | None = None
    shop: ymt.Shop | None = None
    shop_file: Path | None = None

    def count(self) -> dict:
        return {s: len(x) for s, x in self.items.items() if x}


@dataclass
class Found:
    items: list = field(default_factory=list)  # (ped, Item)
    collections: list = field(default_factory=list)  # only from read()
    replacements: list = field(default_factory=list)
    unused: list = field(default_factory=list)  # clothing files nothing refers to
    other: list = field(default_factory=list)  # scripts and data of the source resources
    notes: list = field(default_factory=list)
    options: dict = field(default_factory=dict)


def natural(path) -> list:
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", str(path).lower())]


def files(folder: Path, edition: str = "legacy") -> list[Path]:
    """As one edition of the game sees a resource: Enhanced takes stream_enhanced/ instead of stream/ where it exists."""
    folder = Path(folder)
    tops = ("stream", "stream_enhanced") if edition == "enhanced" else ("stream_enhanced", "stream")
    skip = SKIP_DIRS | ({tops[0]} if (folder / tops[1]).is_dir() else set())
    out = [p for p in folder.rglob("*") if p.is_file() and not skip & {x.lower() for x in p.relative_to(folder).parts}]
    return sorted(out, key=natural)


# ---- loose files ----------------------------------------------------------------------------------------------------------


def scan(source, ped: str | None = None, slot: str | None = None) -> Found:
    """A folder of loose files, or a clothing.json that describes them (it may also sit in the folder)."""
    source = Path(source)
    spec = source if source.suffix.lower() == ".json" else source / "clothing.json"
    root = spec.parent
    if not root.is_dir() or (source.suffix.lower() == ".json" and not source.is_file()):
        raise ForgeError(f"no folder {source}", "pass the folder with your .ydd, .ytd or image files")
    options = load_json(spec) if spec.is_file() else {}
    if not isinstance(options, dict) or not isinstance(options.get("items", {}), dict):
        raise ForgeError(f'{spec.name} needs an object with "items": {{"path/of/model.ydd": {{...}}}}', "fivemforge guide clothing options")
    found, models, textures = Found(options=options), {}, {}
    free_models, free_textures = [], []
    rows = {k.replace("\\", "/").lower(): v for k, v in options.get("items", {}).items()}
    named = {str((root / t).resolve()).lower() for v in rows.values() for t in _files_of(v)}  # used by an entry: not to be guessed again
    for f in files(root):
        ext = f.suffix.lower()
        if ext not in {".ydd", ".yld", ".ytd"} | names.IMAGES:
            continue
        n = names.parse(f.stem)
        if str(f.resolve()).lower() in named and rel(f, root).lower() not in rows:
            continue
        if n and (n.kind == "model") == (ext in (".ydd", ".yld")):
            group = models if n.kind == "model" else textures
            group.setdefault((f.parent if not n.owner else n.owner, n.slot, n.number), []).append((n, f))
        elif ext in (".ydd", ".yld"):
            free_models.append(f)
        else:
            free_textures.append(f)
    default_ped = _ped(ped) if ped else None

    def ped_of(f: Path, owner: str) -> str:
        known = names.split_owner(owner)[0] if owner else ""
        if known:
            return known
        for part in reversed(f.relative_to(root).parts[:-1]):
            for word in [part.lower(), *re.split(r"[^a-z]+", part.lower())]:
                if word in names.PED_WORD:
                    return names.PEDS[names.PED_WORD[word]]
        if default_ped:
            return default_ped
        raise ForgeError(
            f"cannot tell whether {rel(f, root)} is for the male or the female ped",
            "put the files in folders named male and female, or add --ped male",
        )

    for (where, item_slot, number), group in models.items():
        main = [(n, f) for n, f in group if f.suffix.lower() == ".ydd" and not n.alternate]
        if not main:
            found.unused += [rel(f, root) for _, f in group]
            continue
        if len(main) > 1:
            raise ForgeError(
                f"two models claim {item_slot} {number:03d}: {rel(main[0][1], root)} and {rel(main[1][1], root)}", "rename or remove one of them"
            )
        n, f = main[0]
        tex = sorted(textures.pop((where, item_slot, number), []), key=lambda x: x[0].letter)
        raced = n.raced if n.raced is not None else any(t.raced for t, _ in tex)
        item = _item(item_slot, f, [t for _, t in tex], bool(raced), rel(f, root))
        item.alternates = {a.alternate: p for a, p in group if a.alternate and p.suffix.lower() == ".ydd"}
        item.cloth = next((p for a, p in group if p.suffix.lower() == ".yld" and not a.alternate), None)
        item.first_person = 1 in item.alternates and item_slot in ("jbib", "accs", "teef", "task", "decl", "hand", "uppr")
        found.items.append((ped_of(f, n.owner), item))
    found.unused += [rel(f, root) for group in textures.values() for _, f in group]
    free_models = [f for f in free_models if f.suffix.lower() == ".ydd"]
    owners = {t: _owner_of(t, free_models) for t in free_textures}
    for f in free_models:
        entry = rows.get(rel(f, root).lower(), {})
        if entry.get("skip"):
            continue
        by_name = next((s for part in reversed(f.relative_to(root).parts[:-1]) if (s := names.find_slot(part))), None)
        item_slot = _slot(entry.get("slot") or slot) if entry.get("slot") or slot else by_name or names.find_slot(f.stem)
        if not item_slot:
            raise ForgeError(
                f"cannot tell what {rel(f, root)} is",
                "put it in a folder named after its slot (tops, trousers, shoes, hats ... or jbib, lowr, feet, p_head), or pass --slot",
            )
        own = [t for t in free_textures if owners[t] == f]
        cloth = f.with_suffix(".yld")
        item = _item(item_slot, f, sorted(own, key=natural), False, rel(f, root))
        item.cloth = cloth if cloth.is_file() else None
        found.items.append((_ped(entry["ped"]) if entry.get("ped") else ped_of(f, ""), item))
    found.unused += [rel(t, root) for t, m in owners.items() if m is None]
    found.items.sort(key=lambda x: (names.SLOTS.index(x[1].slot), natural(x[1].label)))
    known = {item.label.lower(): (i, item) for i, (_, item) in enumerate(found.items)}
    for key, entry in rows.items():
        if entry.get("skip"):
            found.items = [x for x in found.items if x[1].label.lower() != key]
        elif key not in known:
            raise ForgeError(f"clothing.json names {key}, which is not there", "paths are relative to clothing.json and include .ydd")
        else:
            _apply(known[key][1], entry, root, known)
    if not found.items:
        raise ForgeError(
            f"no clothing models in {source}",
            "it needs .ydd files, with .ytd or image files beside them; make a model with: fivemforge clothing model <mesh>",
        )
    return found


def _files_of(entry) -> list[str]:
    if not isinstance(entry, dict):
        raise ForgeError("every item in clothing.json is an object", "fivemforge guide clothing options")
    return [
        *entry.get("textures", []),
        *([entry["first_person"]] if entry.get("first_person") else []),
        *entry.get("alternates", {}).values(),
        *([entry["cloth"]] if entry.get("cloth") else []),
    ]


def _owner_of(texture: Path, models: list[Path]) -> Path | None:
    """red_shirt_b.png belongs to red_shirt.ydd, also from a folder of that name; one model alone in its folder takes everything there."""
    for folder in texture.parents:
        here = [m for m in models if m.parent == folder]
        if here:
            best = (
                here
                if len(here) == 1
                else [m for m in here if texture.stem.lower().startswith(m.stem.lower()) or m.stem.lower() in (p.lower() for p in texture.parts[:-1])]
            )
            return max(best, key=lambda m: len(m.stem), default=None)
    return None


def _ped(word: str) -> str:
    w = str(word).lower()
    return names.PEDS[names.PED_WORD[w]] if w in names.PED_WORD else w


def _slot(word: str) -> str:
    s = names.find_slot(str(word))
    if not s:
        raise ForgeError(
            f"no clothing slot {word!r}",
            f"components: {', '.join(names.COMPONENTS)}; props: {', '.join(names.PROPS)}; or a plain word such as tops, shoes, hats",
        )
    return s


def _item(slot: str, model: Path, textures: list, raced: bool, label: str) -> Item:
    if names.is_prop(slot):
        row = ymt.Prop(
            [(0, 0, i, 0, 0, 255) for i in range(len(textures))], prop_flags=PROP_FLAGS.get(slot, 0), render_flags=_buckets(model) >> 1 & 1
        )
    else:
        row = ymt.Row([(1 if raced else 0, 255)] * len(textures), mask=1 | _buckets(model) & 0b1110 | (16 if raced else 0))
    return Item(slot, model, textures, row, label)


def _wear(item: Item, textures: list) -> None:
    item.textures, row = textures, item.row
    row.textures = (
        [(0, 0, i, 0, 0, 255) for i in range(len(textures))] if isinstance(row, ymt.Prop) else [(1 if row.raced else 0, 255)] * len(textures)
    )


def _buckets(model: Path) -> int:
    """Shader passes the model uses, a bit each: 1 alpha, 2 decal, 3 cutout. Rockstar's files repeat them in propMask and renderFlags."""
    mask = 0
    for d in rsc.drawables(model):
        for g in (g for lod in d.lods.values() for g in lod):
            mask |= 1 << d.shaders[g.shader].bucket if g.shader < len(d.shaders) else 0
    return mask


OPTIONS = {
    "slot",
    "ped",
    "textures",
    "skin",
    "heels",
    "cut_hair",
    "sound",
    "flags",
    "first_person",
    "alternates",
    "switch",
    "cloth",
    "hide_in_first_person",
    "skip",
}


def _apply(item: Item, entry: dict, root: Path, known: dict) -> None:
    wrong = set(entry) - OPTIONS
    if wrong:
        raise ForgeError(f"clothing.json: {item.label} has an unknown option {min(wrong)!r}", f"options: {', '.join(sorted(OPTIONS))}")

    def path(p: str) -> Path:
        f = root / p
        if not f.is_file():
            raise ForgeError(f"clothing.json: {item.label} names {p}, which is not there", "paths are relative to clothing.json")
        return f

    row, prop = item.row, names.is_prop(item.slot)
    if "textures" in entry:
        _wear(item, [path(p) for p in entry["textures"]])
    if "skin" in entry and not prop:
        row.mask = row.mask & ~0x30 | (16 if entry["skin"] else 0)
        row.textures = [(1 if entry["skin"] else 0, 255)] * len(item.textures)
    mods = list(row.mods)
    if "heels" in entry:
        if item.slot != "feet":
            raise ForgeError(f"clothing.json: heels on {item.label}, which is {item.slot}", "heels belong to shoes (feet)")
        mods[ymt.HEEL] = float(entry["heels"])
    if "cut_hair" in entry:
        if item.slot != "p_head":
            raise ForgeError(f"clothing.json: cut_hair on {item.label}, which is {item.slot}", "cut_hair belongs to hats (p_head)")
        mods[ymt.HAIR] = -abs(float(entry["cut_hair"]))
    row.mods = tuple(mods)
    row.audio = entry.get("sound", row.audio)
    if "flags" in entry:
        setattr(row, "prop_flags" if prop else "flags", int(entry["flags"]))
    if "hide_in_first_person" in entry:
        name = "prop_flags" if prop else "flags"
        setattr(row, name, getattr(row, name) & ~HIDE | (HIDE if entry["hide_in_first_person"] else 0))
    if entry.get("first_person"):
        item.alternates[1], item.first_person = path(entry["first_person"]), True
    for k, v in entry.get("alternates", {}).items():
        item.alternates[int(k)] = path(v)
    if entry.get("cloth"):
        item.cloth = path(entry["cloth"])
    for k, when in entry.get("switch", {}).items():
        if int(k) not in item.alternates:
            raise ForgeError(f"clothing.json: {item.label} switches to alternate {k}, which has no model", 'add "alternates": {"1": "model.ydd"}')
        targets = []
        for w in when if isinstance(when, list) else [when]:
            if isinstance(w, dict):  # an item of the base game or another pack
                s = _slot(w["slot"])
                targets.append(
                    (
                        w.get("collection", ""),
                        255 if names.is_prop(s) else names.slot_id(s),
                        names.slot_id(s) if names.is_prop(s) else 255,
                        int(w["index"]),
                    )
                )
            else:
                hit = known.get(str(w).lower())
                targets.append(hit[1] if hit else _slot(w))
        item.switches.append((int(k), targets))


# ---- finished resources -----------------------------------------------------------------------------------------------------


def read(*folders, edition: str = "legacy") -> Found:
    found = Found()
    by_name: dict[tuple, Item] = {}
    switches, first_person = [], set()
    for folder in map(Path, folders):
        if not folder.is_dir():
            raise ForgeError(f"no folder {folder}", "pass a clothing resource")
        every = files(folder, edition)
        peds = {
            f.stem.lower() for f in every if f.suffix.lower() == ".yft"
        }  # whole peds bring their own .ymt and items; `fivemforge ped` looks after them
        every = [f for f in every if f.stem.lower().split("^")[0].removesuffix("_p") not in peds]
        streamed: dict[str, Path] = {}
        for f in every:
            if f.suffix.lower() in (".ydd", ".ytd", ".yld"):
                streamed.setdefault(f.name.lower(), f)
        used: set[str] = set()
        shops = {}
        for f in every:
            low = f.name.lower()
            if f.suffix.lower() not in (".meta", ".xml"):
                if f.suffix.lower() in (".lua", ".js", ".html", ".sql") and low not in ("fxmanifest.lua", "__resource.lua"):
                    found.other.append(rel(f, folder.parent))
                continue
            head = f.read_bytes()[:4000].decode("latin-1")
            if "<ShopPedApparel" in head:
                s = ymt.read_shop(f)
                shops[s.full.lower()] = (s, f)
            elif "<FirstPersonAlternateData" in head:
                first_person |= set(ymt.read_first_person(f))
            elif "<CAlternateVariations" in head:
                switches += ymt.read_switches(f)
        for f in (f for f in every if f.suffix.lower() == ".ymt"):
            try:
                v = ymt.read_variation(f)
            except ForgeError as e:
                if "another kind" not in str(e) and "not a game resource" not in str(e):
                    found.notes.append(str(e))
                continue
            stem = f.stem.lower()
            ped, name, _ = names.split_owner(stem)
            shop, shop_file = shops.get(stem, (None, None))
            if shop:
                ped, name = shop.ped.lower() or ped, shop.collection.lower() or name
            c = Collection(ped, name, folder=folder, ymt=f, variation=v, shop=shop, shop_file=shop_file)
            for kind, table in ((names.COMPONENTS, v.components), (names.PROPS, v.props)):
                for i, rows in table.items():
                    if i < len(kind):
                        c.items[kind[i]] = [_existing(c, kind[i], n, row, streamed, used) for n, row in enumerate(rows)]
            for s, items in c.items.items():
                for n, item in enumerate(items):
                    by_name[c.ped, c.name, s, n] = item
                    item.first_person = f"{c.ped}_{c.name}/{names.model(s, n, item.raced)}" in first_person
                    found.items.append((c.ped, item))
            found.collections.append(c)
        for low, f in streamed.items():
            if low in used:
                continue
            n = names.parse(f.stem)
            (found.replacements if n and n.owner and _replaces(n.owner) else found.unused if n else found.other).append(f)
    for s in switches:
        item = by_name.get((s.ped, s.collection.lower(), names.COMPONENTS[s.component] if s.component < 12 else "", s.index))
        if item is None:
            found.notes.append(
                f"a switch for {s.collection or 'the base game'} component {s.component} drawable {s.index} has no item here and is dropped"
            )
            continue
        targets = []
        for when in s.when:
            slot = names.PROPS[when[2]] if when[2] < 13 and when[1] > 11 else names.COMPONENTS[when[1]] if when[1] < 12 else ""
            targets.append(by_name.get((s.ped, when[0].lower(), slot, when[3])) or when)
        item.switches.append((s.alternate, targets))
    return found


def _replaces(owner: str) -> bool:
    ped, collection, _ = names.split_owner(owner)
    return not collection or official(ped, collection)


def _existing(c: Collection, slot: str, number: int, row, streamed: dict, used: set) -> Item:
    owner, raced = names.owner(c.ped, c.name, slot), isinstance(row, ymt.Row) and row.raced

    def get(name: str, ext: str) -> Path | None:
        key = f"{owner}^{name}{ext}".lower()
        if key in streamed:
            used.add(key)
        return streamed.get(key)

    textures = [get(names.texture(slot, number, i, raced), ".ytd") for i in range(min(len(row.textures), TEXTURES))]
    item = Item(slot, get(names.model(slot, number, raced), ".ydd"), textures, row, f"{c.name}/{slot}_{number:03d}")
    for a in range(1, getattr(row, "alternates", 0) + 1):
        f = get(names.model(slot, number, raced, a), ".ydd")
        if f:
            item.alternates[a] = f
    item.cloth = get(names.model(slot, number, raced), ".yld")
    return item


# ---- numbering ------------------------------------------------------------------------------------------------------------


def arrange(items: list, pack: str, limit: int = LIMIT) -> list[Collection]:
    """Collections for (ped, Item) pairs in order; a new part starts when a slot is full."""
    out: dict[tuple, Collection] = {}
    counts: dict[tuple, int] = {}
    for ped, item in items:
        key = (ped, "props" if names.is_prop(item.slot) else item.slot)
        part = counts.get(key, 0) // limit + 1
        counts[key] = counts.get(key, 0) + 1
        c = out.setdefault((ped, part), Collection(ped, names.collection_name(pack, ped, part)))
        c.items.setdefault(item.slot, []).append(item)
    return [out[k] for k in sorted(out, key=lambda k: (k[0] != names.PEDS["m"], k))]


def last_build(out: Path) -> dict:
    f = Path(out) / MARK
    try:
        d = load_json(f) if f.is_file() else {}
    except ValueError:
        raise ForgeError(
            f"{f} is damaged, and it holds the numbers players' outfits are stored with",
            "restore it from a backup; without it delete it, and check the numbers after the build",
        ) from None
    return d if isinstance(d.get("collections"), dict) else {}


def _source(texture: Path, item: Item) -> str:
    return Path(os.path.relpath(texture, item.model.parent)).as_posix() if item.model and texture.drive == item.model.drive else texture.name


def keep_numbers(items: list, out: Path, name: str, force: bool) -> tuple[list, list]:
    """Outfits are stored with numbers, so a new build keeps those of the last one: known items and textures in their old
    order, new ones behind them. -> (items, [(ped, collection, slot, old number, item)])"""
    old = last_build(out)
    if old and old["pack"] != name and not force:
        raise ForgeError(
            f"the last build in {out} was called {old['pack']!r}",
            f"keep --name {old['pack']}: outfits are stored with it. --force renames the pack and writes a table old -> new",
        )
    known = {(ped, item.slot, item.label): (ped, item) for ped, item in items}
    order, moves, gone = [], [], []
    for collection, c in old.get("collections", {}).items():
        for slot, rows in c["items"].items():
            for n, row in enumerate(rows):
                hit = known.pop((c["ped"], slot, row["from"]), None)
                if hit is None:
                    gone.append(f"{collection}/{slot}_{n:03d} ({row['from']})")
                    continue
                order.append(hit)
                moves.append((c["ped"], collection, slot, n, hit[1]))
                have = {_source(t, hit[1]): t for t in hit[1].textures if t}
                wear = []
                for i, t in enumerate(row["textures"]):
                    f = next((Path(out) / "stream").rglob(t[1:]), None) if t.startswith("+") else have.pop(t, None)
                    if f is None:
                        gone.append(f"texture {names.LETTERS[i]} of {collection}/{slot}_{n:03d} ({t})")
                    else:
                        wear.append(f)
                if wear + list(have.values()) != hit[1].textures:
                    _wear(hit[1], wear + list(have.values()))
    if gone and not force:
        raise ForgeError(
            f"{len(gone)} of the last build are gone, so later numbers would move: {', '.join(gone[:3])}",
            "put the files back, or other files under the same names; --force closes the gap and writes a table old -> new for stored outfits",
        )
    rest = {id(item) for _, item in known.values()}
    return order + [x for x in items if id(x[1]) in rest], moves


def positions(collections: list[Collection]) -> dict:
    """id(item) -> (collection, slot, local index)"""
    return {id(item): (c, slot, i) for c in collections for slot, items in c.items.items() for i, item in enumerate(items)}


# ---- writing --------------------------------------------------------------------------------------------------------------


def check_name(name: str) -> str:
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", name):
        raise ForgeError(
            f"{name!r} cannot be a pack name",
            "use 2 to 31 lower case letters, digits and underscores, starting with a letter; do not change it later: outfits are stored with it",
        )
    return name


def check_out(out: Path, inputs: list, force: bool, mark: str = MARK) -> None:
    """Refuse a folder that holds something else. Nothing is changed here: staged() replaces the last build at the very end."""
    out = Path(out)
    for i in inputs:
        if Path(i).resolve() == out.resolve() or out.resolve() in Path(i).resolve().parents:
            raise ForgeError(f"{i} lies inside the output folder", "write to another folder")
    if out.exists() and any(out.iterdir()):
        if not (out / mark).is_file() and not force:
            raise ForgeError(
                f"{out} already holds files that this command did not make",
                "choose another --out, or add --force to replace its stream folder and metadata",
            )


@contextmanager
def staged(out: Path):
    """An empty folder to build in. Only when everything worked, its files take the place of the last build."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f".{out.name}-", dir=out.parent, ignore_cleanup_errors=True) as td:
        new, old = Path(td) / "new", Path(td) / "old"
        new.mkdir()
        old.mkdir()
        yield new
        out.mkdir(exist_ok=True)
        ours = [
            f for f in out.glob("*.meta") if re.search(rb"<(ShopPedApparel|FirstPersonAlternateData|CAlternateVariations)", f.read_bytes()[:4000])
        ]
        for p in (out / "stream", out / "stream_enhanced", *ours):
            if p.exists():
                replace_retry(p, old / p.name)
        for p in new.iterdir():
            replace_retry(p, out / p.name)


def write(collections: list[Collection], out: Path, pack: str, edition: str = "legacy", fmt: str = "auto", extra: list = ()) -> dict:
    """Write the resource. `extra`: files copied unchanged into stream/ (replacements of game items)."""
    with staged(Path(out)) as new:
        return _write(collections, new, Path(out), pack, edition, fmt, extra)


def _write(collections: list[Collection], out: Path, final: Path, pack: str, edition: str, fmt: str, extra: list) -> dict:
    where = positions(collections)
    stream = out / "stream"
    stream.mkdir(parents=True, exist_ok=True)
    data_files, jobs, first_person, switches, notes = [], [], [], [], []
    for c in collections:
        full = f"{c.ped}_{c.name}"
        folder = stream / full
        for slot, items in c.items.items():
            owner = names.owner(c.ped, c.name, slot)
            for i, item in enumerate(items):
                _files(item, folder / f"{owner}^", i, jobs, fmt)
                if item.first_person:
                    first_person.append(f"{full}/{names.model(slot, i, item.raced)}")
                for alternate, targets in item.switches:
                    when = _targets(targets, c, where)
                    if when:
                        switches.append(ymt.Switch(c.ped, c.name, names.slot_id(slot), i, alternate, when))
        v = variation(c)
        ymt.write(ymt.variation_xml(v), folder / f"{full}.ymt")
        creature = ""
        heels, cuts = [any(abs(i.row.mods[m]) > 1e-4 for i in c.items.get(s, ())) for s, m in (("feet", ymt.HEEL), ("p_head", ymt.HAIR))]
        if heels or cuts:
            creature = f"mp_creaturemetadata_{c.name}"
            ymt.write(
                ymt.creature_xml(len(c.items.get("feet", ())) if heels else 0, len(c.items.get("p_head", ())) if cuts else 0),
                folder / f"{creature}.ymt",
            )
        write_text(out / f"{full}.meta", ymt.shop_xml(c.ped, c.name, creature))
        data_files.append(("SHOP_PED_APPAREL_META_FILE", f"{full}.meta"))
    if first_person:
        write_text(out / f"first_person_alternates_{pack}.meta", ymt.first_person_xml(first_person))
        data_files.append(("PED_FIRST_PERSON_ALTERNATE_DATA", f"first_person_alternates_{pack}.meta"))
    if switches:
        write_text(out / f"pedalternatevariations_{pack}.meta", ymt.switches_xml(switches))
        data_files.append(("ALTERNATE_VARIATIONS_FILE", f"pedalternatevariations_{pack}.meta"))
        if sum(len(s.when) for s in switches) > 400:
            notes.append(f"{len(switches)} model switches: the game keeps 512 for all packs together, more crash it (ERR_MEM_MULTI_ALLOC_FREE)")
    for f in extra:
        jobs.append(("copy", f, stream / "replaced" / f.name))
    run_jobs(jobs)
    if edition in ("enhanced", "both"):
        enhance(stream, out / "stream_enhanced")
        if edition == "enhanced":
            shutil.rmtree(stream)
    text, before = manifest(pack, data_files, edition), final / "fxmanifest.lua"
    write_text(out / "fxmanifest.lua", text)
    if before.is_file() and stamp(before) != last_build(final).get("manifest"):
        shutil.copyfile(before, out / "fxmanifest.old.lua")
        notes.append("fxmanifest.lua had been changed by hand; that version is now fxmanifest.old.lua")

    def rows(items: list, c: Collection) -> list:
        return [
            {
                "from": i.label,
                "textures": [
                    f"+{names.owner(c.ped, c.name, i.slot)}^{names.texture(i.slot, n, k, i.raced)}.ytd" if final in t.parents else _source(t, i)
                    for k, t in enumerate(i.textures)
                    if t
                ],
            }
            for n, i in enumerate(items)
        ]

    save_json(
        out / MARK,
        {
            "about": "What each number is: collection -> slot -> list, first entry = local index 0. The next build keeps these numbers, so "
            "keep this file; the server does not need it.",
            "pack": pack,
            "manifest": stamp(out / "fxmanifest.lua"),
            "collections": {c.name: {"ped": c.ped, "items": {slot: rows(items, c) for slot, items in c.items.items()}} for c in collections},
        },
        indent=1,
    )
    return {"files": len(jobs) + sum(1 for _ in out.rglob("*.ymt")), "notes": notes}


def stamp(f: Path) -> str:
    return hashlib.sha1(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:12]


def _targets(targets: list, c: Collection, where: dict) -> tuple:
    out = []
    for t in targets:
        if isinstance(t, tuple):
            out.append(t)
            continue
        hits = (
            [where[id(t)]]
            if isinstance(t, Item) and id(t) in where
            else [(c, t, i) for i in range(len(c.items.get(t, ())))]
            if isinstance(t, str)
            else []
        )
        for col, slot, i in hits:
            prop = names.is_prop(slot)
            out.append((col.name, 255 if prop else names.slot_id(slot), names.slot_id(slot) if prop else 255, i))
    return tuple(out)


def _files(item: Item, prefix: Path, number: int, jobs: list, fmt: str) -> None:
    def dest(name: str, ext: str) -> Path:
        return prefix.parent / f"{prefix.name}{name}{ext}"

    if item.model:
        jobs.append(("copy", item.model, dest(names.model(item.slot, number, item.raced), ".ydd")))
    for a, f in item.alternates.items():
        jobs.append(("copy", f, dest(names.model(item.slot, number, item.raced, a), ".ydd")))
    if item.cloth:
        jobs.append(("copy", item.cloth, dest(names.model(item.slot, number, item.raced), ".yld")))
    for i, t in enumerate(item.textures):
        name = names.texture(item.slot, number, i, item.raced)
        if t is not None:
            jobs.append(("copy", t, dest(name, ".ytd")) if t.suffix.lower() == ".ytd" else ("ytd", t, dest(name, ".ytd"), name, fmt))


def run_jobs(jobs: list) -> None:
    """("copy", from, to) and ("ytd", image, to, texture name, format)"""
    for _, src, dst in (j for j in jobs if j[0] == "copy"):
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    images.ytds([j[1:] for j in jobs if j[0] == "ytd"])


def variation(c: Collection) -> ymt.Variation:
    v = ymt.Variation(c.name, flags=c.variation.flags) if c.variation else ymt.Variation(c.name)
    for slot, items in c.items.items():
        table = v.props if names.is_prop(slot) else v.components
        rows = []
        for item in items:
            row = replace(item.row)
            if isinstance(row, ymt.Row):
                row.alternates, row.cloth = max(item.alternates, default=0), item.cloth is not None
            rows.append(row)
        table[names.slot_id(slot)] = rows
    return v


def enhance(stream: Path, out: Path) -> None:
    """GTA V Enhanced reads stream_enhanced/ instead of stream/: models and textures converted, metadata as it is."""
    convert = []
    for f in (f for f in stream.rglob("*") if f.is_file()):
        dst = out / f.relative_to(stream)
        dst.parent.mkdir(parents=True, exist_ok=True)
        if f.suffix.lower() in (".ydd", ".ytd", ".yft") and rage.header(f).get("edition") == "legacy":
            convert.append(["regen", f, dst, "--to", "gen9"])
        else:
            shutil.copyfile(f, dst)
    for job, got in zip(convert, rage.batch(convert)):
        if got.get("ok") is False:
            raise ForgeError(
                f"{job[1].name} cannot be converted for Enhanced: {got['error']}", "fivemforge clothing check shows what is wrong with it"
            )


def manifest(pack: str, data_files: list, edition: str) -> str:
    lines = ["fx_version 'cerulean'", "game 'gta5'", "", f"description '{pack}: clothing'", "version '1.0.0'"]
    if data_files:
        lines += ["", "files {", *[f"    '{f}'," for _, f in data_files], "}", "", *[f"data_file '{k}' '{f}'" for k, f in data_files]]
    if edition != "legacy":
        lines += ["", '-- GTA V Enhanced: every collection needs room in server.cfg: increase_pool_size "MetaDataStore" 100']
    return "\n".join(lines) + "\n"
