"""map: placement maps, interiors and props: build, look, check, compare, convert."""
from __future__ import annotations

import json
import shutil
import tempfile
from collections import Counter
from pathlib import Path

from .. import pictures, reload
from ..maps import do
from ..registry import arg, command
from ..resources import find_resources, is_resource
from ..util import ForgeError, fitting, write_text

ACTIONS = {
    "build": "placements, xml or a list to a map",
    "mlo": "an interior from a json, by name (--kind) or from a model (--from)",
    "edit": "objects, rooms, portals, lamps, sets of what exists",
    "prop": "a mesh to a prop",
    "check": "mistakes in files, a resource or server",
    "info": "rooms, portals, sizes; --picture draws the plan",
    "view": "pictures from every side; --world: in the city",
    "merge": "clashes between maps, and one map out of several",
    "export": "objects as json, lua, csv or Menyoo xml",
    "refs": "which script coordinates lie in which room",
    "atlas": "search interiors and zones",
    "doors": "the doors of an interior, for a lock script",
    "routes": "ways from the street to each room",
    "density": "too many maps at one spot",
    **do.actions(),
}
SCRIPTED = {".json": "json", ".lua": "lua", ".csv": "csv", ".xml": "menyoo"}
PROP = ("scale", "height", "turn", "origin", "lod", "triangles", "lods", "collision", "collision_triangles", "material", "texture")


def _q(p) -> str:
    return f'"{p}"' if " " in str(p) else str(p)


@command("map", "Maps, interiors (MLO), props: make, open in the city, change, look at, check; one word says what: map kinds, map mlo, map edit", "assets",
         args=[arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
               arg("paths", nargs="*", metavar="path", help="file, resource, folder, or atlas query"),
               arg("--out", metavar="PATH", help="output resource folder or file"),
               arg("--name", metavar="NAME", help="prop/build name (default: file name)"),
               arg("--edition", choices=["legacy", "both"], help="both adds stream_enhanced/ (default both, mlo legacy)"),
               arg("--model", metavar="MODEL", help="build/export: model for bare coordinate lines"),
               arg("--xml", metavar="DIR", help="keep CodeWalker XML there"),
               arg("--force", action="store_true", help="replace files the forge did not make"),
               arg("--scale", type=float, metavar="N", help="prop: scale factor"),
               arg("--height", type=float, metavar="M", help="prop: height in metres; open/cut: height of the opening (2.3)"),
               arg("--turn", type=float, metavar="DEG", help="prop: turn around Z axis"),
               arg("--origin", choices=["base", "centre", "keep"], help="prop: origin (default base)"),
               arg("--collision", choices=["auto", "box", "convex", "mesh", "none"], help="prop: collision shape"),
               arg("--material", metavar="NAME", help="prop: surface material"),
               arg("--dynamic", action="store_true", help="prop: pushable/throwable"),
               arg("--triangles", type=int, metavar="N", help="prop: max triangles (15000)"),
               arg("--collision-triangles", type=int, metavar="N", help="prop: max collision triangles (400)"),
               arg("--lods", type=int, metavar="N", help="prop: LOD count 1-4"),
               arg("--lod", type=float, metavar="M", help="prop: LOD distance in m"),
               arg("--texture", type=int, metavar="PX", help="prop: max texture side (1024)"),
               arg("--directx", action="store_true", help="prop: normal maps are already DirectX"),
               arg("--picture", metavar="FILE", help="info/atlas/open/mlo --from: draw the plan"),
               arg("--room", metavar="NAME", help="info/view/routes/edit: only this one; open: size, 8x6x3"),
               arg("--interior", metavar="NAME", help="which one, by name; open: your interior.json"),
               arg("--annotate", action="store_true", help="info/view: stamp object #id labels"),
               arg("--refs", metavar="SERVER", help="info --picture: overlay script coords from SERVER"),
               arg("--camera", nargs=3, type=float, metavar=("X", "Y", "Z"), help="view: camera at (interior or world)"),
               arg("--look", nargs=3, type=float, metavar=("X", "Y", "Z"), help="view: what --camera looks at"),
               arg("--portal", type=int, metavar="ID", help="view: shoot both sides of portal ID"),
               arg("--object", type=int, metavar="ID", dest="object_id", help="view: zoom onto object ID"),
               arg("--world", action="store_true", help="view: in the city, with the buildings around"),
               arg("--size", type=int, default=960, metavar="PX", help="view: picture width (960)"),
               arg("--near", nargs="+", type=float, metavar="N", help="refs/atlas/density: filter near x y [z]"),
               arg("--radius", type=float, metavar="M", help="metres around: refs 40, atlas 200, occluders 5"),
               arg("--resource", metavar="NAME", help="refs: limit to one resource"),
               arg("--limit", type=int, metavar="N", help="refs/atlas/density: max rows"),
               arg("--set", action="append", default=[], metavar="NAME", dest="sets", help="view/doors: show entity set (or all)"),
               arg("--vanilla", metavar="FILE", help="merge: vanilla ymap (auto-fetched if indexed)"),
               arg("--as", choices=sorted(set(SCRIPTED.values())), dest="kind", help="export: format"),
               arg("--full", action="store_true", help="show everything instead of the first rows"),
               *do.args()],
         examples=["fivemforge map mlo bar.json --out resources/abc_bar",
                   "fivemforge map info resources/abc_bar --interior main --picture plan.png --annotate",
                   "fivemforge map routes resources/abc_bar --room kitchen --full",
                   "fivemforge map view resources/abc_bar --out pics --annotate --portal 0",
                   "fivemforge map refs server/resources --interior abc_bar",
                   "fivemforge map atlas server/resources hospital --picture atlas.png",
                   "fivemforge map merge server/resources", *do.examples()],
         notes="Start from: fivemforge new mlo <name>. Which tool: fivemforge guide maps")
