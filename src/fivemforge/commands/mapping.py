"""map: placement maps, interiors and props: build, look, check, compare, convert."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from .. import reload
from ..registry import arg, command
from ..resources import find_resources, is_resource
from ..util import ForgeError

ACTIONS = {
    "build": "placements to a resource: build <map.json | Menyoo xml | ymap | Map Editor xml | lua, json or csv list> --out <resource>",
    "mlo": "a complete interior from a description of its rooms: mlo <interior.json> --out <resource>",
    "edit": "change an interior or map that exists, also a foreign one: edit <resource> <changes.json> --out <copy>. Objects, doors, light of a "
            "room, entity sets, new rooms and openings, its place; without --out it only says what would happen. Walls and floors are geometry: fivemforge guide mlo-edit",
    "prop": "a glb, gltf, fbx, obj or blend as a streamable prop with collision and LODs: prop <file> --out <resource>",
    "check": "what is wrong with ymap, ytyp and ybn files, binary or XML; a file, folder, resource or server",
    "info": "what is in a map or interior: rooms, portals, models, sizes; --room lists the objects of a room, --picture draws the plan",
    "view": "pictures of a map, interior or prop from its game files: view <resource> --out <folder>",
    "merge": "maps of several resources that get in each other's way; with ymaps and --vanilla, one ymap with all edits",
    "export": "the props of a map as a json, lua, csv or Menyoo list: export <map> --out <file> --as lua",
}
SCRIPTED = {".json": "json", ".lua": "lua", ".csv": "csv", ".xml": "menyoo"}
PROP = ("scale", "height", "turn", "origin", "lod", "triangles", "lods", "collision", "collision_triangles", "material", "texture")


def _q(p) -> str:
    return f'"{p}"' if " " in str(p) else str(p)


@command("map", "Maps, interiors (MLO) and props: " + ", ".join(ACTIONS), "assets",
         args=[arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
               arg("paths", nargs="*", metavar="path", help="the file, resource or folder the action works on; merge takes several"),
               arg("--out", metavar="PATH",
                   help="build, mlo, prop: resource folder (made when missing); edit: the changed copy; view: folder; merge, export: folder or file"),
               arg("--name", metavar="NAME", help="prop: model name; build: map name. Lower case with your prefix; default: the file name"),
               arg("--edition", choices=["legacy", "both"], help="both adds Enhanced copies in stream_enhanced/. Default both, for mlo legacy"),
               arg("--model", metavar="MODEL", help="build, export: the model for lines that hold only coordinates"),
               arg("--xml", metavar="DIR", help="build, mlo, prop: also keep the CodeWalker XML there"),
               arg("--force", action="store_true", help="replace files the forge did not make"),
               arg("--scale", type=float, metavar="N", help="prop: factor; 0.01 for a file in centimetres"),
               arg("--height", type=float, metavar="M", help="prop: height in metres, instead of a factor"),
               arg("--turn", type=float, metavar="DEG", help="prop: turn around the vertical axis"),
               arg("--origin", choices=["base", "centre", "keep"], help="prop: where position 0 is (default base: middle of the underside)"),
               arg("--collision", choices=["auto", "box", "convex", "mesh", "none"],
                   help="prop: default auto, a box when it fits, else hulls or a reduced mesh"),
               arg("--material", metavar="NAME", help="prop: surface for sound and bullet holes, e.g. WOOD_SOLID_SMALL, METAL_HOLLOW_MEDIUM"),
               arg("--dynamic", action="store_true", help="prop: it can be pushed and thrown"),
               arg("--triangles", type=int, metavar="N", help="prop: limit of the nearest model (15000)"),
               arg("--collision-triangles", type=int, metavar="N", help="prop: limit of a mesh collision (400)"),
               arg("--lods", type=int, metavar="N", help="prop: number of detail levels 1 to 4; default by triangles"),
               arg("--lod", type=float, metavar="M", help="prop: distance up to which it is drawn; default by size"),
               arg("--texture", type=int, metavar="PX", help="prop: largest texture side (1024)"),
               arg("--directx", action="store_true", help="prop: its normal maps are DirectX style already (green points down)"),
               arg("--picture", metavar="FILE", help="info: write the plan from above as a PNG"),
               arg("--room", metavar="NAME", help="info: list its objects with number and place; view: only this room"),
               arg("--set", action="append", default=[], metavar="NAME", dest="sets", help="view: show this entity set as well; all for every one"),
               arg("--vanilla", metavar="FILE", help="merge: the game's own version of the ymap"),
               arg("--as", choices=sorted(set(SCRIPTED.values())), dest="kind", help="export: format; default by the file extension"),
               arg("--full", action="store_true", help="info, check, merge: everything instead of the first rows")],
         examples=["fivemforge map mlo bar.json --out resources/abc_bar", "fivemforge map info resources/abc_bar --picture plan.png",
                   "fivemforge map view resources/abc_bar --out pictures",
                   "fivemforge map info resources/abc_bar --room office", "fivemforge map edit resources/abc_bar changes.json --out edited/abc_bar",
                   "fivemforge map build market.xml --out resources/abc_market",
                   "fivemforge map prop stall.glb --out resources/abc_stall --height 2.4 --material WOOD_SOLID_MEDIUM",
                   "fivemforge map merge server/resources"],
         notes="A spec to start from: fivemforge new mlo <name>, fivemforge new map <name>. "
               "Which of ymap, MLO, IPL or entity set: fivemforge guide maps")
def map_(a) -> dict:
    return {"build": _build, "mlo": _mlo, "prop": _prop, "check": _check, "info": _info, "view": _view, "merge": _merge,
            "edit": _edit, "export": _export}[a.action](a)


def _one(a, what: str) -> Path:
    if len(a.paths) != 1:
        raise ForgeError(f"map {a.action} needs one path: {what}" + (f", got {len(a.paths)}" if a.paths else ""), ACTIONS[a.action],
                         next="fivemforge map --help")
    p = Path(a.paths[0])
    if not p.exists():
        raise ForgeError(f"no file or folder {p}", "check the path")
    return p


def _file(a, what: str) -> Path:
    p = _one(a, what)
    if p.is_dir():
        raise ForgeError(f"{p} is a folder, map {a.action} reads {what}", ACTIONS[a.action])
    return p


def _out(a, what: str) -> str:
    if not a.out:
        raise ForgeError(f"map {a.action} needs --out <{what}>", ACTIONS[a.action])
    return a.out


# ---- making ---------------------------------------------------------------------------------------------------------------

def _finish(result: dict, out, look: str) -> dict:
    """Read back what was written and judge it with the rules everybody else's files get."""
    from ..maps import check
    files = check.load(check.files(out), Path(out))
    rows = [f for f in check.check(files) if f.level != "info"]
    result["read_back"] = "no findings" if not rows else [{"rule": f.rule, "at": f.file, "message": f.message} for f in rows[:10]]
    result["ok"] = not any(f.level == "error" for f in rows)
    result["not_tested"] = "loading in the game"
    result |= reload.note_of(out)
    result["next"] = look
    return result


