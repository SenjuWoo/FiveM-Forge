"""Unified server catalog (items, vehicles, weapons, jobs, gangs, emotes, sounds, clothing, maps) and cross-resource consistency doctor."""
from __future__ import annotations

import hashlib
import json
import math
import re
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from . import luaparse as lp, vanilla
from .clothing import catalog as cloth_cat
from .maps.canvas import Canvas
from .resources import find_resources, is_resource
from .server import startup
from .util import ForgeError, read_text, run_proc, which
from .vehicles.data import base as vehicle_base

_SKIP_DIRS = {".git", "node_modules", ".forge"}
_ITEM_CALL_RX = re.compile(
    r"""(?:\b(?:AddItem|RemoveItem|HasItem|GetItemByName|CanCarryItem|GetItemCount)\s*\(\s*(?:[^,'"]+?,\s*)?)['"]([a-zA-Z0-9_.-]+)['"]"""
)
_VEH_META_RX = re.compile(r"<modelName>\s*([^<\s]+)\s*</modelName>", re.I)
_WPN_META_RX = re.compile(r"<Name>\s*((?:WEAPON|GADGET|VEHICLE_WEAPON)_[^<\s]+)\s*</Name>", re.I)
_ITEM_ROW_RX = re.compile(r"""^\s*(?:\[\s*['"]([^'"]+)['"]\s*\]|([A-Za-z_][A-Za-z0-9_]*))\s*=\s*\{(.*)$""")
_CURRENCY_ALIASES = {"money", "cash", "bank", "black_money", "dirty_money", "markedbills"}
_VALID_STREAM_HEADERS = (b"RSC7", b"FXAP", b"<?xml", b"<CMap", b"<CMlo", b"<CBou", b"<C")
_CHECK_EXTS = (".ycd", ".ymap", ".ytyp", ".ybn")


def _root_and_profile(path) -> tuple[Path, Path, dict]:
    p = Path(path)
    if not p.exists():
        raise ForgeError(f"no server or resources folder {p}", "check the path")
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


def _is_encrypted_lua(path: Path) -> bool:
    try:
        return path.read_bytes()[:4] == b"FXAP"
    except OSError:
        return True


def _resolve_profile_files(server: Path, res_root: Path, profile: dict, key: str, auto_patterns: tuple[str, ...]) -> list[Path]:
    cfg = profile.get("catalog") or {}
    if isinstance(cfg.get(key), str):
        cand = server / cfg[key]
        return [cand] if cand.is_file() else []
    if isinstance(cfg.get(key), list):
        return [server / p for p in cfg[key] if (server / p).is_file()]
    hits: list[Path] = []
    for res in find_resources(res_root):
        for rel in res.files:
            low = rel.replace("\\", "/").lower()
            if any(low.endswith(pat) for pat in auto_patterns):
                p = res.path / rel
                if p.is_file() and not _is_encrypted_lua(p):
                    hits.append(p)
    return hits


def _extract_field(body: str, key: str) -> str | None:
    m = re.search(rf"""\b{key}\s*=\s*(?:'([^']*)'|"([^"]*)"|([0-9.]+|true|false))""", body)
    if not m:
        return None
    return m[1] if m[1] is not None else (m[2] if m[2] is not None else m[3])


def _item_image_dirs(server: Path, res_root: Path, profile: dict) -> list[Path]:
    cfg = profile.get("catalog") or {}
    dirs: list[Path] = []
    if isinstance(cfg.get("item_images"), str):
        cand = server / cfg["item_images"]
        if cand.is_dir():
            dirs.append(cand)
    elif isinstance(cfg.get("item_images"), list):
        dirs += [server / p for p in cfg["item_images"] if (server / p).is_dir()]
    if not dirs:
        for res in find_resources(res_root):
            for rel in ("web/images", "html/images", "images"):
                cand = res.path / rel
                if cand.is_dir():
                    dirs.append(cand)
    return dirs


