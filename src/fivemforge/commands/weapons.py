"""weapon: new weapons from a vanilla one, tuning, attachments, merging, checking."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from .. import content, lint, reload
from ..registry import arg, command
from ..resources import Resource, is_resource, locate
from ..util import ForgeError, clip, read_text, short, write_text
from ..weapons import build, check, model, register, stats, table
from ..weapons.pack import NAMES, Pack, data_files, declare, manifest

ACTIONS = {
    "list": "vanilla weapons with their numbers; words filter by name or group",
    "show": "numbers, shots to kill and tunable values of a vanilla weapon or a weapon resource",
    "new": "a weapon resource: new WEAPON_X --like WEAPON_PISTOL [--model gun.glb]",
    "tune": "change values of a weapon resource: tune <resource> --set damage=34,rpm=600",
    "patch": "change vanilla weapons for the whole server: patch WEAPON_PISTOL --set damage=20; patch guns --climb 0.4",
    "part": "add an attachment: part <resource> scope|clip|suppressor|flashlight|grip COMPONENT_X [--model scope.glb]",
    "merge": "several weapon resources into one: merge <resource> <resource> ... --name weapons",
    "check": "metadata, links, models and bones of a weapon resource, or of all in a resources or server folder",
}
RECOIL = "client/recoil.lua"
GUNS = ("pistol", "smg", "rifle", "shotgun", "sniper", "mg")
NOT_TESTED = "in the game: that it loads, its feel, how it sits in the hand; fivemforge guide weapons#when-it-does-not-work names the causes"


@command("weapon", "Make, tune and check weapons: " + ", ".join(ACTIONS), "assets",
         args=[arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
               arg("what", nargs="*", help="weapon name, resource folder or words, as the action needs"),
               arg("--like", metavar="WEAPON", help="new: the vanilla weapon whose animations, sounds and numbers it starts from; part: a vanilla component"),
               arg("--label", metavar="TEXT", help="name players see"),
               arg("--model", metavar="FILE", help="glb, fbx, obj, blend, or a finished .ydr with its .ytd; without it the base weapon's model is used"),
               arg("--set", action="append", default=[], metavar="K=V", dest="values", help="values, for example damage=34,rpm=600,clip=20; names: weapon show"),
               arg("--climb", type=float, metavar="DEG", help="camera climb per shot in degrees, as a small client script; 0 removes it. "
                                                        "patch: also for pistols, smgs, rifles, shotguns, snipers, mgs or all guns"),
               arg("--extra", default="", metavar="LIST", help="new: also write pickup, loadout, shop (comma separated); servers rarely need them"),
               arg("--ammo", choices=["shared", "own"], default="shared", help="new: share the base weapon's ammo type or have an own one"),
               arg("--ox", metavar="DIR", help="ox_inventory folder: write the item into its data/weapons.lua"),
               arg("--icon", metavar="PNG", help="new, with --ox: the picture of the item, copied to web/images/<WEAPON>.png of ox_inventory"),
               arg("--from", metavar="DIR", dest="source", help="read base weapons from this folder with extracted .meta files, or from a weapon resource, first"),
               arg("--into", metavar="RESOURCE", help="new: add the weapon to this weapon resource"),
               arg("--out", default=".", metavar="DIR", help="folder the resource is created in"),
               arg("--name", metavar="NAME", help="resource name"),
               arg("--weapon", metavar="WEAPON", help="which weapon of a resource with several"),
               arg("--forward", choices=["+x", "-x", "+y", "-y", "+z", "-z"], help="direction the barrel (or blade) points in the model file, in Blender axes (Z up)"),
               arg("--up", choices=["+x", "-x", "+y", "-y", "+z", "-z"], help="direction the sights are"),
               arg("--length", type=float, metavar="M", help="length in metres; default: as long as the base weapon"),
               arg("--offset", metavar="X,Y,Z", help="move the model in metres: forward, left, up"),
               arg("--triangles", type=int, default=0, metavar="N", help="limit for the close-up model (12000)"),
               arg("--texture", type=int, default=1024, metavar="PX", help="largest texture side"),
               arg("--directx", action="store_true", help="the normal maps of the model file are DirectX style already (green points down)"),
               arg("--full", action="store_true", help="show: every tunable value; list: all rows"),
               arg("--force", action="store_true", help="write into an existing folder")],
         examples=["fivemforge weapon new WEAPON_VIPER --like carbinerifle --label \"Viper AR\" --model viper.glb --set damage=36,rpm=650",
                   "fivemforge weapon tune resources/viper --set damage=30,headshot=1.8", "fivemforge weapon list shotgun", "fivemforge weapon check resources/viper"],
         notes="Vanilla numbers are bundled, so nothing has to be extracted from the game. Background: fivemforge guide weapons")
def weapon(a) -> dict:
    return {"list": _list, "show": _show, "new": _new, "tune": _tune, "patch": _patch, "part": _part, "merge": _merge, "check": _check}[a.action](a)


def _table(a) -> dict:
    t = table.bundled()
    if not a.source:
        return t
    src = Path(a.source)
    if not src.exists():
        raise ForgeError(f"no folder {src}", "give a folder with weapons.meta and its sisters")
    import copy
    n = {k: v["info"] for k, v in t["weapons"].items()}
    t = table.collect(src if src.is_dir() else src.parent, copy.deepcopy(t))
    if all(t["weapons"][k]["info"] == v for k, v in n.items()) and len(t["weapons"]) == len(n):
        raise ForgeError(f"{src} holds no weapon metadata that differs from the bundled", "it needs weapons.meta, weaponanimations.meta and, best, weaponcomponents.meta")
    return t


def _one(a, what: str) -> str:
    if len(a.what) != 1:
        raise ForgeError(f"weapon {a.action} needs {what}", ACTIONS[a.action], next="fivemforge weapon --help")
    return a.what[0]


def _list(a) -> dict:
    words = [table.SLANG.get(w.lower(), w.lower()) for w in a.what]
    rows = []
    for name, w in sorted(_table(a)["weapons"].items()):
        if not table.usable(w):
            continue
        group = w["info"].get("Group", "").replace("GROUP_", "").lower()
        if all(x in f"{name} {group}".lower() for x in words):
            s = stats.summary(w["info"])
            rows.append({"weapon": name, "group": group, **s})
    if not rows:
        raise ForgeError(f"no vanilla weapon matches {' '.join(a.what)!r}", "try a group: pistol, smg, rifle, shotgun, sniper, mg, heavy, melee, thrown", next="fivemforge weapon list")
    shown = clip(rows, 500 if a.full else 40, "add a word, or --full")
    return {"weapons": shown["items"] if "items" in shown else rows, **{k: v for k, v in shown.items() if k != "items"}}


def _show(a) -> dict:
    target = _one(a, "a weapon name or a resource")
    if is_resource(Path(target)):
        p = Pack.open(Path(target))
        name = p.pick(a.weapon)
        info, base = p.weapons()[name], p.bases().get(name)
        extra = {"file": p.owner(name), **({"like": base} if base else {})}
    else:
        t = _table(a)
        name = table.find(target, t)
        info, extra = t["weapons"][name]["info"], {}
    out = {"weapon": name, **extra, "group": info.get("Group", "").replace("GROUP_", "").lower(), "model": info.get("Model"), "ammo": info.get("AmmoInfo"),
           **stats.summary(info)}
    fight = stats.fight(info)
    if fight:
        out["to_kill"] = fight
        out["note"] = stats.MELEE if "without armour" in fight else \
            "calculated from the file for body shots by one player on another; headshots, limbs and server scripts change it"
    out["values"] = stats.explain(info, a.full)
    out["flags"] = info.get("WeaponFlags", "")
    parts = {p["AttachBone"]: [c["Name"] for c in p.get("Components", [])] for p in info.get("AttachPoints", [])}
    if parts:
        out["attachments"] = parts
    return out


def _offset(text: str | None):
    if not text:
        return None
    try:
        v = [float(x) for x in text.split(",")]
        if len(v) != 3:
            raise ValueError
    except ValueError:
        raise ForgeError(f"--offset {text!r} is not three numbers", "forward,left,up in metres: --offset 0.02,0,-0.01") from None
    if max(map(abs, v)) > 2:
        raise ForgeError(f"--offset {text}: more than 2 metres", "values are metres; 1 cm is 0.01")
    return v


def _model(a, skeleton: dict, name: str, stream: Path, picture: Path, part: str = "", magazine: str = "") -> dict:
    src = Path(a.model)
    if src.suffix.lower() in (".ydr",) or src.is_dir():
        return model.adopt(src, name, stream)
    if a.length is not None and not 0.02 <= a.length <= 3:
        raise ForgeError(f"--length {a.length}: weapons are 0.02 to 3 metres long", "vanilla: a pistol 0.22, a rifle 0.75 to 1.1")
    return model.convert(src, skeleton, name, stream, picture=picture, part=part, triangles=a.triangles, texture=a.texture, magazine=magazine, forward=a.forward, up=a.up,
                         length=a.length, offset=_offset(a.offset), directx=a.directx)


def _new(a) -> dict:
    weapon = build.weapon_name(_one(a, "one name, for example WEAPON_VIPER"))
    if not a.like:
        raise ForgeError("which weapon should it behave like?", "add --like: the new weapon starts with that weapon's animations, sounds, recoil and numbers",
                         next="fivemforge weapon list")
    extras = tuple(x for x in re.split(r"[,\s]+", a.extra) if x)
    if set(extras) - {"pickup", "loadout", "shop"}:
        raise ForgeError(f"--extra {a.extra!r}", "choose from pickup, loadout, shop")
    _degrees(a)
    if a.icon:
        if not a.ox:
            raise ForgeError("--icon needs --ox", "it is copied into the ox_inventory folder that --ox names")
        if not Path(a.icon).is_file():
            raise ForgeError(f"no such file: {a.icon}", "a PNG, square, 100 to 256 pixels, transparent background")
        content.picture(Path(a.icon))  # refuses what is no PNG
    t = _table(a)
    base = table.find(a.like, t)
    values, label = stats.parse(a.values), a.label or weapon.removeprefix("WEAPON_").replace("_", " ").title()
    if a.into:
        dest = Path(a.into)
        pack = Pack.open(dest)
        if weapon in pack.weapons():
            raise ForgeError(f"{pack.name} already has {weapon}", "change it with weapon tune, or choose another name")
    else:
        dest = Path(a.out) / (a.name or weapon.lower())
        if dest.exists() and any(dest.iterdir()) and not a.force:
            raise ForgeError(f"{dest} already exists", "choose another --name, add the weapon to it with --into, or --force to write over it")
        pack = Pack(dest)
    mine, src_model = build.model_name(weapon, t["weapons"][base]["info"]), t["weapons"][base]["info"]["Model"].lower()
    made = {}
    if a.model:
        skeleton = t.get("skeletons", table.bundled()["skeletons"]).get(src_model)
        if not skeleton:
            raise ForgeError(f"the forge has no skeleton for {src_model}", "choose a vanilla weapon with --like, or give a finished .ydr")
        has_clip = any(b[0].lower() == "wapclip" for b in skeleton["bones"]) and any("CLIP" in c["Name"].upper() for p in t["weapons"][base]["info"].get("AttachPoints", []) for c in p["Components"])
        made = _model(a, skeleton, mine, dest / "stream", dest / ".forge" / f"{mine}.png", magazine=f"{mine}_mag1" if has_clip else "")
    new = build.make(t, base, weapon, label, values, model=mine if a.model else "", magazine=made.get("magazine", ""), own_ammo=a.ammo == "own", extras=extras)
    pack.merge(new["trees"], new["texts"])
    pack.save()
    pack.save_names()
    pack.note(**{weapon: base})
    client = [NAMES]
    if a.climb:
        _recoil(dest, {weapon: a.climb})
        client.append(RECOIL)
    if a.into:
        _manifest(dest, new["trees"], client)
    else:
        write_text(dest / "fxmanifest.lua", manifest(label, pack.trees, client, description=f"{label}, based on {base}"))
    info = new["info"]
    out = {"weapon": weapon, "path": str(dest), "like": base, "files": sorted({*pack.written, "fxmanifest.lua", *client, *(f"stream/{f}" for f in made.get("files", []))}),
           **stats.summary(info)}
    if made:
        out["model"] = {k: v for k, v in made.items() if k != "files"}
        if made.get("picture"):
            end = "the blade or head points to the right" if "without armour" in stats.fight(info) else "the barrel must end at the red dot"
            out["look"] = (f"open {made['picture']}: {end} and the grip sits right beside the green dot, where the hand is; "
                           "correct with --forward, --length, --offset")
    else:
        out["model"] = f"{src_model} (the game's own); add --model to use yours"
    if new["changed"]:
        out["changed"] = {k: {"from": v[0], "to": v[1]} for k, v in new["changed"].items()}
    notes = new["notes"] + _melee(new["changed"], info)
    if notes:
        out["notes"] = notes
    out["register"] = _register(a, weapon, label, info, base)
    out["give"] = f"/giveweapon needs your framework; plain Lua, client: GiveWeaponToPed(PlayerPedId(), `{weapon}`, {max(1, stats.get(info, 'ClipSize'))}, false, true)"
    path = _q(dest)
    out["not_tested"] = NOT_TESTED
    out["next"] = [f"fivemforge weapon check {path}", f"fivemforge weapon show {path}", f"fivemforge check {path}"]
    return out | reload.note("weapon")


def _melee(changed: dict, info: dict) -> list[str]:
    return [stats.MELEE] if "Damage" in (changed or {}) and stats.get(info, "FireType") == "MELEE" else []


def _register(a, weapon: str, label: str, info: dict, base: str) -> dict:
    if a.ox:
        file = register.ox_file(Path(a.ox))
        entry = register.ox_weapon(weapon, label, info, base, read_text(file))
        done = {"ox_inventory": register.ox_insert(file, "Weapons", weapon, entry), "entry": entry}
        image = file.parents[1] / "web" / "images" / f"{weapon}.png"
        if a.icon:
            image.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(a.icon, image)
        elif not image.is_file():
            return {**done, "image": f"no picture yet: --icon <png> copies one to web/images/{weapon}.png, square, 100 to 256 pixels"}
        return {**done, "image": str(image)}
    return {"ox_inventory, data/weapons.lua, table Weapons (--ox writes it)": register.ox_weapon(weapon, label, info, base), **register.lines(weapon, label, info, base)}


def _q(p: Path) -> str:
    return f'"{p}"' if " " in str(p) else str(p)


def _manifest(folder: Path, roots, client: list[str]) -> None:
    """Add what the manifest of an existing resource lacks."""
    p = folder / "fxmanifest.lua"
    text = declare(read_text(p), roots)
    res = Resource(folder)
    have = {f["rel"] for f in res.script_files("client")}
    for c in client:
        if c not in have:
            text = text.rstrip("\n") + f"\nclient_script '{c}'\n"
    write_text(p, text)


def _degrees(a) -> None:
    if a.climb is not None and not 0 <= a.climb <= 10:
        raise ForgeError(f"--climb {a.climb}: use 0 to 10 degrees", "0.2 is mild, 0.6 is strong")


def _recoil(folder: Path, kicks: dict[str, float]) -> None:
    p = folder / RECOIL
    rows = dict(re.findall(r"\[`(WEAPON_\w+)`\] = \{ ([\d.]+), [\d.]+ \}", read_text(p))) if p.is_file() else {}
    rows.update(kicks)
    rows = {k: float(v) for k, v in rows.items() if float(v) > 0}
    body = "\n".join(f"    [`{k}`] = {{ {v:g}, {v * 0.4:g} }}," for k, v in rows.items())
    write_text(p, f"""-- Camera climb per shot in degrees: up, sideways. The game itself only shakes the camera.
