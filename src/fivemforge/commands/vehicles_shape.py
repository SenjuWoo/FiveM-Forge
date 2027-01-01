"""`vehicle edit`, `part`, `kit`, `replace` and `model`: everything about the shape of a vehicle."""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

from .. import reload
from ..assets import editions
from ..pictures import claim
from ..resources import Resource
from ..util import ForgeError, clip
from ..vehicles import build, convert, data, edit, looks, metas, model, packs, parts, reshape, undo
from ..vehicles.fleet import Fleet, surroundings
from .vehicles_args import mesh_options, need, resource

# ---- edit ------------------------------------------------------------------------------------------------------------------------


def _pairs(texts: list[str], option: str, example: str) -> list[tuple[str, str]]:
    out = []
    for text in texts:
        name, eq, value = text.partition("=")
        if not eq or not name.strip() or not value.strip():
            raise ForgeError(f"{option} {text!r}: expected name=value", f"{option} {example}")
        out.append((name.strip(), value.strip()))
    return out


def _placed(text: str, option: str) -> tuple[str, list[float] | None]:
    """file.glb or file.glb@x,y,z"""
    file, at, spot = text.rpartition("@")
    return (file, reshape.read_vector(spot, option)) if at and re.fullmatch(r"[-\d., ]+(top)?", spot.lower()) else (text, None)


def _mesh(path: str, option: str, also: tuple = ()) -> str:
    p = Path(path)
    if not p.is_file():
        raise ForgeError(f"{option}: no file {path}", "check the path; quote it when it has spaces")
    if p.suffix.lower() not in (*convert.MESHES, *also):
        raise ForgeError(f"{option}: {p.name} is not a model the forge reads", f"use {', '.join((*convert.MESHES, *also))}")
    return str(p.resolve())


def _word(value: str, known: dict, option: str) -> str:
    want = value.strip().lower().replace(" ", "_").replace("-", "_")
    if want not in known:
        raise ForgeError(f"{option}: no {value!r}", f"use one of these: {', '.join(known)}")
    return known[want]


