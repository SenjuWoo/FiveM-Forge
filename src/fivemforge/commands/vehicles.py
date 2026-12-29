"""vehicle: add-on vehicles from any source, handling, checks, ids, packs, models, liveries, siren lights."""

from __future__ import annotations

import difflib
import re
from collections import Counter
from pathlib import Path

from .. import lint, rage, reload
from ..pictures import fresh
from ..registry import arg, command
from ..resources import Resource, find_resources, is_resource, locate
from ..util import ForgeError, clip, short, write_text
from ..vehicles import build, convert, data, edit, handling, metas, model, packs, siren
from ..vehicles.fleet import Fleet, surroundings

ACTIONS = {
    "new": "an add-on vehicle: new <name> [source] --like <game vehicle>; source: .glb/.fbx/.obj/.blend, .yft, dlc.rpf, .zip, "
    "a folder, or nothing for a generated car",
    "handling": "read, explain or change handling: handling <game vehicle|handling.meta|resource> [words] [--style drift] "
    "[--top-speed 260 --zero-to-100 4.5] [--set f=v]",
    "check": "metas, ids, names, sounds and model files of vehicle resources against each other and the game",
    "ids": "tuning kit, siren and light ids of a whole server and their conflicts; --apply gives the clashing ones free ids",
    "merge": "several vehicle resources into one: merge <resource> <resource> ... --name cars",
    "split": "one resource per vehicle out of a pack: split <pack> [vehicle ...] --out <folder>",
    "model": "look into a .yft or a mesh: bones, wheels, doors, collision, detail levels, problems; with --out it builds the model files from a mesh",
    "livery": "add images as liveries: livery <resource> <image> ...; --template sheet.png draws the sheet to paint on",
    "siren": "emergency lights for the lamps of a car: siren <resource> --pattern double --colors red,blue",
}
FAMILIES = ("VEHICLE-", "STREAM-", "MANIFEST-")


@command(
    "vehicle",
    "Make, tune, check, merge and light vehicles: " + ", ".join(ACTIONS),
    "assets",
    args=[
        arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
        arg("what", nargs="*", help="names, files or folders, as the action needs"),
        arg("--like", metavar="VEHICLE", help="new: the game vehicle whose layout, cameras, sound and handling it starts from"),
        arg("--label", metavar="TEXT", help="new: name players see"),
        arg("--make", metavar="TEXT", help="new: manufacturer players see"),
        arg("--all-audio", action="store_true", help="new: take every sound file of a pack, not only those of its cars"),
        arg("--class", metavar="CLASS", dest="vclass", help="new: vehicle class, for example sport, super, suv, emergency"),
        arg("--spawn", action="store_true", help="new: add a server command `car <model>` for testing, admins only"),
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
        arg("--paint", action="append", default=[], metavar="MATERIAL", help="mesh: material that takes the paint colour"),
        arg("--triangles", type=int, metavar="N", help="mesh: limit for the close-up model (120000)"),
        arg("--texture", type=int, metavar="PX", help="mesh, livery: largest texture side (1024)"),
        arg("--directx", action="store_true", help="mesh: its normal maps are DirectX style already (green points down)"),
        arg("--picture", metavar="PNG", help="new, model: draw the finished vehicle from its game files; livery: one picture per new livery"),
        arg("--template", metavar="PNG", help="livery: draw the sheet to paint on"),
        arg("--car", metavar="MODEL", help="handling, livery, siren, model: which vehicle of a resource with several"),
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
            help="new, merge, split: folder the resource is created in; model: folder for the model files; "
            "handling: a new resource with the entry, or a .meta file",
        ),
        arg("--name", metavar="NAME", help="merge: resource name; model: name of the built model"),
        arg("--full", action="store_true", help="everything: all fields with their meaning, all findings"),
        arg("--force", action="store_true", help="write into an existing folder"),
    ],
    examples=[
        'fivemforge vehicle new viper viper.glb --like sultan --label "Viper GT" --picture viper.png',
        "fivemforge vehicle new srt dlc.rpf --edition both",
        "fivemforge vehicle handling resources/viper --style drift",
        "fivemforge vehicle handling sultan traction",
        "fivemforge vehicle ids resources --apply",
        "fivemforge vehicle siren resources/cop --pattern triple --colors red,blue",
        "fivemforge vehicle merge cars/a cars/b --name cars --out resources",
    ],
    notes="Values of the game's vehicles are bundled. Tables: fivemforge data vehicles, vehicle-classes, vehicle-colours. "
    "Background: fivemforge guide vehicles",
)
def vehicle(a) -> dict:
    return {
        "new": _new,
        "handling": _handling,
        "check": _check,
        "ids": _ids,
        "merge": _merge,
        "split": _split,
        "model": _model,
        "livery": _livery,
        "siren": _siren,
    }[a.action](a)


