"""Pictures of the installed game: a place seen from the street and from above with a plan of it, and sheets of single models.

    view_place(-52.0, -1294.0, 29.0, out="pictures")          # six views and a plan with the names of the buildings
    preview_models(["prop_bench_01a"], "sheet.png")
"""

from __future__ import annotations

import re
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import blend, pictures, rage, vanilla
from .maps import check as mapcheck, geo
from .maps.canvas import Canvas
from .place import _heights, _spot, fetch, house, more_books, objects, server_objects
from .server import scope
from .util import ForgeError

VIEWS = ("street_south", "street_north", "street_west", "street_east", "overview_sw", "top_ortho")


def _site_plan(out_path: Path, x: float, y: float, z: float, radius: float, items: list[dict], server_mlos: list[dict]) -> str:
    """Draw a north-up site plan PNG with grid, building footprints, server MLO overlays and target crosshair."""
    from .maps.plan import Sheet

    size = 1100
    c = Canvas(size, size, (248, 249, 251))
    pad = radius * 1.1
    s = Sheet(c, 50, 50, size - 100, size - 100, (x - pad, y - pad), (x + pad, y + pad))
    # Pass 1: fills of the footprints, the largest first, then the grid, then their edges
    sized = [r for r in items if r.get("size") and max(r["size"][0], r["size"][1]) >= 2.0]
    sized.sort(key=lambda r: -(r["size"][0] * r["size"][1]))
    sized = [r for r in sized if r["size"][0] * r["size"][1] <= 15000 and (house(r["model"], r["kind"], r["size"]) or max(r["size"][:2]) <= 12)]  # not the ground

    def footprint(shape):
        lo, hi, pos, turn, *grown = shape
        k = grown[0] if grown else 1.0
        return (lo[0] * k, lo[1] * k, 0), (hi[0] * k, hi[1] * k, 0), pos, turn
    kinds = [(r, (210, 224, 242), (46, 94, 168), 2) if r["kind"] == "interior" else (r, (228, 232, 238), (78, 86, 98), 2) for r in sized]
    kinds += [(m, (245, 212, 236), (186, 46, 138), 3) for m in server_mlos]
    for r, fill, _, _ in kinds:
        s.box(*footprint(r["_shape"]), fill, 1, fill)
    s.grid()
    for r, _, edge, wide in kinds:
        s.box(*footprint(r["_shape"]), edge, wide)
    # Pass 2: draw all labels cleanly on top without occlusion
    drawn_labels: list[tuple[float, float, float]] = []
    for r in sized:
        sx, sy, _ = r["size"]
        px, py = s.p(geo.scale(geo.add(*r["_box"]), 0.5))
        label = f"{r['model'][:22]} ({sx:.0f}x{sy:.0f})"
        w = len(label) * 6
        if not any(abs(px - lx) < (w + lw) / 2 + 4 and abs(py - ly) < 12 for lx, ly, lw in drawn_labels):
            c.text(px, py, label, (25, 30, 38), 1, centred=True, paper=(255, 255, 255))
            drawn_labels.append((px, py, w))
    for mlo in server_mlos:
        blo, bhi = mlo["box"]
        mid = ((blo[0] + bhi[0]) / 2, (blo[1] + bhi[1]) / 2)
        px, py = s.p(mid)
        c.text(px, py - 10, f"MLO: {mlo['interior'][:20]}", (140, 20, 100), 1, centred=True, paper=(255, 245, 252))
    # Target crosshair
    tx, ty = s.p((x, y))
    c.line((tx - 14, ty), (tx + 14, ty), (210, 36, 36), 3)
    c.line((tx, ty - 14), (tx, ty + 14), (210, 36, 36), 3)
    c.text(tx, ty + 18, "TARGET", (210, 36, 36), 1, centred=True, paper=(255, 255, 255))
    c.polygon([(0, 0), (size, 0), (size, 40), (0, 40)], (248, 249, 251))
    c.text(14, 14, f"Site plan at ({x:.1f}, {y:.1f}, {z:.1f})  r={radius:.0f} m  north up", (30, 34, 40), 2)
    # North arrow top right
    nx, ny = size - 42, 42
    c.line((nx, ny + 18), (nx, ny - 14), (30, 34, 40), 3)
    c.polygon([(nx, ny - 22), (nx - 7, ny - 8), (nx + 7, ny - 8)], (30, 34, 40))
    c.text(nx, ny - 32, "N", (30, 34, 40), 2, centred=True)
    return pictures.sign(c.save(out_path))


