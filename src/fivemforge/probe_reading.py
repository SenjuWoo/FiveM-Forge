"""What a run of the probe in the game means: its result or the log of the client read, explained in words, and as a page.

A result: {resource, game, build, finished, during?, reason?, steps: [{kind, name, step, ok, value?}]}; it is made by live/forge-live/probe.lua.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from .server import live, logs
from .util import ForgeError, load_json, read_text, short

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
    return sheet.save(folder / "report.html", sheet.page(title, f"Measured by the game itself {str(d.get('at', ''))[:16].replace('T', ' ')}. What a person answered begins with the word person.", parts))