# ---- shared ----------------------------------------------------------------------------------------------------------------


def _need(a, low: int, high: int | None, what: str) -> list[str]:
    if len(a.what) < low or high is not None and len(a.what) > high:
        raise ForgeError(
            f"vehicle {a.action}: {'missing' if len(a.what) < low else 'too many words:'} {what if len(a.what) < low else ' '.join(a.what[high:])}",
            ACTIONS[a.action],
            next="fivemforge vehicle --help",
        )
    return a.what


def _resource(path: str) -> Resource:
    p = Path(path)
    if not p.exists():
        raise ForgeError(f"no folder {path}", "check the path; quote it when it has spaces")
    if not is_resource(p):
        inside = find_resources(p) if p.is_dir() else []
        raise ForgeError(
            f"{path} is not a resource",
            f"it holds {len(inside)}: {', '.join(r.name for r in inside[:6])}; name one" if inside else "a resource has an fxmanifest.lua",
        )
    return Resource(p)


def _tuning(a) -> dict:
    return {"style": a.style, "drive": a.drive, "top": a.top_speed, "sprint_time": a.zero_to_100, "values": a.values, "flags": a.flags}


def _mesh_options(a) -> dict:
    parts = {}
    for text in a.parts:
        for one in text.split(","):
            name, eq, part = one.rpartition("=")
            if not eq or not name.strip() or not part.strip():
                raise ForgeError(f"--parts {one!r}: expected object=part", "--parts Cube.004=boot")
            parts[name.strip()] = part.strip()
    given = {k: getattr(a, k) for k in ("forward", "up", "length", "paint", "triangles", "texture", "directx")}
    return {**given, "parts": parts}


# ---- new ----------------------------------------------------------------------------------------------------------------------


def _new(a) -> dict:
    name, *rest = _need(a, 1, 2, "a name: fivemforge vehicle new viper [source]")
    wish = build.Wish(
        a.like, a.label, a.make, a.vclass, a.edition, a.force, a.spawn, _tuning(a), _mesh_options(a), convert.picture_file(Path(a.picture), a.force) if a.picture else None,
        a.all_audio,
    )
    return build.make(name, Path(rest[0]) if rest else None, wish, Path(a.out or ".") / name.lower()) | reload.note("vehicle", edition=a.edition)


# ---- handling -------------------------------------------------------------------------------------------------------------------