def view_place(x: float, y: float, z: float | None = None, out=None, radius: float | None = None, server=None, size: int | None = None, force: bool = False) -> dict:
    """Render street-level N/S/E/W, overview, top ortho, and a labeled site plan around (x, y, z)."""
    radius, size = 35.0 if radius is None else radius, 960 if size is None else max(200, min(int(size), 3840))
    _spot(x, y, radius, 150)
    out_dir = pictures.folder(out, ("site_plan", *VIEWS), force)
    z, level, roof, _ = _heights(x, y, z, radius)
    origin = (x, y, level)

    rows = objects(x, y, z, radius, "")
    srv = server_objects(server, x, y, z, radius) if server else {"interiors": [], "entities": []}
    site = _site_plan(out_dir / "site_plan.png", x, y, level, radius, rows, srv["interiors"])

    # Pick nearest/largest vanilla drawables (cap at 80 unique models for speed)
    mesh_limit = 80
    seen_models: dict[str, dict] = {}
    placed_local = []
    for r in rows:
        if r["kind"] == "unknown":
            continue
        _, _, pos, turn, *grown = r["_shape"]
        placed_local.append((r["model"], geo.sub(pos, origin), turn, grown))
        if r["model"] not in seen_models:
            seen_models[r["model"]] = r
    chosen = sorted(
        seen_models.values(),
        key=lambda r: (r["away"] > radius * 0.6, -(max(r["size"] or [0]) ** 2), r["away"]),
    )[:mesh_limit]
    model_files, books = {}, set()
    for r in chosen:
        known = vanilla.archetype(r["model"]) or {"name": r["model"], "txd": ""}
        hit = vanilla.file(known["name"], "ydr") or vanilla.file(known["name"], "yft")
        if hit:
            model_files[r["model"]] = hit["at"]
            book = vanilla.file(known["txd"] or "", "ytd")
            if book:
                books.add(book["at"])
    got = fetch([*model_files.values(), *sorted(books)]) if model_files else {}

    wanted: dict = {}
    jobs = []
    for name, at_path in model_files.items():
        if at_path in got:
            wanted[name] = None
            jobs.append((name, got[at_path]))
    # Fall back to boxes for remaining models with known size
    for name, r in seen_models.items():
        if name not in wanted and r.get("size"):
            wanted[name] = [list(r["_shape"][0]), list(r["_shape"][1])]
    # interiors of the server: the edges of their box, which hide nothing
    for i, mlo in enumerate(srv["interiors"]):
        tag = f"srv_mlo_{i}"
        blo, bhi, pos, turn = mlo["_shape"]
        wanted[tag] = {"frame": [list(blo), list(bhi)]}
        placed_local.append((tag, geo.sub(pos, origin), turn, (1.0, 1.0)))

    cam_d = min(max(radius * 0.68, 12.0), 26.0)
    eye_z = 2.4
    cameras = [
        {"name": "street_south", "eye": [0.0, -cam_d, eye_z], "target": [0.0, 0.0, 2.2], "fov": 72},
        {"name": "street_north", "eye": [0.0, cam_d, eye_z], "target": [0.0, 0.0, 2.2], "fov": 72},
        {"name": "street_west", "eye": [-cam_d, 0.0, eye_z], "target": [0.0, 0.0, 2.2], "fov": 72},
        {"name": "street_east", "eye": [cam_d, 0.0, eye_z], "target": [0.0, 0.0, 2.2], "fov": 72},
        {"name": "overview_sw", "eye": [-cam_d * 1.15, -cam_d * 1.25, cam_d * 0.85], "target": [0.0, 0.0, 2.0], "fov": 60},
        {"name": "top_ortho", "eye": [0.0, -0.01, max(radius * 2.2, 60.0)], "target": [0.0, 0.0, 0.0], "ortho": radius * 2.1},
    ]

    from .maps.view import around
    inside = {i for c in cameras for i in around(c["eye"], [(n, p, q, *k) for n, p, q, k in placed_local], wanted)}
    placed_local = [e for i, e in enumerate(placed_local) if i not in inside]

    with tempfile.TemporaryDirectory(prefix="forge-place-view-") as td:
        tmp = Path(td)
        textures = tmp / "textures"
        textures.mkdir()

        def _export(job):
            name, path = job
            rage.to_xml(path, tmp / f"{name}.{'yft' if '.yft' in path.name else 'ydr'}.xml")

        def _export_txd(path):
            rage.to_xml(path, textures / f"{path.stem}.ytd.xml")

        if jobs or books:
            with ThreadPoolExecutor(4) as pool:
                list(pool.map(_export, jobs))
                list(pool.map(_export_txd, [got[b] for b in sorted(books) if b in got]))
                list(pool.map(_export_txd, more_books(tmp, textures)))
        for d in sorted(tmp.rglob("*.dds"), key=lambda d: "game" in d.parts):
            if d.parent != textures:
                dest = textures / d.name
                if not dest.exists():
                    shutil.copyfile(d, dest)
        rendered = blend.run("map_render.py", {
            "folder": str(tmp),
            "textures": str(textures),
            "models": wanted,
            "rooms": [],
            "levels": [],
            "cameras": cameras,
            "frame": None,
            "around": False,
            "outside": False,
            "out": str(out_dir),
            "width": int(size),
            "height": round(int(size) * 0.62),
            "entities": [(n, list(p), list(q), list(k)) for n, p, q, k in placed_local if n in wanted],
        })
    for shot in rendered["pictures"]:
        pictures.sign(shot["file"])
    pics = [site, *(p["file"] for p in rendered.get("pictures", []))]
    return {
        "place": [x, y, round(level, 2)],
        "ground": round(level, 2),
        **({"roof": roof} if roof is not None else {}),
        "site_plan": site,
        "pictures": pics,
        "models_drawn": len(jobs),
        "boxes_drawn": sum(1 for v in wanted.values() if isinstance(v, list)),
        **({"server_interiors": [m["interior"] for m in srv["interiors"]], "server_interiors_drawn": "magenta edges of their box"} if srv["interiors"] else {}),
        **({"blank": rendered["blank"], "warning": "one colour only: the camera stands in something. Another place or --radius"} if rendered.get("blank") else {}),
        **({"missing_textures": rendered["missing_textures"][:8], "grey": "surfaces without their texture"} if rendered.get("missing_textures") else {}),
        "how": "street-level N/S/E/W, overview, top ortho from GTA V archives plus a labeled site plan; lighting in game differs",
    }


