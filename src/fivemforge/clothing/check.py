"""What breaks a clothing pack: used by `fivemforge clothing check` and, without opening models, by `fivemforge check`.

    for f in structure(found, resource): ...   # names, metadata, manifest; milliseconds
    for f in contents(items): ...              # models and textures; about 10 ms per file

A finding is {rule, level, file, message, fix}; RULES says what each one means.
"""

from __future__ import annotations

import re
import tempfile
import zlib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .. import budgets, rage
from ..resources import Resource
from ..util import ForgeError, joaat, rel
from . import names, rsc, skeleton, strands, ymt
from .numbers import official
from .pack import LIMIT, Collection, Found, Item
from .rules import RULES

PED_SHADERS = {
    joaat(n)
    for n in """
        ped ped_alpha ped_cloth ped_cloth_enveff ped_decal ped_decal_decoration ped_decal_exp ped_decal_nodiff ped_default ped_default_cloth
        ped_default_enveff ped_default_mp ped_default_palette ped_emissive ped_enveff ped_fur ped_hair_cutout_alpha
        ped_hair_cutout_alpha_cloth ped_hair_spiked ped_nopeddamagedecals ped_palette ped_wrinkle ped_wrinkle_cloth ped_wrinkle_cloth_enveff
        ped_wrinkle_cs ped_wrinkle_enveff
    """.split()
}
MOVING = {"uppr", "lowr", "feet", "accs", "jbib"}
CLOTHES = re.compile(r"mp_[mf]_freemode_01", re.IGNORECASE)
NEAR = re.compile(r"\^?((?:" + "|".join(names.SLOTS) + r")_[^.]*)$", re.IGNORECASE)


def _finding(rule: str, file: str, message: str, fix: str = "", level: str | None = None) -> dict:
    return {"rule": rule, "level": level or RULES[rule][0], "file": file, "message": message, **({"fix": fix} if fix else {})}


# ---- names, counts and metadata ---------------------------------------------------------------------------------------------


def asked_for(c: Collection) -> set[str]:
    """Every file the variation file of a collection counts, in lower case."""
    out = set()
    for slot, items in c.items.items():
        owner = names.owner(c.ped, c.name, slot)
        for i, item in enumerate(items):
            out.update(f"{owner}^{names.model(slot, i, item.raced, a)}.ydd" for a in range(getattr(item.row, "alternates", 0) + 1))
            out.add(f"{owner}^{names.model(slot, i, item.raced)}.yld")
            out.update(f"{owner}^{names.texture(slot, i, k, item.raced)}.ytd" for k in range(len(item.textures)))
    return {x.lower() for x in out}


@dataclass
class Elsewhere:
    """What the other resources of a server have: a large collection is often spread over several, with the variation file in one of them."""

    streamed: set = field(default_factory=set)  # names of their clothing files
    asked: set = field(default_factory=set)  # names their variation files count
    collections: set = field(default_factory=set)  # (ped, collection)


def around(others, mine: Found) -> Elsewhere:
    """Of the other packs of a server, as (resource, what pack.read found in it). One with the same collection is a copy, not the other half."""
    out, own = Elsewhere(), {(c.ped, c.name) for c in mine.collections}
    for res, found in others:
        if own & {(c.ped, c.name) for c in found.collections}:
            continue
        out.streamed.update(f.rsplit("/", 1)[-1].lower() for f in res.files if f.lower().endswith((".ydd", ".ytd", ".yld")))
        for c in found.collections:
            out.asked |= asked_for(c)
            out.collections.add((c.ped, c.name))
    return out


