"""The PC side of `fivemforge probe`: which assets a resource has, the probe put into a copy of it or driven through forge-live, and
what the answers mean. The part that runs in the game is live/forge-live/probe.lua; live/probe/ starts it where forge-live is not there.

An entry of the list: {kind, name, hash? (when only the hash is known), look? (the question for a person), and what the file promises}.
A result: {resource, game, build, finished, during?, reason?, steps: [{kind, name, step, ok, value?}]}.
"""
from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

from . import content
from .resources import Resource
from .server import live, logs, process, quote, state_dir
from .util import PKG, ForgeError, load_json, read_text, save_json, short, write_text

STARTER = PKG / "live" / "probe"
FOLDER = "probe"  # of the scripts in the resource that is tested
MARK = "-- The probe of `fivemforge probe`. For test servers: take these lines and the folder probe/ out before players get this resource."
QUESTIONS = 40  # more assets than this and only the first of each kind is shown to the person

LOOK = {
    "placed": "Does it stand where it belongs, not floating, with nothing missing?",
    "car": "Get in and drive: are paint, glass, lights, wheels and sound right, and does it dent?",
    "prop": "Walk against it: is it solid, with the right size and the right pictures?",
    "ped": "Does it look right from all sides, with nothing stretched?",
    "interior": "Walk through every room and look back: no holes, no black rooms, nothing vanishing?",
    "clothing": "Watch the ped walk: does the piece follow the body, with no skin through it?",
    "tattoo": "Is the picture on the skin, at the right place and the right way up?",
    "weapon": "Aim and shoot: do hand, sights, flash and sound fit?",
    "radio": "Listen to the car radio: is it the right music, clean and as loud as other stations?",
    "page": "Is there a dark card on the right with a red, a green and a blue field and a running clock?",
    "sound": "Did you hear it three times, clean and not too quiet?",
    "anim": "Is this the movement you made, with the feet on the ground?",
    "effect": "Do you see the effect, in the right size?",
}

# ---- what there is to test ------------------------------------------------------------------------------------------------------


DYNAMIC, DOOR = 131072, 67108864             # flags of an archetype: falls and can be pushed; hangs on a hinge


def _cars(res: Resource, used: set) -> tuple[list, list]:
    from .vehicles import data, packs
    from .vehicles.fleet import Fleet

    order = data.table("schema")["enums"]["eVehicleModType"]
    ids = {n: i if i < 11 else i + 14 for i, n in enumerate(order) if i < 36}  # in the game the parts without a model lie between
    rows = []
    for p in packs.read(Fleet([res]))[0]:
        used.update(Path(f).stem.lower() for f in p.files)
        if f"stream/{p.name}.yft" not in {k.lower() for k in p.files}:
            continue  # only its values are changed, the model is the game's
        row = {"kind": "car", "name": p.name}
        mass = next((h.get("fMass=") for h in p.handling.values()), None)
        if mass is not None:
            row["mass"] = float(mass)
        mods: dict[str, int] = {}
        for kit in list(p.kits.values())[:1]:
            for m in kit.get("visibleMods") or []:
                if m.get("type") in ids:
                    mods[str(ids[m["type"]])] = mods.get(str(ids[m["type"]]), 0) + 1
        if mods:
            row["mods"] = mods
        rows.append(row)
    return rows, []