def _resolve_weapon_model(name: str) -> str:
    """The model behind WEAPON_PISTOL; any other name as it is."""
    if not name.lower().startswith(("weapon_", "gadget_")):
        return name
    from . import data
    try:
        table = data.table("weapons")
    except ForgeError:
        return name  # no game data here: the name is looked up as it is
    at, model = table.columns.index("name"), table.columns.index("model")
    return next((str(r[model]) for r in table.rows if str(r[at]).lower() == name.lower() and r[model]), name)


def _server_asset(resources, name: str) -> tuple[Path | None, Path | None]:
    """(<name>.ydr or .yft, <name>.ytd) that one of these resources streams."""
    low, model, book = name.lower(), None, None
    for res in resources:
        for f in res.files:
            if not f.lower().startswith("stream/"):
                continue
            last = f.rsplit("/", 1)[-1].lower()
            if last in (f"{low}.ydr", f"{low}.yft"):
                model = model or res.path / f
            elif last == f"{low}.ytd":
                book = book or res.path / f
    return model, book


def _named(raw: str) -> str:
    """A model by its name, its hash (0x6BA514AC) or a weapon's name."""
    if not raw.lower().startswith("0x"):
        return _resolve_weapon_model(raw)
    if not re.fullmatch(r"0[xX][0-9a-fA-F]{1,8}", raw):
        raise ForgeError(f"{raw!r} is no hash", "0x and up to eight digits 0-9 a-f, or a model name")
    known = vanilla.names(int(raw, 16)) if vanilla.ready() else []
    return known[0]["name"] if known else raw


