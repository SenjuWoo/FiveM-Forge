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
from .server import live, process, quote, state_dir
from .util import PKG, ForgeError, read_text, save_json, write_text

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


def peds_in(res: Resource, used: set) -> tuple[list, list]:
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
    for find in (_maps, _cars, peds_in, _clothes, _tattoos, _weapons, _sounds, _radio, _anims, _effects, _textures):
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
    if res.manifest.values("data_file"):
        notes.append("localGame does not find the files of data_file (it reads <name>peds.meta for <name>/peds.meta), so add-on peds and cars stay unknown there; use a test server")
    return {"resource": str(out), "assets": count(entries), **({"left_out": notes[:12]} if notes else {}), "do": steps(out)}


def steps(folder: Path) -> list[str]:
    """How a person starts it."""
    n = folder.resolve().name
    return [f"on a test server with up to 10 slots: copy it to resources/, ensure {n}, join. The sure way; fivemforge preflight start makes such a server",
            f"without a server and without a key (Legacy, only what lies in stream/): copy {quote(folder)} to FiveM.app/usermaps/resources/{n}, start "
            f"FiveM.exe +set moo 31337 (localGame needs developer mode), wait for the menu, F8, localGame {n}. A model that is known and does not load: start the game again",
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


def servers_ready(server: Path) -> None:
    if process.state(server).get("phase") != "ready":
        raise ForgeError(
            f"the server in {server} is not running", "start it, join it, then run the probe", next=f"fivemforge server start {quote(server)}"
        )