def _maps(res: Resource, used: set) -> tuple[list, list]:
    from .maps import check, geo, meta

    found = check.files(res.path)
    files = check.load(found, res.path)
    models = {meta.name_hash(n) for ext in ("ydr", "yft", "ydd") for n in found.get(ext, {})}
    archetypes = [a for _, m in files.types.values() for a in m["archetypes"]]
    own = {meta.name_hash(a["name"]): a for a in archetypes}
    inside = {meta.name_hash(e["archetypeName"]) for a in archetypes if a["_type"] == "CMloArchetypeDef" for e in a["entities"]}
    props, placed, rooms, notes = [], [], [], [f"{f.file}: {f.message}" for f in files.findings]

    def named(kind: str, name: str) -> dict:
        return {"kind": kind, "name": name, **({"hash": meta.name_hash(name)} if meta.is_hash(name) else {})}

    for a in archetypes:
        if a["_type"] != "CMloArchetypeDef" and {meta.name_hash(a["name"]), meta.name_hash(a["drawableDictionary"] or "")} & models:
            falls = a["physicsDictionary"] and a["flags"] & DYNAMIC and not a["flags"] & DOOR
            props.append({**named("prop", a["name"]), **({"collision": True} if a["physicsDictionary"] else {}), **({"moves": True} if falls else {}),
                          **({"look": ""} if meta.name_hash(a["name"]) in inside else {})})  # seen with its interior
        used.update(x.lower() for x in (a["textureDictionary"], a["name"]) if x)
    for stem, (_, m) in files.maps.items():
        if m["flags"] & 1:
            notes.append(f"{stem}.ymap appears only after RequestIpl('{stem}'); look at it yourself")
            continue
        mlos = [e for e in m["entities"] if e["_type"] == "CMloInstanceDef"]
        for e in mlos:
            a = own.get(meta.name_hash(e["archetypeName"]))
            if not a or len(a["rooms"]) < 2:
                continue
            r = a["rooms"][1]
            middle = [(r["bbMin"][0] + r["bbMax"][0]) / 2, (r["bbMin"][1] + r["bbMax"][1]) / 2, r["bbMin"][2] + 1.0]
            at = geo.add(e["position"], geo.rotate(geo.world(e["rotation"], mlo=True), middle))
            rooms.append(
                {
                    **named("interior", a["name"]),
                    "coords": [round(float(v), 2) for v in at],
                    "rooms": len(a["rooms"]),
                    "portals": len(a["portals"]),
                    **({} if meta.is_hash(r["name"]) else {"room": r["name"]}),
                }
            )
        rest = [e for e in m["entities"] if e not in mlos and not e["lodLevel"].endswith(("_LOD", "SLOD1", "SLOD2", "SLOD3", "SLOD4"))]
        rest.sort(key=lambda e: meta.name_hash(e["archetypeName"]) not in own)
        seen: dict = {}
        for e in rest:
            seen.setdefault(e["archetypeName"], e)
        placed += [{**named("placed", n), "coords": [round(float(v), 2) for v in e["position"]]} for n, e in list(seen.items())[:3]]
    placed_interiors = {r["name"] for r in rooms}
    notes += [f"the interior {a['name']} stands nowhere: no .ymap of this resource places it" for a in archetypes
              if a["_type"] == "CMloArchetypeDef" and a["name"] not in placed_interiors]
    return placed + props + rooms, notes


def _clothes(res: Resource, used: set) -> tuple[list, list]:
    from .clothing import names, pack

    found, rows = pack.read(res.path), []
    for f in res.files:
        if f.lower().endswith(".ytd") and names.parse(Path(f).stem):
            used.add(Path(f).stem.lower())
    for c in found.collections:
        if not c.shop:
            continue
        for slot, items in c.items.items():
            if items:
                rows.append(
                    {
                        "kind": "clothing",
                        "name": c.name,
                        "model": c.ped,
                        "prop" if names.is_prop(slot) else "component": names.slot_id(slot),
                        "count": len(items),
                    }
                )
    return rows, [f"{len(found.replacements)} clothing files replace pieces of the game; put them on and look"] if found.replacements else []


def _peds(res: Resource, used: set) -> tuple[list, list]:
    from .clothing import peds

    rows, names = [], {f.lower() for f in res.files}
    for f in res.files:
        if f.lower().endswith(".meta") and peds.is_meta(res.path / f):
            for n in peds.entries(res.path / f)[1]:
                if f"stream/{n}.yft" in names:
                    rows.append({"kind": "ped", "name": n})
                used.update({n, f"{n}_p"})
    used.update(Path(f).stem.lower() for f in names if "^" in f)
    return rows, []


def _tattoos(res: Resource, used: set) -> tuple[list, list]:
    from .clothing import tattoo

    rows = []
    for f in res.files:
        if f.lower().endswith(".xml") and tattoo.is_overlay(res.path / f):
            col = tattoo.overlays(res.path / f)
            for p in col["presets"]:
                used.add(p["txd"].lower())
                rows.append({"kind": "tattoo", "name": p["name"], "collection": col["collection"], "picture": p["txd"],
                             "model": "mp_f_freemode_01" if p["gender"] == "GENDER_FEMALE" else "mp_m_freemode_01"})
    return rows, []


def _weapons(res: Resource, used: set) -> tuple[list, list]:
    from .weapons import pack

    if not pack.data_files(res):
        return [], []
    rows = []
    for name, info in pack.Pack.open(res.path).weapons().items():
        row = {"kind": "weapon", "name": name}
        if info.get("Damage") is not None:
            row["damage"] = float(info["Damage"])
        parts = [c["Name"] for point in info.get("AttachPoints") or [] for c in point.get("Components") or [] if c.get("Name")]
        if parts:
            row["components"] = parts
        model = str(info.get("Model") or "").lower()
        used.update({model, f"{model}_hi", f"{model}+hi", f"{model}_mag1"})
        rows.append(row)
    return rows, []