def _jobs(a) -> list[dict]:
    """What the options ask for, in an order in which nothing undoes the one before."""
    out = []
    if a.scale and a.size:
        raise ForgeError("--scale and --size say the same thing twice", "--size gives metres, --scale a factor: use one of them")
    if a.scale:
        ks = [float(x) for x in re.findall(r"\d*\.?\d+", a.scale)]
        if len(ks) not in (1, 3):
            raise ForgeError(f"--scale {a.scale!r}: expected one factor, or width,length,height", "--scale 1.05")
        out.append({"do": "scale", "by": ks * (3 if len(ks) == 1 else 1)})
    if a.size:
        ks = [float(x) if x.strip() not in ("", "-") else None for x in re.sub(r"[^\d.,-]", "", a.size).split(",")]
        if len(ks) > 3 or not any(ks) or any(k and not 0.2 <= k <= 60 for k in ks):
            raise ForgeError(
                f"--size {a.size!r}: expected length,width,height in metres", "--size 4.6 for the length alone, the rest follows; --size 4.6,1.9,1.35"
            )
        if len(ks) > 1 and all(ks[:2]) and ks[1] > ks[0]:
            raise ForgeError(
                f"--size {a.size!r} is {ks[0]:g} m long and {ks[1]:g} m wide", "decimals take a point, commas part length,width,height: --size 4.6"
            )
        out.append({"do": "scale", "to": [*ks, None, None][:3]})
    if a.wheels:
        out.append(
            {
                "do": "wheels",
                "file": _mesh(a.wheels, "--wheels", (".yft",)),
                "radius": reshape.metres(a.wheel_radius, "--wheel-radius") if a.wheel_radius else None,
                "flip": a.flip,
            }
        )
    if a.lower:
        out.append({"do": "lower", "by": reshape.metres(a.lower, "--lower")})
    if a.track or a.track_rear:
        front = reshape.metres(a.track, "--track") if a.track else 0
        out.append({"do": "track", "front": front, "rear": reshape.metres(a.track_rear, "--track-rear") if a.track_rear else front})
    if a.remove:
        out.append({"do": "remove", "parts": [p.strip().lower() for text in a.remove for p in text.split(",") if p.strip()]})
    look = {k: v for k, v in mesh_options(a).items() if k == "directx" and v}
    for name, text in _pairs(a.part, "--part", "wing_lf=fender.glb"):
        file, at = _placed(text, "--part")
        out.append({"do": "part", "name": name.lower(), "file": _mesh(file, "--part"), "at": at, **look})
    for name, text in _pairs(a.extra, "--extra", "3=box.glb@0,-0.6,top"):
        number = re.fullmatch(r"(?:extra_)?(\d{1,2})", name.lower())
        if not number or not 1 <= int(number[1]) <= 14:
            raise ForgeError(f"--extra {name}: extras have the numbers 1 to 14", "--extra 3=box.glb@0,-0.6,top")
        file, at = _placed(text, "--extra")
        out.append({"do": "part", "name": f"extra_{number[1]}", "file": _mesh(file, "--extra"), "at": at, **look})
    for text in a.bone:
        name, at = _placed(text, "--bone")
        if at is None or not re.fullmatch(r"[A-Za-z][\w]{1,40}", name):
            raise ForgeError(
                f"--bone {text!r}: expected name@x,y,z",
                "--bone siren1@-0.3,0.1,top; metres from the middle of the car, x to the right, y to the front, z up or `top` for on the car",
            )
        out.append({"do": "bone", "name": name, "at": at})
    for what, layer in _pairs(a.paint, "--paint", "bonnet=secondary"):
        out.append({"do": "paint", "what": what, "layer": _word(layer, reshape.LAYERS, "--paint")})
    if a.glass:
        out.append({"do": "glass", "material": _word(a.glass, reshape.GLASS, "--glass")})
    if a.script:
        if not Path(a.script).is_file():
            raise ForgeError(f"--script: no file {a.script}", "a Python file; what it can use: fivemforge guide vehicle-edit")
        out.append({"do": "script", "file": a.script})
    if not out:
        raise ForgeError(
            "nothing to change was named",
            "--lower 5cm, --track 3cm, --scale 1.05, --size 4.6, --wheels rim.glb, --remove boot, --part bonnet=scoop.glb, --extra 3=box.glb, "
            "--paint bonnet=secondary, --bone siren1@-0.4,0,top, --glass bulletproof, --script change.py",
            next="fivemforge guide vehicle-edit",
        )
    return out


def _edit(a) -> dict:
    target = Path(need(a, 1, 1, "a vehicle resource or a .yft")[0])
    if a.undo:
        return undo.back(resource(str(target)), a.force) | reload.note("vehicle")
    jobs = _jobs(a)
    if not target.exists() and target.name.lower() in data.models():
        name = target.name.lower()
        raise ForgeError(
            f"{name} is a car of the game: change a copy of it",
            f"make the copy, then change that one. In the place of the game's {name}, for everybody: fivemforge vehicle replace {name} <changed .yft>",
            next=f"fivemforge vehicle new my{name} {name}",
        )
    if not target.exists():
        raise ForgeError(f"no file or folder {target}", "check the path; quote it when it has spaces")
    after = convert.picture_file(Path(a.picture), a.force) if a.picture else None
    before = claim(after.with_stem(f"{after.stem}_before"), a.force) if after else None
    if target.is_file():
        return _edit_file(a, reshape.Files(target), jobs, before, after)
    return _edit_resource(a, resource(str(target)), jobs, before, after)


def _judged(got: dict, force: bool) -> None:
    if bad := [p for p in got["problems"] if p["level"] == "error"]:
        if not force:
            raise ForgeError(
                f"nothing was changed: the car would have a fault afterwards: {bad[0]['problem']}",
                f"{bad[0].get('fix', '')}; --force does it anyway".lstrip("; "),
            )


def _said(got: dict) -> dict:
    out = {"done": got["done"], "different_now": got["changed"]}
    for k in ("unasked", "problems", "notes"):
        if got[k]:
            out[k] = got[k]
    out["checked"] = "read back from the new files and compared with the old ones: " + (
        "nothing else is different" if not got["unasked"] else "see `unasked` for what else is different"
    )
    return out


