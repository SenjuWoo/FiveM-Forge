"""vehicle: make, change, tune, check, merge and light vehicles. The arguments and the small actions; shape and driving are in modules of their own."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from .. import lint, rage, reload
from ..pictures import fresh
from ..registry import arg, command
from ..resources import Resource, find_resources, is_resource, locate
from ..util import ForgeError, clip, short
from ..vehicles import build, convert, edit, handling, metas, packs, parts, reshape, siren
from ..vehicles.fleet import Fleet, surroundings
from .vehicles_args import USAGE, need, resource
from .vehicles_drive import _handling
from .vehicles_shape import _edit, _kit, _model, _part, _replace, _view, wish

ACTIONS = {
    "new": "an add-on vehicle: new <name> [source] --like <game vehicle>; source: .glb/.fbx/.obj/.blend, .yft, dlc.rpf, .zip, "
    "a folder, the name of a game vehicle for a copy of it, or nothing for a generated one (--body suv, truck, motorbike, trailer, boat)",
    "edit": "change a finished vehicle: edit <resource> --lower 5cm --track 3cm --wheels rim.glb --remove boot --paint bonnet=secondary; "
    "--undo takes the last change back",
    "part": "tuning parts for the tuning menu: part <resource> [model ...] --slot spoiler, or --generate wing,skirts",
    "kit": "the tuning parts a car offers: kit <resource>; --remove takes some out",
    "replace": "a model in the place of a vehicle of the game, for everybody: replace <game vehicle> <source>",
    "handling": 'read, explain or change handling: handling <game vehicle|handling.meta|resource> [words] [--want "more grip, less top speed"] '
    "[--style drift] [--top-speed 260 --zero-to-100 4.5] [--set f=v]",
    "check": "metas, ids, names, sounds and model files of vehicle resources against each other and the game",
    "ids": "tuning kit, siren and light ids of a whole server and their conflicts; --apply gives the clashing ones free ids",
    "merge": "several vehicle resources into one: merge <resource> <resource> ... --name cars",
    "split": "one resource per vehicle out of a pack: split <pack> [vehicle ...] --out <folder>",
    "model": "look into a .yft or a mesh: bones, wheels, doors, collision, detail levels, problems; with --out it builds the model files from a mesh; "
    "mesh with --picture: every part with a number",
    "view": "nine pictures as close to the game as it gets, by day and with the lamps on, and what is wrong with the look: "
    "view <resource|file.yft|game vehicle> --out look.png [--paint 1f6f4a]",
    "livery": "add images as liveries: livery <resource> <image> ...; --template sheet.png draws the sheet to paint on",
    "siren": "emergency lights for the lamps of a car: siren <resource> --pattern double --colors red,blue",
}
USAGE.update(ACTIONS)
FAMILIES = ("VEHICLE-", "STREAM-", "MANIFEST-")


@command(
    "vehicle",
    "Make, change, tune, check, merge and light vehicles: " + ", ".join(ACTIONS),
    "assets",
    args=[
        arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
        arg("what", nargs="*", help="names, files or folders, as the action needs"),
        arg("--like", metavar="VEHICLE", help="new: the game vehicle whose layout, cameras, sound and handling it starts from"),
        arg(
            "--body",
            metavar="KIND",
            help="new: suv, van, pickup, truck, sports car ... for a generated vehicle; motorbike, trailer or boat for a mesh, too",
        ),
        arg("--label", metavar="TEXT", help="new: name players see; part: names in the tuning menu, with commas"),
        arg("--make", metavar="TEXT", help="new: manufacturer players see"),
        arg("--all-audio", action="store_true", help="new: take every sound file of a pack, not only those of its cars"),
        arg("--class", metavar="CLASS", dest="vclass", help="new: vehicle class, for example sport, super, suv, emergency"),
        arg("--spawn", action="store_true", help="new: add a server command `car <model>` for testing, admins only"),
        arg("--want", metavar="TEXT", help='new, handling: in your own words: "more grip, less top speed", "brakes are too weak"'),
        arg("--style", choices=list(handling.STYLES) + ["drift"], help="new, handling: move the values into the range of this kind of car"),
        arg("--drive", choices=list(handling.DRIVES), help="new, handling: driven wheels"),
        arg("--top-speed", type=float, metavar="KMH", help="new, handling: aim for this top speed"),
        arg("--zero-to-100", type=float, metavar="S", help="new, handling: aim for this time from 0 to 100 km/h"),
        arg(
            "--set",
            action="append",
            default=[],
            metavar="FIELD=V",
            dest="values",
            help="new, handling: fMass=1500, fBrakeForce=*1.2, vecCentreOfMassOffset.z=-0.1",
        ),
        arg("--flag", action="append", default=[], metavar="NAME", dest="flags", help="new, handling: set a handling flag; --flag=-NAME clears it"),
        arg("--live", action="store_true", help="handling: print the change as client Lua for a running game, write nothing"),
        arg("--forward", choices=["+x", "-x", "+y", "-y", "+z", "-z"], help="mesh: direction the front looks in the file, in Blender axes (Z up)"),
        arg("--up", choices=["+x", "-x", "+y", "-y", "+z", "-z"], help="mesh: direction the roof is"),
        arg("--length", type=float, metavar="M", help="mesh: length of the finished car in metres"),
        arg(
            "--parts",
            action="append",
            default=[],
            metavar="OBJECT=PART",
            help="mesh: say what an object is, for example Cube.004=boot or Lamp1=siren1",
        ),
        arg(
            "--paint",
            action="append",
            default=[],
            metavar="MATERIAL",
            help="view: the colour it is painted in, 1f6f4a; mesh, part: material that takes the paint colour; "
            f"edit: bonnet=secondary, a part, layer or texture and its new layer: {', '.join(k for k in reshape.LAYERS if '_' not in k)}",
        ),
        arg("--paint2", action="append", default=[], metavar="MATERIAL", help="mesh: material that takes the second paint colour; view: that colour"),
        arg("--dials", metavar="STYLE", help="mesh: gauges that move, for example sultan: fivemforge data vehicle-dials"),
        arg("--triangles", type=int, metavar="N", help="mesh: limit for the close-up model (120000)"),
        arg("--texture", type=int, metavar="PX", help="mesh, livery: largest texture side (1024)"),
        arg("--directx", action="store_true", help="mesh: its normal maps are DirectX style already (green points down)"),
        arg(
            "--picture",
            metavar="PNG",
            help="draw the finished vehicle from its game files; edit: before and after; livery, part: one picture for each; "
            "model with a mesh: its parts with numbers",
        ),
        arg("--lower", metavar="M", help="edit: put the body closer to the road, 0.05 or 5cm; negative lifts it"),
        arg("--track", metavar="M", help="edit: wheels further out on each side"),
        arg("--track-rear", metavar="M", help="edit: the same for the rear wheels alone"),
        arg("--scale", metavar="F", help="edit: 1.05 makes it five per cent larger; or width,length,height"),
        arg("--size", metavar="L,W,H", help="edit: size in metres; the length alone is enough"),
        arg("--wheels", metavar="FILE", help="edit: other wheels, from a model of one wheel or the .yft of another vehicle"),
        arg("--wheel-radius", metavar="M", help="edit: radius of the new wheels with tyre; without it that of the old ones"),
        arg("--flip", action="store_true", help="edit: the new wheels show their inner side: turn them"),
        arg("--remove", action="append", default=[], metavar="PARTS", help="edit: parts to take away, boot,extra_1; kit: tuning parts to take out"),
        arg("--part", action="append", default=[], metavar="BONE=FILE", help="edit: another model for a part of the car: wing_lf=fender.glb"),
        arg(
            "--extra",
            action="append",
            default=[],
            metavar="N=FILE[@X,Y,Z]",
            help="edit: a part scripts can switch on and off, extra 1 to 14: 3=box.glb@0,-0.6,top",
        ),
        arg(
            "--bone",
            action="append",
            default=[],
            metavar="NAME[@X,Y,Z]",
            help="edit: a point of the car, new or moved: siren1@-0.3,0.1,top; part: the bone it hangs on",
        ),
        arg("--glass", choices=list(reshape.GLASS), help="edit: how much the panes hold"),
        arg("--script", metavar="PY", help="edit: your own Python with the open vehicle"),
        arg("--undo", action="store_true", help="edit: put the files back as they were before the last edit, part, kit or handling"),
        arg("--slot", metavar="WORD", help="part: where in the tuning menu, spoiler, bumper_f, bonnet ...: fivemforge data vehicle-slots"),
        arg("--generate", metavar="LIST", help=f"part: drawn by the forge on this car: {', '.join(parts.MAKE)}"),
        arg("--at", metavar="X,Y,Z", help="part: middle of the part, in metres from the middle of the car; z can be the word top"),
        arg("--off", metavar="BONES", help="part: parts of the car it hides, bumper_f; none hides nothing"),
        arg("--metas", action="store_true", help="replace: driving, sound and colours of its own as well"),
        arg("--template", metavar="PNG", help="livery: draw the sheet to paint on"),
        arg("--car", metavar="MODEL", help="edit, part, kit, handling, livery, siren, model, view: which vehicle of a resource with several"),
        arg("--pattern", choices=list(siren.PATTERNS), default="double", help="siren: how the lamps flash"),
        arg(
            "--colors",
            default="red,blue",
            metavar="LIST",
            help=f"siren: one for all, two for left,right or three for left,middle,right: {', '.join(siren.COLOURS)} or hex",
        ),
        arg("--bpm", type=int, default=600, metavar="N", help="siren: steps per minute, 32 steps are one round"),
        arg("--no-headlights", action="store_true", help="siren: headlights and tail lights do not flash along"),
        arg("--apply", action="store_true", help="ids: write the new ids"),
        arg(
            "--edition",
            choices=["legacy", "enhanced", "both"],
            default="legacy",
            help="new: also write stream_enhanced/; check, ids, merge: rules of this edition",
        ),
        arg(
            "--out",
            metavar="DIR",
            help="new, replace, merge, split: folder the resource is created in; model, edit: folder for the model files; "
            "handling: a new resource with the entry, or a .meta file; view: the picture",
        ),
        arg("--name", metavar="NAME", help="merge: resource name; model: name of the built model"),
        arg("--full", action="store_true", help="everything: all fields with their meaning, all findings"),
        arg("--force", action="store_true", help="write into an existing folder"),
    ],
    examples=[
        'fivemforge vehicle new viper viper.glb --like sultan --label "Viper GT" --picture viper.png',
        "fivemforge vehicle new srt dlc.rpf --edition both",
        "fivemforge vehicle view resources/viper --out viper_look.png --paint 1f6f4a",
        "fivemforge vehicle edit resources/viper --lower 5cm --wheels rim.glb --picture viper.png",
        "fivemforge vehicle part resources/viper --generate wing,skirts --picture parts.png",
        'fivemforge vehicle handling resources/viper --want "more grip, less top speed"',
        "fivemforge vehicle handling sultan traction",
        "fivemforge vehicle ids resources --apply",
        "fivemforge vehicle siren resources/cop --pattern triple --colors red,blue",
        "fivemforge vehicle merge cars/a cars/b --name cars --out resources",
    ],
    notes="Values of the game's vehicles are bundled. Tables: fivemforge data vehicles, vehicle-slots, vehicle-paint-layers, vehicle-dials, vehicle-colours. "
    "Background: fivemforge guide vehicles",
)
def vehicle(a) -> dict:
    return {
        "new": _new,
        "edit": _edit,
        "part": _part,
        "kit": _kit,
        "replace": _replace,
        "handling": _handling,
        "check": _check,
        "ids": _ids,
        "merge": _merge,
        "split": _split,
        "model": _model,
        "view": _view,
        "livery": _livery,
        "siren": _siren,
    }[a.action](a)


# ---- new ----------------------------------------------------------------------------------------------------------------------


def _new(a) -> dict:
    name, *rest = need(a, 1, 2, "a name: fivemforge vehicle new viper [source]")
    return build.make(name, Path(rest[0]) if rest else None, wish(a), Path(a.out or ".") / name.lower()) | reload.note("vehicle", edition=a.edition)


# ---- check, ids -----------------------------------------------------------------------------------------------------------------


def _check(a) -> dict:
    target = need(a, 0, 1, "")[0] if a.what else "."
    root, found = locate(target)
    if not found:
        raise ForgeError(f"no resource in {target}", "a resource has an fxmanifest.lua")
    fleet = Fleet(found)
    mine = [r for r in found if any(x[0] is r for x in [*fleet.metas, *fleet.broken, *fleet.unloaded])]
    if not mine:
        raise ForgeError(f"no vehicle in {target}", "a vehicle resource has a vehicles.meta, handling.meta, carcols.meta or carvariations.meta")
    around = [r for r in found if r not in mine] + surroundings(found)
    lint.load()
    rep = lint.run(mine, around, a.edition, root)
    many = len(mine) > 1
    rows = [
        {
            "level": f["level"],
            "rule": f["rule"],
            "at": (f"{f['resource']}/" if many else "") + (f["file"] or "fxmanifest.lua") + (f":{f['line']}" if f["line"] else ""),
            "problem": f["message"],
            **({"fix": f["fix"]} if f.get("fix") else {}),
        }
        for f in rep.findings
        if f["rule"].startswith(FAMILIES)
    ]
    looked = 0
    if rage.probe()["ready"]:
        up = {
            i.text_of("child").lower(): i.text_of("parent").lower()
            for _, _, m in fleet.metas
            if m.kind == "vehicles"
            for i in m.items("txdRelationships")
        }
        budget = len(fleet.cars) if a.full else 25
        for car in fleet.cars[:budget]:
            looked += 1
            try:
                seen = build.inspected(car.res, metas.obj(car.item)[1], [(p, c) for c, p in up.items()])
            except ForgeError as e:
                seen = [{"level": "error", "problem": str(e), "fix": e.fix}]
            seen += parts.astray(car.res, car.name)[0]
            rows += [
                {
                    "level": x["level"],
                    "rule": "model",
                    "at": (f"{car.res.name}/" if many else "") + f"{x.get('part', car.name)}.yft",
                    "problem": x["problem"],
                    **({"fix": x["fix"]} if x.get("fix") else {}),
                }
                for x in seen
            ]
    n = Counter(r["level"] for r in rows)
    rows.sort(key=lambda r: lint.LEVELS.index(r["level"]))
    shown = rows if a.full else [r for r in rows if r["level"] != "info"][:20]
    for r in shown:
        if not a.full:
            r["problem"] = short(r["problem"], 260)
    out = {
        "ok": not n["error"],
        "resources": len(mine),
        "vehicles": len(fleet.cars),
        "models_opened": looked,
        "errors": n["error"],
        "warnings": n["warning"],
        "infos": n["info"],
        "findings": shown,
    }
    if len(rows) > len(shown):
        out["not_shown"] = f"{len(rows) - len(shown)}, {n['info']} of them notes: --full"
    if looked < len(fleet.cars):
        out["note"] = f"{len(fleet.cars) - looked} model files were not opened: " + ("--full" if rage.probe()["ready"] else "fivemforge setup rage")
    return out


def _ids(a) -> dict:
    target = need(a, 0, 1, "")[0] if a.what else "."
    _, found = locate(target)
    got = edit.ids(found, a.apply, "legacy" if a.edition == "legacy" else "enhanced")
    if not got["ids"]:
        return {"resources": len(found), "note": "no tuning kits, siren or light settings of its own here"}
    count = Counter(r["what"] for r in got["ids"])
    if a.apply:
        return {
            "resources": len(found),
            "changed": got["changes"][:40],
            "files": len(got["files"]),
            "conflicts_left": 0,
            **(reload.note("vehicle") if got["changes"] else {}),
            "next": f"fivemforge vehicle check {packs.quoted(target)}",
        }
    out = {
        "ok": not got["conflicts"],
        "resources": len(found),
        "own_ids": dict(count),
        "conflicts": clip([{k: v for k, v in r.items() if v not in ("", [])} for r in got["conflicts"]], 200 if a.full else 20, "--full"),
    }
    if a.full or not got["conflicts"]:
        out["ids"] = clip(
            [f"{r['what']} {r['id']} {r['name']} ({r['resource']})" for r in sorted(got["ids"], key=lambda r: (r["what"], r["id"] or 0))],
            400 if a.full else 40,
            "--full",
        )
    if got["changes"]:
        out |= {"would_change": got["changes"][:20], "next": f"fivemforge vehicle ids {packs.quoted(target)} --apply"}
    return out


# ---- merge, split -----------------------------------------------------------------------------------------------------------------


def _merge(a) -> dict:
    found: list[Resource] = []
    for w in need(a, 1, None, "the resources to merge"):
        p = Path(w)
        if not p.exists():
            raise ForgeError(f"no folder {w}", "check the path")
        found += [Resource(p)] if is_resource(p) else find_resources(p)
    found = list({r.path.resolve(): r for r in found}.values())
    cars = [r for r in found if Fleet([r]).cars]
    wanted = {d for r in cars for d in r.dependencies()}
    extras = [r for r in found if r not in cars and (r.name in wanted or Fleet([r]).metas)]
    if len(cars) < 2:
        raise ForgeError(f"{len(cars)} vehicle resources found, merging needs two", "name them, or the folder that holds them")
    if not a.name or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,47}", a.name):
        raise ForgeError(
            "merge needs --name with a resource name" if not a.name else f"{a.name!r} cannot be a resource name",
            "--name cars; a to z, 0 to 9, _ and -",
        )
    dest = Path(a.out or ".") / a.name
    if any(dest.resolve() == r.path.resolve() for r in cars):
        raise ForgeError(f"{dest} is one of the resources to merge", "choose another --name or --out")
    packs.prepare(dest, a.force)
    others = [r for r in surroundings([Resource(dest)]) if r.path not in {c.path for c in cars}]
    got = packs.merge(cars, dest, a.name.replace("_", " "), packs.Ids(Fleet(others), "legacy" if a.edition == "legacy" else "enhanced"), extras)
    size = sum(f.stat().st_size for f in dest.rglob("*") if f.is_file())
    out = {
        "path": str(dest),
        "merged": len(cars),
        **({"with": [r.name for r in extras]} if extras else {}),
        "vehicles": clip(got["vehicles"], 60, f"fivemforge vehicle check {packs.quoted(dest)}"),
        "model_files": got["model_files"],
        "mb": round(size / 1e6, 1),
    }
    for key, limit in (("new_ids", 15), ("changed", 15), ("same_content", 10), ("same_textures", 10), ("scripts_not_merged", 15)):
        if got[key]:
            out[key] = clip(got[key], limit)
    if got["same_textures"]:
        out["tip"] = "put shared textures into one .ytd and name it as parent of the cars in txdRelationships of vehicles.meta"
    old = [r.name for r in [*cars, *extras]]
    out["next"] = [
        f"fivemforge vehicle check {packs.quoted(dest)}",
        f"replace {', '.join(old[:6])}{' ...' if len(old) > 6 else ''} in server.cfg with: ensure {a.name}",
    ]
    return out | reload.note("vehicle", edition=a.edition)


def _split(a) -> dict:
    pack, *only = need(a, 1, None, "the pack")
    if not a.out:
        raise ForgeError("split needs --out", "--out resources/[cars]")
    res, dest = resource(pack), Path(a.out)
    names = [n.lower() for n in only] or sorted({c.name.lower() for c in Fleet([res]).cars})
    if not a.force and (there := [n for n in [*names, f"{res.name}_shared"] if (dest / n).exists()]):
        raise ForgeError(f"{dest / there[0]} already exists", "choose another --out, or add --force")
    got = packs.split(res, dest, only)
    return {
        "out": str(dest),
        **got,
        "next": [
            f"fivemforge vehicle check {packs.quoted(dest)}",
            f"stop {res.name} in server.cfg before you start the new ones: the same model twice breaks both",
        ],
    }


# ---- model, livery, siren ------------------------------------------------------------------------------------------------------------


def _livery(a) -> dict:
    res, *pictures = need(a, 1, None, "a resource")
    if not pictures and not a.template:
        raise ForgeError(
            "vehicle livery needs an image or --template",
            ACTIONS["livery"],
            next=f"fivemforge vehicle livery {packs.quoted(res)} --template sheet.png",
        )
    target = convert.picture_file(Path(a.picture), a.force) if a.picture else None
    if a.template:
        fresh(a.template, a.force)
    out = edit.liveries(resource(res), a.car, [Path(p) for p in pictures], Path(a.template) if a.template else None, a.texture or 1024)
    if target and pictures:
        fleet, car = edit.pick(resource(res), a.car)
        yft, added = edit.file_of(fleet, f"{car.name}.yft"), list(out["added"])
        files = [target] if len(added) == 1 else [target.with_stem(f"{target.stem}_{livery.rsplit('_', 1)[1]}") for livery in added]
        out["pictures"] = {livery: str(convert.picture(yft, file, livery, a.force)) for livery, file in zip(added, files)}
    return out | (reload.note("vehicle") if pictures else {})


def _siren(a) -> dict:
    res = resource(need(a, 1, 1, "a resource")[0])
    out = edit.lights(res, a.car, a.pattern, [c for c in a.colors.split(",") if c.strip()], a.bpm, Fleet(surroundings([res])), not a.no_headlights)
    return out | {
        **reload.note("vehicle"),
        "next": [f"fivemforge vehicle check {packs.quoted(res.path)}", "in the car E switches the lights"],
    }