def _build(a) -> dict:
    from ..maps import build
    source, out = _file(a, "a spec or a placement file"), _out(a, "resource folder")
    spec = {}
    if a.name:
        spec["name"] = a.name
    return _finish(build.build(source, out, model=a.model, edition=a.edition or "both", keep_xml=a.xml, force=a.force, **spec), out,
                   f"fivemforge map info {_q(out)} --picture plan.png")


def _mlo(a) -> dict:
    from ..maps import interior
    source, out = _file(a, "the description of an interior (json)"), _out(a, "resource folder")
    made = interior.generate(source, out, edition=a.edition or "legacy", keep_xml=a.xml, force=a.force)
    made["not_made"] = "audio occlusion (street noise inside) and navmesh (peds of scripts find no way): fivemforge guide mlo"
    return _finish(made, out, f"fivemforge map view {_q(out)} --out pictures")


def _edit(a) -> dict:
    from ..maps import edit
    if len(a.paths) != 2:
        raise ForgeError("map edit needs a resource and a file of changes", "; ".join(f"{k}: {v}" for k, v in edit.DOES.items()),
                         next="fivemforge guide mlo-edit")
    if not Path(a.paths[0]).exists():
        raise ForgeError(f"no file or folder {a.paths[0]}", "check the path")
    r = edit.run(*a.paths, a.out, force=a.force)
    if not a.full and len(r["changes"]) > 25:
        r |= {"changes": r["changes"][:25], "changes_not_shown": f"{len(r['changes']) - 25} more: --full"}
    if not r["written"]:
        return {**r, "next": f"fivemforge map edit {_q(a.paths[0])} {_q(a.paths[1])} --out <folder for the changed copy>"}
    r["ok"] = r["new_findings"] == "none"
    r["not_tested"] = "loading in the game"
    return r | reload.note_of(a.out) | {"next": f"fivemforge map view {_q(a.out)} --out pictures"}