def scan_items(server: Path, res_root: Path, profile: dict) -> tuple[list[dict], list[Path]]:
    files = _resolve_profile_files(
        server, res_root, profile, "items",
        ("data/items.lua", "shared/items.lua", "items.lua"),
    )
    img_dirs = _item_image_dirs(server, res_root, profile)
    img_map: dict[str, Path] = {}
    for d in img_dirs:
        try:
            for p in d.iterdir():
                if p.is_file() and p.suffix.lower() in (".png", ".webp", ".jpg", ".jpeg"):
                    img_map.setdefault(p.stem.lower(), p)
        except OSError:
            continue

    items: list[dict] = []
    seen: set[str] = set()
    for path in files:
        if _is_encrypted_lua(path):
            continue
        text = read_text(path)
        rel = path.relative_to(server).as_posix() if server in path.parents else str(path)
        for lineno, line in enumerate(text.splitlines(), 1):
            stripped = line.lstrip()
            if stripped.startswith("--"):
                continue
            m = _ITEM_ROW_RX.match(line)
            if not m:
                continue
            name = m[1] or m[2]
            body = m[3]
            if not name or name.lower() in ("return", "local", "if", "for", "function", "end"):
                continue
            # Require at least one typical item property on the line so unrelated config tables are ignored
            if not any(k in body for k in ("label", "weight", "stack", "description", "icon", "close", "usable", "image")):
                continue
            if name in seen:
                continue
            seen.add(name)
            img = img_map.get(name.lower())
            weight_s = _extract_field(body, "weight")
            items.append({
                "name": name,
                "label": _extract_field(body, "label") or name,
                "weight": int(float(weight_s)) if weight_s and weight_s.replace(".", "", 1).isdigit() else None,
                "stack": _extract_field(body, "stack") != "false",
                "icon": _extract_field(body, "icon"),
                "has_image": bool(img),
                **({"image_path": str(img)} if img else {}),
                "defined_in": f"{rel}:{lineno}",
            })
    return items, img_dirs