def map_(a) -> dict:
    own = {"build": _build, "mlo": _mlo, "prop": _prop, "check": _check, "info": _info, "view": _view, "merge": _merge,
           "edit": _edit, "export": _export, "refs": _refs, "atlas": _atlas, "doors": _doors, "routes": _routes, "density": _density}
    return (own.get(a.action) or do.runner(a.action))(a)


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

def finish(result: dict, out, look: str) -> dict:
    """Read back what was written and judge it with the rules everybody else's files get."""
    from ..maps import check, judge
    found = check.files(out)
    files = check.load(found, Path(out))
    rows = [f for f in [*check.check(files), *judge.everything(files, found)] if f.level != "info"]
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
    return finish(build.build(source, out, model=a.model, edition=a.edition or "both", keep_xml=a.xml, force=a.force, **spec), out,
                   f"fivemforge map info {_q(out)} --picture plan.png")


def _mlo(a) -> dict:
    from ..maps import interior
    how = {"edition": a.edition or "legacy", "keep_xml": a.xml, "force": a.force}
    if a.brought and not a.out:
        from ..maps import brought
        picture = a.picture
        found = brought.plan(a.brought, a.scale or 1.0, picture)
        where = " ".join([" ".join(map(str, a.paths)), f"--from {_q(a.brought)}", *([f"--scale {a.scale:g}"] if a.scale else [])]).strip()
        return {"nothing_written": "this is the plan", **found, **({"picture": f"{picture}: rooms in colours, doorways green, windows blue"} if picture else {}),
                "choices": ["it is right: run `next`", "a room is missing or two are one: name boxes room_<name> and planes portal_<room>_<room> in the model",
                            "a doorway is closed by its door: name the leaf door_1, it is left out and a working one is hung"],
                "next": f"fivemforge map mlo {where} --out resources/abc_house"}
    if a.room_kind or a.brought:
        source, made = _by_name(a, how)
        out = _out(a, "resource folder")
    else:
        source, out = _file(a, "the description of an interior (json); a room or building by name: --kind, see fivemforge map kinds"), _out(a, "resource folder")
        made = interior.generate(source, out, **how)
    made["not_made"] = {"sound of the rooms": f"fivemforge map occlusion {_q(out)}",
                        "navmesh": "peds of scripts find no way by themselves, clerks need none: fivemforge guide mlo-ready#people-inside"}
    made["into_the_city"] = [f"on free ground, or instead of a house (--replace): fivemforge map place {_q(source)} <x> <y> <z> --out <resource>",
                             f"behind a wall of the game, with a door to the street: fivemforge map open <x> <y> <z> --interior {_q(source)} --out <resource>",
                             f"far away, by key press: fivemforge map place {_q(source)} <x> <y> <z> --instance --out <resource>"]
    return finish(made, out, f"fivemforge map view {_q(out)} --out pictures")