def _prop(a) -> dict:
    from ..maps import props
    source, out = _file(a, "a mesh"), _out(a, "resource folder")
    given = {k: getattr(a, k) for k in PROP if getattr(a, k) is not None}
    flags = {k: True for k in ("dynamic", "directx") if getattr(a, k)}
    return _finish(props.generate(source, a.name or source.stem, out, edition=a.edition or "both", keep_xml=a.xml, force=a.force, **given, **flags),
                   out,
                   f"fivemforge map view {_q(out)} --out pictures")


# ---- reading ----------------------------------------------------------------------------------------------------------------

def _sets(paths) -> dict:
    """{name: (Loaded, resource or None)} for resources, server folders, loose folders and files."""
    from ..maps import check
    out = {}

    def put(name, value):
        while name in out:
            name += "'"
        out[name] = value
    for p in paths:
        p = Path(p)
        if not p.exists():
            raise ForgeError(f"no file or folder {p}", "check the path")
        found = [] if p.is_file() else find_resources(p / "resources" if (p / "resources").is_dir() and not is_resource(p) else p)
        for r in found:
            put(r.name, (check.load(check.files(r.path), r.path), r))
        if not found:
            put(p.name, (check.load(check.files(p), p if p.is_dir() else p.parent), None))
    if not any(x.maps or x.types or x.bounds or x.findings for x, _ in out.values()):
        raise ForgeError(f"no .ymap, .ytyp or .ybn in {', '.join(str(p) for p in paths)}",
                         "give a map resource, a server folder or a file; XML from CodeWalker works too")
    return out


def _check(a) -> dict:
    from ..maps import check
    path = _one(a, "a file, folder, resource or server")
    found = _sets([path])
    names = {h for x, _ in found.values() for h in x.names}
    rows = []
    for name, (x, res) in found.items():
        mine = [*check.check(x), *check.missing_models(x, names), *check.sizes(check.files(res.path if res else path), res.path if res else path)]
        if res:
            entries = res.manifest.meta.get("data_file", [])
            asked = [str(e.extra) for e in entries if e.value == "DLC_ITYP_REQUEST" and e.extra]
            if x.maps or x.types or x.bounds:
                mine += check.manifest(x, bool(res.manifest.values("this_is_a_map")), asked,
                                       any(e.value == "INTERIOR_PROXY_ORDER_FILE" for e in entries))
            if (res.path / "stream_enhanced").is_dir():
                mine += check.enhanced(x)
        rows += [(f, f"{name}/{f.file}" if len(found) > 1 else f.file) for f in mine]
    order = ("error", "warning", "info")
    rows.sort(key=lambda r: (order.index(r[0].level), r[1], r[0].rule))
    n = Counter(f.level for f, _ in rows)
    show = rows if a.full else rows[:25]
    out = {"ok": not n["error"],
           "read": {"ymap": sum(len(x.maps) for x, _ in found.values()), "ytyp": sum(len(x.types) for x, _ in found.values()),
                    "ybn": sum(len(x.bounds) for x, _ in found.values())},
           "errors": n["error"], "warnings": n["warning"], "infos": n["info"],
           "findings": [{"rule": f.rule, "level": f.level, "at": at, "message": f.message, **({"fix": f.fix} if f.fix else {})} for f, at in show],
           "rules": {r: check.RULES[r][2] for r in dict.fromkeys(f.rule for f, _ in show)}}
    if len(rows) > len(show):
        out["not_shown"] = dict(Counter(f.rule for f, _ in rows[len(show):]).most_common())
    if len(found) > 1:
        out["next"] = f"fivemforge map merge {_q(path)}"
    return out