def _render_item_sheet(items: list[dict], out_path: Path, title: str, cols: int = 8) -> str:
    tw, th, bar = 112, 112, 26
    pad = 8
    head = 34
    cols = max(1, min(cols, len(items)))
    rows = math.ceil(len(items) / cols)
    W = cols * tw + (cols + 1) * pad
    H = head + rows * (th + bar) + (rows + 1) * pad
    c = Canvas(W, H, (28, 31, 38))
    c.text(pad, 10, title[:100], (235, 238, 244), 2)
    with tempfile.TemporaryDirectory(prefix="forge-item-sheet-") as td:
        tmp = Path(td)
        for idx, it in enumerate(items):
            r, col = divmod(idx, cols)
            x0 = pad + col * (tw + pad)
            y0 = head + pad + r * (th + bar + pad)
            img_p = Path(it["image_path"]) if it.get("image_path") else None
            rgb = cloth_cat._decode_rgb(img_p, tw, th, tmp) if img_p else None
            if rgb:
                for row_y in range(th):
                    dst = ((y0 + row_y) * W + x0) * 3
                    src = row_y * tw * 3
                    c.pixels[dst:dst + tw * 3] = rgb[src:src + tw * 3]
            else:
                c.polygon([(x0, y0), (x0 + tw, y0), (x0 + tw, y0 + th), (x0, y0 + th)], (46, 50, 60))
                c.text(x0 + tw // 2, y0 + th // 2, "no img", (145, 152, 165), 1, centred=True)
            c.polygon([(x0, y0 + th), (x0 + tw, y0 + th), (x0 + tw, y0 + th + bar), (x0, y0 + th + bar)], (18, 20, 26))
            c.text(x0 + 4, y0 + th + 9, it["name"][:17], (220, 226, 236), 1)
    return c.save(out_path)


def _known_vanilla_vehicles() -> set[str]:
    try:
        out = {k.lower() for k in vehicle_base().get("vehicles", {})}
        out |= {k.lower() for k in vehicle_base().get("variations", {})}
    except Exception:
        out = set()
    return out


def scan_vehicles(server: Path, res_root: Path, profile: dict) -> list[dict]:
    meta_models: dict[str, str] = {}
    for res in find_resources(res_root):
        for rel in res.files:
            if not rel.lower().endswith("vehicles.meta"):
                continue
            text = read_text(res.path / rel)
            for model in _VEH_META_RX.findall(text):
                meta_models.setdefault(model.lower(), f"{res.name}/{rel}")

    vanilla_set = _known_vanilla_vehicles()
    files = _resolve_profile_files(
        server, res_root, profile, "vehicles",
        ("vehicles.lua", "shared/vehicles.lua"),
    )
    out: list[dict] = []
    seen: set[str] = set()
    for path in files:
        if _is_encrypted_lua(path):
            continue
        rel = path.relative_to(server).as_posix() if server in path.parents else str(path)
        text = read_text(path)
        for lineno, line in enumerate(text.splitlines(), 1):
            if line.lstrip().startswith("--"):
                continue
            m = re.search(r"""\bmodel\s*=\s*['"]([a-zA-Z0-9_]+)['"]""", line)
            if not m:
                continue
            model = m[1].lower()
            if model in seen:
                continue
            seen.add(model)
            is_addon = model in meta_models
            is_vanilla = (vanilla.has("vehicle", model) if vanilla.ready() else False) or model in vanilla_set
            src = "addon" if is_addon else ("vanilla" if is_vanilla else "missing")
            price_s = _extract_field(line, "price")
            out.append({
                "model": model,
                "category": _extract_field(line, "category"),
                "price": int(float(price_s)) if price_s and price_s.replace(".", "", 1).isdigit() else None,
                "class": _extract_field(line, "class"),
                "source": src,
                **({"meta": meta_models[model]} if is_addon else {}),
                "defined_in": f"{rel}:{lineno}",
            })
    # Also include streamed addon vehicles not listed in dealership table
    for model, where in sorted(meta_models.items()):
        if model not in seen:
            out.append({"model": model, "source": "addon", "meta": where, "listed": False})
    return out


def scan_weapons(server: Path, res_root: Path, profile: dict) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    files = _resolve_profile_files(
        server, res_root, profile, "weapons",
        ("data/weapons.lua", "shared/weapons.lua"),
    )
    for path in files:
        if _is_encrypted_lua(path):
            continue
        rel = path.relative_to(server).as_posix() if server in path.parents else str(path)
        for lineno, line in enumerate(read_text(path).splitlines(), 1):
            if line.lstrip().startswith("--"):
                continue
            for m in re.finditer(r"\b(WEAPON_[A-Z0-9_]+)\b", line):
                name = m[1]
                if name not in seen:
                    seen.add(name)
                    out.append({"name": name, "source": "script", "defined_in": f"{rel}:{lineno}"})
    for res in find_resources(res_root):
        for rel in res.files:
            if not rel.lower().endswith(".meta") or "weapon" not in rel.lower():
                continue
            for name in _WPN_META_RX.findall(read_text(res.path / rel)):
                if name not in seen:
                    seen.add(name)
                    out.append({"name": name, "source": "meta", "defined_in": f"{res.name}/{rel}"})
    return out


def _scan_roles_table(server: Path, res_root: Path, profile: dict, key: str, patterns: tuple[str, ...]) -> list[dict]:
    files = _resolve_profile_files(server, res_root, profile, key, patterns)
    out: list[dict] = []
    seen: set[str] = set()
    for path in files:
        if _is_encrypted_lua(path):
            continue
        rel = path.relative_to(server).as_posix() if server in path.parents else str(path)
        try:
            tree = lp.parse(read_text(path))
        except lp.LuaSyntaxError:
            continue
        for node in lp.walk(tree):
            if node.k != "Table":
                continue
            for k, v in node.items:
                if v.k != "Table":
                    continue
                name = k.value if k and k.k == "Str" else (k.name if k and k.k == "Name" else None)
                if not name or name in seen:
                    continue
                fields = {fk.value if fk and fk.k == "Str" else (fk.name if fk and fk.k == "Name" else ""): fv for fk, fv in v.items}
                if "grades" not in fields:
                    continue
                seen.add(name)
                label = fields["label"].value if fields.get("label") and fields["label"].k == "Str" else name
                rtype = fields["type"].value if fields.get("type") and fields["type"].k == "Str" else None
                grades = []
                if fields["grades"].k == "Table":
                    for gk, gv in fields["grades"].items:
                        if gv.k != "Table":
                            continue
                        gname_key = gk.value if gk and gk.k == "Str" else (str(gk.value) if gk and gk.k == "Num" else "")
                        gf = {fk.value if fk and fk.k == "Str" else (fk.name if fk and fk.k == "Name" else ""): fv for fk, fv in gv.items}
                        grades.append({
                            "grade": gname_key,
                            "name": gf["name"].value if gf.get("name") and gf["name"].k == "Str" else "",
                            **({"payment": gf["payment"].value} if gf.get("payment") and gf["payment"].k == "Num" else {}),
                            **({"isboss": True} if gf.get("isboss") and gf["isboss"].k == "Bool" and gf["isboss"].value else {}),
                        })
                out.append({"name": name, "label": label, **({"type": rtype} if rtype else {}), "grades": grades, "defined_in": f"{rel}:{k.line if k else v.line}"})
    return out


def scan_emotes(server: Path, res_root: Path) -> dict:
    emotes = 0
    corrupt_ycds: list[str] = []
    for res in find_resources(res_root):
        for rel in res.files:
            low = rel.lower()
            if "animationlist" in low and low.endswith(".lua") and not _is_encrypted_lua(res.path / rel):
                emotes += len(re.findall(r"""^\s*\[\s*['"][^'"]+['"]\s*\]\s*=\s*\{""", read_text(res.path / rel), re.M))
            elif low.endswith(".ycd") and "stream" in low:
                try:
                    head = (res.path / rel).read_bytes()[:4]
                except OSError:
                    continue
                if head not in (b"RSC7", b"FXAP"):
                    corrupt_ycds.append(f"{res.name}/{rel}")
    return {"emotes_approx": emotes, "corrupt_ycds": corrupt_ycds}


def scan_sounds(server: Path, res_root: Path) -> dict:
    awc_count = 0
    rel_count = 0
    missing_refs: list[str] = []
    for res in find_resources(res_root):
        for rel in res.files:
            low = rel.lower()
            if low.endswith(".awc"):
                awc_count += 1
            elif low.endswith(".rel"):
                rel_count += 1
        try:
            entries = res.manifest.meta.get("data_file", [])
        except ForgeError:
            continue
        for e in entries:
            if not str(e.value).startswith("AUDIO_") or not e.extra:
                continue
            target = str(e.extra).replace("\\", "/")
            if not (res.path / target).exists() and not (res.path / (target + ".rel")).exists() and not (res.path / (target + ".awc")).exists():
                missing_refs.append(f"{res.name}: {e.value} -> {target}")
    return {"awc_files": awc_count, "rel_files": rel_count, "missing_audio_refs": missing_refs}


def check_consistency(server: Path, res_root: Path, profile: dict) -> list[dict]:
    """Run 6 cross-resource consistency checks across the server."""
    findings: list[dict] = []
    items, _ = scan_items(server, res_root, profile)
    item_names = {i["name"].lower() for i in items} | _CURRENCY_ALIASES

    # 1. ITEM-NO-IMAGE
    for it in items:
        if not it["has_image"]:
            findings.append({
                "rule": "ITEM-NO-IMAGE",
                "level": "info",
                "at": it["defined_in"],
                "message": f"item {it['name']!r} has no image file",
                "fix": f"add web/images/{it['name']}.png",
            })

    # 2. ITEM-UNKNOWN (only when we actually found an item list)
    if items:
        for res in find_resources(res_root):
            for rel in res.files:
                if not rel.lower().endswith(".lua") or _is_encrypted_lua(res.path / rel):
                    continue
                if "items.lua" in rel.lower():
                    continue
                text = read_text(res.path / rel)
                for lineno, line in enumerate(text.splitlines(), 1):
                    if line.lstrip().startswith("--"):
                        continue
                    for m in _ITEM_CALL_RX.finditer(line):
                        iname = m[1]
                        if iname.lower() not in item_names:
                            findings.append({
                                "rule": "ITEM-UNKNOWN",
                                "level": "warning",
                                "at": f"{res.name}/{rel}:{lineno}",
                                "message": f"unknown item {iname!r} passed to inventory call",
                                "fix": f"define {iname!r} in items.lua or fix the typo",
                            })

    # 3. VEH-UNKNOWN
    vehicles = scan_vehicles(server, res_root, profile)
    for v in vehicles:
        if v["source"] == "missing":
            findings.append({
                "rule": "VEH-UNKNOWN",
                "level": "warning",
                "at": v.get("defined_in", v["model"]),
                "message": f"vehicle model {v['model']!r} is neither vanilla nor in any streamed vehicles.meta",
                "fix": "stream its addon resource or remove the entry",
            })

    # 4. RES-DUPLICATE
    by_name: dict[str, list[str]] = defaultdict(list)
    for res in find_resources(res_root):
        rel = res.path.relative_to(res_root).as_posix() if res_root in res.path.parents else res.name
        by_name[res.name.lower()].append(rel)
    for name, paths in sorted(by_name.items()):
        if len(paths) > 1:
            findings.append({
                "rule": "RES-DUPLICATE",
                "level": "error",
                "at": ", ".join(paths),
                "message": f"resource {name!r} exists {len(paths)} times; one wins unpredictably",
                "fix": "keep one copy and remove the duplicates",
            })

    # 5. STREAM-CORRUPT (.ycd, .ymap, .ytyp, .ybn)
    for res in find_resources(res_root):
        for rel in res.files:
            low = rel.lower()
            if not low.endswith(_CHECK_EXTS):
                continue
            parts = set(low.split("/"))
            if not (parts & {"stream", "stream_enhanced"}):
                continue
            try:
                head = (res.path / rel).read_bytes()[:8]
            except OSError:
                continue
            if not any(head.startswith(sig) for sig in _VALID_STREAM_HEADERS):
                findings.append({
                    "rule": "STREAM-CORRUPT",
                    "level": "error",
                    "at": f"{res.name}/{rel}",
                    "message": f"invalid header {head[:4]!r} (expected RSC7, FXAP or XML)",
                    "fix": "restore the original or run `fivemforge asset repack`",
                })

    # 6. MIRROR-DRIFT
    for group in profile.get("mirrors") or ():
        if not isinstance(group, list) or len(group) < 2:
            continue
        hashes: dict[str, str] = {}
        for rel in group:
            p = server / rel
            if p.is_file():
                hashes[rel] = hashlib.sha256(p.read_bytes()).hexdigest()[:12]
        if len(set(hashes.values())) > 1:
            ref_rel, ref_hash = next(iter(hashes.items()))
            drifted = [r for r, h in hashes.items() if h != ref_hash]
            findings.append({
                "rule": "MIRROR-DRIFT",
                "level": "warning",
                "at": ref_rel,
                "message": f"mirror group out of sync; differs from {ref_rel}: {', '.join(drifted)}",
                "fix": "apply the same fix to every copied module in the group",
            })

    order = {"error": 0, "warning": 1, "info": 2}
    findings.sort(key=lambda f: (order[f["level"]], f["rule"], f["at"]))
    return findings


def _filter(rows: list[dict], query: str) -> list[dict]:
    if not query:
        return rows
    words = query.lower().split()
    return [r for r in rows if all(w in json.dumps(r).lower() for w in words)]


def run_catalog(path, kind: str = "summary", query: str = "", *, check: bool = False,
                out=None, item_range: str | None = None, limit: int = 30, full: bool = False) -> dict:
    server, res_root, profile = _root_and_profile(path)
    if check:
        findings = check_consistency(server, res_root, profile)
        counts = dict(Counter(f["level"] for f in findings))
        shown = findings if full else findings[:max(1, limit)]
        res_d: dict = {
            "ok": not counts.get("error"),
            "errors": counts.get("error", 0),
            "warnings": counts.get("warning", 0),
            "infos": counts.get("info", 0),
            "findings": shown,
        }
        if len(findings) > len(shown):
            res_d["not_shown"] = f"{len(findings) - len(shown)} more: --full or --limit"
        return res_d

    if kind == "items":
        items, img_dirs = scan_items(server, res_root, profile)
        rows = _filter(items, query)
        if out:
            lo, hi = cloth_cat._parse_range(item_range, len(rows))
            chosen = rows[lo:hi]
            out_p = Path(out).resolve()
            if out_p.suffix.lower() != ".png":
                out_p = out_p / "items_sheet.png"
            sheet = _render_item_sheet(chosen, out_p, f"Items ({lo}-{hi - 1} of {len(rows)})")
            return {"ok": True, "sheet": sheet, "shown": len(chosen), "total": len(rows)}
        shown = rows if full else rows[:max(1, limit)]
        d: dict = {"ok": True, "total": len(rows), "image_dirs": [str(x) for x in img_dirs[:3]], "items": shown}
        if len(rows) > len(shown):
            d["not_shown"] = f"{len(rows) - len(shown)} more: --full or --limit"
        return d

    if kind == "vehicles":
        rows = _filter(scan_vehicles(server, res_root, profile), query)
        shown = rows if full else rows[:max(1, limit)]
        d = {"ok": True, "total": len(rows), "vehicles": shown}
        if len(rows) > len(shown):
            d["not_shown"] = f"{len(rows) - len(shown)} more: --full or --limit"
        return d

    if kind == "weapons":
        rows = _filter(scan_weapons(server, res_root, profile), query)
        shown = rows if full else rows[:max(1, limit)]
        d = {"ok": True, "total": len(rows), "weapons": shown}
        if len(rows) > len(shown):
            d["not_shown"] = f"{len(rows) - len(shown)} more: --full or --limit"
        return d

    if kind == "jobs":
        rows = _filter(_scan_roles_table(server, res_root, profile, "jobs", ("shared/jobs.lua", "config/jobs.lua", "jobs.lua")), query)
        shown = rows if full else rows[:max(1, limit)]
        d = {"ok": True, "total": len(rows), "jobs": shown}
        if len(rows) > len(shown):
            d["not_shown"] = f"{len(rows) - len(shown)} more: --full or --limit"
        return d

    if kind == "gangs":
        rows = _filter(_scan_roles_table(server, res_root, profile, "gangs", ("shared/gangs.lua", "config/gangs.lua", "gangs.lua")), query)
        shown = rows if full else rows[:max(1, limit)]
        d = {"ok": True, "total": len(rows), "gangs": shown}
        if len(rows) > len(shown):
            d["not_shown"] = f"{len(rows) - len(shown)} more: --full or --limit"
        return d

    if kind == "emotes":
        return {"ok": True, **scan_emotes(server, res_root)}

    if kind == "sounds":
        return {"ok": True, **scan_sounds(server, res_root)}

    if kind == "clothing":
        return cloth_cat.catalog_summary(server, full=full)

    if kind == "maps":
        from .maps import refs as maprefs
        return maprefs.atlas(server, query, limit=limit, full=full)

    # summary or all
    items, _ = scan_items(server, res_root, profile)
    vehs = scan_vehicles(server, res_root, profile)
    wpns = scan_weapons(server, res_root, profile)
    jobs = _scan_roles_table(server, res_root, profile, "jobs", ("shared/jobs.lua", "config/jobs.lua", "jobs.lua"))
    gangs = _scan_roles_table(server, res_root, profile, "gangs", ("shared/gangs.lua", "config/gangs.lua", "gangs.lua"))
    emotes = scan_emotes(server, res_root)
    sounds = scan_sounds(server, res_root)
    return {
        "ok": True,
        "server": str(server),
        "counts": {
            "resources": len(find_resources(res_root)),
            "items": len(items),
            "items_with_image": sum(1 for i in items if i["has_image"]),
            "vehicles": len(vehs),
            "vehicles_missing": sum(1 for v in vehs if v["source"] == "missing"),
            "weapons": len(wpns),
            "jobs": len(jobs),
            "gangs": len(gangs),
            "emotes_approx": emotes["emotes_approx"],
            "corrupt_ycds": len(emotes["corrupt_ycds"]),
            "awc_files": sounds["awc_files"],
            "missing_audio_refs": len(sounds["missing_audio_refs"]),
        },
        "next": f'fivemforge catalog "{server}" --check',
    }