def preview_models(model_names: list[str], out_file, size: int | None = None, server=None, force: bool = False) -> dict:
    """A labelled contact sheet of up to 16 props, vehicles or weapons; a list of peds goes to the sheet of `ped view`."""
    asked = list(dict.fromkeys(m.strip() for m in model_names if m.strip()))
    if not asked:
        raise ForgeError("no models given", "fivemforge vanilla preview prop_cs_cardbox_01 prop_off_chair_01 --out sheet.png")
    from .clothing import ped_catalog
    from .clothing.ped_view import view_peds
    resources = scope.of(server).resources if server else []
    names = {raw: _named(raw) for raw in asked}
    peds = [raw for raw in asked if ped_catalog.is_known_ped(names[raw], server)]
    if len(peds) == len(asked):
        return view_peds([names[r] for r in asked], out_file, server=server, size=size, force=force)
    chosen = [raw for raw in asked if raw not in peds][:16]
    out_path = pictures.place(out_file, "prop_sheet.png", force)
    res, shown, missing = _drawn(chosen, names, resources, {"out": str(out_path), "size": max(192, min(int(size or 384), 768))})
    return {
        "ok": True,
        "sheet": pictures.sign(out_path),
        "count": res.get("count", len(shown)),
        "sizes": res.get("sizes", {}),
        **({"missing": missing} if missing else {}),
        **({"not_shown": f"{len(asked) - len(peds) - len(chosen)} more: 16 fit on a sheet"} if len(asked) - len(peds) > len(chosen) else {}),
        **({"peds": peds, "next": f"fivemforge ped view {' '.join(peds[:16])} --out peds.png"} if peds else {}),
        "note": "the red arrow is +Y of the model, where heading 0 points. Which side is the front the picture shows: chairs, machines and doors of the game "
                "mostly look the other way, -Y, so they face you at the heading you look along",
    }


def icon_models(words: list[str], out, size: int | None = None, server=None, force: bool = False) -> dict:
    """One picture per model on clear ground, for a shop or an inventory; `water=prop_ld_flow_bottle` names the file after the item."""
    models = {}
    for word in dict.fromkeys(w.strip() for w in words if w.strip()):
        item, _, model = word.partition("=")
        model = model or item
        if not re.fullmatch(r"\w[\w-]*", item) or not re.fullmatch(r"\w[\w-]*", model):
            raise ForgeError(f"{word!r} is no model", "a model name, or <file name>=<model name>: water=prop_ld_flow_bottle")
        models[item] = model
    if len(models) > 64:
        raise ForgeError(f"{len(models)} models", "64 at a time")
    folder = Path(out).resolve()
    if folder.is_file() or folder.suffix:
        raise ForgeError(f"{folder.name} is no folder", "--out <folder>: every model becomes a picture of its own")
    for item in models:
        pictures.fresh(folder / f"{item}.webp", force)
    folder.mkdir(parents=True, exist_ok=True)
    names = {item: _named(model) for item, model in models.items()}
    resources = scope.of(server).resources if server else []
    res, shown, missing = _drawn(list(models), names, resources, {"out": "", "icons": str(folder), "size": max(64, min(int(size or 256), 1024))})
    made = [folder / f"{r['name']}.webp" for r in shown]
    return {
        "ok": not missing,
        "folder": folder.as_posix(),
        "pictures": [p.name for p in made],
        "kilobytes": round(sum(p.stat().st_size for p in made) / 1024),
        "size": f"{res['tile_px']}x{res['tile_px']}",
        **({"missing": missing} if missing else {}),
        "use": "a page of the kit: image = 'nui://<resource>/web/images/<name>.webp', with 'web/images/*.webp' in files{}; "
               "ox_inventory: put them into its web/images, client = { image = '<name>.webp' }",
    }