def _sounds(res: Resource, used: set) -> tuple[list, list]:
    """Every sound of a set that plays from a bank of this resource; what a set borrows from the game is not its business."""
    from .audio import bank, check

    if not any(f.endswith(".rel") for f in res.files):
        return [], []
    words = check.words(res) | {f"{Path(f).name.split('.')[0].lower()}_sounds" for f in res.files if f.endswith(".rel")}
    packs, rows, notes = {check.key(b): b for b in check.banks(res)}, [], []
    for f in [f for r in check.declared(res) if r["type"] == "AUDIO_SOUNDDATA" for f in r["files"]]:
        d = bank.read_dat54(res.path / f, words)
        own = {check.key(n): packs.get(check.key(s["container"])) for n, s in d["sounds"].items()}
        for name, sounds in d["sets"].items():
            for n, child in sounds.items():
                home = own.get(check.key(child))
                if home and not n.startswith("hash_"):
                    rows.append({"kind": "sound", "name": n, "set": name, "bank": home})
                elif home:
                    notes.append(f"the set {name} has a sound without a readable name ({n}), so it cannot be asked for")
    return rows, notes


def _radio(res: Resource, used: set) -> tuple[list, list]:
    """Stations that `audio radio` made; they are listed in data/radio.lua."""
    file = res.path / next((f for f in res.files if f.endswith("data/radio.lua")), "none")
    names = re.findall(r"name = '(RADIO_\w+)'", read_text(file)) if file.is_file() else []
    return [{"kind": "radio", "name": n} for n in dict.fromkeys(names)], []


def _anims(res: Resource, used: set) -> tuple[list, list]:
    from .anims import ycd

    rows = []
    for f in res.files:
        if f.lower().startswith("stream/") and f.lower().endswith(".ycd") and Path(f).stem.lower() not in used:
            rows += [{"kind": "anim", "name": Path(f).stem, "clip": c.name} for c in ycd.read(res.path / f) if c.tracks(ycd.ROTATION)]
    return rows, []


def _effects(res: Resource, used: set) -> tuple[list, list]:
    from . import particles

    rows = []
    for f in res.files:
        if f.lower().startswith("stream/") and f.lower().endswith(".ypt"):
            rows += [
                {"kind": "effect", "name": Path(f).stem, "effect": n, **({} if row[0] else {"once": True})}
                for n, row in particles.read(res.path / f).items()
            ]
    return rows, []


def _textures(res: Resource, used: set) -> tuple[list, list]:
    from .clothing import rsc

    rows = []
    for f in res.files:
        stem = Path(f).stem.lower()
        if f.lower().startswith("stream/") and f.lower().endswith(".ytd") and stem not in used and stem.removesuffix("+hi") not in used:
            rows.append({"kind": "texture", "name": Path(f).stem, "pictures": [t.name for t in rsc.textures(res.path / f)][:20]})
    return rows, []


def assets(res: Resource) -> tuple[list[dict], list[str]]:
    """(every asset the game can be asked for, in the order it is tried; what the probe leaves out)"""
    entries, notes, used = [], [], set()  # used: texture and clip dictionaries that belong to something else
    for find in (_maps, _cars, _peds, _clothes, _tattoos, _weapons, _sounds, _radio, _anims, _effects, _textures):
        try:
            rows, said = find(res, used)
        except (ForgeError, ValueError) as e:
            rows, said = [], [f"{find.__name__[1:]}: {e}"]
        entries += rows
        notes += said
    first = set()
    for e in entries:
        if e.pop("look", None) is None and e["kind"] in LOOK and (len(entries) <= QUESTIONS or e["kind"] not in first):
            e["look"] = LOOK[e["kind"]]
            first.add(e["kind"])
    return entries, notes


def count(entries: list[dict]) -> dict:
    out: dict[str, int] = {}
    for e in entries:
        out[e["kind"]] = out.get(e["kind"], 0) + 1
    return out


def found(path) -> tuple[Resource, list[dict], list[str]]:
    res = Resource(Path(path))
    entries, notes = assets(res)
    if not entries:
        raise ForgeError(
            f"{res.name} has no asset the game can be asked for",
            "; ".join(notes[:4]) or "it holds scripts only; run those with boot and test",
            next=f"fivemforge asset info {quote(path)}",
        )
    return res, entries, notes


