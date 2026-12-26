"""Server-wide clothing ID mapping (official + custom + split-meta packs) and numbered visual contact sheets."""
from __future__ import annotations

import json
import math
import re
import tempfile
from collections import defaultdict
from pathlib import Path

from ..maps.canvas import Canvas
from ..resources import find_resources, is_resource
from ..server import startup
from ..util import ForgeError, clip, load_json, read_text, run_proc, which
from . import images, names, numbers, work, ymt

_THUMB_RX = re.compile(r"^([mf])_([cp])(\d+)_(.+)_(\d+)\.(webp|png|jpg|jpeg)$", re.I)
_YMT_COL_RX = re.compile(r"^(mp_[mf]_freemode_01)_(?:p_)?(.+?)$", re.I)
_SKIP_DIRS = {".git", "node_modules", ".forge"}


def _root_and_profile(server_path) -> tuple[Path, Path, dict]:
    p = Path(server_path)
    if not p.exists():
        raise ForgeError(f"no server or resources folder {p}", "check --server path")
    server = p if (p / "resources").is_dir() and not is_resource(p) else (startup.server_of(p) or p)
    res_root = server / "resources" if (server / "resources").is_dir() and not is_resource(server) else p
    profile: dict = {}
    for d in dict.fromkeys((p, server)):
        cfg = d / ".fivemforge.json"
        if cfg.is_file():
            try:
                data = json.loads(read_text(cfg))
                if isinstance(data, dict):
                    profile = data
                    break
            except (OSError, ValueError):
                pass
    return server, res_root, profile


def _slot_meta(slot: str) -> tuple[bool, int]:
    if slot in names.COMPONENTS:
        return False, names.COMPONENTS.index(slot)
    if slot in names.PROPS:
        return True, names.PROPS.index(slot)
    return False, -1


def _ordered_resources(server: Path, res_root: Path) -> list:
    found = find_resources(res_root)
    if (server / "server.cfg").is_file():
        started = startup.read(server, found)
        order = {r.name.lower(): i for i, r in enumerate(started.order)}
        found.sort(key=lambda r: (order.get(r.name.lower(), 10**6), r.name.lower()))
    else:
        found.sort(key=lambda r: r.name.lower())
    return found


def _find_thumbs(server: Path, res_root: Path, profile: dict, thumbs_arg: str | None) -> tuple[dict, list[str]]:
    """Index (ped_short, is_prop, slot_idx, collection_low, local) -> Path."""
    roots: list[Path] = []
    if thumbs_arg:
        tp = Path(thumbs_arg)
        if tp.is_dir():
            roots.append(tp)
    elif isinstance((profile.get("catalog") or {}).get("thumbs"), str):
        tp = server / profile["catalog"]["thumbs"]
        if tp.is_dir():
            roots.append(tp)
    if not roots:
        for res in find_resources(res_root):
            for rel in ("web/thumbs", "html/thumbs", "thumbs"):
                cand = res.path / rel
                if cand.is_dir():
                    roots.append(cand)
    index: dict[tuple[str, bool, int, str, int], Path] = {}
    for root in roots:
        try:
            for p in root.iterdir():
                if not p.is_file():
                    continue
                m = _THUMB_RX.match(p.name)
                if not m:
                    continue
                key = (m[1].lower(), m[2].lower() == "p", int(m[3]), m[4].lower(), int(m[5]))
                index.setdefault(key, p)
        except OSError:
            continue
    return index, [str(r) for r in roots]


def _scan_stream_assets(resources: list) -> dict[tuple[str, str], dict]:
    """Index every streamed clothing file by (ped, collection_low) across ALL resources (handles split-meta packs!)."""
    out: dict[tuple[str, str], dict] = {}
    for res in resources:
        encrypted = (res.path / ".fxap").is_file()
        for rel in res.files:
            if not rel.lower().endswith((".ydd", ".ytd")):
                continue
            name = Path(rel).name
            stem = Path(name).stem
            parsed = names.parse(stem)
            if not parsed or not parsed.owner:
                continue
            ped, collection, _ = names.split_owner(parsed.owner)
            if not collection:
                continue
            key = (ped, collection.lower())
            entry = out.setdefault(key, {
                "resources": set(),
                "encrypted": False,
                "slots": defaultdict(lambda: {"models": {}, "textures": defaultdict(set)}),
            })
            entry["resources"].add(res.name)
            if encrypted:
                entry["encrypted"] = True
            slot_info = entry["slots"][parsed.slot]
            full_path = res.path / rel
            if name.lower().endswith(".ydd") and parsed.alternate == 0:
                slot_info["models"][parsed.number] = full_path
            elif name.lower().endswith(".ytd"):
                slot_info["textures"][parsed.number].add(full_path)
    return out