def _by_name(a, how: dict) -> tuple:
    """--kind: write the description, build it, and leave it in the resource to go on with."""
    from ..maps import interior, ready, said
    from ..maps.package import clean_name
    at, heading = said.one_spot(a.paths, a.heading, "fivemforge map mlo 1740 3270 41 --kind bar --out resources/abc_bar", looks_in=False) if a.paths else (None, a.heading)
    out = _out(a, "resource folder")
    name, found = a.name or clean_name(Path(out).name), {}
    with tempfile.TemporaryDirectory(prefix="forge-kind-") as td:
        file = Path(td) / "interior.json"
        if a.brought:
            from ..maps import brought
            spec, found = brought.describe(a.brought, td, name, a.scale or 1.0)
            spec |= {"at": list(at or (1740.0, 3270.0, 41.1)), "heading": heading or 0}
        else:
            spec = ready.describe(a.room_kind, a.style, name, at, heading, a.wear)
        write_text(file, _lines(spec))
        made = interior.generate(file, out, **how)
        shutil.copyfile(file, Path(out) / "interior.json")
        if a.brought:
            shutil.copytree(Path(td) / "model", Path(out) / "model", dirs_exist_ok=True)
            made |= {k: found[k] for k in ("openings", "unsure") if found.get(k)}
    source = Path(out) / "interior.json"
    made["description"] = f"{source.as_posix()}: change it (rooms, furnish, style), then fivemforge map mlo {_q(source)} --out {_q(out)}"
    if not a.paths:
        made.setdefault("notes", []).insert(0, "no place was given, it stands on the airfield of Sandy Shores: x y z behind `map mlo` puts it elsewhere")
    return source, made