def structure(found: Found, res: Resource | None = None, enhanced: bool = False, elsewhere: Elsewhere | None = None) -> list[dict]:
    out: list[dict] = []
    elsewhere = elsewhere or Elsewhere()
    root = res.path if res else None

    def where(p: Path | None, c: Collection | None = None) -> str:
        if not p:
            return ""
        top = root or (c.folder if c else p.parent)
        return p.relative_to(top).as_posix() if p.is_relative_to(top) else rel(p, top)

    sent = declared(res) if res else {}
    for c in found.collections:
        file = where(c.ymt, c)
        out += _missing(c, file, elsewhere.streamed)
        for slot, items in c.items.items():
            if len(items) > LIMIT:
                out.append(
                    _finding(
                        "CLOTH-LIMIT", file, f"{len(items)} {slot} drawables; 255 is the most", "fivemforge clothing split <resource> --out <folder>"
                    )
                )
        props = sum(len(x) for s, x in c.items.items() if names.is_prop(s))
        if props > LIMIT:
            out.append(
                _finding(
                    "CLOTH-LIMIT", file, f"{props} props over all anchors; 255 is the most", "fivemforge clothing split <resource> --out <folder>"
                )
            )
        if c.ymt.stem.lower() != f"{c.ped}_{c.name}" or (c.variation.dlc_hash and c.variation.dlc_hash != joaat(c.name)):
            out.append(
                _finding(
                    "CLOTH-REGISTER",
                    file,
                    f"the .ymt carries another collection name inside than {c.name!r}",
                    "rebuild it: fivemforge clothing merge <resource> --out <folder>",
                    "warning",
                )
            )
        if res:
            out += _registered(c, file, sent, where)
        if enhanced and c.items.get("p_head") and not official(c.ped, c.name):
            out.append(
                _finding(
                    "CLOTH-ENHANCED-HATS",
                    file,
                    f"{len(c.items['p_head'])} add-on hats in {c.name}",
                    "leave p_head out of the Enhanced version until the client is fixed",
                )
            )
        for slot, items in c.items.items():
            for i, item in enumerate(items):
                want = getattr(item.row, "alternates", 0)
                owner = names.owner(c.ped, c.name, slot)
                there = {a for a in range(1, want + 1) if f"{owner}^{names.model(slot, i, item.raced, a)}.ydd".lower() in elsewhere.streamed}
                if want > len(there | set(item.alternates)):
                    out.append(
                        _finding(
                            "CLOTH-ALTERNATE",
                            file,
                            f"{slot}_{i:03d} counts {want} alternate models, {len(there | set(item.alternates))} are there",
                            f"add {names.model(slot, i, item.raced, want)}.ydd or rebuild the pack",
                        )
                    )
    for f in found.unused:
        n = names.parse(f.stem) if isinstance(f, Path) else None
        if n and f.name.lower() not in elsewhere.asked:
            out.append(_extra(n, f, found, where, elsewhere.collections))
    if res:
        out += _names(res, enhanced)
    return out


def _missing(c: Collection, file: str, streamed: set) -> list[dict]:
    out, models, textures = [], [], []
    for slot, items in c.items.items():
        for i, item in enumerate(items):
            owner = names.owner(c.ped, c.name, slot)
            if item.model is None:
                models.append(f"{owner}^{names.model(slot, i, item.raced)}.ydd")
            textures += [f"{owner}^{names.texture(slot, i, k, item.raced)}.ytd" for k, t in enumerate(item.textures) if t is None]
    for what, rows in (("model", models), ("texture", textures)):
        rows = [x for x in rows if x.lower() not in streamed]
        if rows:
            more = f" and {len(rows) - 3} more" if len(rows) > 3 else ""
            out.append(
                _finding(
                    "CLOTH-MISSING",
                    file,
                    f"{len(rows)} {what}{'s' if len(rows) > 1 else ''} missing: {', '.join(rows[:3])}{more}",
                    "add the files with exactly these names, or rebuild the pack from its models",
                )
            )
    return out


def _extra(n: names.Name, f: Path, found: Found, where, others: set) -> dict:
    ped, collection, _ = names.split_owner(n.owner)
    c = next((c for c in found.collections if c.name == collection and (c.ped == ped or f"{c.ped}_{c.name}" == n.owner)), None)
    file = where(f, c)
    if c is None and (ped, collection) in others:
        return _finding(
            "CLOTH-EXTRA",
            file,
            f"the variation file of {collection} in another resource does not count this file, so it never loads",
            "rebuild the pack so that the counts match, or remove the file",
        )
    if c is None:
        return _finding(
            "CLOTH-REGISTER",
            file,
            f"no variation file for collection {collection or n.owner!r}",
            f"add {n.owner.replace('_p_', '_', 1)}.ymt; fivemforge clothing build makes it",
        )
    items = c.items.get(n.slot, [])
    if n.number >= len(items):
        return _finding(
            "CLOTH-EXTRA",
            file,
            f"{c.name} has {len(items)} {n.slot} drawables, so number {n.number:03d} never loads",
            "rebuild the pack; numbers start at 000 without gaps",
        )
    item = items[n.number]
    if n.raced is not None and n.raced != item.raced:
        want = (
            names.model(n.slot, n.number, item.raced)
            if n.kind == "model"
            else names.texture(n.slot, n.number, names.LETTERS.index(n.letter), item.raced)
        )
        return _finding(
            "CLOTH-RACE",
            file,
            f"the variation file says {'_r and _whi' if item.raced else '_u and _uni'} for {n.slot} {n.number:03d}",
            f"rename to {n.owner}^{want}{f.suffix}, or rebuild the pack",
        )
    return _finding(
        "CLOTH-EXTRA",
        file,
        f"{n.slot} {n.number:03d} has {len(item.textures)} textures and {getattr(item.row, 'alternates', 0)} alternates in the variation "
        f"file; this one never loads",
        "rebuild the pack so that the counts match",
    )