def _scan_ymts(resources: list) -> dict[tuple[str, str], dict]:
    """Read every custom .ymt variation file in resources (handles standalone meta resources too)."""
    found: dict[tuple[str, str], dict] = {}
    for res in resources:
        for rel in res.files:
            if not rel.lower().endswith(".ymt"):
                continue
            stem = Path(rel).stem
            m = _YMT_COL_RX.match(stem)
            if not m:
                continue
            ped, col = m[1].lower(), m[2].lower()
            if numbers.official(ped, col):
                continue
            path = res.path / rel
            try:
                v = ymt.read_variation(path)
            except Exception:
                continue
            slots: dict[str, list[int]] = {}
            for idx, rows in v.components.items():
                if rows and idx < len(names.COMPONENTS):
                    slots[names.COMPONENTS[idx]] = [len(r.textures) for r in rows]
            for idx, rows in v.props.items():
                if rows and idx < len(names.PROPS):
                    slots[names.PROPS[idx]] = [len(r.textures) for r in rows]
            if slots:
                found[(ped, col)] = {"meta_resource": res.name, "ymt": str(path), "slots": slots}
    return found


def scan_server_collections(server_path, *, edition: str = "legacy", build: int | None = None, thumbs: str | None = None) -> dict:
    """Build complete official + custom clothing collection table with exact global ID ranges."""
    server, res_root, profile = _root_and_profile(server_path)
    eff_build = int(build if build is not None else (profile.get("build") or numbers.NEWEST))
    resources = _ordered_resources(server, res_root)
    assets = _scan_stream_assets(resources)
    ymts = _scan_ymts(resources)
    thumb_idx, thumb_dirs = _find_thumbs(server, res_root, profile, thumbs)

    collections: dict[str, list[dict]] = {ped: [] for ped in names.PEDS.values()}
    offsets: dict[tuple[str, str], int] = {}

    def push(ped: str, col_name: str, slot_counts: dict[str, list[int]], *, official: bool,
             meta_res: str = "", asset_res: list[str] | None = None, encrypted: bool = False):
        slot_ranges = {}
        for slot, tex_counts in slot_counts.items():
            if not tex_counts:
                continue
            first = offsets.get((ped, slot), 0)
            count = len(tex_counts)
            slot_ranges[slot] = {"first": first, "last": first + count - 1, "count": count, "textures": tex_counts}
            offsets[(ped, slot)] = first + count
        collections[ped].append({
            "collection": col_name,
            "official": official,
            "meta_resource": meta_res,
            "asset_resources": sorted(asset_res or ()),
            "encrypted": encrypted,
            "slots": slot_ranges,
        })

    # 1. Official collections in game load order
    for ped in names.PEDS.values():
        for col_name, slot_map in numbers.loaded(ped, edition, eff_build):
            slot_counts = {slot: [int(t.rstrip("r")) for t in items] for slot, items in slot_map.items()}
            push(ped, col_name, slot_counts, official=True, meta_res="game")

    # 2. Custom collections from .ymt (in resource load order) + asset-only collections inferred from filenames
    custom_keys = sorted(
        set(ymts) | set(assets),
        key=lambda k: (
            0 if k in ymts else 1,
            k[0],
            ymts[k]["meta_resource"].lower() if k in ymts else sorted(assets[k]["resources"])[0].lower(),
            k[1],
        ),
    )
    for ped, col in custom_keys:
        if numbers.official(ped, col):
            continue
        asset_info = assets.get((ped, col))
        if (ped, col) in ymts:
            slot_counts = ymts[(ped, col)]["slots"]
            meta_res = ymts[(ped, col)]["meta_resource"]
        else:
            slot_counts = {}
            for slot, sdata in asset_info["slots"].items():
                nums = sorted(set(sdata["models"]) | set(sdata["textures"]))
                if nums:
                    slot_counts[slot] = [len(sdata["textures"].get(i, ())) for i in range(max(nums) + 1)]
            meta_res = "(inferred from filenames)"
        push(
            ped,
            col,
            slot_counts,
            official=False,
            meta_res=meta_res,
            asset_res=list(asset_info["resources"]) if asset_info else [],
            encrypted=bool(asset_info and asset_info["encrypted"]),
        )

    return {
        "server": str(server),
        "build": eff_build,
        "edition": edition,
        "collections": collections,
        "totals": {f"{ped}:{slot}": count for (ped, slot), count in sorted(offsets.items())},
        "assets": assets,
        "thumbs": thumb_idx,
        "thumb_dirs": thumb_dirs,
    }