def _lines(spec: dict) -> str:
    """The description with one room and one opening a line: made for reading and changing."""
    def value(v):
        if isinstance(v, dict) and any(isinstance(c, (dict, list)) for c in v.values()):
            return "{\n" + ",\n".join(f"    {json.dumps(k)}: {json.dumps(c, ensure_ascii=False)}" for k, c in v.items()) + "\n  }"
        if isinstance(v, list) and v and isinstance(v[0], dict):
            return "[\n" + ",\n".join("    " + json.dumps(c, ensure_ascii=False) for c in v) + "\n  ]"
        return json.dumps(v, ensure_ascii=False)
    return "{\n" + ",\n".join(f"  {json.dumps(k)}: {value(v)}" for k, v in spec.items()) + "\n}\n"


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
    return finish(props.generate(source, a.name or source.stem, out, edition=a.edition or "both", keep_xml=a.xml, force=a.force, **given, **flags),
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
    from ..maps import check, judge
    path = _one(a, "a file, folder, resource or server")
    found = _sets([path])
    names = {h for x, _ in found.values() for h in x.names}
    rows = []
    for name, (x, res) in found.items():
        root = res.path if res else path
        on_disk = check.files(root)
        mine = [*check.check(x), *check.missing_models(x, names), *check.sizes(on_disk, root), *judge.everything(x, on_disk)]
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
    target = pictures.place(a.picture, "plan.png", a.force) if a.picture else None
    if (a.refs or a.annotate) and not target:
        raise ForgeError(f"--{'refs' if a.refs else 'annotate'} draws into the plan", "add --picture plan.png", next=f"fivemforge map info {_q(path)} --picture plan.png")
    files = check.load(check.files(path), path if path.is_dir() else path.parent)
    if not (files.maps or files.types or files.bounds):
        raise ForgeError(f"no readable .ymap, .ytyp or .ybn in {path}",
                         "; ".join(f.message for f in files.findings[:3]) or "give a map resource or a file; XML from CodeWalker works too")
    if a.room:
        from ..maps import edit
        return {**edit.listing(files, a.room, a.full, interior=a.interior), "next": f"fivemforge map edit {_q(path)} <changes.json>"}
    out = plan.info(files, a.full, a.interior)
    if target:
        ref_hits = None
        if a.refs:
            from ..maps import refs as maprefs
            interiors = [x for _, m in files.types.values() for x in m["archetypes"] if x["_type"] == "CMloArchetypeDef"]
            if interiors:
                from ..maps import meta
                chosen = plan.pick_interior(interiors, a.interior)
                want_h = meta.name_hash(chosen["name"])
                inst = next((e for _, y in files.maps.values() for e in y["entities"]
                             if e["_type"] == "CMloInstanceDef" and meta.name_hash(e["archetypeName"]) == want_h), None)
                ref_hits = maprefs.refs_for_interior(a.refs, chosen, inst)
        made = plan.picture(files, target, interior=a.interior, annotate=a.annotate, refs=ref_hits)
        out["picture"] = made or "nothing to draw: no interior and no placed entity"
        if a.annotate and made and "annotated" not in made:
            out["not_annotated"] = "a ymap has no object numbers for map edit; the plan names the models"
    if files.findings:
        out["unreadable"] = [f"{f.file}: {f.message}" for f in files.findings[:5]]
    if not a.picture and (files.maps or files.types):
        out["next"] = f"fivemforge map info {_q(path)} --picture plan.png"
    return out


def _view(a) -> dict:
    from .. import vanilla
    from ..maps import view
    path, out = _one(a, "a resource, folder or ydr"), _out(a, "folder for the pictures")
    if a.world:
        from ..maps import scene
        r = scene.render(path, out, camera=a.camera, look=a.look, size=max(200, min(a.size, 3840)), force=a.force)
        return {**r, "how": "rendered in Blender from the game files and yours; light, weather and people in the game differ"}
    r = view.render(path, out, room=a.room, sets=tuple(a.sets), interior=a.interior, annotate=a.annotate,
                    camera=a.camera, look=a.look, portal=a.portal, object_id=a.object_id, size=max(200, min(a.size, 3840)), force=a.force)
    boxes = "" if "drawn_as_boxes" not in r else "blue boxes stand for props of the game, " + (
        "" if vanilla.ready() else "their models come from the installed one after `fivemforge vanilla index`, ")
    return {**r, "how": f"rendered in Blender from the game files; {boxes}light and materials in the game differ"}


# ---- several maps, other formats ------------------------------------------------------------------------------------------------

def _merge(a) -> dict:
    from ..maps import merge
    if not a.paths:
        raise ForgeError("map merge needs a server folder, or two or more resources or ymaps", ACTIONS["merge"], next="fivemforge map --help")
    all_ymap = len(a.paths) >= 2 and all(Path(p).suffix.lower() in (".ymap", ".xml") and Path(p).is_file() for p in a.paths)
    if a.vanilla or all_ymap:
        return _merge_ymap(a)
    found = {n: x for n, (x, _) in _sets(a.paths).items()}
    if a.out:
        return _merge_all(a, found)
    rows = merge.conflicts(found)
    out = {"ok": not rows, "compared": sum(1 for x in found.values() if x.maps or x.types or x.bounds), "conflicts": rows if a.full else _fewer(rows)}
    n = len(rows) if a.full else fitting(out["conflicts"], None, 15, 6500)
    out["conflicts"] = out["conflicts"][:n]
    if len(rows) > n:
        out["not_shown"] = f"{len(rows) - n} more: --full"
        out["kinds"] = dict(Counter(r["kind"] for r in rows).most_common())
    return out


def _from_game(stem: str) -> Path:
    """The ymap of this name as the installed game has it."""
    from .. import place, vanilla
    if not vanilla.ready():
        raise ForgeError("no --vanilla given and the game is not indexed yet",
                         "pass --vanilla <game x.ymap> or run `fivemforge vanilla index` for auto-fetch", next="fivemforge vanilla index")
    got = place.extract("ymap", [stem])
    if stem not in got:
        raise ForgeError(f"vanilla game has no {stem}.ymap", "pass --vanilla <file> manually")
    return got[stem]


def _merge_ymap(a) -> dict:
    from ..maps import merge, meta
    from ..maps.package import Out, clean_name
    if len(a.paths) < 2:
        raise ForgeError("two or more edited versions of the ymap are needed",
                         "fivemforge map merge a/x.ymap b/x.ymap --out <resource>")
    out = _out(a, "resource folder")
    given = a.vanilla if a.vanilla and a.vanilla.lower() != "auto" else None
    stem = Path(given or a.paths[0]).name.split(".")[0].lower()
    base = merge.read(given or _from_game(stem))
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
    return {"ok": not report.get("clashes"), "ymap": f"{stem}.ymap", "vanilla": given or "auto",
            **report, "resource": done["resource"], "files": done["files"],
            "do": f"delete {stem}.ymap from: {', '.join(edits)}. Else the versions still fight", "next": f"fivemforge map info {_q(out)}"}


def _merge_all(a, found: dict) -> dict:
    """Every ymap of the game that several resources edit, as one resource."""
    from ..maps import merge, meta, models
    from ..maps.package import Out, clean_name
    makers: dict[str, dict] = {}
    for who, files in found.items():
        for stem, (path, _) in files.maps.items():
            makers.setdefault(stem, {})[who] = path
    twice = {stem: who for stem, who in makers.items() if len(who) > 1}
    ours = {stem: who for stem, who in twice.items() if models.vanilla("ymap", stem)}
    rest = sorted(set(twice) - set(ours))
    if not ours:
        raise ForgeError("no two of these resources edit the same ymap of the game: there is nothing to merge",
                         f"in several resources, but not of the game: {', '.join(rest[:6])}; keep one of each" if rest else
                         "without --out the command lists every other clash", next=f"fivemforge map merge {' '.join(_q(p) for p in a.paths)}")
    pack, rows = Out(a.out, clean_name(Path(a.out).name), "legacy", a.xml, a.force), []
    for stem, who in sorted(ours.items()):
        merged, report = merge.merge(merge.read(_from_game(stem)), {n: merge.read(p) for n, p in who.items()})
        pack.add(f"{stem}.ymap", meta.to_xml(merged))
        rows.append({"ymap": f"{stem}.ymap", **report, "delete_from": sorted(who)})
    done = pack.write()
    out = {"ok": not any(r.get("clashes") for r in rows), "merged": rows if a.full else rows[:12], "resource": done["resource"], "files": done["files"],
           "do": "delete each of these ymaps from the resources in delete_from. Else the versions still fight", "next": f"fivemforge map check {_q(a.out)}"}
    if len(rows) > len(out["merged"]):
        out["not_shown"] = f"{len(rows) - len(out['merged'])} more: --full"
    if rest:
        out["not_of_the_game"] = rest[:12]
    return out


def _fewer(found: list) -> list:
    """Conflicts with long lists of names cut: a stray copy of a pack clashes in every file."""
    out = []
    for row in found:
        for k, v in row.items():
            if isinstance(v, list) and len(v) > 6:
                row = {**row, k: [*v[:6], f"{len(v) - 6} more"]}
        out.append(row)
    return out


def _refs(a) -> dict:
    from ..maps import refs as maprefs
    path = _one(a, "a server folder, resources folder or resource")
    return maprefs.scan_refs(path, near=a.near, radius=a.radius, interior=a.interior,
                             resource=a.resource, limit=a.limit, full=a.full)


def _atlas(a) -> dict:
    from ..maps import refs as maprefs
    if not a.paths:
        raise ForgeError("map atlas needs a server or resources folder", "fivemforge map atlas <server> [query] [--picture atlas.png]")
    folder, query = a.paths[0], " ".join(a.paths[1:])
    return maprefs.atlas(folder, query, near=a.near, radius=a.radius, picture=a.picture, limit=a.limit, full=a.full, force=a.force)


def _doors(a) -> dict:
    import json

    from ..maps import check
    from ..maps import doors as mapdoors
    from ..util import write_text
    path = _one(a, "an MLO resource, folder or ytyp/ymap")
    files = check.load(check.files(path), path if path.is_dir() else path.parent)
    if not files.types:
        raise ForgeError(f"no readable .ytyp in {path}", "give an MLO resource or folder containing its .ytyp and .ymap")
    out = mapdoors.extract(files, interior=a.interior, sets=tuple(a.sets), full=a.full or bool(a.out))
    if a.out:
        dest = Path(a.out)
        if dest.suffix.lower() not in (".json", ".lua"):
            raise ForgeError(f"unsupported output format for {dest.name}", "use --out doors.json or --out shared/door_catalog.lua")
        if dest.exists() and not a.force:
            marker = dest.read_text(encoding="utf-8", errors="ignore")[:120]
            if "fivemforge map doors" not in marker and "door_entities" not in marker:
                raise ForgeError(f"{dest} exists already and was not made by the forge", "choose another path or pass --force")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.suffix.lower() == ".lua":
            write_text(dest, mapdoors.to_lua(out))
        else:
            write_text(dest, json.dumps(out, indent=1) + "\n")
        return {k: v for k, v in out.items() if k != "locks"} | {"out": str(dest), "next": "fivemforge recipe doorlock-sync --into <resource>"}
    out["next"] = f"fivemforge map doors {_q(path)} --out shared/door_catalog.lua"
    return out


def _routes(a) -> dict:
    from ..maps import routes
    path = _one(a, "a .ytyp, .ytyp.xml or MLO resource")
    return routes.analyze(path, room=a.room, interior=a.interior, full=a.full)


def _density(a) -> dict:
    from ..maps import density
    path = _one(a, "a server folder, resources folder or resource")
    found = {n: x for n, (x, _) in _sets([path]).items()}
    return density.analyze(found, near=a.near, radius=a.radius or 0.0, limit=a.limit or 12, full=a.full)


def _export(a) -> dict:
    from ..maps import build
    source, out = _one(a, "a map file or resource"), _out(a, "file")
    kind = a.kind or SCRIPTED.get(Path(out).suffix.lower())
    if not kind:
        raise ForgeError(f"no format for {Path(out).name}", "end the file in .json, .lua, .csv or .xml (Menyoo), or say --as")
    if Path(out).exists() and not a.force:
        raise ForgeError(f"{out} exists already", "another name, or --force")
    return build.export(source, out, kind, a.model)