def _edit_file(a, files: reshape.Files, jobs, before, after) -> dict:
    if not a.out:
        raise ForgeError("where should the changed files go?", "add --out <folder>; a resource is changed in place, and --undo takes it back")
    dest = Path(a.out)
    there = [f for f in (files.main.name, f"{files.name}_hi.yft", f"{files.name}.ytd") if (dest / f).exists()]
    if there and not a.force:
        raise ForgeError(f"{dest / there[0]} already exists", "--force replaces it, or choose another --out")
    if dest.resolve() == files.main.parent.resolve():
        raise ForgeError("--out is the folder of the original", "choose another folder: the original stays the way back")
    with tempfile.TemporaryDirectory(prefix="forge-edited-") as t:
        got = reshape.change(files, jobs, Path(t), a.texture or 1024)
        _judged(got, a.force)
        dest.mkdir(parents=True, exist_ok=True)
        for f in got["files"]:
            shutil.copyfile(Path(t) / f, dest / f)
    out = {"out": str(dest), "files": got["files"], **_said(got)}
    if after:
        out["pictures"] = [
            str(convert.picture(files.main, before, force=True)),
            str(convert.picture(dest / files.main.name, after, force=True, ytd=files.ytd)),
        ]
    out["next"] = f"fivemforge vehicle new my{files.name} {packs.quoted(dest / files.main.name)} --like <game vehicle>"
    return out


def _edit_resource(a, res: Resource, jobs, before, after) -> dict:
    fleet, car = edit.pick(res, a.car)
    name = car.name.lower()
    yft = edit.file_of(fleet, f"{name}.yft")
    files = reshape.Files(yft, edit.file_of(fleet, f"{(car.text('txdName') or name).lower()}.ytd", False))
    first = str(convert.picture(yft, before, force=True, ytd=files.ytd)) if before else None
    with undo.keep(res) as step, tempfile.TemporaryDirectory(prefix="forge-edited-") as t:
        got = reshape.change(files, jobs, Path(t), a.texture or 1024)
        _judged(got, a.force)
        for f in got["files"]:
            shutil.copyfile(Path(t) / f, (files.ytd or yft).with_name(f) if f.endswith(".ytd") else yft.with_name(f))
        sized = _wheel_scale(car, got["wheel"]) if any(j["do"] in ("wheels", "scale") for j in jobs) else {}
        twin = _twin(res)
    out = {"vehicle": name, "resource": str(res.path), **_said(got)}
    if sized:
        out["wheel_scale"] = sized
    if twin:
        out["enhanced"] = twin
    if after:
        out["pictures"] = [first, str(convert.picture(yft, after, force=True, ytd=files.ytd))]
    out["files_changed"] = step.changed
    path = packs.quoted(res.path)
    out["next"] = [f"fivemforge vehicle check {path}", f"take it back: fivemforge vehicle edit {path} --undo"]
    if got["sirens"] > 1 and any(j["do"] == "bone" and j["name"].lower().startswith("siren") for j in jobs):
        out["next"].insert(0, f"fivemforge vehicle siren {path} --pattern double --colors red,blue")
    return out | reload.note("vehicle")


def _wheel_scale(car, wheel: dict) -> dict:
    """wheelScale of vehicles.meta belongs to the tyre: the game sizes the wheels a tuning shop puts on with it."""
    front = wheel.get("wheel_lf") or next(iter(wheel.values()), None)
    out = {}
    for field, radius in (("wheelScale", front), ("wheelScaleRear", wheel.get("wheel_lr") or front)):
        node = car.item.get(field)
        if radius and node is not None:
            value = metas.fmt(round(radius * build.WHEEL_SCALE, 4))
            if value != node.value:
                out[field] = f"{node.value} -> {value}"
                car.meta.set(node, value)
    if out:
        car.meta.save()
    return out


def _twin(res: Resource) -> dict | None:
    """The files for GTA V Enhanced are made from the Legacy ones, so they follow every change."""
    if not (res.path / "stream_enhanced").is_dir():
        return None
    got = editions.convert(res.path, "enhanced", force=True)
    return {k: got[k] for k in ("converted", "copied", "failed") if k in got}