def declared(res: Resource) -> dict:
    """data_file type -> set of files"""
    out: dict[str, set] = {}
    for e in res.manifest.meta.get("data_file", []) if res.manifest_path else []:
        for p in [e.extra] if isinstance(e.extra, str) else e.extra or []:
            out.setdefault(e.value.upper(), set()).update(x.lower() for x in res.expand(str(p)))
    return out


def _registered(c: Collection, file: str, sent: dict, where) -> list[dict]:
    full, line = f"{c.ped}_{c.name}", "data_file 'SHOP_PED_APPAREL_META_FILE' '{}'"
    if official(c.ped, c.name):
        return []  # replaces a collection the game registers itself
    if c.shop is None:
        return [
            _finding(
                "CLOTH-REGISTER",
                file,
                f"no shop metadata has fullDlcName {full}",
                f"add {full}.meta with a ShopPedApparel block; fivemforge clothing merge <resource> --out <folder> writes it",
            )
        ]
    out, meta = [], where(c.shop_file, c)
    if meta.lower() not in sent.get("SHOP_PED_APPAREL_META_FILE", ()):
        out.append(_finding("CLOTH-REGISTER", meta, "this shop metadata is not registered in fxmanifest.lua", line.format(meta)))
    creature = c.shop.creature.lower()
    for slot, index, what in (("feet", ymt.HEEL, "heels"), ("p_head", ymt.HAIR, "hats that press hair down")):
        n = sum(abs(i.row.mods[index]) > 1e-4 for i in c.items.get(slot, ()))
        if n and not creature:
            out.append(
                _finding(
                    "CLOTH-CREATURE",
                    meta,
                    f"{n} {what}, but creatureMetaData is empty",
                    "rebuild the pack: fivemforge clothing merge <resource> --out <folder>",
                )
            )
    if creature and not creature.startswith("mp_creaturemetadata_mp") and not any(f.stem.lower() == creature for f in c.folder.rglob("*.ymt")):
        out.append(
            _finding(
                "CLOTH-CREATURE",
                meta,
                f"creatureMetaData names {c.shop.creature}, which is not in the resource",
                f"add {c.shop.creature}.ymt to stream/, or leave the tag empty",
            )
        )
    return out


def _names(res: Resource, enhanced: bool) -> list[dict]:
    out = []
    for f in res.files:
        p = Path(f)
        low = p.name.lower()
        if (
            p.suffix.lower() not in (".ydd", ".ytd", ".yld")
            or not (f.startswith("stream/") or (enhanced and f.startswith("stream_enhanced/")))
            or not CLOTHES.match(low)
        ):
            continue
        if names.parse(p.stem) or "^" not in low and p.suffix.lower() == ".ytd" and not NEAR.search(p.stem):
            continue
        near = NEAR.search(p.stem)
        if "^" not in low:
            message, fix = (
                "no ^ between the ped or collection and the item",
                f"rename to {p.stem[: near.start()].rstrip('_')}^{near[1]}{p.suffix}" if near else "",
            )
        else:
            message = "the part after ^ is not <slot>_<000>_<u or r> or <slot>_diff_<000>_<a-z>_<uni or whi>"
            fix = "for example ^jbib_000_u.ydd, ^jbib_diff_000_a_uni.ytd, ^p_head_000.ydd, ^p_head_diff_000_a.ytd"
        out.append(_finding("CLOTH-NAME", f, message, fix))
    return out