def _thumb_for(scan: dict, ped: str, slot: str, col_name: str, local: int) -> Path | None:
    ped_short = "m" if ped == "mp_m_freemode_01" else "f"
    is_prop, slot_idx = _slot_meta(slot)
    col_key = "base" if col_name == "" else col_name.lower()
    return scan["thumbs"].get((ped_short, is_prop, slot_idx, col_key, local))


def resolve_id(text: str, *, server=None, edition: str = "legacy", build: int | None = None, thumbs: str | None = None) -> dict:
    """Resolve global clothing ID <-> collection/local index, including custom server packs when `server` is provided."""
    if not server:
        eff_build = build if build is not None else numbers.NEWEST
        ped, slot, info = work.target(text, edition, eff_build)
        is_prop, slot_idx = _slot_meta(slot)
        return {"ped": ped, "slot": slot, "slot_id": slot_idx, "is_prop": is_prop, "build": eff_build, "edition": edition, **info}

    m = re.fullmatch(r"\s*(m|f|male|female)\s*/\s*(?:([a-z0-9_]+)\s*/\s*)?([a-z_]+?)([_ ])(\d{1,5})(?:_[ur])?\s*", text.lower())
    slot = names.find_slot(m[3]) if m else None
    if not slot:
        raise ForgeError(
            f"{text!r} is not a clothing id",
            'use "m/jbib 450" (global id) or "m/mycol/jbib_012" (collection + local) or "m/jbib_003" (base game)',
        )
    ped = names.PEDS[names.PED_WORD[m[1]]]
    num = int(m[5])
    is_prop, slot_idx = _slot_meta(slot)
    scan = scan_server_collections(server, edition=edition, build=build, thumbs=thumbs)
    want_local = bool(m[2] or m[4] == "_")
    want_col = (m[2] or "").lower()

    for col in scan["collections"][ped]:
        sr = col["slots"].get(slot)
        if not sr:
            continue
        if want_local:
            if col["collection"].lower() == want_col:
                if num >= sr["count"]:
                    raise ForgeError(f"{col['collection'] or 'base'} has {sr['count']} {slot} drawables (0-{sr['count'] - 1})", "lower the local index")
                local = num
                glob = sr["first"] + local
                break
        elif sr["first"] <= num <= sr["last"]:
            local = num - sr["first"]
            glob = num
            break
    else:
        total = scan["totals"].get(f"{ped}:{slot}", 0)
        raise ForgeError(
            f"{text} not found on this server (total {slot} for {ped}: {total}, build {scan['build']})",
            f'try "fivemforge clothing catalog \\"{server}\\" --ped {("male" if ped == "mp_m_freemode_01" else "female")} --slot {slot}"',
        )

    owner = names.owner(ped, col["collection"], slot)
    tex_count = sr["textures"][local] if local < len(sr["textures"]) else 0
    thumb = _thumb_for(scan, ped, slot, col["collection"], local)
    asset_info = scan["assets"].get((ped, col["collection"].lower()))
    model_path = asset_info["slots"].get(slot, {}).get("models", {}).get(local) if asset_info else None
    return {
        "ped": ped,
        "slot": slot,
        "slot_id": slot_idx,
        "is_prop": is_prop,
        "global": glob,
        "collection": col["collection"] or "base",
        "local": local,
        "textures": tex_count,
        "official": col["official"],
        "meta_resource": col["meta_resource"],
        "asset_resources": col["asset_resources"],
        "encrypted": col["encrypted"],
        "model": f"{owner}^{names.model(slot, local)}.ydd",
        **({"model_path": str(model_path)} if model_path else {}),
        **({"thumbnail": str(thumb)} if thumb else {}),
        "build": scan["build"],
        "edition": edition,
    }