def _entry(a) -> tuple[handling.Entry, str, str | None]:
    """(entry, where it comes from, vehicle type)"""
    target = a.what[0]
    p = Path(target)
    if p.is_file():
        meta = metas.load(p)
        if meta.kind != "handling":
            raise ForgeError(f"{p.name} is a {meta.kind or 'different'} file", "give a handling.meta, a resource or a game vehicle")
        rows, types, where = handling.entries(meta), {}, str(p)
    elif p.is_dir():
        fleet = Fleet([_resource(target)])
        if fleet.broken:
            raise ForgeError(f"{fleet.broken[0][1]}: {fleet.broken[0][2]}", fleet.broken[0][2].fix)
        types = {c.text("handlingId").upper(): c.text("type") for c in fleet.cars}
        names = {c.name.lower(): c.text("handlingId").upper() for c in fleet.cars}
        rows = [e for _, _, m in fleet.metas if m.kind == "handling" for e in handling.entries(m)]
        if a.car and a.car.lower() in names:
            a.car = names[a.car.lower()]
        where = target
        if not rows:
            raise ForgeError(
                f"{target} has no handling entry",
                "its vehicles use the handling of the game: fivemforge vehicle handling <game vehicle> --out <folder>",
            )
    else:
        if re.search(r"[/\\]|\.\w+$", target):
            raise ForgeError(f"no file or folder {target}", "check the path; quote it when it has spaces")
        if target.upper() in data.handlings() and target.lower() not in data.models():
            hid = target.upper()
        else:
            hid = data.model(data.find(target))["handlingId"].upper()
        kind = next((data.model(m)["type"] for m in data.users(hid)), None)
        return handling.Entry(data.handling(hid)), "game", kind
    if not rows:
        raise ForgeError(f"{where} has no handling entry", 'it needs <HandlingData><Item type="CHandlingData">')
    if a.car:
        hit = [e for e in rows if e.name.upper() == a.car.upper()]
        if not hit:
            near = difflib.get_close_matches(a.car.upper(), [e.name for e in rows], 3, 0.5)
            raise ForgeError(
                f"no entry {a.car!r} in {where}", f"closest: {', '.join(near)}" if near else f"it has {', '.join(e.name for e in rows[:10])}"
            )
        rows = hit
    if len(rows) > 1:
        raise ForgeError(f"{where} has {len(rows)} entries", f"say which with --car: {', '.join(e.name for e in rows[:15])}")
    return rows[0], where, types.get(rows[0].name.upper())


def _handling(a) -> dict:
    _need(a, 1, None, "a game vehicle, a handling.meta or a resource")
    e, where, vtype = _entry(a)
    words = [w.lower() for w in a.what[1:]]
    classes = [data.model(m)["vehicleClass"] for m in data.users(e.name)] or [""]
    vclass = Counter(classes).most_common(1)[0][0].replace("COMPACTS", "COMPACT")
    wheels = handling.kind_of(e) in ("car", "bike")
    before = handling.performance(e) if wheels else {}
    if a.live or a.out or any(_tuning(a).values()):
        return _tuned(a, e, where, vtype, before)
    table = data.table("fields")
    out = {"handling": e.name, "from": where, **({"class": vclass[3:].lower()} if vclass else {}), **{k: v for k, v in before.items() if v}}
    if words:
        return out | _explained(e, words, vclass, table)
    rows = {}
    for field, (group, unit, _) in table["fields"].items():
        value = e.raw(field)
        if value is None:
            continue
        low, mid, high = data.spread(field, vclass) or (None, None, None) if vclass else (None, None, None)
        odd = low is not None and handling.field_kind(field)[0] != "v3" and not low <= e.num(field) <= high
        rows.setdefault(group, {})[field] = value if mid is None else f"{value} (class {mid:g}{', unusual' if odd else ''})"
    out["fields"] = rows
    out["flags"] = {f: e.flags(f) for f in handling.FLAG_FIELDS if e.raw(f) is not None and e.flags(f)}
    subs = {s["!"]: {k.rstrip("=@"): v for k, v in s.items() if k != "!"} for s in e.subs()}
    if subs:
        out["sub_handling"] = (
            subs if a.full else {k: f"{len(v)} fields: fivemforge vehicle handling {packs.quoted(a.what[0])} {k}" for k, v in subs.items()}
        )
    problems = _review(e, vtype)
    if problems:
        out["problems"] = problems
    out["next"] = [
        f"fivemforge vehicle handling {packs.quoted(a.what[0])} traction   (what the fields mean)",
        f"fivemforge vehicle handling {packs.quoted(a.what[0])} " + ("--style grip" if wheels else "--set fMass=*1.1"),
    ]
    return out


def _review(e: handling.Entry, vtype: str | None) -> list[str]:
    return [f"{level} {field}: {problem}" + (f" ({fix})" if fix else "") for level, field, problem, fix in handling.review(e, vtype)]