# ---- into a resource ------------------------------------------------------------------------------------------------------------


def add(folder: Path, entries: list[dict], about: dict | None = None) -> None:
    """Put the probe and its list into a resource. A page of its own takes the pictures, where the resource has none."""
    text = (
        "-- What the probe loads, in this order, and what the files promise. Written by `fivemforge probe`.\nForgeProbeList = "
        + content.lua(entries)
        + "\n"
        + (f"ForgeProbeAbout = {content.lua(about)}\n" if about else "")
    )
    write_text(folder / FOLDER / "list.lua", text)
    manifest = folder / "fxmanifest.lua"
    page = not Resource(folder).manifest.meta.get("ui_page")
    for f in (live.SOURCE / "probe.lua", STARTER / "start.lua", STARTER / "server.lua", *((STARTER / "page.lua", STARTER / "page.html", live.SOURCE / "ui" / "shot.js") if page else ())):
        write_text(folder / FOLDER / f.name, read_text(f))
    write_text(folder / "pictures" / "README.txt", "The probe puts a picture of every asset here when it runs on a test server.\n")
    ui = f"ui_page '{FOLDER}/page.html'\nfiles {{ '{FOLDER}/page.html', '{FOLDER}/shot.js' }}\n" if page else ""
    write_text(manifest, read_text(manifest).rstrip("\n") + f"\n\n{MARK}\nshared_script '{FOLDER}/list.lua'\n"
               f"client_scripts {{\n    '{FOLDER}/probe.lua',\n" + (f"    '{FOLDER}/page.lua',\n" if page else "") + f"    '{FOLDER}/start.lua',\n}}\nserver_script '{FOLDER}/server.lua'\n{ui}")


