"""clothing: add-on packs, replacements, new models, recolours and logos, checks and pictures."""

from __future__ import annotations

import tempfile
from collections import Counter
from pathlib import Path

from .. import reload
from ..pictures import fresh
from ..registry import arg, command
from ..util import ForgeError, clip, rel, save_json

ACTIONS = {
    "build": "loose .ydd/.ytd/images -> add-on resource",
    "model": "garment mesh -> .ydd on ped skeleton with LODs",
    "texture": "recolour, image, logo or --template UV map",
    "body": "ped joints, measures, arms, --out body.obj",
    "view": "render front/side/back/poses of a .ydd or --item",
    "info": "inspect a pack, .ydd, .ytd or .ymt",
    "check": "check clothing packs, folders or a server",
    "merge": "merge packs + old->new remap table",
    "split": "split a pack by ped, slot or count",
    "replace": "replace a vanilla item (--as m/jbib_003)",
    "before": "older game build table for clothing-migrate",
    "id": "global id <-> collection/local (--server for custom packs)",
    "catalog": "server clothing ranges and visual PNG contact sheets",
}
SLOTS = (
    "a server with more than 10 slots streams clothing only with a paid plan on its key (policy subdir_file_mapping); without it the "
    "items stay invisible, with no error"
)
MIGRATE = "fivemforge new clothing-migrate <name>"
POSES = "front, side, back, arms up, a step; then every other texture from the front"
UNPROVEN = "how it looks and moves in the game: nothing here loads a game client"


