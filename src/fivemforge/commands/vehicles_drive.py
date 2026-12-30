"""`vehicle handling`: how a vehicle drives, in fields, targets or the words of a driver."""

from __future__ import annotations

import difflib
import re
from collections import Counter
from contextlib import nullcontext
from pathlib import Path

from .. import reload
from ..util import ForgeError, write_text
from ..vehicles import data, handling, metas, packs, undo
from ..vehicles.fleet import Fleet
from .vehicles_args import need, resource, tuning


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
        fleet = Fleet([resource(target)])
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


ESTIMATE = (
    "top speed is the game's own formula; 0-100 is a simulation, good for comparing. In the game both hang on the frame rate too: "
    "the same car was measured at 185 km/h with 30 pictures a second and at 227 with 350 (FiveM pull request 4059)"
)


def _handling(a) -> dict:
    need(a, 1, None, "a game vehicle, a handling.meta or a resource")
    e, where, vtype = _entry(a)
    words = [w.lower() for w in a.what[1:]]
    classes = [data.model(m)["vehicleClass"] for m in data.users(e.name)] or [""]
    vclass = Counter(classes).most_common(1)[0][0].replace("COMPACTS", "COMPACT")
    wheels = handling.kind_of(e) in ("car", "bike")
    before = handling.performance(e) if wheels else {}
    if a.live or a.out or any(tuning(a).values()):
        return _tuned(a, e, where, vtype, before)
    table = data.table("fields")
    out = {"handling": e.name, "from": where, **({"class": vclass[3:].lower()} if vclass else {}), **{k: v for k, v in before.items() if v}}
    if words:
        return out | _explained(e, words, vclass, table)
    rows = {}
    for field, (group, _unit, _) in table["fields"].items():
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
        f"fivemforge vehicle handling {packs.quoted(a.what[0])} " + ('--want "more grip, less top speed"' if wheels else "--set fMass=*1.1"),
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
    understood = handling.tune(e, **tuning(a))
    changes = e.changes()
    if not changes and a.live:
        raise ForgeError(
            "--live prints a change, and none is given" if not any(tuning(a).values()) else f"{e.name} already has these values",
            'add --want "more grip", --set, --style, --drive, --top-speed, --zero-to-100 or --flag',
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
        **({"understood": [f"{w['wish']}: {w['means']}" for w in understood]} if understood else {}),
        "changes": {f: said(f, b, v) for f, b, v in changes},
        **({"before": before, "after": after, "estimate": ESTIMATE} if before else {}),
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
    target = Path(a.what[0])
    with undo.keep(resource(str(target)), (e.meta.path,)) if target.is_dir() else nullcontext():
        path = e.meta.save()
        back = next(x for x in handling.entries(metas.load(path)) if x.name == e.name)
        if back.row != e.row:
            raise ForgeError(f"{path.name}: the change did not read back", "report it: a forge bug", code=3)
    return out | {
        "changed": True,
        "file": str(path),
        **reload.note("handling"),
        "next": [
            *([f"take it back: fivemforge vehicle edit {packs.quoted(target)} --undo"] if target.is_dir() else []),
            "measure it: fivemforge new vehicle-lab <name>",
        ],
    }