def _drawn(chosen: list[str], names: dict[str, str], resources, how: dict) -> tuple[dict, list[dict], list[str]]:
    """Gets these models and their textures out of the game or a server and has Blender draw them: (its answer, what was drawn, what was not found)."""
    files, books, missing, meta_items, local_items = {}, set(), [], [], []
    need_vehshare = False
    for raw in chosen:
        name = names[raw]
        srv_model, srv_ytd = _server_asset(resources, name)
        if srv_model is not None and mapcheck.escrowed(srv_model):
            missing.append(f"{raw} (encrypted, only its author can open it)")
            continue
        if srv_model is not None:
            local_items.append({"name": raw, "stem": name.lower(), "model": srv_model, "ytd": srv_ytd if srv_ytd and not mapcheck.escrowed(srv_ytd) else None,
                                "ext": srv_model.suffix.lower().lstrip(".")})
            need_vehshare |= srv_model.suffix.lower() == ".yft"
            continue
        hit = (vanilla.file(name, "ydr") or vanilla.file(name, "yft")) if vanilla.ready() else None
        if not hit:
            missing.append(raw)
            continue
        ext = "yft" if hit["at"].lower().endswith(".yft") else "ydr"
        files[name] = hit["at"]
        # its texture dictionary, and <name>.ytd for vehicles and weapons, whose textures share the model name
        for book in ((vanilla.archetype(name) or {}).get("txd"), name):
            known = vanilla.file(book, "ytd") if book else None
            if known:
                books.add(known["at"])
        need_vehshare |= ext == "yft" and ("vehicles.rpf" in hit["at"].lower() or vanilla.has("vehicle", name))
        meta_items.append({"name": raw, "stem": name, "ext": ext})

    if need_vehshare and vanilla.ready():
        vs = vanilla.file("vehshare", "ytd")
        if vs:
            books.add(vs["at"])

    if not meta_items and not local_items:
        if not vanilla.ready():
            raise ForgeError("the game is not indexed yet", "about a minute, reads your GTA V Legacy without changing it", next="fivemforge vanilla index")
        raise ForgeError(f"none of {', '.join(missing)} found in the indexed game", "check names with `fivemforge vanilla find <words>`")

    got = fetch([*files.values(), *sorted(books)]) if (files or books) else {}
    with tempfile.TemporaryDirectory(prefix="forge-propsheet-") as td:
        tmp = Path(td)
        textures = tmp / "textures"
        textures.mkdir()
        render_items = []
        jobs = []
        ytd_jobs = []
        for it in local_items:
            xml_name = f"{it['stem']}.{it['ext']}.xml"
            jobs.append((it["model"], tmp / xml_name))
            if it["ytd"]:
                ytd_jobs.append(it["ytd"])
            render_items.append({"name": it["name"], "file": xml_name})
        for it in meta_items:
            p = got.get(files[it["stem"]])
            if not p:
                missing.append(it["name"])
                continue
            xml_name = f"{it['stem']}.{it['ext']}.xml"
            jobs.append((p, tmp / xml_name))
            render_items.append({"name": it["name"], "file": xml_name})
        for b in sorted(books):
            if b in got:
                ytd_jobs.append(got[b])
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda j: rage.to_xml(j[0], j[1]), jobs))
            list(pool.map(lambda p: rage.to_xml(p, textures / f"{p.stem}.ytd.xml"), ytd_jobs))
            if vanilla.ready():
                list(pool.map(lambda p: rage.to_xml(p, textures / f"{p.stem}.ytd.xml"), more_books(tmp, textures)))
        for d in sorted(tmp.rglob("*.dds"), key=lambda d: "game" in d.parts):
            if d.parent != textures:
                dest = textures / d.name
                if not dest.exists():
                    shutil.copyfile(d, dest)
        res = blend.run("prop_sheet.py", {
            "folder": str(tmp),
            "textures": str(textures),
            "models": render_items,
            **how,
        })
    return res, render_items, missing