def _decode_rgb(path: Path, tw: int, th: int, tmp: Path) -> bytes | None:
    """Decode webp/png/jpg/ytd to tw*th*3 RGB24 bytes with dark slate padding."""
    ext = path.suffix.lower()
    if ext == ".ytd":
        try:
            img = images.load(path, (tw, th))
            rgb = bytearray(tw * th * 3)
            for i in range(tw * th):
                rgb[i * 3:i * 3 + 3] = img.data[i * 4:i * 4 + 3]
            return bytes(rgb)
        except Exception:
            return None
    ff = which("ffmpeg")
    if ff:
        raw_out = tmp / f"{id(path)}_{path.stem}.rgb"
        vf = f"scale={tw}:{th}:force_original_aspect_ratio=decrease,pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2:color=0x252932"
        r = run_proc([ff, "-y", "-v", "error", "-i", str(path), "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", str(raw_out)], timeout=30)
        if r["code"] == 0 and raw_out.is_file():
            data = raw_out.read_bytes()
            if len(data) == tw * th * 3:
                return data
    if ext in (".png", ".jpg", ".jpeg", ".bmp", ".tga"):
        try:
            img = images.load(path, (tw, th))
            rgb = bytearray(tw * th * 3)
            for i in range(tw * th):
                rgb[i * 3:i * 3 + 3] = img.data[i * 4:i * 4 + 3]
            return bytes(rgb)
        except Exception:
            return None
    return None