def make(source, out, force: bool = False) -> dict:
    """A copy of a resource with the probe in it."""
    res, entries, notes = found(source)
    out = Path(out)
    here, there = res.path.resolve(), out.resolve()
    if there == here or here in there.parents:
        raise ForgeError(f"{out} lies inside the resource", "the probe goes into a copy; give a folder outside of it")
    if not (res.path / "fxmanifest.lua").is_file():
        raise ForgeError(f"{res.name} has no fxmanifest.lua", "the probe needs one", next=f"fivemforge check {quote(source)}")
    if out.exists() and any(out.iterdir()):
        if not force or not (out / FOLDER / "list.lua").is_file():
            raise ForgeError(
                f"{out} is not empty", "choose another folder" if not (out / FOLDER / "list.lua").is_file() else "--force makes this copy again"
            )
        shutil.rmtree(out)
    if (res.path / FOLDER / "list.lua").is_file():
        raise ForgeError(
            f"{res.name} has the probe already", "start it, or make the copy from the original", next=f"fivemforge probe read {quote(source)}"
        )
    shutil.copytree(res.path, out, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", "node_modules", ".forge"))
    add(out, entries)
    deep = sorted({f.rsplit("/", 1)[0] for f in res.files if f.startswith("stream/") and f.count("/") > 1})
    if deep:
        notes.append(f"localGame reads only stream/ itself, not {', '.join(deep[:3])}; use a test server, or move those files up")
    return {"resource": str(out), "assets": count(entries), **({"left_out": notes[:12]} if notes else {}), "do": steps(out)}


def steps(folder: Path) -> list[str]:
    """How a person starts it."""
    n = folder.resolve().name
    return [f"without a server (Legacy): copy {quote(folder)} to FiveM.app/usermaps/resources/{n}, start FiveM, F8, localGame {n}",
            f"on a test server with up to 10 slots: copy it to resources/, ensure {n}, join",
            "it runs by itself; then answer the questions on the screen with Y or N",
            f"fivemforge probe read (the log of this PC), or fivemforge probe read <server>/resources/{n}/result.json"]


# ---- through forge-live ----------------------------------------------------------------------------------------------------------


def drive(server: Path, source, player: int | None = None, pictures: Path | None = None) -> tuple[Path, dict]:
    """Load every asset of a resource in the game of a player on a running test server, one question at a time."""
    res, entries, notes = found(source)
    if (server / "resources").resolve() not in res.path.resolve().parents:
        raise ForgeError(f"{res.name} is not in the resources of {server.name}", "copy it there first, or put the probe into a copy",
                         next=f"fivemforge probe make {quote(source)} --out {res.name}_probe")
    state = live.call(server, "lua", {"code": f"return GetResourceState({content.lua(res.name)})"})["values"][0]
    if state != "started":
        seen = live.restart(server, res.name)
        if seen["state"] != "started":
            raise ForgeError(
                f"{res.name} does not start: it is {seen['state']}",
                "read what the server says about it",
                next=f"fivemforge server logs {quote(server)}",
            )
        notes.append("the resource was started just now; what the game reads when a player joins (weapons, peds, clothing) needs a reconnect first")
    result = {
        "resource": res.name,
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "finished": False,
        "steps": [],
        **({"left_out": notes} if notes else {}),
    }
    where = live.call(server, "where", {"player": player})
    result.update(game="gta5", build=where["build"])
    shots = []
    for e in entries:
        seconds = 90 + 3 * int(e.get("count", 0))
        try:
            result["steps"] += live.call(server, "probe", {"player": player, "entry": e, "seconds": seconds}, timeout=seconds + 30)["steps"]
            if pictures and "look" in e and live.call(server, "show", {"player": player, "entry": e, "seconds": 30}, timeout=60)["shown"]:
                f = Path(pictures) / re.sub(r"[^\w@+-]+", "_", f"{len(shots) + 1:02}_{e['kind']}_{e['name']}.jpg")
                live.shot(server, player, f, 1280)
                shots.append(str(f))
        except ForgeError as err:
            result.update(during={"kind": e["kind"], "name": e["name"]}, reason=str(err))
            break
    else:
        result["finished"] = True
        live.call(server, "probe", {"player": player, "leave": True, "seconds": 30}, timeout=60)
    if shots:
        result["pictures"] = shots
    file = state_dir(server) / "probe" / f"{res.name}.json"
    save_json(file, result, indent=1)
    return file, result


# ---- reading a result ------------------------------------------------------------------------------------------------------------

LINE = re.compile(r"PROBE\|([^|]*)\|([^|]*)\|([^|]*)\|(ok|FAIL)\|(.*)$")

# (kind or "", step, what a failure means, what to do); the first row that fits counts. {name} and {value} are filled in.
WHY = [
    ("", r"^script$", "the probe itself stopped: {value}", "report it together with this line"),
    (
        "",
        r"^the game went away",
        "the game crashed or left while this was loading ({value}); it was left out after that",
        "this file is the suspect: test it alone (`fivemforge probe make` on a resource with only it), and `fivemforge asset info` on the file",
    ),
    ("", r"^person:", "you said no", "say what was wrong in your own words; the guide of the type has a table of faults and causes"),
    (
        "weapon",
        r"^weapon known",
        "the game does not know the weapon: weapons.meta did not load",
        "weapon data is read when a player joins: reconnect, then look for `failed loading` in the log. `fivemforge weapon check` reads the files",
    ),
    (
        "weapon",
        r"^ped has it",
        "the ped did not take the weapon although the game knows it",
        "an anticheat or a weapon script on the server takes it away again; test on a server without them",
    ),
    (
        "weapon",
        r"^visible",
        "the model of the weapon never appeared in the hand",
        "the model name in weapons.meta, weaponarchetypes.meta and stream/ have to be the same",
    ),
    (
        "weapon",
        r"^damage",
        "the game uses {value}, the file says something else",
        "another weapons.meta with this name loaded later, or a damage modifier is set by a script",
    ),
    ("weapon", r"^takes", "the component does not fit this weapon", "it needs an attach point in weapons.meta and an entry in weaponcomponents.meta"),
    (
        "placed",
        r"^the map loads",
        "the game never loaded the map at this place",
        "the .ymap is not in stream/, its extents do not hold the entity, or this_is_a_map is missing",
    ),
    (
        "placed|prop",
        r"^model known",
        "the game does not know the model",
        "its .ytyp did not load: data_file 'DLC_ITYP_REQUEST' for it, or the name in the .ytyp differs from the file",
    ),
    ("car", r"^model known", "the game does not know the model", "vehicles.meta did not load, or has another modelName than the .yft"),
    (
        "ped",
        r"^model known",
        "the game does not know the ped",
        "peds.meta is read when a player joins: reconnect; then check the data_file 'PED_METADATA_FILE' line",
    ),
    (
        "car",
        r"^handling",
        "the game drives it with {value} kg, not with the value of its file (the Adder has 1800)",
        "handlingId in vehicles.meta and handlingName in handling.meta have to be the same, and handling.meta needs its data_file line",
    ),
    ("car", r"^seats", "it has {value} seats", "the layout in vehicles.meta and the seat bones of the model do not fit together"),
    ("car", r"^has a name", "there is no text for its gameName", "AddTextEntry('<gameName>', '<name>') in a client script"),
    (
        "car",
        r"^tuning",
        "the game finds {value} parts",
        "modKit in carvariations.meta and carcols.meta: the kit id is taken by another car, or a part model is not in stream/",
    ),
    ("car", r"^stands", "it fell through the ground or hangs in the air", "no collision in the model, or wheel bones at the wrong height"),
    ("car", r"^rolls", "it does not roll as a car does: {value}", "its collision touches the ground, or the wheels stick in the body"),
    ("prop", r"^comes to rest", "it fell through the ground or hangs in the air ({value})", "its collision is open or too thin: build it again with --collision convex"),
    ("prop", r"^moves", "it stands like a rock ({value})", "the .ytyp needs the flag for dynamic things: fivemforge map prop <file> --dynamic"),
    ("interior", r"^outside is", "the game puts the street before the door into the room", "the shell reaches too far out: the room has to end at the wall"),
    ("interior", r"^walked", "somebody who walks to the door does not get in ({value})",
     "the wall of the game still has its collision there, a leaf is locked, or there is a step: `fivemforge map check`"),
    ("interior", r"^is inside", "behind the door the game still says street", "the portal of the door is turned the wrong way, or stands beside the opening"),
    ("radio", r"^a car", "the car to listen in never came", "nothing to do with the station: run it again"),
    ("radio", r"^(the station|it is still)", "the car does not play this station",
     "AUDIO_GAMEDATA and AUDIO_SOUNDDATA name <file>.dat without .rel, and the player has to join after the resource started"),
    ("radio", r"^has a name", "there is no text for the station", "AddTextEntry('<station>', '<name>') in a client script; `audio radio` writes it"),
    ("page", r"^the page answers", "the page did not load", "look for red lines of the page in F8; `files` has to list it"),
    ("page", r"^(browser|covers|loads its|sees)", "the page works only in part: {value}", "an old client, or another page that lies over the whole screen"),
    ("prop", r"^has a size", "the game reads a size of zero", "the .ytyp has empty bounds; build it again"),
    (
        "prop",
        r"^is solid",
        "the .ytyp promises collision and the game finds none",
        "the collision is not embedded in the model, and there is no .ybn of its name",
    ),
    ("ped", r"^stands", "it fell through the ground", "the skeleton of the .yft is damaged or from another edition"),
    (
        "interior",
        r"^interior exists",
        "there is no interior at this place",
        "the .ymap needs the entry as CMloInstanceDef and contentFlags with 8, and the .ytyp has to load before it",
    ),
    ("interior", r"^interior ready", "it never finished loading", "one of its models or its collision is missing or broken"),
    ("interior", r"^(rooms|portals)$", "the game counts {value}, the .ytyp has another number", "another resource has an interior of the same name"),
    (
        "interior",
        r"^floor|^did not fall",
        "there is nothing to stand on",
        "the .ybn of the interior is missing or lies somewhere else than the shell",
    ),
    (
        "interior",
        r"^player is in",
        "the game puts the player into another room ({value})",
        "the room numbers in the collision or the portals are wrong: `fivemforge map check`",
    ),
    (
        "clothing",
        r"^pieces",
        "the game finds {value} pieces in this collection",
        "clothing is read when a player joins: reconnect; then the .meta with SHOP_PED_APPAREL_META_FILE "
        "and the .ymt have to name the same collection",
    ),
    (
        "clothing",
        r"^piece",
        "a model or texture of this piece never arrived",
        "its file name does not fit collection, slot and number: `fivemforge clothing check`",
    ),
    ("clothing", r"^the other", "three pieces failed, so the rest was not tried", "repair those first"),
    (
        "tattoo",
        r"^picture",
        "the texture file of the tattoo never loaded",
        "txdHash in the overlay file and the name of the .ytd have to be the same",
    ),
    ("sound", r"^bank", "the sound bank never loaded", "AUDIO_WAVEPACK names the folder, the .awc lies in it, and `files` lists it"),
    (
        "sound",
        r"^plays",
        "the sound was over at once: the game does not know this name in this set",
        "AUDIO_SOUNDDATA names <file>.dat while the file is <file>.dat54.rel",
    ),
    ("anim", r"^dictionary known", "the game does not know the dictionary", "the .ycd is not in stream/, or has another name"),
    ("anim", r"^clip", "the dictionary has no such clip", "clip names are inside the file: `fivemforge anim info`"),
    ("anim", r"^plays", "the clip did not start", "it is no clip for a ped, or another script stopped it"),
    ("effect", r"(burns|starts)$", "the asset has no such effect", "effect names are inside the file: `fivemforge particle info`"),
    ("texture", r"^picture", "the dictionary has no such picture", "`fivemforge asset info` lists what is in the file"),
    (
        "",
        r"loaded$|^spawns$",
        "the file never finished loading",
        "it is broken, made for the other edition, or needs a texture dictionary that is not there: `fivemforge asset check`",
    ),
    ("", r"^is a (vehicle|ped)$", "the model is of another kind", "another resource or the game has a model of the same name"),
]


def why(step: dict) -> dict:
    for kinds, pattern, means, fix in WHY:
        if (not kinds or step["kind"] in kinds.split("|")) and re.search(pattern, step["step"]):
            return {"means": means.format(name=step["name"], value=step.get("value") or "nothing"), "fix": fix}
    return {}


def from_log(lines: list[str]) -> dict:
    """The last run of a probe in the log of a client."""
    out: dict = {"finished": False, "steps": []}
    at, start = None, None
    for i, raw in enumerate(lines):
        m = LINE.search(logs.strip(raw))
        if not m:
            continue
        kind, name, step, ok, value = m.groups()
        if step == "started":
            words = value.split()
            out, at, start = {"finished": False, "steps": [], "resource": words[0] if words else ""}, None, i
            if len(words) >= 3 and words[2].isdigit():
                out.update(game=words[1], build=int(words[2]))
            if len(words) == 4 and words[3].count("/") == 2:
                out["about"] = dict(zip(("what", "forge", "edition"), words[3].split("/")))
        elif kind == "-":
            out["finished"] = out["finished"] or step == "finished"
            out["measured"] = True
        elif step in ("begin", "end"):
            at = {"kind": kind, "name": name} if step == "begin" else None
        else:
            out["steps"].append({"kind": kind, "name": name, "step": step, "ok": ok == "ok", **({"value": value} if value else {})})
    if start is None and not out["steps"]:
        return {}
    if at:
        out["during"] = at
    said = logs.problems([x for x in lines[start or 0:] if "PROBE|" not in x], 10)
    if said["items"]:
        out["log"] = said["items"]
    return out


def load(path) -> tuple[Path, dict]:
    """A result.json, a client log, a resource with a result in it, or without a path the newest log of this PC."""
    if path is None:
        file = live.client_log()
        if not file:
            raise ForgeError("no log of a FiveM client from the last 15 minutes on this PC", "give the result.json of the test server, or a log",
                             next="fivemforge probe read <server>/resources/<name>/result.json")
    else:
        file = Path(path)
        if file.is_dir():
            file = file / "result.json"
    if not file.is_file():
        raise ForgeError(
            f"no result in {file}",
            "the probe writes it when the assets are measured; without a server the result is in the log of the client",
            next="fivemforge probe read",
        )
    if file.suffix.lower() == ".json":
        base = file.parent
        try:
            d = load_json(file)
        except ValueError as e:
            raise ForgeError(f"{file.name} is not readable as JSON: {e}", "run the probe again; it writes the file anew") from None
        if (
            not isinstance(d, dict)
            or not isinstance(d.get("steps"), list)
            or not all(isinstance(s, dict) and {"kind", "name", "step"} <= set(s) for s in d["steps"])
        ):
            raise ForgeError(f"{file.name} is no result of the probe", "it is called result.json and lies in the resource that has the probe")
        d["pictures"] = [{**p, "file": str(base / Path(p["file"]).name if (base / Path(p["file"]).name).is_file() else base / "pictures" / Path(p["file"]).name)}
                         if isinstance(p, dict) and isinstance(p.get("file"), str) else str(p) for p in d.get("pictures") or []]
        return file, d
    d = from_log(read_text(file).splitlines())
    if not d:
        raise ForgeError(
            f"no probe ran in {file.name}", "start the resource with the probe in the game first", next="fivemforge probe golden --out forge_golden"
        )
    return file, d


def read(d: dict, full: bool = False) -> dict:
    """The result in words: what failed, why, and what to do."""
    rows: dict[tuple, list] = {}
    for s in d["steps"]:
        rows.setdefault((s["kind"], s["name"]), []).append(s)
    bad = [
        {
            "asset": f"{s['kind']} {s['name']}",
            "step": short(s["step"], 160),
            **({"value": short(str(s["value"]), 200)} if s.get("value") else {}),
            **why(s),
        }
        for s in d["steps"]
        if not s.get("ok")
    ]
    during = d.get("during")
    asked = [s for s in d["steps"] if s["step"].startswith("person:")]
    out: dict = {"ok": bool(rows) and not bad and not during and bool(d.get("finished") or d.get("measured")), "resource": d.get("resource", "")}
    if d.get("build"):
        out["game"] = f"{d.get('game', 'gta5')} build {d['build']}"
    out["assets"] = {"tested": len(rows), "failed": len({b["asset"] for b in bad}), "steps": len(d["steps"])}
    if during:
        out["stopped_at"] = {
            "asset": f"{during['kind']} {during['name']}",
            **({"reason": short(str(d["reason"]), 300)} if d.get("reason") else {}),
            "means": "the game went away or stopped answering while it loaded this asset: that file is the first suspect",
            "fix": "take it out of the resource and run the probe again; if the rest passes, that file is broken: `fivemforge asset check`",
        }
    elif not d.get("finished") and not d.get("measured"):
        out["note"] = "the run is not at its end yet, or the game was closed"
    if bad:
        out["failed"] = bad if full else bad[:12]
        if len(bad) > len(out["failed"]):
            out["failed_not_shown"] = f"{len(bad) - 12} more: --full"
    out["person"] = (
        {"yes": sum(bool(s["ok"]) for s in asked), "no": sum(not s["ok"] for s in asked)}
        if asked
        else "nobody answered the questions yet: /probe look in the game"
    )
    measured = {f"{k} {n}": "; ".join(f"{s['step']} {s['value']}" for s in steps if s.get("value") and s.get("ok")) for (k, n), steps in rows.items()}
    shown = {k: short(v, 1000 if full else 240) for k, v in list(measured.items())[: None if full else 14] if v}
    if shown:
        out["measured"] = shown
    if d.get("log"):
        out["log"] = d["log"][:6]
    if d.get("pictures"):
        out["look_at"] = [p if isinstance(p, str) else p["file"] for p in d["pictures"]][: None if full else 20]
    if d.get("left_out"):
        out["left_out"] = d["left_out"][:20]
    return out


def report(d: dict, out: Path, force: bool = False) -> str:
    """The result as a page: what was measured, what a person said, a picture of every asset that has one."""
    from . import sheet

    said = read(d, full=True)
    rows: dict[tuple, list] = {}
    for s in d["steps"]:
        rows.setdefault((s["kind"], s["name"]), []).append(s)
    parts = [sheet.tiles([(len(rows), "assets"), (said["assets"]["steps"], "measurements and answers"), (said["assets"]["failed"], "assets with a fault"),
                          (said.get("game", "unknown"), "the game")])]
    if said.get("stopped_at"):
        parts.append(sheet.section("The game went away", sheet.words([f"{said['stopped_at']['asset']}: {said['stopped_at'].get('reason', '')}", said["stopped_at"]["fix"]])))
    if said.get("failed"):
        parts.append(sheet.section("What failed", sheet.table(["asset", "step", "the game said", "it means", "do"], [[b["asset"], b["step"], b.get("value", ""), b.get("means", ""), b.get("fix", "")] for b in said["failed"]])))
    folder = sheet.mine(out, "report.html", force)
    shown = []
    for p in d.get("pictures") or []:
        file, text = (Path(p), Path(p).stem) if isinstance(p, str) else (Path(p["file"]), f"{p['kind']} {p['name']}")
        if file.is_file():
            shutil.copy2(file, folder / file.name)
            shown.append((file.name, text))
    if shown:
        parts.append(sheet.section("Seen by the game's own camera", sheet.shots(shown)))
    parts.append(sheet.section("Everything that was measured", sheet.table(["asset", "step", "", "the game said"], [
        [f"{k} {n}", s["step"], "ok" if s["ok"] else "FAILED", s.get("value") or ""] for (k, n), steps in rows.items() for s in steps], 3000)))
    title = f"{d.get('resource', 'A resource')} in the game"
    return sheet.save(folder / "report.html", sheet.page(title, f"Measured by the game itself {str(d.get('at', ''))[:16].replace('T', ' ')}. What a person answered begins with "person".", parts))


def servers_ready(server: Path) -> None:
    if process.state(server).get("phase") != "ready":
        raise ForgeError(
            f"the server in {server} is not running", "start it, join it, then run the probe", next=f"fivemforge server start {quote(server)}"
        )
