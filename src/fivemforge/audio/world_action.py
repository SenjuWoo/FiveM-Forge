"""`audio room`, `zone`, `emitter`, `siren`, `play` and `extract`: the answers of the command. The work is in rooms.py, places.py, sirens.py, extract.py."""
from __future__ import annotations

import re
from pathlib import Path

from .. import reload
from ..resources import Resource
from ..util import ForgeError, clip, shell_word
from . import bank, check, packs

STATION = re.compile(r"RADIO_\w+", re.I)


def run(a) -> dict:
    return {"room": _room, "zone": _place, "emitter": _place, "siren": _siren, "play": _play, "extract": _extract}[a.action](a)


# ---- what is typed ------------------------------------------------------------------------------------------------------------

def _numbers(text: str, option: str, count: int, example: str) -> tuple[float, ...]:
    """x,y,z in any of the ways coordinates are copied: vector3(1.0, 2.0, 3.0), 1 2 3, 80x60x20."""
    found = re.findall(r"-?\d+(?:\.\d+)?", re.sub(r"vec(?:tor)?[234]", "", text).replace("x", " "))
    if len(found) < count:
        raise ForgeError(f"{option} {text!r} needs {count} numbers", f"for example {option} {example}")
    return tuple(float(v) for v in found[:count])


def _pair(text: str, option: str, example: str) -> tuple[float, float]:
    found = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(?:[-,: ]|to|bis|a)\s*(\d+(?:\.\d+)?)\s*", text)
    if not found:
        raise ForgeError(f"cannot read {option} {text!r}", f"two numbers, for example {option} {example}")
    return float(found[1]), float(found[2])


# ---- a sound at a place -------------------------------------------------------------------------------------------------------

def _place(a) -> dict:
    from . import places
    folder, files = Path(a.what[0]), a.what[1:]
    if a.remove:
        name = a.name or (files[0] if len(files) == 1 else None)
        if not name:
            raise ForgeError("which place?", f"it has {', '.join(places.listed(folder)) or 'none'}", next=f"fivemforge audio {a.action} {shell_word(folder)} --name <name> --remove")
        return {"resource": str(folder), **places.drop(folder, name), "next": f"fivemforge check {shell_word(folder)}"}
    station = a.station or next((f for f in files if STATION.fullmatch(f)), None)
    if station:
        at = a.at or "x,y,z"
        raise ForgeError(f"a radio station at a place is started by a script: {station}", "the game has one speaker that scripts may place; the template puts it at the nearest of your places",
                         next=f"fivemforge new speakers my_speakers --set station={station.upper()} --set \"at={at}\"")
    if not files:
        have = places.listed(folder)
        if have:
            rows = [{"name": n, "is": "zone" if "size" in p else "emitter", "at": p["at"], **{k: p[k] for k in ("size", "turn", "distance", "every", "hours", "volume") if p.get(k)}, "sounds": list(p["sounds"])} for n, p in have.items()]
            return {"ok": True, "resource": str(folder), "places": clip(rows, 10**6 if a.full else 30, "--full"), "next": f"fivemforge audio check {shell_word(folder)}"}
        raise ForgeError("which sounds?", "sound files after the resource: hum_loop.wav never stops, gull_1.wav and gull_2.wav are takes of one sound",
                         next=f"fivemforge audio {a.action} {shell_word(folder)} hum_loop.wav --at x,y,z")
    if not a.at:
        raise ForgeError("where?", "add --at x,y,z: stand there and take your coordinates from your admin menu or `coords`", next=f"fivemforge audio {a.action} {shell_word(folder)} {shell_word(files[0])} --at 25.7,-1347.3,29.5")
    if a.action == "zone" and not a.size:
        raise ForgeError("how large is the zone?", "add --size length,width,height in metres, for example --size 80,60,20; for one point: audio emitter")
    at = _numbers(a.at, "--at", 3, "25.7,-1347.3,29.5")
    size = _numbers(a.size, "--size", 3, "80,60,20") if a.action == "zone" else None
    name = a.name or re.sub(r"(?:_loop|_?\d)+$", "", Path(files[0]).stem) or a.action
    made = places.put(folder, name, [Path(f) for f in files], at, size, None if size else a.distance or 20.0, a.turn or 0.0,
                      _pair(a.every, "--every", "20-60") if a.every else None, _pair(a.hours, "--hours", "21-5") if a.hours else None, lufs=a.loudness, plain=a.pcm)
    warnings = [f"{n}: {w}" for n, r in made["sounds"].items() for w in r.pop("warnings", [])] + bank.hiss(made["noise_db"], "--pcm stores it without")
    point = a.action == "emitter"
    return {"resource": str(folder), **made, **({"warnings": warnings} if warnings else {}), "server_cfg": f"ensure {folder.name}",
            "try_in_game": [f"go to {', '.join(f'{v:g}' for v in at)}: " + (f"it is heard from about {a.distance or 20:g} metres and gets louder" if point else "inside the box the sounds play, outside they fade"),
                            "restart the game client once after the first start of the resource: game settings are read when it loads"],
            "next": [f"fivemforge check {shell_word(folder)}", f"fivemforge audio {a.action} {shell_word(folder)}"], **reload.note("audio"),
            "not_tested": "the files hold what the game's own zones hold and every link was read back; that it is heard, and how loud, only the game shows"}