@command(
    "clothing",
    "Make, change and check clothing: " + ", ".join(ACTIONS),
    "assets",
    args=[
        arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
        arg("what", nargs="*", help="files or folders, as the action needs"),
        arg(
            "--out",
            metavar="DIR",
            help="resource folder to write (build, merge, split, replace), folder for loose files (model, texture), picture file or folder (view), .obj (body)",
        ),
        arg(
            "--name",
            metavar="NAME",
            help="pack name, part of every collection name and stored with players' outfits; default: the folder name. model: item name",
        ),
        arg("--ped", choices=["male", "female"], help="for files whose folder or name does not say it; model, body: default male"),
        arg("--slot", metavar="SLOT", help="jbib, lowr, feet, p_head ... or tops, trousers, shoes, hats ..."),
        arg("--item", metavar="ITEM", help="texture, view: an item of a pack, for example street_m/jbib_003"),
        arg(
            "--colour",
            "--color",
            action="append",
            default=[],
            metavar="C",
            help="texture: recolour, #rrggbb or a name; repeat or separate with commas for several variants",
        ),
        arg("--mask", metavar="IMAGE", help="texture: recolour only where this image is white"),
        arg("--image", action="append", default=[], metavar="FILE", help="texture, model, view: a finished picture as variant; repeat for a, b, c"),
        arg("--logo", metavar="FILE", help="texture: print this picture on the garment (.ydd needed)"),
        arg("--hair", action="store_true", help="texture: turn a picture of hair into the mask that the game tints with the player's hair colour"),
        arg(
            "--at",
            default="chest",
            metavar="PLACE",
            help="logo place: chest, left-chest, back, upper-back, left-sleeve, right-sleeve, left-leg, cap ... or side,across,height in metres",
        ),
        arg("--width", type=float, default=0.22, metavar="M", help="logo width in metres (0.22)"),
        arg("--template", metavar="PNG", help="texture: write the UV map to paint on"),
        arg("--normal", metavar="IMAGE", help="model: normal map, green down (DirectX)"),
        arg("--directx", action="store_true", help="model: the normal maps in the mesh file are DirectX style already (green points down)"),
        arg("--specular", metavar="IMAGE", help="model: specular map; red strength, green sharpness, blue the grain (58 cloth, 230 skin), alpha how much of it"),
        arg("--material", default="auto", metavar="KIND", help="model: auto, cloth, cutout, alpha, decal, emissive, hair"),
        arg("--weights-from", metavar="YDD", help="model: copy weights and size from a similar finished item"),
        arg("--no-fit", action="store_true", help="model: keep size and place of the mesh"),
        arg("--scale", type=float, default=1.0, metavar="F", help="model: extra scale after fitting"),
        arg("--move", default="", metavar="X,Y,Z", help="model: shift in metres after fitting (left, back, up)"),
        arg("--turn", default="", metavar="DEG", help="model: turn first; 180, or x90,z180"),
        arg("--pose", choices=["auto", "a", "t"], default="auto", help="model: arms of the mesh; t is turned down to the ped's pose"),
        arg("--triangles", type=int, default=0, metavar="N", help="model: most triangles of the full model (20000)"),
        arg("--heels", type=float, metavar="H", help="model: heel height of shoes, -3 to 3, usually 1"),
        arg("--cut-hair", type=float, metavar="F", help="model: how far a hat presses hair down, 0 to 1"),
        arg("--skin", action="store_true", help="model: parts of it show the player's skin (_r)"),
        arg("--size", type=int, default=1024, metavar="PX", help="model: side of the textures"),
        arg("--as", dest="target", metavar="ITEM", help='replace: m/jbib_003, m/mp_m_2023_02/jbib_004 or "m/jbib 312"'),
        arg("--by", default="ped", metavar="HOW", help="split: ped, slot or a number"),
        arg("--build", type=int, metavar="N", help="id, before, catalog: sv_enforceGameBuild; default: what the server sets, else the newest"),
        arg("--server", metavar="DIR", help="id, catalog: custom packs of this server too"),
        arg("--pack", metavar="NAME", help="catalog: filter by collection name"),
        arg("--range", dest="item_range", metavar="A-B", help="catalog: slice of items for PNG sheet (max 48)"),
        arg("--thumbs", metavar="DIR", help="catalog, id: explicit thumbnails folder"),
        arg(
            "--format",
            choices=["auto", "BC1", "BC3", "BC7"],
            default="auto",
            help="compression of image textures; auto: BC1, or BC3 with transparency",
        ),
        arg("--edition", choices=["legacy", "enhanced", "both"], default="legacy", help="which game the files are for"),
        arg("--full", action="store_true", help="every row"),
        arg("--no-picture", action="store_true", help="model, texture: skip the picture"),
        arg("--force", action="store_true", help="replace existing output"),
    ],
    examples=[
        "fivemforge clothing body --ped female --out body.obj",
        "fivemforge clothing model shirt.glb --slot tops --ped male --out my_clothes",
        "fivemforge clothing build my_clothes --out resources/street",
        "fivemforge clothing texture resources/street --item street_m/jbib_000 --colour black,#a01c20",
        "fivemforge clothing texture shirt.ydd --logo crew.png --at back --width 0.3",
        "fivemforge clothing merge packs/a packs/b --out resources/all_clothes",
        "fivemforge clothing check resources",
    ],
    notes="Store outfits as collection name plus local index, never as global numbers. Background: fivemforge guide clothing",
)
def clothing(a) -> dict:
    return {
        "build": _build,
        "model": _model,
        "texture": _texture,
        "body": _body,
        "view": _view,
        "info": _info,
        "check": _check,
        "merge": _merge,
        "split": _split,
        "replace": _replace,
        "before": _before,
        "id": _id,
        "catalog": _catalog,
    }[a.action](a)


def _one(a, what: str) -> Path:
    if len(a.what) != 1:
        raise ForgeError(f"clothing {a.action} needs {what}", ACTIONS[a.action], next="fivemforge clothing --help")
    p = Path(a.what[0])
    if not p.exists():
        raise ForgeError(f"no file or folder {p}", "check the path")
    return p


def _slot(a) -> str | None:
    if not a.slot:
        return None
    from ..clothing import pack

    return pack._slot(a.slot)