local climb = {{
{body}
}}

CreateThread(function()
    while true do
        local ped = PlayerPedId()
        local kick = climb[GetSelectedPedWeapon(ped)]
        if kick then
            if IsPedShooting(ped) then
                SetGameplayCamRelativePitch(GetGameplayCamRelativePitch() + kick[1], 1.0)
                SetGameplayCamRelativeHeading(GetGameplayCamRelativeHeading() + (math.random() * 2 - 1) * kick[2])
            end
            Wait(0)
        else
            Wait(500)
        end
    end
end)
""")


def _tune(a) -> dict:
    folder = Path(_one(a, "a weapon resource"))
    p = Pack.open(folder)
    name = p.pick(a.weapon)
    if not a.values and a.climb is None and not a.label:
        raise ForgeError("nothing to change", f"add --set, for example --set damage=34,rpm=600; what there is: fivemforge weapon show {_q(folder)}", next=f"fivemforge weapon show {_q(folder)}")
    info, before = p.weapons()[name], stats.fight(p.weapons()[name])
    changed = stats.apply(info, stats.parse(a.values))
    if "ClipSize" in changed:
        for point in info.get("AttachPoints", []):
            for c in point.get("Components", []):
                own = p.components().get(c["Name"].upper())
                if c.get("Default") and own and own["_type"] == "CWeaponComponentClipInfo":
                    changed[f"{own['Name']}.ClipSize"] = [own.get("ClipSize"), changed["ClipSize"][1]]
                    own["ClipSize"] = changed["ClipSize"][1]
                    break
                if c.get("Default") and "CLIP" in c["Name"].upper():
                    changed["note"] = [None, f"{c['Name']} is the game's own magazine and keeps its size; add one with weapon part {_q(folder)} clip"]
    if changed:
        p.rewrite(name)
        if "CWeaponComponentInfoBlob" in p.trees:
            p.save(["CWeaponComponentInfoBlob"])
    if a.label:
        p.texts[info.get("HumanNameHash", "")] = a.label
        p.save_names()
        _manifest(folder, [], [NAMES])
    if a.climb is not None:
        _degrees(a)
        _recoil(folder, {name: a.climb})
        _manifest(folder, [], [RECOIL])
        changed["climb"] = [None, a.climb]
    after = stats.fight(info)
    note = changed.pop("note", None) or next(([None, n] for n in _melee(changed, info)), None)
    return {"weapon": name, "file": p.owner(name), "changed": {k: {"from": v[0], "to": v[1]} for k, v in changed.items()} or "nothing: the values were already so",
            **({"note": note[1]} if note else {}), **({"to_kill": {"before": before, "after": after}} if before != after else {}),
            **reload.note("weapon"), "next": f"fivemforge weapon check {_q(folder)}"}


def _patch(a) -> dict:
    t = _table(a)
    word = _one(a, "a vanilla weapon")
    _degrees(a)
    if a.climb is not None and not a.values:
        return _patch_climb(a, t, word)
    name = table.find(word, t)
    if not a.values:
        raise ForgeError("nothing to change", f"add --set, for example --set damage=20; what there is: fivemforge weapon show {name}", next=f"fivemforge weapon show {name}")
    import copy
    info = copy.deepcopy(t["weapons"][name]["info"])
    folder = Path(a.out) / (a.name or "weapon_balance")
    p = Pack(folder)
    if is_resource(folder):
        p = Pack.open(folder)
        info = p.weapons().get(name, info)
    elif folder.exists() and any(folder.iterdir()):
        raise ForgeError(f"{folder} exists and is no resource", "choose another --name")
    before = stats.fight(info)
    changed = stats.apply(info, stats.parse(a.values))
    note = []
    clips = [c for pt in info.get("AttachPoints", []) for c in pt.get("Components", []) if c.get("Default") and "CLIP" in c["Name"].upper()]
    if "ClipSize" in changed and clips:
        note.append(f"{clips[0]['Name']} decides the magazine and keeps its size: a component is not patched by this file type")
    note += _melee(changed, info)
    root = "CWeaponInfoBlob"
    p.merge({root: {"Infos": [{}, {"Infos": [info]}, {}, {}], "Name": f"PATCH - {p.name}"}})
    p.files[root] = p.files.get(root, "data/weapons_patch.meta") if is_resource(folder) else "data/weapons_patch.meta"
    p.save()
    p.note(**{name: name})
    if not (folder / "fxmanifest.lua").is_file():
        write_text(folder / "fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\n\nname 'Weapon balance'\ndescription 'Changed values of vanilla weapons'\nversion '1.0.0'\n\n"
                                              "files {\n    'data/*.meta',\n}\n\ndata_file 'WEAPONINFO_FILE_PATCH' 'data/weapons_patch.meta'\n")
    if a.climb is not None:
        _recoil(folder, {name: a.climb})
        _manifest(folder, [], [RECOIL])
        changed["climb"] = [None, a.climb]
    after = stats.fight(info)
    return {"weapon": name, "path": str(folder), "file": p.files[root], "changed": {k: {"from": v[0], "to": v[1]} for k, v in changed.items()} or "nothing: the values were already so",
            **({"to_kill": {"before": before, "after": after}} if before != after else {}), **({"notes": note} if note else {}),
            "how": "the file holds the complete entry of each changed weapon, so no other value is lost",
            "or_by_script": f"SetWeaponDamageModifier(`{name}`, 0.8) on every client changes damage alone, without a file",
            "not_tested": NOT_TESTED, **reload.note("weapon"),
            "next": [f"fivemforge weapon check {_q(folder)}", f"ensure {p.name} in server.cfg"]}


def _patch_climb(a, t: dict, word: str) -> dict:
    """Recoil for vanilla weapons: one, a group in the plural, or all guns."""
    groups = GUNS if word.lower() == "guns" else [g for g in GUNS if word.lower() == g + "s"]
    names = [n for n, w in sorted(t["weapons"].items()) if table.usable(w) and w["info"].get("Group", "").replace("GROUP_", "").lower() in groups] \
        or [table.find(word, t)]
    folder = Path(a.out) / (a.name or "weapon_recoil")
    if not is_resource(folder):
        if folder.exists() and any(folder.iterdir()):
            raise ForgeError(f"{folder} exists and is no resource", "choose another --name")
        write_text(folder / "fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\n\nname 'Weapon recoil'\n"
                                              "description 'Camera climb for vanilla weapons'\nversion '1.0.0'\n")
    _recoil(folder, dict.fromkeys(names, a.climb))
    _manifest(folder, [], [RECOIL])
    return {"path": str(folder), "file": RECOIL, "climb": a.climb, "weapons": len(names),
            "how": "repeat it with a group or one weapon for other degrees: patch snipers --climb 1.2; all numbers stand in the file",
            "not_tested": "in the game: how strong it feels", "next": f"fivemforge check {_q(folder)}"}


def _part(a) -> dict:
    if len(a.what) != 3 or a.what[1] not in build.KINDS:
        raise ForgeError("weapon part needs a resource, a kind and a name", f"weapon part <resource> {'|'.join(build.KINDS)} COMPONENT_VIPER_SCOPE [--model scope.glb]")
    folder, kind = Path(a.what[0]), a.what[1]
    name = re.sub(r"\W", "_", a.what[2].upper())
    name = name if name.startswith("COMPONENT_") else f"COMPONENT_{name}"
    p = Pack.open(folder)
    gun = p.pick(a.weapon)
    t = table.bundled()
    sizes = {k: v for k, v in (x.split("=", 1) for s in a.values for x in s.split(",") if "=" in x)}
    if set(sizes) - {"clip"} or not re.fullmatch(r"\d+", sizes.get("clip", "0")):
        raise ForgeError("a part knows one value: clip", "--set clip=60 for a magazine; damage and recoil belong to the weapon")
    if name in t["components"] or name in p.components():
        raise ForgeError(f"{name} already exists", "choose another name")
    label, mdl = a.label or name.removeprefix("COMPONENT_").replace("_", " ").title(), f"w_at_{name.removeprefix('COMPONENT_').lower()}" if a.model else ""
    merged = {**t, "components": {**t["components"], **p.components()}}
    info = p.weapons()[gun]
    new = build.part(merged, info, kind, name, mdl, label, int(sizes.get("clip", 0)), a.like or "")
    made = {}
    if a.model:
        ref = t["components"][(a.like or build.LIKE[kind]).upper()]
        box = PART_BOX[kind]
        skeleton = {"min": box[0], "max": box[1], "sig": [0, 0, 0, 0], "bones": PART_BONES.get(kind) or [[model.ATTACH[kind], 0, -1, 0, 0, 0, 0, 0, 0, 1, 0]]}
        made = _model(a, skeleton, mdl, folder / "stream", folder / ".forge" / f"{mdl}.png", part=kind)
        if kind == "suppressor":
            new["component"]["MuzzleBone"] = ref.get("MuzzleBone", "Gun_SuMuzzle")
    p.merge(new["trees"], new["texts"])
    p.save([r for r in ("CWeaponInfoBlob", *new["trees"])])
    p.save_names()
    _manifest(folder, new["trees"], [NAMES])
    item = "at_" + name.removeprefix("COMPONENT_").removeprefix("AT_").lower()
    entry = register.ox_component(name, label, kind, item)
    reg = register.ox_insert(register.ox_file(Path(a.ox)), "Components", item, entry) if a.ox else None
    return {"component": name, "weapon": gun, "bone": new["bone"], "files": sorted({*p.written, *(f"stream/{f}" for f in made.get("files", []))}),
            **({"model": {k: v for k, v in made.items() if k != "files"}} if made else {"model": new["component"].get("Model") or "none: only the numbers change"}),
            "register": {"ox_inventory, data/weapons.lua, table Components": entry, **({"written": reg} if reg else {})},
            "give": f"GiveWeaponComponentToPed(PlayerPedId(), `{gun}`, `{name}`)", "not_tested": NOT_TESTED, **reload.note("weapon"),
            "next": f"fivemforge weapon check {_q(folder)}"}


# size and bones of the vanilla part each kind starts from: medium scope, rifle suppressor, rifle flashlight, angled grip, 30-round magazine
PART_BOX = {"scope": ([-0.0707, -0.0268, -0.0072], [0.0773, 0.0227, 0.0818]), "suppressor": ([-0.0012, -0.0229, -0.0232], [0.2298, 0.0229, 0.0233]),
            "flashlight": ([-0.045, -0.014, -0.014], [0.045, 0.014, 0.014]), "grip": ([-0.02, -0.015, -0.1], [0.02, 0.015, 0.005]), "clip": ([-0.0245, -0.0114, -0.1527], [0.0455, 0.0114, 0.0018])}
PART_BONES = {"suppressor": [["AAPSupp", 0, -1, 0, 0, 0, 0, 0, 0, 1, 1], ["Gun_SuMuzzle", 19851, 0, 0.2298, 0, 0, 0, 0, 0, 1, 0]],
              "flashlight": [["AAPFlsh", 0, -1, 0, 0, 0, 0, 0, 0, 1, 1], ["Gun_FLMuzzle", 17662, 0, 0.045, 0, 0, 0, 0, 0, 1, 0]]}


def _merge(a) -> dict:
    if len(a.what) < 2:
        raise ForgeError("weapon merge needs at least two resources", ACTIONS["merge"])
    packs = [Pack.open(Path(x)) for x in a.what]
    dest = Path(a.out) / (a.name or "weapons")
    if dest.exists() and any(dest.iterdir()) and not a.force:
        raise ForgeError(f"{dest} already exists", "choose another --name")
    seen: dict[str, str] = {}
    for p in packs:
        for k in [*p.weapons(), *p.components()]:
            if k in seen:
                raise ForgeError(f"{k} is in {seen[k]} and in {p.name}", "keep one of them, then merge")
            seen[k] = p.name
    out, scripts, left = Pack(dest), [], []
    for p in packs:
        for root in {t["_root"] for t in [*p.trees.values(), *(t for _, t in p.others)]}:
            for tree in p.all(root):
                out.merge({root: tree})
        out.texts.update(p.texts)
        res = Resource(p.path)
        for f in res.files:
            if f.startswith("stream/"):
                to = dest / "stream" / f.rsplit("/", 1)[-1]
                if to.exists() and to.read_bytes() != (p.path / f).read_bytes():
                    raise ForgeError(f"{to.name} is in two resources with different content", "rename one of the models, then merge")
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p.path / f, to)
        for side in ("client", "server"):
            left += [f"{p.name}/{f['rel']}" for f in res.script_files(side) if f["rel"] not in (NAMES, RECOIL)]
        if (p.path / RECOIL).is_file():
            _recoil(dest, {k: float(v) for k, v in re.findall(r"\[`(WEAPON_\w+)`\] = \{ ([\d.]+),", read_text(p.path / RECOIL))})
            scripts = [RECOIL]
        out.note(**p.bases())
    out.trees["CWeaponInfoBlob"]["Name"] = f"DLC - {out.name.upper()}"
    if "CWeaponComponentInfoBlob" in out.trees:
        out.trees["CWeaponComponentInfoBlob"]["InfoBlobName"] = f"DLC - {out.name.upper()}"
    out.save()
    if out.texts:
        out.save_names()
        scripts = [NAMES, *scripts]
    write_text(dest / "fxmanifest.lua", manifest(out.name, out.trees, scripts, description=f"{len(out.weapons())} weapons") if scripts else
               manifest(out.name, out.trees, ["client/names.lua"]).replace("\nclient_scripts {\n    'client/names.lua',\n}\n", ""))
    return {"path": str(dest), "weapons": sorted(out.weapons()), "components": len(out.components()), "files": sorted(set(out.written)),
            **({"not_copied": left[:20], "note": "other scripts were left behind; move them by hand"} if left else {}),
            **reload.note("weapon"),
            "next": [f"fivemforge weapon check {_q(dest)}", f"remove {', '.join(p.name for p in packs)} from the server when it passes"]}


def _check(a) -> dict:
    from ..lint.weapons import RULES
    target = _one(a, "a weapon resource, or a folder with several")
    every = locate(target)[1]
    mine = [r for r in every if data_files(r)] if len(every) > 1 else every
    if not mine:
        raise ForgeError(f"no weapon resource in {target}", "a manifest with data_file 'WEAPONINFO_FILE' makes one",
                         next="fivemforge weapon new --help")
    found = [f for f in lint.run(mine, [r for r in every if r not in mine]).findings if f["rule"] in RULES]
    rows, guns, unread = [], {}, ""
    from .. import rage
    for res in mine:
        broken = [f for f in found if f["resource"] == res.name and f["rule"] == "WEAPON-META" and f["level"] == "error"]
        if not broken and rage.probe().get("ready"):
            seen, more = check.models(res.path)
            rows += seen
            found += [{"rule": r, "level": lv[0] if lv else lint.RULES[r].level, "resource": res.name, "file": f, "line": n, "message": m, "fix": x} for r, f, n, m, x, *lv in more]
        elif not broken and (res.path / "stream").is_dir():
            unread = "models were not read: fivemforge setup rage"
        if not any("well-formed" in f["message"] for f in broken):
            guns |= {n: stats.summary(i) for n, i in Pack.open(res.path).weapons().items()}
    if not guns and not found:
        raise ForgeError(f"{mine[0].name} defines no weapon", "its manifest needs data_file 'WEAPONINFO_FILE'", next="fivemforge weapon new --help")
    bad = [f for f in found if f["level"] == "error"]
    found.sort(key=lambda f: lint.LEVELS.index(f["level"]))
    return {"ok": not bad, **({"resource": mine[0].name} if len(mine) == 1 else {"resources": [r.name for r in mine][:20]}),
            "weapons": dict(list(guns.items())[:20]), "models": rows[:20],
            "findings": [{**f, "message": short(f["message"], 240)} for f in found[:25]], **({"more": len(found) - 25} if len(found) > 25 else {}),
            **({"not_checked": unread} if unread else {}), "limits_of_this_check": "files only: how the weapon looks in the hand and sounds has to be seen in the game"}