# ---- rooms --------------------------------------------------------------------------------------------------------------------

def _room(a) -> dict:
    from . import rooms
    folder = Path(a.what[0])
    each = {}
    for pair in (p for v in a.values for p in v.split(",") if p.strip()):
        name, eq, kind = pair.partition("=")
        if not eq:
            raise ForgeError(f"cannot read {pair!r}", "write room=kind, for example --set bar=hall")
        each[name.strip()] = kind.strip().lower()
    made = rooms.room(folder, a.like.lower() if a.like else None, each)
    ways, warnings = made.pop("ways"), []
    if made["kept"]:
        warnings.append(f"{', '.join(made['kept'])} was there and stays: it was not made by the forge")
    if made["no_place"]:
        warnings.append(f"no .ymap here places {', '.join(made['no_place'])}, so it has echo but no file for the way through its doors")
    if any(w["doorways"] == 0 for w in ways):
        warnings.append("the interior has no portals: sound cannot find a way out of a room")
    rows = made.pop("rooms")
    return {"resource": str(folder), "interiors": made["interiors"], "rooms": clip(rows, 10**6 if a.full else 24, "--full"), "sound_ways": ways, "files": made["files"],
            **({"warnings": warnings} if warnings else {}), "kinds": {k: v[2] for k, v in rooms.KINDS.items()}, "change": f"fivemforge audio room {shell_word(folder)} --set {shell_word(rows[0]['room'])}=hall" if rows else "",
            "again_when": "the interior is moved, renamed, or gets other rooms or doors; check says so",
            "try_in_game": ["shoot or shout inside: small rooms answer short and hard, halls long", "play a sound in one room and walk to the next: it gets dull behind a closed door and clear when it opens"],
            "next": [f"fivemforge check {shell_word(folder)}", f"fivemforge audio check {shell_word(folder)}"], **reload.note("map"),
            "not_tested": "names, numbers and paths were read back; how it sounds only the game shows"}


# ---- a siren ------------------------------------------------------------------------------------------------------------------

def _siren(a) -> dict:
    from . import sirens
    folder, *files = a.what
    if not files:
        raise ForgeError("which sound files?", "; ".join(f"{k}.wav: {v[1]}" for k, v in sirens.TONES.items()), next=f"fivemforge audio siren {shell_word(folder)} slow.wav fast.wav horn.wav")
    made = sirens.siren(Path(folder), a.car, [Path(f) for f in files], a.like, a.loudness if a.loudness is not None else -12.0, a.pcm)
    warnings = [f"{n}: {w}" for n, r in made["tones"].items() for w in r.pop("warnings", [])] + bank.hiss(made["noise_db"], "--pcm stores it without")
    return {"resource": str(folder), **made, **({"warnings": warnings} if warnings else {}),
            "try_in_game": ["lights on, then the siren key: slow is heard", "hold the horn while the siren runs: fast", "a second player stands 100 metres away and hears it too"],
            "scripts": "a siren script plays them by name: PlaySoundFromEntity(id, 'slow', vehicle, '" + made["set"] + "', false, 0)",
            "next": [f"fivemforge check {shell_word(folder)}", f"fivemforge audio check {shell_word(folder)}"], **reload.note("vehicle"),
            "not_tested": "every link was read back; which key plays which tone is the game's rule for its own police cars and was not heard"}


# ---- from a script ------------------------------------------------------------------------------------------------------------