def _findings(rows: list[dict], a) -> dict:
    from ..clothing import check

    order = {"error": 0, "warning": 1, "info": 2}
    rows = sorted(rows, key=lambda f: order[f["level"]])
    counts = check.summary(rows)
    rows = rows if a.full else check.grouped(rows)
    return {"counts": counts, "findings": clip(rows, 500 if a.full else 15, "--full shows all")} if rows else {"counts": {}}


# ---- packs -----------------------------------------------------------------------------------------------------------------------


def _build(a) -> dict:
    from ..clothing import check, names, pack, work

    source = _one(a, "one folder or clothing.json")
    found = pack.scan(source, a.ped, _slot(a))
    out = work.out_folder(a.out, [source], a.force)
    name = work.pack_name(a.name or found.options.get("name"), out)
    work.usable(found)
    before = [f for f in check.check_loose(found) if f["rule"] != "CLOTH-MISSING" or f["level"] != "error"]
    bare = [i.label for _, i in found.items if not i.textures]
    if bare:
        raise ForgeError(f"no texture for {', '.join(bare[:4])}", "put <model>_a.png (or .ytd) beside the model")
    items, old = pack.keep_numbers(found.items, out, name, a.force)
    cols = pack.arrange(items, name)
    got = pack.write(cols, out, name, a.edition, a.format)
    table = work.remap(old, cols)
    if any((r["from"], r["first"]) != (r["to"], r["at"]) for r in table):
        save_json(out / work.REMAP, {"about": work.ABOUT, "rows": table}, indent=1)
        got["notes"].append(f"items moved: {out / work.REMAP} says where, for the outfits that are stored already ({MIGRATE})")
    rows = _after(out)
    many = [c for c in cols if c.name not in (names.collection_name(name, c.ped),)]
    return {
        "ok": not any(f["level"] == "error" for f in rows + before),
        "resource": str(out),
        "collections": work.report(cols, a.edition),
        "files": got["files"],
        **_findings(rows + before, a),
        **({"unused": clip(found.unused, 500 if a.full else 8)} if found.unused else {}),
        "notes": got["notes"] + (["more than 255 of a kind: the rest went into further collections"] if many else []) + _notes(a),
        "store": f"collection name + local index, for example {cols[0].name} and 0; numbers of every item: {pack.MARK}",
        "global_numbers": "first_global is right on game build 3889 while this is the first custom pack; every update and pack moves it",
        "checked": "every .ymt read back and compared with the files; models and textures opened",
        "not_checked": UNPROVEN,
        "next": [
            f"fivemforge clothing view {out} --item {cols[0].name}/{next(iter(cols[0].items))}_000",
            f"ensure {out.name} in server.cfg",
        ],
        **reload.note("clothing"),
        "watch": SLOTS,
    }


def _notes(a) -> list[str]:
    return ['server.cfg on Enhanced: increase_pool_size "MetaDataStore" 100'] if a.edition != "legacy" else []


def _after(out: Path) -> list[dict]:
    """Read the finished resource back, each edition the way its game does."""
    from ..clothing import check, pack
    from ..resources import Resource

    rows = [
        f
        for top, edition in (("stream", "legacy"), ("stream_enhanced", "enhanced"))
        if (out / top).is_dir()
        for f in check.structure(pack.read(out, edition=edition), Resource(out), edition == "enhanced")
    ]
    return list({(f["rule"], f["file"], f["message"]): f for f in rows}.values()) + check.editions(out)


def _merge(a) -> dict:
    from ..clothing import work

    if not a.what:
        raise ForgeError("clothing merge needs one or more packs", ACTIONS["merge"], next="fivemforge clothing --help")
    out = work.out_folder(a.out, a.what, a.force)
    got = work.merge(a.what, out, work.pack_name(a.name, out), a.edition, a.format, a.force)
    rows = _after(out)
    return {
        "ok": not any(f["level"] == "error" for f in rows),
        "resource": str(out),
        **got,
        **_findings(rows, a),
        "table": str(out / work.REMAP),
        "stored_outfits": [
            f"{MIGRATE} makes a resource that repairs saved clothes: let it learn the numbers while the old packs still run (/clothes learn before)",
            "replace the old packs by the new one in server.cfg and put the table into its data folder",
            "its README has the other steps",
        ],
        "not_checked": UNPROVEN,
        "next": [f"fivemforge clothing check {out}"],
    }