# ---- part, kit ----------------------------------------------------------------------------------------------------------------------


def _part(a) -> dict:
    path, *meshes = need(a, 1, None, "a resource, then the models of the parts")
    res = resource(path)
    if len(a.bone) > 1 or a.bone and "@" in a.bone[0]:
        raise ForgeError("a part hangs on one bone", "--bone boot; where exactly: --at x,y,z")
    draw = [w for w in (a.generate or "").split(",") if w.strip()]
    hide = None if a.off is None else [b.strip() for b in a.off.split(",") if b.strip() and b.strip().lower() != "none"]
    target = convert.picture_file(Path(a.picture), a.force) if a.picture else None
    around = Fleet(surroundings([res]))
    labels = [x.strip() for x in a.label.split(",")] if a.label else []
    at = reshape.read_vector(a.at, "--at") if a.at else None
    look = {k: v for k, v in mesh_options(a).items() if k in ("paint", "directx", "texture") and v}
    groups = [draw] if a.slot or meshes or not draw else parts.by_slot(draw)
    out = {}
    with undo.keep(res) as step:
        for group in groups:
            files, bone = [Path(m) for m in meshes], a.bone[0] if a.bone else None
            got = parts.add(Resource(res.path), a.car, a.slot, files, around, group, labels, bone, hide, at, look)
            labels = labels[len(got["parts"]) :]
            out = got | {k: [*out.get(k, []), *got[k]] for k in ("parts", "notes")}
        twin = _twin(res)
    if twin:
        out["enhanced"] = twin
    if target:
        fleet, car = edit.pick(Resource(res.path), a.car)
        yft, ytd = (edit.file_of(fleet, f, False) for f in (f"{out['vehicle']}.yft", f"{(car.text('txdName') or car.name).lower()}.ytd"))
        files = [target] if len(out["parts"]) == 1 else [target.with_stem(f"{target.stem}_{i + 1}") for i in range(len(out["parts"]))]
        out["pictures"] = [
            str(convert.picture(yft, f, force=True, parts=[(edit.file_of(fleet, f"{p['name']}.yft"), p["bone"])], hide=p["hides"], ytd=ytd))
            for f, p in zip(files, out["parts"])
        ]
    out["files_changed"] = step.changed
    where = packs.quoted(res.path)
    out["next"] = [
        f"fivemforge vehicle check {where}",
        "in the game: a tuning shop that offers these slots; one of your own: fivemforge new mechanic workshop",
        f"take it back: fivemforge vehicle edit {where} --undo",
    ]
    return {k: v for k, v in out.items() if v not in ([], None)} | reload.note("vehicle")


def _kit(a) -> dict:
    res = resource(need(a, 1, 1, "a resource")[0])
    if not a.remove:
        return parts.listing(res, a.car)
    with undo.keep(res):
        out = parts.take(res, a.car, [p.strip() for text in a.remove for p in text.split(",") if p.strip()])
        _twin(res)
    return out | {"next": f"take it back: fivemforge vehicle edit {packs.quoted(res.path)} --undo"} | reload.note("vehicle")


# ---- replace ------------------------------------------------------------------------------------------------------------------------------


def _replace(a) -> dict:
    name, source = need(a, 2, 2, "the car of the game and what takes its place: fivemforge vehicle replace police cop.glb")
    name = data.find(name)
    return build.make(name, Path(source), wish(a, replace=True), Path(a.out or ".") / f"{name}_model") | reload.note("vehicle", edition=a.edition)


def wish(a, replace: bool = False) -> build.Wish:
    """The options of `new` and `replace`."""
    from .vehicles_args import tuning

    look = mesh_options(a)
    if any("=" in m for m in look["paint"] or []):
        raise ForgeError(
            "--paint here names the material that takes the paint colour",
            "--paint Body, a second colour with --paint2 Roof; parts of a finished car: fivemforge vehicle edit <resource> --paint bonnet=secondary",
        )
    return build.Wish(
        like=a.like,
        label=a.label,
        make=a.make,
        vclass=a.vclass,
        edition=a.edition,
        force=a.force,
        spawn=a.spawn,
        tune=tuning(a),
        mesh=look,
        picture=convert.picture_file(Path(a.picture), a.force) if a.picture else None,
        all_audio=a.all_audio,
        body=a.body,
        replace=replace,
        with_metas=a.metas,
    )