def _render_sheet(items: list[dict], out_path: Path, title: str, cols: int = 6) -> str:
    tw, th, bar = 192, 192, 38
    cell_h = th + bar
    pad = 10
    head = 38
    cols = max(1, min(cols, len(items)))
    rows = math.ceil(len(items) / cols)
    W = cols * tw + (cols + 1) * pad
    H = head + rows * cell_h + (rows + 1) * pad
    c = Canvas(W, H, (28, 31, 38))
    c.text(pad, 12, title[:100], (235, 238, 244), 2)
    with tempfile.TemporaryDirectory(prefix="forge-cloth-sheet-") as td:
        tmp = Path(td)
        for idx, it in enumerate(items):
            r, col = divmod(idx, cols)
            x0 = pad + col * (tw + pad)
            y0 = head + pad + r * (cell_h + pad)
            rgb = _decode_rgb(it["preview"], tw, th, tmp) if it.get("preview") else None
            if rgb:
                for row_y in range(th):
                    dst = ((y0 + row_y) * W + x0) * 3
                    src = row_y * tw * 3
                    c.pixels[dst:dst + tw * 3] = rgb[src:src + tw * 3]
            else:
                c.polygon([(x0, y0), (x0 + tw, y0), (x0 + tw, y0 + th), (x0, y0 + th)], (46, 50, 60))
                c.text(x0 + tw // 2, y0 + th // 2, "no preview", (145, 152, 165), 1, centred=True)
            # Label bar
            c.polygon([(x0, y0 + th), (x0 + tw, y0 + th), (x0 + tw, y0 + cell_h), (x0, y0 + cell_h)], (18, 20, 26))
            c.text(x0 + 6, y0 + th + 6, f"#{it['global']}", (255, 224, 120), 2)
            sub = f"{it['collection'][:16]}/{it['local']}"
            c.text(x0 + 6, y0 + th + 24, sub[:30], (190, 198, 212), 1)
    return c.save(out_path)


def _parse_range(text: str | None, total: int) -> tuple[int, int]:
    if not text:
        return 0, min(total, 48)
    m = re.fullmatch(r"\s*(\d+)\s*[-:]\s*(\d+)\s*", text)
    if not m:
        raise ForgeError(f"--range {text!r} is not start-end", "example: --range 0-23")
    lo, hi = int(m[1]), int(m[2])
    if hi < lo:
        lo, hi = hi, lo
    hi = min(hi + 1, lo + 48, total)
    return lo, hi


def catalog_summary(server_path, *, ped: str | None = None, slot: str | None = None, pack: str | None = None,
                    edition: str = "legacy", build: int | None = None, thumbs: str | None = None,
                    out=None, item_range: str | None = None, full: bool = False) -> dict:
    """Summarize all clothing collections on a server, and optionally render a numbered visual contact sheet."""
    scan = scan_server_collections(server_path, edition=edition, build=build, thumbs=thumbs)
    if ped in ("male", "female", "m", "f"):
        ped_filter = [names.PEDS[names.PED_WORD[ped]]]
    elif ped in names.PEDS.values():
        ped_filter = [ped]
    else:
        ped_filter = list(names.PEDS.values())

    if out:
        if len(ped_filter) != 1 or not slot:
            raise ForgeError("a visual sheet needs --ped male|female and --slot <slot>",
                             "example: fivemforge clothing catalog . --ped male --slot jbib --range 0-23 --out tops.png")
        p_key = ped_filter[0]
        target_slot = names.find_slot(slot)
        if not target_slot:
            raise ForgeError(f"unknown slot {slot!r}", "examples: jbib, lowr, feet, berd, task, p_head")
        items = []
        for col in scan["collections"][p_key]:
            if pack and pack.lower() not in (col["collection"] or "base").lower():
                continue
            sr = col["slots"].get(target_slot)
            if not sr:
                continue
            asset_info = scan["assets"].get((p_key, col["collection"].lower()))
            tex_map = asset_info["slots"].get(target_slot, {}).get("textures", {}) if asset_info else {}
            for local in range(sr["count"]):
                thumb = _thumb_for(scan, p_key, target_slot, col["collection"], local)
                ytd = next(iter(sorted(tex_map.get(local, ()))), None) if not thumb else None
                items.append({
                    "global": sr["first"] + local,
                    "collection": col["collection"] or "base",
                    "local": local,
                    "preview": thumb or ytd,
                })
        if not items:
            raise ForgeError(f"no {target_slot} items matched", "check --ped, --slot and --pack")
        lo, hi = _parse_range(item_range, len(items))
        chosen = items[lo:hi]
        out_path = Path(out).resolve()
        if out_path.suffix.lower() != ".png":
            out_path = out_path / "clothing_sheet.png"
        title = f"{p_key} {target_slot}" + (f" [{pack}]" if pack else "") + f" ({lo}-{hi - 1} of {len(items)})"
        sheet = _render_sheet(chosen, out_path, title)
        return {
            "ok": True,
            "sheet": sheet,
            "ped": p_key,
            "slot": target_slot,
            "shown": len(chosen),
            "total": len(items),
            "with_preview": sum(1 for x in chosen if x["preview"]),
            "next": f'fivemforge clothing id "{("m" if p_key == "mp_m_freemode_01" else "f")}/{target_slot} {chosen[0]["global"]}" --server "{server_path}"',
        }

    # Summary JSON
    rows = []
    for p_key in ped_filter:
        for col in scan["collections"][p_key]:
            if pack and pack.lower() not in (col["collection"] or "base").lower():
                continue
            if slot:
                ts = names.find_slot(slot)
                sr = col["slots"].get(ts or slot)
                if not sr:
                    continue
                ranges = {ts or slot: f"{sr['first']}-{sr['last']} ({sr['count']})"}
            else:
                ranges = {s: f"{sr['first']}-{sr['last']}" for s, sr in col["slots"].items()}
            if not col["official"] or pack:
                rows.append({
                    "ped": "m" if p_key == "mp_m_freemode_01" else "f",
                    "collection": col["collection"] or "base",
                    "official": col["official"],
                    "meta_resource": col["meta_resource"],
                    "asset_resources": col["asset_resources"],
                    "encrypted": col["encrypted"],
                    "ranges": ranges,
                })
    shown = rows if full else rows[:20]
    out_d: dict = {
        "ok": True,
        "build": scan["build"],
        "edition": scan["edition"],
        "custom_collections": sum(1 for r in rows if not r["official"]),
        "thumb_dirs": scan["thumb_dirs"][:4],
        "thumbnails_indexed": len(scan["thumbs"]),
        "totals": {k: v for k, v in scan["totals"].items() if not slot or k.endswith(":" + (names.find_slot(slot) or slot))},
        "collections": shown,
    }
    if len(rows) > len(shown):
        out_d["not_shown"] = f"{len(rows) - len(shown)} more: --full"
    return out_d