def editions(folder: Path, deep: bool = True) -> list[dict]:
    """stream/ against stream_enhanced/: same files, right format, and with `deep` the same models inside."""
    sets = {}
    for top, edition in (("stream", "legacy"), ("stream_enhanced", "enhanced")):
        sets[edition] = {
            f.relative_to(folder / top).as_posix().lower(): f
            for f in (folder / top).rglob("*")
            if f.suffix.lower() in (".ydd", ".ytd", ".yld", ".ymt")
        }
    out = []
    for edition, files in sets.items():
        for f in files.values():
            if f.suffix.lower() in (".ydd", ".ytd") and rage.header(f).get("edition", edition) != edition:
                fix = "fivemforge asset convert <resource> --to enhanced, or build the pack again with --edition both"
                out.append(
                    _finding("CLOTH-EDITION", rel(f, folder), f"this is a {'Legacy' if edition == 'enhanced' else 'GTA V Enhanced'} file", fix)
                )
    old, new = sets["legacy"], sets["enhanced"]
    if not old or not new:
        return out
    for name in sorted(set(old) ^ set(new)):
        side = "stream_enhanced" if name in old else "stream"
        out.append(
            _finding(
                "CLOTH-EDITION",
                f"{'stream' if name in old else 'stream_enhanced'}/{name}",
                f"there is no counterpart in {side}/",
                "build the pack again with --edition both",
            )
        )
    if out or not deep:
        return out
    with tempfile.TemporaryDirectory(prefix="forge-back-") as td:  # converted back, so that the vertices themselves are compared
        models = [n for n in old if n.endswith(".ydd") and not rage.header(old[n])["kind"].startswith("escrowed")]
        back = {n: Path(td) / f"{i}.ydd" for i, n in enumerate(models)}
        rage.batch([["regen", new[n], back[n], "--to", "gen8"] for n in models])
        for name, a in sorted(old.items()):
            same = (
                _inside(a) == _inside(back[name])
                if name in back and back[name].is_file()
                else a.read_bytes() == new[name].read_bytes()
                if name.endswith((".ymt", ".yld"))
                else _inside(a) == _inside(new[name])
                if name.endswith(".ytd")
                else rage.header(a)["kind"].startswith("escrowed")
            )
            if not same:
                out.append(
                    _finding(
                        "CLOTH-EDITION",
                        f"stream_enhanced/{name}",
                        "it does not hold the same as the Legacy file",
                        "build the pack again with --edition both",
                    )
                )
    return out


def _inside(f: Path) -> list:
    if f.suffix.lower() == ".ytd":
        return [(t.name.lower(), t.width, t.height) for t in rsc.textures(f)]
    return [
        (lod, g.triangles, zlib.crc32(repr(g.vertices().columns["Position"]).encode()))
        for d in rsc.drawables(f)
        for lod, gs in d.lods.items()
        for g in gs
    ]


def collisions(packs: list[tuple[str, Collection]]) -> list[tuple[str, dict]]:
    """(resource, finding) for collections that more than one resource ships."""
    seen: dict[tuple, str] = {}
    out = []
    for resource, c in packs:
        key = (c.ped, c.name)
        first = seen.setdefault(key, resource)
        if first != resource:
            out.append(
                (
                    resource,
                    _finding(
                        "CLOTH-COLLISION",
                        rel(c.ymt, c.folder),
                        f"collection {c.name} is also in {first}",
                        "remove one of them, or build one again under another --name",
                    ),
                )
            )
    return out


# ---- models and textures ----------------------------------------------------------------------------------------------------


def contents(items: list, limit: int = 400) -> tuple[list[dict], dict]:
    """Open the files of (ped, Item) pairs. Returns findings and {models, textures, skipped}."""
    out, done = [], Counter()
    for _, item in items:
        for f in (item.model, *item.alternates.values()):
            if f is None:
                continue
            if done["models"] >= limit:
                done["skipped"] += 1
                continue
            done["models"] += 1
            out += _guard(f, model, item) if f == item.model else _guard(f, model, None)
        for f in item.textures:
            if f is None or f.suffix.lower() != ".ytd":
                continue
            if done["textures"] >= limit * 4:
                done["skipped"] += 1
                continue
            done["textures"] += 1
            out += _guard(f, texture, item)
    return out, dict(done)


def _guard(f: Path, fn, item) -> list[dict]:
    try:
        kind = rage.header(f)["kind"]
        if kind.startswith("escrowed"):
            return [_finding("CLOTH-ESCROW", f.name, "protected by Asset Escrow, not checked")]
        return fn(f, item)
    except ForgeError as e:
        return [_finding("CLOTH-FILE", f.name, str(e), e.fix)]