# ---- model --------------------------------------------------------------------------------------------------------------------------------------


def _view(a) -> dict:
    """A vehicle of a resource, one file, or a car of the game to hold it against."""
    what = need(a, 1, 1, "a resource, a .yft or a vehicle of the game")[0]
    target, ytd = Path(what), None
    colours = {k: v[0] for k, v in (("paint", a.paint), ("paint2", a.paint2)) if v}
    if not target.exists() and what.lower() in data.models():
        out = Path(a.out or f"{what.lower()}_look.png")
        with tempfile.TemporaryDirectory(prefix="forge-car-") as td:
            return {"ok": True, "vehicle": what.lower(), **looks.show(looks.of_the_game(what.lower(), Path(td)), out, **colours, force=a.force)}
    if not target.exists():
        raise ForgeError(f"no file and no vehicle of the game called {what}", "a resource, a .yft, or a name from: fivemforge data vehicles")
    if target.is_dir():
        fleet, car = edit.pick(resource(what), a.car)
        target = edit.file_of(fleet, f"{car.name}.yft") or target
        ytd = edit.file_of(fleet, f"{(car.text('txdName') or car.name).lower()}.ytd", False)
    seen = looks.show(target, Path(a.out or f"{target.stem}_look.png"), **colours, ytd=ytd, force=a.force)
    return {
        "ok": not seen["findings"],
        "vehicle": target.stem,
        **seen,
        "next": "look at the picture: smudges or bars on paint and glass, lamps without depth, parts that glow by day. To compare: fivemforge vehicle view sultan",
        "not_in_it": "normal maps, reflections and the light of the game",
    }


def _model(a) -> dict:
    target = Path(need(a, 1, 1, "a .yft, a mesh or a resource")[0])
    if not target.exists():
        raise ForgeError(f"no file {target}", "check the path; quote it when it has spaces")
    if target.is_dir():
        res = resource(str(target))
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
        **({"reaches_m": {k: [round(v, 2) for v in p] for k, p in zip(("from", "to"), m.box)}} if m.box else {}),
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
    if not a.out and a.picture:
        got = convert.numbered(file, Path(a.picture), mesh_options(a), a.force)
        return {
            "file": file.name,
            "written": False,
            "picture": str(a.picture),
            "pieces": clip(got["pieces"], 400 if a.full else 40, "--full"),
            "next": [
                f'is a number the wrong part? fivemforge vehicle new <name> {packs.quoted(file)} --like sultan --parts "#12=door_dside_f,#7=bonnet" --picture car.png'
            ],
        }
    if not a.out:
        got = convert.inspect(file, mesh_options(a))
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
            "next": [
                f'wrong part? --parts "object=part". Objects without a clear name get numbers in a picture: fivemforge vehicle model {packs.quoted(file)} --picture parts.png. Then: fivemforge vehicle new <name> {packs.quoted(file)} --like sultan --picture car.png'
            ],
        }
    name = build.model_name(a.name or re.sub(r"\W+", "_", file.stem))
    dest = Path(a.out)
    there = [f for f in (f"{name}.yft", f"{name}_hi.yft", f"{name}.ytd") if (dest / f).exists()]
    if there and not a.force:
        raise ForgeError(f"{dest / there[0]} already exists", "--force replaces it")
    made = convert.build(file, name, dest, mesh_options(a))
    if a.picture:
        made["picture"] = str(convert.picture(dest / f"{name}.yft", Path(a.picture), force=a.force))
    if made["wheel"]:
        made["next"] = "wheelScale in vehicles.meta: " + metas.fmt(round(made["wheel"]["radius"] * build.WHEEL_SCALE, 4))
    return {"out": str(dest), **made}