def _split(a) -> dict:
    from ..clothing import work

    source = _one(a, "one pack")
    if not a.out:
        raise ForgeError("where should the parts go?", "add --out <folder>")
    done = work.split(source, Path(a.out), work.pack_name(a.name, source), a.by, a.edition, a.force)
    return {"parts": done, "table": str(Path(a.out) / f"{work.pack_name(a.name, source)}_{work.REMAP}"), "not_checked": UNPROVEN}


def _replace(a) -> dict:
    from ..clothing import work

    source = _one(a, "one .ydd")
    if not a.target:
        raise ForgeError(
            "which item of the game should it replace?",
            '--as m/jbib_003 (base game), m/mp_m_2023_02/jbib_004 (DLC) or "m/jbib 312" (number in a clothing menu)',
        )
    work.target(a.target, "legacy" if a.edition == "legacy" else "enhanced")
    out = work.out_folder(a.out, [source], a.force)
    got = work.replace(source, a.target, out, work.pack_name(a.name, out), a.edition)
    return {
        "resource": str(out),
        **got,
        "not_checked": UNPROVEN,
        "watch": "players, menus and saved outfits that use the item now show yours; an add-on item (clothing build) leaves the game's own alone",
    }


def _id(a) -> dict:
    from ..clothing import catalog, names, numbers

    text, edition = " ".join(a.what), "enhanced" if a.edition == "enhanced" else "legacy"
    if not text:
        if a.server:
            return catalog.catalog_summary(a.server, ped=a.ped, slot=a.slot, edition=edition, build=a.build, thumbs=a.thumbs, full=a.full)
        build = a.build or numbers.NEWEST
        rows = {ped: numbers.totals(ped, edition, build) for ped in names.PEDS.values()}
        return {"build": build, "first_custom_number": rows, "next": 'fivemforge clothing id "m/jbib 312"'}
    return catalog.resolve_id(text, server=a.server, edition=edition, build=a.build, thumbs=a.thumbs)


def _catalog(a) -> dict:
    from ..clothing import catalog

    server = a.what[0] if a.what else a.server
    if not server:
        raise ForgeError("clothing catalog needs a server or resources folder", "fivemforge clothing catalog <server> [--ped male --slot jbib --out sheet.png]")
    edition = "enhanced" if a.edition == "enhanced" else "legacy"
    return catalog.catalog_summary(
        server, ped=a.ped, slot=a.slot, pack=a.pack, edition=edition,
        build=a.build, thumbs=a.thumbs, out=a.out, item_range=a.item_range, full=a.full, force=a.force,
    )


def _before(a) -> dict:
    from ..clothing import numbers

    source = _one(a, "data/after.json of a clothing-migrate resource")
    build = a.build or numbers.NEWEST
    table, packs = numbers.before(source, "enhanced" if a.edition == "enhanced" else "legacy", build)
    out = Path(a.out or source.with_name("before.json"))
    if out.exists() and not a.force:
        raise ForgeError(f"{out} exists: these are numbers somebody learned", "keep it when it is from before the change; --force writes over it")
    save_json(out, table)
    return {
        "file": str(out),
        "build": build,
        "packs": packs,
        "assumed": "these packs ran before too, in the same order and with the same content; only the game build changed",
        "next": ["server console: clothes preview, then clothes apply with an empty server"],
    }