def _explained(e: handling.Entry, words: list[str], vclass: str, table: dict) -> dict:
    """Fields and flags whose name, group or meaning has all the words."""

    def hit(*texts):
        return all(any(w in t.lower() for t in texts) for w in words)

    fields, flags = {}, {}
    for field, (group, unit, meaning) in table["fields"].items():
        if hit(field, group, meaning):
            spread = data.spread(field, vclass) if vclass else None
            fields[field] = {"value": e.raw(field), "unit": unit, "means": meaning, **({"class_low_mid_high": list(spread)} if spread else {})}
    for owner, rows in table["sub"].items():
        for field, meaning in rows.items():
            if hit(field, meaning, owner):
                fields[field] = {"value": e.raw(field), "means": meaning, "in": owner}
    for field, rows in table["flags"].items():
        on = set(e.flags(field))
        for bit, name, meaning in rows:
            if hit(name, meaning, field):
                flags[name] = f"{'on' if name in on else 'off'}, {field} {1 << bit:X}: {meaning}"
    if not fields and not flags:
        near = difflib.get_close_matches(words[0], [f.lower() for f in table["fields"]], 3, 0.5)
        raise ForgeError(
            f"no handling field or flag about {' '.join(words)!r}",
            f"closest: {', '.join(near)}" if near else "try traction, brake, suspension, engine, damage or steering",
        )
    keep = 14
    return {k: v for k, v in (("fields", dict(list(fields.items())[:keep])), ("flags", dict(list(flags.items())[:keep]))) if v} | (
        {"more": f"{len(fields) + len(flags) - keep} more: add a word"} if len(fields) > keep or len(flags) > keep else {}
    )


def _tuned(a, e: handling.Entry, where: str, vtype: str | None, before: dict) -> dict:
    if len(a.what) > 1:
        raise ForgeError(
            f"unexpected {' '.join(a.what[1:])}", "changes are options: --set field=value, --style, --top-speed; words only explain fields"
        )
    handling.tune(e, **_tuning(a))
    changes = e.changes()
    if not changes and a.live:
        raise ForgeError(
            "--live prints a change, and none is given" if not any(_tuning(a).values()) else f"{e.name} already has these values",
            "add --set, --style, --drive, --top-speed, --zero-to-100 or --flag",
        )
    if not changes and not a.out:
        return {"handling": e.name, "from": where, "changed": False, "note": "the entry already has these values"}
    after = handling.performance(e) if before else {}
    old = handling.Entry(e.before)

    def said(field, was, now):
        if field not in handling.FLAG_FIELDS:
            return f"{'absent' if was is None else was} -> {now}"
        on, off = set(e.flags(field)), set(old.flags(field)) if was is not None else set()
        return f"{was or 0} -> {now}: " + " ".join([*(f"+{n}" for n in sorted(on - off)), *(f"-{n}" for n in sorted(off - on))])

    out = {
        "handling": e.name,
        "from": where,
        "changes": {f: said(f, b, v) for f, b, v in changes},
        **(
            {"before": before, "after": after, "estimate": "top speed is the game's own formula; 0-100 is a simulation, good for comparing"}
            if before
            else {}
        ),
    }
    problems = _review(e, vtype)
    if problems:
        out["problems"] = problems
    if a.live:
        return out | {
            "changed": False,
            "client_lua": ["local veh = GetVehiclePedIsIn(PlayerPedId(), false)", *e.live(), "ModifyVehicleTopSpeed(veh, 0.0)"],
            "note": "for testing: it counts for this car on this client until it is gone. The last line makes the engine take the values over; "
            "that 0.0 is enough for it follows from the native's documentation and was not seen in the game",
        }
    if a.out:
        dest = Path(a.out)
        text = metas.document("CHandlingDataMgr", {"HandlingData": [{"!": "CHandlingData", **{k: v for k, v in e.row.items() if k != "!"}}]})
        if dest.suffix.lower() == ".meta":
            if dest.exists() and not a.force:
                raise ForgeError(f"{dest} already exists", "--force replaces it")
            write_text(dest, text)
            return out | {
                "changed": True,
                "file": str(dest),
                "next": f"in fxmanifest.lua: file '{dest.name}' and data_file 'HANDLING_FILE' '{dest.name}'",
            }
        name = re.sub(r"[^a-z0-9_-]", "_", dest.name.lower())
        packs.prepare(dest, a.force)
        write_text(dest / "data" / "handling.meta", text)
        write_text(dest / "fxmanifest.lua", packs.manifest(f"Handling of {e.name}", {"handling"}, False))
        return out | {
            "changed": True,
            "path": str(dest),
            "next": f"ensure {name} in server.cfg",
            **reload.note("handling"),
        }
    if where == "game":
        return out | {
            "changed": False,
            "patch": e.patch() if len(e.patch()) < 3500 else e.patch()[:3500] + " ...",
            "next": f"write it as a resource: fivemforge vehicle handling {packs.quoted(a.what[0])} ... --out resources/{e.name.lower()}_handling",
        }
    e.write_back()
    path = e.meta.save()
    back = next(x for x in handling.entries(metas.load(path)) if x.name == e.name)
    if back.row != e.row:
        raise ForgeError(f"{path.name}: the change did not read back", "report it: a forge bug", code=3)
    return out | {
        "changed": True,
        "file": str(path),
        **reload.note("handling"),
        "next": "measure it with fivemforge new vehicle-lab",
    }