def _info(a) -> dict:
    from ..maps import check, plan
    path = _one(a, "a map file, resource or folder")
    if a.picture and Path(a.picture).suffix.lower() != ".png":
        raise ForgeError(f"{a.picture} is no .png", "the plan is a PNG file")
    files = check.load(check.files(path), path if path.is_dir() else path.parent)
    if not (files.maps or files.types or files.bounds):
        raise ForgeError(f"no readable .ymap, .ytyp or .ybn in {path}",
                         "; ".join(f.message for f in files.findings[:3]) or "give a map resource or a file; XML from CodeWalker works too")
    if a.room:
        from ..maps import edit
        return {**edit.listing(files, a.room, a.full), "next": f"fivemforge map edit {_q(path)} <changes.json>"}
    out = plan.info(files, a.full)
    if a.picture:
        made = plan.picture(files, a.picture)
        out["picture"] = made or "nothing to draw: no interior and no placed entity"
    if files.findings:
        out["unreadable"] = [f"{f.file}: {f.message}" for f in files.findings[:5]]
    if not a.picture and (files.maps or files.types):
        out["next"] = f"fivemforge map info {_q(path)} --picture plan.png"
    return out


def _view(a) -> dict:
    from .. import vanilla
    from ..maps import view
    path, out = _one(a, "a resource, folder or ydr"), _out(a, "folder for the pictures")
    r = view.render(path, out, room=a.room, sets=tuple(a.sets))
    boxes = "" if "drawn_as_boxes" not in r else "blue boxes stand for props of the game, " + (
        "" if vanilla.ready() else "their models come from the installed one after `fivemforge vanilla index`, ")
    return {**r, "how": f"rendered in Blender from the game files; {boxes}light and materials in the game differ"}


# ---- several maps, other formats ------------------------------------------------------------------------------------------------

def _merge(a) -> dict:
    from ..maps import merge
    if not a.paths:
        raise ForgeError("map merge needs a server folder, or two or more resources or ymaps", ACTIONS["merge"], next="fivemforge map --help")
    if a.vanilla:
        return _merge_ymap(a)
    found = {n: x for n, (x, _) in _sets(a.paths).items()}
    rows = merge.conflicts(found)
    out = {"ok": not rows, "compared": sum(1 for x in found.values() if x.maps or x.types or x.bounds), "conflicts": rows if a.full else rows[:15]}
    if len(rows) > 15 and not a.full:
        out["not_shown"] = f"{len(rows) - 15} more: --full"
    return out


def _merge_ymap(a) -> dict:
    from ..maps import merge, meta
    from ..maps.package import Out, clean_name
    if len(a.paths) < 2:
        raise ForgeError("two or more edited versions of the ymap are needed",
                         "fivemforge map merge a/x.ymap b/x.ymap --vanilla game/x.ymap --out <resource>")
    out = _out(a, "resource folder")
    base = merge.read(a.vanilla)
    stem = Path(a.vanilla).name.split(".")[0].lower()
    edits = {}
    for p in map(Path, a.paths):
        if p.name.split(".")[0].lower() != stem:
            raise ForgeError(f"{p.name} is not an edit of {stem}.ymap", "a merge needs versions of the same game file")
        who = next((d.name for d in p.resolve().parents if is_resource(d)), p.resolve().parent.name)
        edits[who if who not in edits else f"{who} ({len(edits) + 1})"] = merge.read(p)
    merged, report = merge.merge(base, edits)
    pack = Out(out, clean_name(Path(out).name), "legacy", a.xml, a.force)
    pack.add(f"{stem}.ymap", meta.to_xml(merged))
    done = pack.write()
    return {"ok": not report.get("clashes"), "ymap": f"{stem}.ymap", **report, "resource": done["resource"], "files": done["files"],
            "do": f"delete {stem}.ymap from: {', '.join(edits)}. Else the versions still fight", "next": f"fivemforge map info {_q(out)}"}


def _export(a) -> dict:
    from ..maps import build
    source, out = _one(a, "a map file or resource"), _out(a, "file")
    kind = a.kind or SCRIPTED.get(Path(out).suffix.lower())
    if not kind:
        raise ForgeError(f"no format for {Path(out).name}", "end the file in .json, .lua, .csv or .xml (Menyoo), or say --as")
    if Path(out).exists() and not a.force:
        raise ForgeError(f"{out} exists already", "another name, or --force")
    return build.export(source, out, kind, a.model)