def model(f: Path, item: Item | None) -> list[dict]:
    ds = rsc.drawables(f)
    if len(ds) != 1:
        return [
            _finding("CLOTH-FILE", f.name, f"{len(ds)} models in one file; a streamed item holds exactly one", "export every item as its own .ydd")
        ]
    d, out = ds[0], []
    slot = item.slot if item else ""
    prop = names.is_prop(slot)
    high = d.lods.get("high", [])
    if not high:
        return [_finding("CLOTH-LOD", f.name, "no High level: invisible up close", "export the full model as High", "error")]
    triangles = {lod: sum(g.triangles for g in gs) for lod, gs in d.lods.items()}
    if triangles["high"] <= 12:
        return []  # an empty stand-in: how Rockstar's items hide a slot
    note, warn = budgets.TABLE["kinds"]["clothing"]["one_lod"]
    if not prop and triangles["high"] > note and len(d.lods) == 1:
        out.append(
            _finding(
                "CLOTH-LOD",
                f.name,
                f"{triangles['high']:,} triangles and no Medium or Low; 91 of 100 items of the game above {warn:,} have three levels",
                "add Medium and Low; fivemforge clothing model makes them",
                "warning" if triangles["high"] > warn else "info",
            )
        )
    size = rage.header(f)
    most = max(triangles, key=triangles.get)
    big = max(d.textures, key=lambda t: t.bytes, default=None)
    for measure, n in (("triangles", triangles[most]), ("mib", (size.get("virtual", 0) + size.get("physical", 0)) / 1048576)):
        over = budgets.judge("clothing", measure, n, slot)
        if over:
            line = budgets.limits("clothing", "triangles", slot)[2]
            if measure == "triangles":
                said, fix = f"{most}: {over[1]}", f"make it again from its mesh: fivemforge clothing model --triangles {line}"
            elif big and big.bytes > n * 1048576 / 4:
                said = f"{over[1]}. {big.name} inside it has {big.width}x{big.height} pixels: {big.bytes / 1048576:.2f} MiB"
                fix = f"fivemforge clothing model --size {max(big.width, big.height) // 2}, or for finished files: fivemforge asset optimize <pack>"
            else:
                said, fix = over[1], "fewer triangles or materials"
            out.append(_finding("CLOTH-HEAVY", f.name, said, fix, over[0]))
            break
    if any(s.name not in PED_SHADERS for s in d.shaders):
        out.append(_finding("CLOTH-SHADER", f.name, "a material uses a world shader", "use ped, ped_alpha, ped_decal, ped_emissive or a ped_hair shader"))
    if item is None:
        return out
    out += [_finding("CLOTH-HAIR", f.name, strands.SAYS, strands.FIX)] * (item.slot == "head" and strands.within(d))
    meshes = [(g, g.vertices()) for g in high if g.layout]
    points = [p for _, m in meshes for p in m.columns["Position"]]
    if not prop and not all(g.skinned for g in high):
        out.append(_finding("CLOTH-RIG", f.name, "no bone weights", "fivemforge clothing model <mesh> --slot " + slot))
        return out
    if points:
        off = skeleton.misplaced(slot, points)
        if off:
            out.append(_finding("CLOTH-PLACE", f.name, off, "fit it with fivemforge clothing model <mesh> --slot " + slot))
    colours = [set(m.columns.get(layer, ())) for layer in ("Colour0", "Colour1") for _, m in meshes]
    if any(c == {(255, 255, 255, 255)} for c in colours):
        out.append(
            _finding(
                "CLOTH-COLOUR", f.name, "a vertex colour layer is plain white", "first layer orange (255, 128, 0, 255), second black (0, 0, 0, 0)"
            )
        )
    if not prop and points:
        share = _weights(meshes)
        if slot in MOVING and share and triangles["high"] > 200:
            bone, part = share.most_common(1)[0]
            if part > 0.95:
                out.append(
                    _finding(
                        "CLOTH-WEIGHTS",
                        f.name,
                        f"{part:.0%} of the weight is on {skeleton.name(bone)}",
                        "fivemforge clothing model <mesh> --weights-from <similar item>.ydd",
                    )
                )
        if slot == "feet" and abs(item.row.mods[ymt.HEEL]) > 1e-4 and not any(skeleton.name(b).startswith("EO_") for b in share):
            out.append(
                _finding(
                    "CLOTH-HEELS",
                    f.name,
                    "heel height is set, but no vertex follows an EO_ bone",
                    "fivemforge clothing model <mesh> --slot feet --heels 1",
                )
            )
    return out