# ---- check, ids -----------------------------------------------------------------------------------------------------------------


def _check(a) -> dict:
    target = _need(a, 0, 1, "")[0] if a.what else "."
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
            rows += [
                {
                    "level": x["level"],
                    "rule": "model",
                    "at": (f"{car.res.name}/" if many else "") + f"{car.name}.yft",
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
    target = _need(a, 0, 1, "")[0] if a.what else "."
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
    for w in _need(a, 1, None, "the resources to merge"):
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
    pack, *only = _need(a, 1, None, "the pack")
    if not a.out:
        raise ForgeError("split needs --out", "--out resources/[cars]")
    res, dest = _resource(pack), Path(a.out)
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


def _model(a) -> dict:
    target = Path(_need(a, 1, 1, "a .yft, a mesh or a resource")[0])
    if not target.exists():
        raise ForgeError(f"no file {target}", "check the path; quote it when it has spaces")
    if target.is_dir():
        res = _resource(str(target))
        fleet, car = edit.pick(res, a.car)
        target = edit.file_of(fleet, f"{car.name}.yft")
        found, vclass, vtype = (
            build.inspected(res, metas.obj(car.item)[1], packs.read(fleet)[0][0].parents),
            car.text("vehicleClass"),
            car.text("type"),
        )
    elif target.suffix.lower() == ".yft":
        target = (
            target.with_name(target.name.replace("_hi.yft", ".yft")) if target.with_name(target.name.replace("_hi.yft", ".yft")).is_file() else target
        )
        found, vclass, vtype = None, "", None
    else:
        return _from_mesh(a, target)
    m = model.read(target)
    twin = target.with_name(f"{target.stem}_hi.yft")
    hi = model.read(twin) if twin.is_file() else None
    ytd = target.with_name(f"{target.stem}.ytd")
    held = model.textures(ytd) if ytd.is_file() else None
    vtype = vtype or model.type_of(m)
    if found is None:
        parents = [data.model(target.stem.lower())["txdParent"]] if target.stem.lower() in data.models() else []
        found = model.problems(m, vtype, vclass, hi, held, None, [p for p in parents if p])
    shape = model.summary(m, hi)
    sign = model.liveries(m, held)
    out = {
        "ok": not any(p["level"] == "error" for p in found),
        "model": target.stem,
        "type": vtype[13:].lower(),
        **shape,
        **({"liveries": sign["count"]} if sign["sampler"] else {}),
    }
    if held:
        out["textures"] = clip(
            [f"{n} {t['width']}x{t['height']} {t['format']}" for n, t in sorted(held.items(), key=lambda x: -x[1]["width"] * x[1]["height"])],
            200 if a.full else 10,
            "--full",
        )
    if a.full:
        out["bone_names"] = sorted(m.bones)
        out["physics"] = [{k: c[k] for k in ("bone", "collision", "mass")} for c in m.children]
    if found:
        out["problems"] = found
    if a.picture:
        out["picture"] = str(convert.picture(target, Path(a.picture), force=a.force))
    return out


def _from_mesh(a, file: Path) -> dict:
    if file.suffix.lower() not in convert.MESHES:
        raise ForgeError(f"{file.name}: not a vehicle model", f"use a .yft, {', '.join(convert.MESHES)} or a resource")
    if not a.out:
        got = convert.inspect(file, _mesh_options(a))
        drop = {"files", "textures", "blender_warnings", "from", "materials"}
        roles: dict[str, list[str]] = {}
        for material, role in got.get("materials", {}).items():
            roles.setdefault(role, []).append(material)
        plain = re.compile(r"[^a-z0-9]")
        renamed = (
            {part: names for part, names in got.get("from", {}).items() if not plain.sub("", names[0].lower()).startswith(plain.sub("", part))}
            if got.get("objects", 0) > 1
            else {}
        )
        return {
            "file": file.name,
            "written": False,
            **{k: v for k, v in got.items() if k not in drop and v not in ([], {})},
            "materials": {
                k: ", ".join(v if a.full else v[:12]) + (f" and {len(v) - 12} more" if len(v) > 12 and not a.full else "") for k, v in roles.items()
            },
            **({"objects_used_for": renamed} if renamed else {}),
            "next": [f'wrong part? --parts "object=part"; then: fivemforge vehicle new <name> {packs.quoted(file)} --like sultan --picture car.png'],
        }
    name = build.model_name(a.name or re.sub(r"\W+", "_", file.stem))
    dest = Path(a.out)
    there = [f for f in (f"{name}.yft", f"{name}_hi.yft", f"{name}.ytd") if (dest / f).exists()]
    if there and not a.force:
        raise ForgeError(f"{dest / there[0]} already exists", "--force replaces it")
    made = convert.build(file, name, dest, _mesh_options(a))
    if a.picture:
        made["picture"] = str(convert.picture(dest / f"{name}.yft", Path(a.picture), force=a.force))
    return {"out": str(dest), **made, "next": "wheelScale in vehicles.meta: " + metas.fmt(round(made["wheel"]["radius"] * build.WHEEL_SCALE, 4))}


def _livery(a) -> dict:
    res, *pictures = _need(a, 1, None, "a resource")
    if not pictures and not a.template:
        raise ForgeError(
            "vehicle livery needs an image or --template",
            ACTIONS["livery"],
            next=f"fivemforge vehicle livery {packs.quoted(res)} --template sheet.png",
        )
    target = convert.picture_file(Path(a.picture), a.force) if a.picture else None
    if a.template:
        fresh(a.template, a.force)
    out = edit.liveries(_resource(res), a.car, [Path(p) for p in pictures], Path(a.template) if a.template else None, a.texture or 1024)
    if target and pictures:
        fleet, car = edit.pick(_resource(res), a.car)
        yft, added = edit.file_of(fleet, f"{car.name}.yft"), list(out["added"])
        files = [target] if len(added) == 1 else [target.with_stem(f"{target.stem}_{livery.rsplit('_', 1)[1]}") for livery in added]
        out["pictures"] = {livery: str(convert.picture(yft, file, livery, a.force)) for livery, file in zip(added, files)}
    return out | (reload.note("vehicle") if pictures else {})


def _siren(a) -> dict:
    res = _resource(_need(a, 1, 1, "a resource")[0])
    out = edit.lights(res, a.car, a.pattern, [c for c in a.colors.split(",") if c.strip()], a.bpm, Fleet(surroundings([res])), not a.no_headlights)
    return out | {
        **reload.note("vehicle"),
        "next": [f"fivemforge vehicle check {packs.quoted(res.path)}", "in the car E switches the lights"],
    }