def _play(a) -> dict:
    """Three lines for a script, for whatever somebody wants to hear."""
    from .. import data
    thing = a.what[0]
    if re.match(r"https?://", thing):
        return {"ok": True, "is": "a stream or file on the web: a page plays it, the game cannot", "lines": ["exports['my_radio']:setSpeaker('shop', 'night')     -- names of a speaker and a station in its config; false is off", "exports['my_radio']:setVehicle(vehicle, 'night')"],
                "where": "in a server script", "needs": "the radio template; the address goes into a station of its config, never into the script", "next": "fivemforge new radio my_radio"}
    if STATION.fullmatch(thing):
        name = thing.upper()
        return {"ok": True, "is": "a station of the radio wheel at a place, the same for everyone near",
                "lines": [f"local id = exports['my_speakers']:play('{name}', vector3(25.7, -1347.3, 29.5), 'prop_boombox_01')",
                          "exports['my_speakers']:tune(id, 'RADIO_01_CLASS_ROCK')", "exports['my_speakers']:stop(id)"], "where": "in a server script",
                "in_a_car": f"SetVehRadioStation(vehicle, '{name}')  -- client script of the driver",
                "needs": "the speakers template: a radio in a shop, a club with a DJ or a music box (--set place=shop, club or box)",
                "next": f"fivemforge new speakers my_speakers --set station={name} --set place=box"}
    path = Path(thing)
    if path.is_dir() and packs.note(path).get("sounds"):
        name = path.name
        rows = re.findall(r"^    (?:\['?\"?)?([a-z0-9_]+)(?:'?\"?\])? = \{.*loop = (true|false)", (path / "data/sounds.lua").read_text(encoding="utf-8"), re.M)
        picked = next((n for n, loop in rows if len(a.what) > 1 and n == a.what[1]), None) or next((n for n, _ in rows), "")
        loop = dict(rows).get(picked) == "true"
        lines = ([f"local id = exports['{name}']:loopAt('{picked}', coords)", f"local id = exports['{name}']:loopOn('{picked}', entity)", f"exports['{name}']:stop(id)"] if loop else
                 [f"exports['{name}']:playAt('{picked}', coords)      -- everyone near", f"exports['{name}']:playOn('{picked}', entity)      -- and it follows", f"exports['{name}']:playFor('{picked}', source)     -- one player"])
        return {"ok": True, "sound": picked, "lines": lines, "where": "in a server script; add dependency '" + name + "' to its fxmanifest.lua", "has": [n for n, _ in rows][:40], "next": f"fivemforge test {shell_word(path)}"}
    if path.exists():
        from . import wave
        files = [path] if path.is_file() else [p for p in sorted(path.iterdir()) if p.suffix.lower() in wave.FORMATS]
        if not files:
            raise ForgeError(f"{path} has no sound files and is no sound resource", "wav, mp3, ogg or flac files", next=f"fivemforge audio scan {shell_word(path)}")
        length = wave.read(max(files, key=lambda f: f.stat().st_size))[0].seconds
        if length > 80:
            return {"ok": True, "is": f"a long track ({length:.0f} s): it plays as a radio station, in cars and from speakers", "next": [f"fivemforge audio radio new resources/my_radio {shell_word(path)} --label \"My FM\"", "fivemforge new speakers my_speakers --set station=RADIO_MY_RADIO"]}
        name = re.sub(r"(_loop|_\d+)+$", "", files[0].stem.lower())
        return {"ok": True, "is": "a short sound: a resource plays it for everyone near", "lines": [f"exports['my_sounds']:playAt('{name}', coords)", f"exports['my_sounds']:playOn('{name}', entity)", f"exports['my_sounds']:playFor('{name}', source)"],
                "where": "in a server script, after the resource is made", "next": f"fivemforge audio sounds {shell_word(path)} --out resources/my_sounds"}
    rows = [r for r in data.table("sounds").rows if r[0].lower() == thing.lower() and (len(a.what) < 2 or r[1].lower() == a.what[1].lower())]
    if rows:
        name, group = rows[0]
        return {"ok": True, "is": "a sound of the game", "lines": [f"PlaySoundFrontend(-1, '{name}', '{group}', true)", f"PlaySoundFromEntity(-1, '{name}', entity, '{group}', false, 0)",
                                                                   f"PlaySoundFromCoord(-1, '{name}', coords.x, coords.y, coords.z, '{group}', false, 0, false)"], "where": "in a client script; only this player hears it",
                **({"other_sets": [r[1] for r in rows[1:12]]} if len(rows) > 1 else {}), "next": f"fivemforge audio extract {shell_word(name)} {shell_word(group)} --out wav"}
    raise ForgeError(f"nothing called {thing!r}", "a sound file or folder, a resource made by audio sounds, a station (RADIO_...), a web address, or a sound of the game", next=f"fivemforge data sounds {shell_word(thing)}")


# ---- out of the files ---------------------------------------------------------------------------------------------------------

def _extract(a) -> dict:
    from . import extract
    if not a.out:
        raise ForgeError("where should the .wav files go?", "add --out with a folder", next=f"fivemforge audio extract {' '.join(map(shell_word, a.what))} --out wav")
    out, first = Path(a.out), Path(a.what[0])
    if out.is_file():
        raise ForgeError(f"{out} is a file", "--out takes a folder")
    if first.suffix.lower() == ".awc" and first.is_file():
        made = extract.bank_of(first, out, a.force)
    elif first.is_dir():
        banks = sorted(first.rglob("*.awc"))
        if not banks:
            raise ForgeError(f"{first} has no .awc", "the sounds of a page are ordinary files already", next=f"fivemforge audio scan {shell_word(first)}")
        words = check.words(Resource(first))
        rows = [extract.bank_of(b, out / b.stem if len(banks) > 1 else out, a.force, words) for b in banks[:40]]
        made = {"count": sum(r["count"] for r in rows), "banks": rows, **({"not_done": f"{len(banks) - 40} more banks: name them one by one"} if len(banks) > 40 else {})}
    elif len(a.what) == 2:
        made = extract.script_sound(a.what[0], a.what[1], out, a.force)
    else:
        made = extract.game_bank(a.what[0], out, a.force)
    for rows in ([made] if "sounds" in made else made.get("banks", [])):
        rows["sounds"] = clip(rows["sounds"], 10**6 if a.full else 20, "--full; all files are written")
    return {"ok": True, "folder": str(out), **made, "next": [f"fivemforge audio edit {shell_word(out)}/<file>.wav --do \"pitch -2\" --out new.wav", f"fivemforge audio sounds {shell_word(out)} --out resources/my_sounds"]}