def _info(a) -> dict:
    from ..clothing import model, names, pack, rsc, skeleton, work, ymt

    path = _one(a, "a pack or one file")
    if path.is_file():
        ext = path.suffix.lower()
        if ext == ".ytd":
            return {"file": str(path), "textures": [vars(t) | {"kilobytes": t.bytes // 1024} for t in rsc.textures(path)][:40]}
        if ext == ".ymt":
            v = ymt.read_variation(path)
            named = [(names.COMPONENTS, v.components), (names.PROPS, v.props)]
            return {
                "file": str(path),
                "drawables": {kind[i]: len(rows) for kind, table in named for i, rows in table.items() if rows},
                "textures": {
                    kind[i]: " ".join(str(len(r.textures)) for r in rows)[:300] for kind, table in named for i, rows in table.items() if rows
                },
                "heels": [i for i, r in enumerate(v.components.get(6, ())) if abs(r.mods[ymt.HEEL]) > 1e-4],
                "hair_pressing_hats": [i for i, r in enumerate(v.props.get(0, ())) if abs(r.mods[0]) > 1e-4],
            }
        if ext != ".ydd":
            raise ForgeError(f"{path.name} is no clothing file", "a .ydd, .ytd, .ymt or a pack folder")
        d = rsc.drawables(path)[0]
        points = [p for g in d.lods.get("high", ()) for p in g.vertices().columns["Position"]]
        bones = sorted({skeleton.name(b) for b in model.bones_of(d)})
        return {
            "file": str(path),
            "triangles": {lod: sum(g.triangles for g in gs) for lod, gs in d.lods.items()},
            "materials": len(d.shaders),
            "weighted": bool(bones),
            "bones": bones[:40],
            "textures_inside": [f"{t.name} {t.width}x{t.height} {t.format}" for t in d.textures][:12],
            "box": [[round(v, 3) for v in side] for side in skeleton.bounds(points)],
        }
    found = pack.read(path, edition=a.edition)
    if not found.collections and not found.replacements:
        raise ForgeError(f"no clothing pack in {path}", "for loose files: fivemforge clothing build <folder> --out <resource>")
    sizes = Counter()
    for f in path.rglob("*"):
        if f.suffix.lower() in (".ydd", ".ytd"):
            sizes[f.suffix.lower()[1:] + "_megabytes"] += f.stat().st_size
    return {
        "pack": str(path),
        "collections": clip(work.report(found.collections, a.edition), 200 if a.full else 12, "--full shows all"),
        "size": {k: round(v / 1048576, 2) for k, v in sizes.items()},
        **({"replaces_game_items": clip([f.name for f in found.replacements], 200 if a.full else 10)} if found.replacements else {}),
        **({"unused_files": len(found.unused)} if found.unused else {}),
        **({"notes": found.notes[:8]} if found.notes else {}),
        "next": f"fivemforge clothing check {path}",
    }


def _check(a) -> dict:
    from ..clothing import check, pack
    from ..resources import find_resources

    if not a.what:
        raise ForgeError("clothing check needs a pack, a loose folder or the server's resources folder", ACTIONS["check"])
    rows, packs, seen, done = [], [], [], Counter()
    for w in a.what:
        root = Path(w)
        if not root.is_dir():
            raise ForgeError(f"no folder {root}", "check the path")
        resources = [r for r in find_resources(root) if any(f.lower().endswith((".ydd", ".ymt")) for f in r.files)]
        if not resources:
            found = pack.scan(root, a.ped, _slot(a))
            rows += check.check_loose(found)
            seen.append({"loose": rel(root, Path.cwd()), "items": len(found.items)})
            continue
        read = [(r, pack.read(r.path, edition=a.edition)) for r in resources]
        for r, found in read:
            if not found.collections and not found.replacements and not found.unused:
                continue
            part = check.structure(found, r, a.edition != "legacy", check.around((x for x in read if x[0] is not r), found))
            part += check.editions(r.path)
            deep, count = check.contents(found.items)
            done.update(count)
            packs += [(r.name, c) for c in found.collections]
            rows += [{**f, "resource": r.name} for f in part + deep]
            seen.append({"resource": r.name, "items": len(found.items), "collections": len(found.collections)})
    rows += [{**f, "resource": name} for name, f in check.collisions(packs)]
    if not seen:
        raise ForgeError("no clothing found", "pass a folder with .ydd files or clothing resources")
    return {
        "ok": not any(f["level"] == "error" for f in rows),
        "checked_packs": clip(seen, 100 if a.full else 12),
        **_findings(rows, a),
        "checked": f"names, counts, metadata, manifest; {done['models']} models and {done['textures']} textures opened"
        + (f", {done['skipped']} files skipped" if done["skipped"] else ""),
        "not_checked": UNPROVEN,
    }


# ---- models and textures ---------------------------------------------------------------------------------------------------------


def _model(a) -> dict:
    from ..clothing import model

    mesh = _one(a, "one mesh file")
    slot = _slot(a)
    if not slot:
        raise ForgeError("which part of the body is it for?", "--slot tops, trousers, shoes, undershirt, mask, hair, vest, hat, glasses, watch ...")
    out = Path(a.out or "clothes")
    try:
        move = tuple(float(v) for v in a.move.split(",")) if a.move else (0.0, 0.0, 0.0)
        if len(move) != 3:
            raise ValueError
    except ValueError:
        raise ForgeError(f"--move {a.move} is not three numbers", "metres to the ped's left, back and up, for example 0,0,-0.03") from None
    name = a.name or "".join(c if c.isalnum() else "_" for c in mesh.stem.lower())
    got = model.make(
        mesh,
        slot,
        a.ped or "male",
        out,
        name,
        a.image,
        a.normal,
        a.specular,
        a.material,
        a.weights_from,
        not a.no_fit,
        a.scale,
        move,
        a.turn,
        a.pose,
        a.triangles,
        a.size,
        a.heels,
        a.cut_hair,
        a.skin,
        a.force,
        a.directx,
    )
    pictures = {}
    if not a.no_picture:
        from ..clothing import look

        file = Path(got["file"])
        pictures = {
            k: v
            for k, v in look.draw(
                file, out / "views" / f"{file.parent.parent.name}_{slot}_{name}.png", slot, [file.parent / t for t in got["textures"]], force=True
            ).items()
            if k not in ("slot", "textures")
        }
    findings = got.pop("findings")
    wrong = next((f for f in findings if f["level"] == "error"), None)
    return {
        "ok": not wrong,
        **({"error": wrong["message"], "fix": wrong["fix"]} if wrong else {}),
        **got,
        **pictures,
        **_findings(findings, a),
        "checked": "the .ydd was read back; the picture is drawn from it",
        "not_checked": ("" if "installed game" in pictures.get("on", "") else "whether skin shows through; ") + UNPROVEN,
        "next": [
            "look at the picture: wrong side in front -> --turn 180; too high or wide -> --move 0,0,-0.03 or --scale 0.97, with --force",
            f"fivemforge clothing build {out} --out resources/<pack name>",
        ],
    }


def _source(a):
    """(image to start from, model or None, pack item or None, folder for results, stem)"""
    from ..clothing import look, names, pack, work

    path = _one(a, "a .ydd, .ytd, image or pack")
    if path.is_dir():
        if not a.item:
            raise ForgeError(
                f"{path} is a folder",
                "add --item <collection>/<slot>_<number>, for example --item street_m/jbib_003; fivemforge clothing info lists the collections",
            )
        found = pack.read(path)
        item = work.find(found, a.item)
        it = item[3]
        texture = next((t for t in it.textures if t), None)
        return texture, it.model, item, path, a.item.replace("/", "_")
    if path.suffix.lower() == ".ydd":
        return next(iter(look.textures_for(path)), None), path, None, path.parent, path.stem
    if path.suffix.lower() not in {".ytd"} | names.IMAGES:
        raise ForgeError(f"{path.name} is no texture or model", "a .ydd, .ytd, image or a pack with --item")
    n = names.parse(path.stem)
    model = next(
        (
            f
            for f in path.parent.glob("*.ydd")
            if n and (m := names.parse(f.stem)) and (m.owner, m.slot, m.number, m.alternate) == (n.owner, n.slot, n.number, 0)
        ),
        None,
    )
    model = model or next((f for f in sorted(path.parent.glob("*.ydd")) if path.stem.lower().startswith(f.stem.lower())), None)
    return path, model, None, path.parent, path.stem


def _texture(a) -> dict:
    from ..clothing import images, look, names, texture, work

    start, model, item, folder, stem = _source(a)
    out, result = Path(a.out) if a.out else None, {}
    if a.template:
        if model is None:
            raise ForgeError("the UV map is in the model, and there is none beside this texture", "pass the .ydd")
        sheet = fresh(a.template, a.force)
        side = images.load(start).width if start else 1024
        img, zones = texture.template(texture.surface(model), max(1024, side))
        img.save(sheet)
        result.update(
            template=a.template,
            body_parts=zones,
            template_note="one colour per body part, darker where it faces back; paint below the lines at the same size",
        )
    colours = [images.parse_colour(c) for group in a.colour for c in group.split(",") if c.strip()]
    if not colours and not a.image and not a.logo and not a.hair:
        if a.template:
            return result
        raise ForgeError(
            "what should change?",
            "--colour black,#a01c20 for recolours, --image new.png for finished pictures, --logo crew.png --at back, or --template uv.png "
            "to paint yourself",
        )
    if start is None and not a.image:
        raise ForgeError("no texture found to start from", "put it beside the model as <model>_a.png or .ytd, or pass --image")
    pictures = [images.load(i) for i in a.image]
    if not pictures:
        first = images.load(start)
        mask = images.load(a.mask, (first.width, first.height)) if a.mask else None
        pictures = [images.tint(first, c, mask) for c in colours] or [images.Image(first.width, first.height, bytearray(first.data))]
    elif colours:
        raise ForgeError("--image and --colour together", "recolour first, then use the results as images")
    notes = []
    if a.hair:
        pictures = [images.hair_mask(p) for p in pictures]
    if a.logo:
        if model is None:
            raise ForgeError("a logo is placed on the model, and there is none beside this texture", "pass the .ydd")
        surface, logo = texture.surface(model), images.load(a.logo)
        for p in pictures:
            got = texture.stamp(p, surface, logo, a.at, a.width)
        result["logo"] = {"place": a.at, "width": a.width, **got}
        if got["repeated"] > 0.15:
            notes.append(
                f"{got['repeated']:.0%} of the printed area is used by another part of the garment too (mirrored or stacked UV map): the "
                f"print shows up there as well"
            )
        if got["covered"] < 0.8:
            notes.append(f"only {got['covered']:.0%} of the print lies on cloth")
        if got["texels"] < 1500 and max(pictures[0].width, pictures[0].height) < 1024:
            notes.append(
                f"the print gets few pixels; the texture is {pictures[0].width}x{pictures[0].height}, a larger --image or a wider print is sharper"
            )
    with tempfile.TemporaryDirectory(prefix="forge-tex-") as td:
        if item and not out:
            files = [p.save(Path(td) / f"{i}.png") for i, p in enumerate(pictures)]
            made = work.add_textures(folder, item, files, a.force)
            result.update(added=made, pack=str(folder), item=f"{item[0].name}/{item[1]}_{item[2]:03d}", textures_now=len(item[3].textures))
        else:
            out = out or folder
            out.mkdir(parents=True, exist_ok=True)
            base = names.parse(stem)
            root = stem if base is None and not (len(stem) > 2 and stem[-2] == "_") else stem[:-2] if base is None else stem.split("^")[-1]
            used = {f.stem.lower() for f in out.iterdir()}
            again = bool(a.out and a.force)  # the same folder once more: a, b, c are written over
            free = [x for x in names.LETTERS if again or f"{root}_{x}".lower() not in used]
            if len(free) < len(pictures):
                raise ForgeError(f"{root} would have more than 26 textures", "start a second item with the same model")
            made = [str(p.save(out / f"{root}_{letter}.png")) for p, letter in zip(pictures, free)]
            result.update(written=made)
            rest = [x for x in free[len(pictures) :] if f"{root}_{x}".lower() in used]
            if rest:
                notes.append(f"{root}_{', '.join(rest)} of an earlier run still there, so further variants: delete what you do not want")
            elif free[0] != "a" and a.out:
                notes.append(f"{root}_a to _{chr(ord(free[0]) - 1)} were there already, so these are further variants; --force writes over them")
        if model and not a.no_picture:
            shot = [p.save(Path(td) / f"shown{i}.png") for i, p in enumerate(pictures)]
            views = Path("clothing_views") if item else out / "views"
            result["picture"] = look.draw(model, views / f"{Path(made[0]).stem.replace('^', '_')}.png", item[1] if item else "", shot, force=True)["picture"]
    result["notes"] = notes
    result["next"] = f"fivemforge clothing check {folder}" if item else "fivemforge clothing build <folder> --out resources/<pack name>"
    return result


def _body(a) -> dict:
    from ..clothing import body, fit, names

    ped = names.PED_WORD[a.ped or "male"]
    measures = body.measures(ped)
    out = Path(a.out) if a.out else None
    if out and out.suffix.lower() != ".obj":
        raise ForgeError(f"{out.name} is no .obj", "--out body.obj")
    if out and not measures:
        raise ForgeError("the body comes out of the installed game, and there is no index of it", "with GTA V on this PC",
                         next="fivemforge vanilla index")
    if out and out.exists() and not a.force:
        raise ForgeError(f"{out} exists", "--force replaces it")
    return {
        "ped": names.PEDS[ped],
        **(body.write(ped, out) if out else {}),
        "axes": "metres; x to the ped's left, front towards -y, soles at z -1",
        "joints": body.joints(),
        "pose": "arms hang 57 degrees below a T-pose; clothing model turns a T-pose down by itself",
        "body": measures or "not known: the installed game has it (fivemforge vanilla index)",
        "arms": body.ARMS[ped],
        "arms_note": "numbers of component 3 in the base game that leave the least skin beside a sleeve; a top without them shows gaps or skin",
        "typical_garments": {
            names.LABELS[slot]: f"{size} m {('wide', 'deep', 'tall')[axis]}, {edge} at {height}"
            for slot, (axis, size, edge, height, _) in fit.FIT.items()
            if slot in names.LABELS
        },
        "next": [
            f"model the garment around it, 1 to 2 cm outside the skin, sleeves and hem wider; then fivemforge clothing model <mesh.glb> --slot tops "
            f"--ped {a.ped or 'male'} --out clothes",
        ],
    }


def _view(a) -> dict:
    from ..clothing import look, names, pack, work

    path = _one(a, "a .ydd or a pack")
    if path.is_dir():
        if not a.item:
            raise ForgeError(f"{path} is a folder", "add --item <collection>/<slot>_<number>, for example --item street_m/jbib_003")
        c, slot, number, item = work.find(pack.read(path), a.item)
        if item.model is None:
            raise ForgeError(f"{slot}_{number:03d} has no model file", "fivemforge clothing check " + str(path))
        out = look.target(a.out, f"{c.name}_{slot}_{number:03d}.png")
        return {
            **look.draw(item.model, out, slot, a.image or [t for t in item.textures if t], ped=names.PED_WORD.get(c.ped, "m"), force=a.force),
            "poses": POSES,
        }
    out = look.target(a.out, f"{path.stem.replace('^', '_')}.png")
    return {**look.draw(path, out, _slot(a) or "", a.image, ped=names.PED_WORD.get(a.ped, ""), force=a.force), "poses": POSES}