def _weights(meshes: list) -> Counter:
    share: Counter = Counter()
    for g, m in meshes:
        if "BlendWeights" in m.columns:
            for ws, bs in zip(m.columns["BlendWeights"], m.columns["BlendIndices"]):
                for w, b in zip(ws, bs):
                    if w:
                        share[g.bones[b] if b < len(g.bones) else b] += w
    total = sum(share.values()) or 1
    return Counter({b: w / total for b, w in share.items()})


def texture(f: Path, item: Item) -> list[dict]:
    ts = rsc.textures(f)
    if not ts:
        return [_finding("CLOTH-FILE", f.name, "the texture dictionary is empty", "put one texture in it")]
    t, out = ts[0], []
    side = f"{t.width}x{t.height}"
    if len(ts) > 1:
        out.append(_finding("CLOTH-TEXTURE", f.name, f"{len(ts)} textures in one dictionary; clothing uses one", "one .ytd per texture variant"))
    if t.width & (t.width - 1) or t.height & (t.height - 1):
        out.append(_finding("CLOTH-TEXTURE", f.name, f"{side} is not a power of two", "fivemforge clothing texture resizes it"))
    over = [r for r in (budgets.judge("clothing_textures", "side", max(t.width, t.height), item.slot),
                        budgets.judge("clothing_textures", "mib", t.bytes / 1048576, item.slot)) if r]
    if over:
        level, text = min(over, key=lambda r: ("warning", "info").index(r[0]))
        out.append(
            _finding(
                "CLOTH-TEXTURE",
                f.name,
                f"{side} {t.format}, for every player who wears it: {text}",
                "1024 shows print on a top or a mask, 512 is enough for the rest; BC1 (DXT1) where nothing is transparent",
                level,
            )
        )
    if t.mips == 1 and min(t.width, t.height) > 8:
        out.append(_finding("CLOTH-TEXTURE", f.name, "no mipmaps: it flickers at a distance", "encode it again; fivemforge clothing texture"))
    if t.format in ("A8R8G8B8", "X8R8G8B8", "A8B8G8R8") and max(t.width, t.height) > 64:
        out.append(_finding("CLOTH-TEXTURE", f.name, f"{side} without compression", "BC1 (DXT1), BC3 (DXT5) or BC7"))
    if item.raced and max(t.width, t.height) > 512 and item.slot in ("uppr", "lowr", "feet"):
        out.append(
            _finding(
                "CLOTH-TEXTURE",
                f.name,
                f"{side} on an item with skin",
                "skin-toned uppr, lowr and feet textures are reported to fail above 512x512",
                "info",
            )
        )
    return out


def check_loose(found: Found) -> list[dict]:
    """The same model checks for files that are not a pack yet, plus what the names give away."""
    out = [
        _finding("CLOTH-MISSING", item.label, "no texture found for this model", "put name_a.png, name_b.png or .ytd files beside it", "error")
        for _, item in found.items
        if not item.textures
    ]
    for _, item in found.items:
        letters = [n.letter for t in item.textures if t and (n := names.parse(t.stem)) and n.letter]
        if letters and letters != list(names.LETTERS[: len(letters)]):
            out.append(
                _finding(
                    "CLOTH-MISSING",
                    item.label,
                    f"texture letters {''.join(letters)} have a gap",
                    "build closes the gap; check that no texture was forgotten",
                    "warning",
                )
            )
    return out + contents(found.items)[0]


def grouped(rows: list[dict]) -> list[dict]:
    """The same fault in more than three files becomes one row that names the first ones."""
    groups: dict = {}
    for f in rows:
        groups.setdefault((f["level"], f["rule"], f.get("resource"), f.get("fix", "")), []).append(f)
    return [r for g in groups.values() for r in (g if len(g) < 4 else [{**g[0], "files": len(g), "also": [f["file"] for f in g[1:4]]}])]


def summary(findings: list[dict]) -> dict:
    return {lv: n for lv in ("error", "warning", "info") if (n := sum(f["level"] == lv for f in findings))}
