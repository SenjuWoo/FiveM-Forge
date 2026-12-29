"""Resources made of sounds: effects for scripts, the shot of an add-on gun, an engine from loops.

    sounds(files, dest, settings)       a resource with banks, a sound set, server exports and specs
    gun(folder, weapon, files)          own shot sounds inside an existing weapon resource
    engine(files, dest, like)           a sound resource whose name goes into audioNameHash of a vehicle

File names say what a file is: bell.wav, step_1.wav + step_2.wav (takes of one sound), hum_loop.wav (a loop).
"""
from __future__ import annotations

import re
from pathlib import Path

from .. import scaffold
from ..resources import Resource
from ..util import TEMPLATES, ForgeError, load_json, read_text, save_json, write_bytes, write_text
from ..weapons import stats
from ..weapons.pack import Pack, lua_string
from . import bank, base, wave
from .bank import Entry

LOUDNESS = -16.0
PICTURE = ".forge/waveforms.png"
OPTIONS = {"distance": (1.0, 1000.0), "near": (0.0, 255.0), "volume": (-60.0, 12.0), "pitch": (0.0, 12.0)}


def collect(paths: list[Path]) -> dict[str, dict]:
    """{sound: {"files": [...], "loop": bool}} from files and folders."""
    found: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            found += sorted(f for f in p.rglob("*") if f.suffix.lower() in wave.FORMATS)
        elif p.suffix.lower() in wave.FORMATS and p.is_file():
            found.append(p)
        else:
            raise ForgeError(f"{p} is neither a sound file nor a folder", f"sound files are {', '.join(wave.FORMATS)}")
    if not found:
        raise ForgeError("no sound file there", f"looked for {', '.join(wave.FORMATS)}")
    out: dict[str, dict] = {}
    for f in found:
        stem, loop = f.stem, False
        m = re.fullmatch(r"(.+?)[ _-]+loop", stem, re.I)
        if m:
            stem, loop = m[1], True
        else:
            stem = re.sub(r"(?<=\D)[ _-]+\(?\d{1,2}\)?$", "", stem) or stem
        row = out.setdefault(bank.ident(stem), {"files": [], "loop": loop})
        if row["loop"] != loop or loop and row["files"]:
            raise ForgeError(f"{f.name}: {bank.ident(stem)} exists as a loop and as another file", "give the files different names")
        row["files"].append(f)
    return out


def prepare(f: Path, loop: bool, lufs: float) -> tuple[wave.Sound, dict]:
    """A sample ready for a bank and what was found and done on the way."""
    s, was = wave.read(f)
    now = wave.stats(s)
    said, warn = {"file": f.name, "seconds": now["seconds"]}, []
    if now["clipped"] > 20:
        warn.append(f"{now['clipped']} samples are clipped in the source: it was recorded too loud")
    if not loop and (now["silence_start_ms"] > 15 or now["silence_end_ms"] > 200):
        s = wave.trimmed(s, now)
        said["trimmed_ms"] = [max(0, now["silence_start_ms"] - 5), max(0, now["silence_end_ms"] - 30)]
        now = wave.stats(s)
    if loop:
        jump = wave.seam(s)
        s = s if was.get("loops") else wave.looped(s)  # a file that says it is a loop is one already
        said["loop_step"] = [jump, wave.seam(s)]
    s, db = wave.normalise(s, lufs, now)
    said.update(seconds=round(s.seconds, 3), was=f"{was.get('channels', '?')} ch, {was['rate']} Hz" if was else f.suffix[1:], lufs=[now["lufs"], round(now["lufs"] + db, 1)], gain_db=db)
    if now["lufs"] + db < lufs - 3:
        warn.append(f"stays {lufs - now['lufs'] - db:.0f} dB quieter than the others: its peaks leave no room; compress it, or add volume")
    if warn:
        said["warnings"] = warn
    return s, said


# ---- effects for scripts --------------------------------------------------------------------------------------------------

def _check_name(name: str) -> str:
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,31}", name):
        raise ForgeError(f"{name!r} cannot be the name of a sound resource", "3 to 32 characters: a-z, 0-9 and _, starting with a letter")
    return name


def note(folder: Path) -> dict:
    p = folder / ".fivemforge.json"
    try:
        return load_json(p) if p.is_file() else {}
    except ValueError:
        return {}


def sounds(files: list[Path], dest: Path, every: dict, each: dict[str, dict], lufs: float = LOUDNESS, force: bool = False, plain: bool = False) -> dict:
    """Make the resource, or renew the sounds of one made before; scripts that were edited stay as they are."""
    name = _check_name(dest.name)
    made = note(dest).get("sounds") if dest.is_dir() else None
    if dest.exists() and any(dest.iterdir()) and made is None and not force:
        raise ForgeError(f"{dest} exists and is not a sound resource of the forge", "choose another name, or add --force to write into it")
    rows = collect(files)
    lost = [n for n in each if n not in rows]
    if lost:
        raise ForgeError(f"there is no sound {', '.join(lost)}", f"the files give {', '.join(sorted(rows)[:30])}")
    entries, said, pictures, kept = {}, {}, [], {}
    for n, row in rows.items():
        options = {**((made or {}).get("options", {}).get(n) or {}), **every, **each.get(n, {})}
        takes, notes = zip(*(prepare(f, row["loop"], lufs) for f in row["files"]))
        entries[n] = Entry(list(takes), loop=row["loop"], **options)
        kept[n] = options
        pictures += [(n, t) for t in takes]
        first = notes[0]
        said[n] = {**(first if len(notes) == 1 else {"takes": [x["file"] for x in notes], "seconds": max(x["seconds"] for x in notes), "lufs": [first["lufs"][0], first["lufs"][1]],
                                                     **({"warnings": [f"{x['file']}: {w}" for x in notes for w in x.get("warnings", [])]} if any(x.get("warnings") for x in notes) else {})}),
                   "loop": row["loop"], "distance": entries[n].distance}
    for old in (made or {}).get("files", []):
        (dest / old).unlink(missing_ok=True)
    built = bank.build(name, entries, dest, plain)
    write_text(dest / "data/sounds.lua", sounds_lua(name, entries))
    title = name.replace("_", " ").capitalize()
    values = {"name": name, "title": title}
    for rel, data in scaffold.folder_files(TEMPLATES / "_parts" / "sounds", {}, values).items():
        if force or not (dest / rel).is_file():
            write_bytes(dest / rel, data)
    if force or not (dest / "fxmanifest.lua").is_file():
        write_text(dest / "fxmanifest.lua", _manifest(name, title))
    write_text(dest / ".forge" / ".gitignore", "*\n")
    wave.picture(dest / PICTURE, pictures[:16])
    own = note(dest)
    own["sounds"] = {"files": built["files"], "options": {k: v for k, v in kept.items() if v}}
    save_json(dest / ".fivemforge.json", own, indent=2)
    return {"sounds": said, **built, "picture": str(dest / PICTURE), "picture_rows": [n for n, _ in pictures[:16]]}


def sounds_lua(name: str, entries: dict[str, Entry]) -> str:
    rows = "\n".join(f"    {n if re.fullmatch(r'[a-z_][a-z0-9_]*', n) and n not in LUA_WORDS else f'[{lua_string(n)}]'} = {{ bank = '{bank.FOLDER}/{e.bank}', distance = {float(e.distance)}, "
                     f"seconds = {e.seconds:.2f}, loop = {str(e.loop).lower()} }}," for n, e in sorted(entries.items()))
    return f"-- Written by `fivemforge audio sounds`; run it again after changing a file.\nSounds = {{\n{rows}\n}}\n"


LUA_WORDS = set("and break do else elseif end false for function goto if in local nil not or repeat return then true until while".split())


def _manifest(name: str, title: str) -> str:
    return f"""fx_version 'cerulean'
game 'gta5'

description {lua_string(title)}
version '1.0.0'

shared_script 'data/sounds.lua'
client_script 'client/main.lua'
server_script 'server/main.lua'

files {{
    '{bank.FOLDER}/*.awc',
    'data/{name}.dat54.rel',
}}

data_file 'AUDIO_WAVEPACK' '{bank.FOLDER}'
data_file 'AUDIO_SOUNDDATA' 'data/{name}.dat' -- the file on disk is {name}.dat54.rel

dependency '/onesync'
"""


# ---- the shot of a gun ------------------------------------------------------------------------------------------------------

KEEPER = "client/gunsounds.lua"
SILENT_LOOP = "hash_D5C913D1"   # the loop the game's own tractor uses for the engine parts it does not have


def _parts(files: list[Path], allowed: dict[str, str]) -> dict[str, list[Path]]:
    rows = collect(files)
    odd = [n for n in rows if n not in allowed]
    if odd:
        raise ForgeError(f"cannot tell what {', '.join(odd)} is", "name the files " + "; ".join(f"{k}.wav ({v})" for k, v in allowed.items()))
    return {n: r["files"] for n, r in rows.items()}


def gun(folder: Path, weapon: str | None, files: list[Path], like: str | None = None, lufs: float = -12.0, plain: bool = False) -> dict:
    """Give a weapon of a resource its own shot. Everything else (echo, reload, impacts) stays that of its base weapon."""
    pack = Pack.open(folder)
    name = pack.pick(weapon)
    info = pack.weapons()[name]
    short = name.removeprefix("WEAPON_").lower()
    parts = _parts(files, {"shot": "the shot; several takes as shot_1.wav, shot_2.wav", "suppressed": "the shot with a suppressor", "tail": "the echo after the last shot of an automatic gun"})
    if "shot" not in parts:
        raise ForgeError("no file for the shot", "name it shot.wav, or shot_1.wav, shot_2.wav for several takes")
    from ..weapons import table
    item = str(info.get("Audio") or "")
    if like or item.upper() == f"AUDIO_ITEM_{short}".upper():
        origin = table.find(like, table.bundled()) if like else pack.bases().get(name)
        if not origin or origin not in table.bundled()["weapons"]:
            raise ForgeError(f"which vanilla gun should the other sounds of {name} come from?", "add --like, for example --like carbinerifle")
        item = str(table.bundled()["weapons"][origin]["info"].get("Audio") or "")
    settings, category = base.weapon(item)
    automatic = "Automatic" in stats.get(info, "WeaponFlags").split()
    delay = round(stats.get(info, "TimeBetweenShots") * 1000)

    stem = short if pack.name.lower() == short else f"{pack.name}_{short}".lower()
    container = f"{bank.FOLDER}/{stem}"
    streams, said, pictures = {}, {}, []
    for part, sources in parts.items():
        for n, f in zip(bank.streams_of(part, sources), sources):
            s, said[n] = prepare(f, False, lufs)
            streams[n] = (s, False)
            pictures.append((n, s))
    loud = {"Volume": 0, "PitchVariance": 40, "Category": category}
    items = "".join(bank.sound(f"{stem}_{part}", container, bank.streams_of(part, sources), loud) for part, sources in parts.items())

    def rapid(part: str) -> str:
        """The way the game's own automatic guns fire: the shot again every n ms until the trigger is let go, then the echo."""
        stop = f"{stem}_tail" if "tail" in parts else "null_sound"
        return (f'<Item type="RetriggeredOverlappedSound"><Name>{stem}_{part}_auto</Name>{bank._header({"Category": category})}<LoopCount value="-1"/><LoopCountVariance value="0"/>'
                f'<DelayTime value="{delay}"/><DelayTimeVariance value="0"/><LoopCountVariable/><DelayTimeVariable/><StartSound>{stem}_{part}</StartSound>'
                f"<RetriggerSound>{stem}_{part}</RetriggerSound><StopSound>{stop}</StopSound></Item>\n")
    flags = int(settings["Flags"], 16) & ~3
    if automatic:
        items += "".join(rapid(p) for p in ("shot", "suppressed") if p in parts)
        settings.update(Flags=f"0x{flags | 1:08X}", FireSound="silence", AutoSound=f"{stem}_shot_auto")
    else:
        settings.update(Flags=f"0x{flags:08X}", FireSound=f"{stem}_shot", AutoSound="silence")
    if "suppressed" in parts:
        settings["SuppressedFireSound"] = f"{stem}_suppressed" + ("_auto" if automatic else "")
    for f in ("SlowMoFireSound", "SlowMoFireSoundPresuck"):  # slow motion would bring the vanilla shot back
        settings[f] = "null_sound"
    if "shot" in parts and "InteriorShotSound" in settings:
        settings["InteriorShotSound"] = "null_sound"

    quality = bank.make_awc(streams, folder / bank.FOLDER / f"{stem}.awc", plain)
    bank.write_rel("Dat54", items, [f"{bank.FOLDER}\\{stem}"], folder / "data" / f"{stem}_sounds.dat54.rel")
    entry = (f'<Item type="ItemAudioSettings"><Name>audio_item_{short}</Name><FallBackWeapon>{stem}</FallBackWeapon><Weapons><Item><Category>player</Category><Weapon>{stem}</Weapon></Item></Weapons></Item>\n')
    out = folder / "data" / f"{stem}_game.dat151.rel"
    bank.write_rel("Dat151", base.xml("weapon", stem, settings) + entry, [], out)
    back = bank.read_dat151(out)
    if back.get(base.key(stem), {}).get("type") != "WeaponSettings" or back.get(base.key(f"audio_item_{short}"), {}).get("type") != "ItemAudioSettings":
        raise ForgeError(f"{out.name} does not read back as it was written", "report it: a forge bug", code=3)
    lost = {f: v for f, v in settings.items() if f in back[base.key(stem)]["fields"] and not _same(back[base.key(stem)]["fields"][f], v)}
    if lost:
        raise ForgeError(f"{out.name}: {', '.join(lost)} read back differently", "report it: a forge bug", code=3)

    info["Audio"] = f"AUDIO_ITEM_{short}".upper()
    pack.rewrite(name)
    if like:
        pack.note(**{name: table.find(like, table.bundled())})
    keep(folder, container)
    declare(folder, [f"{bank.FOLDER}/{stem}.awc", f"data/{stem}_sounds.dat54.rel", f"data/{stem}_game.dat151.rel"],
            [("AUDIO_WAVEPACK", bank.FOLDER), ("AUDIO_SOUNDDATA", f"data/{stem}_sounds.dat"), ("AUDIO_GAMEDATA", f"data/{stem}_game.dat")], KEEPER)
    wave.picture(folder / ".forge" / f"{stem}.png", pictures)
    write_text(folder / ".forge" / ".gitignore", "*\n")
    return {"weapon": name, "sounds": said, "noise_db": quality, "fires": f"automatic, a shot every {delay} ms" if automatic else "one sound per shot",
            "other_sounds_from": item, "files": [f"{bank.FOLDER}/{stem}.awc", f"data/{stem}_sounds.dat54.rel", f"data/{stem}_game.dat151.rel", KEEPER], "picture": str(folder / ".forge" / f"{stem}.png")}


def _same(a: str, b: str) -> bool:
    try:
        return abs(float(a) - float(b)) < 1e-4
    except ValueError:
        return a.lower() == b.lower() or base.key(a) == base.key(b) or a[:2] == b[:2] == "0x" and int(a, 16) == int(b, 16)


def keep(folder: Path, container: str, script: str = KEEPER, why: str = "The game loads the sound banks of its own guns only. These stay loaded, so other players' shots are heard too.") -> None:
    """The script that keeps banks loaded which no script asks for."""
    p = folder / script
    have = re.findall(r"^    '([^']+)',", read_text(p), re.M) if p.is_file() else []
    rows = "\n".join(f"    '{b}'," for b in dict.fromkeys([*have, container]))
    write_text(p, f"""-- {why}
local banks = {{
{rows}
}}

CreateThread(function()
    while true do
        for _, bank in ipairs(banks) do RequestScriptAudioBank(bank, false) end
        Wait(10000)
    end
end)

AddEventHandler('onResourceStop', function(name)
    if name ~= GetCurrentResourceName() then return end
    for _, bank in ipairs(banks) do ReleaseNamedScriptAudioBank(bank) end
end)
""")


def remember(folder: Path, mark: str, values: dict) -> None:
    """What the forge has to know about its own output the next time."""
    own = note(folder)
    own[mark] = {**own.get(mark, {}), **values}
    save_json(folder / ".fivemforge.json", own, indent=2)


def undeclare(folder: Path, paths: list[str]) -> None:
    """Take the manifest lines `declare` wrote for these files away again."""
    p = folder / "fxmanifest.lua"
    lines = read_text(p).split("\n")
    quoted = tuple(f"'{x}'" for x in paths)
    text = "\n".join(x for x in lines if not (x.strip().rstrip(",").endswith(quoted) and re.match(r"\s*(?:'|data_file |client_script ')", x)))
    write_text(p, re.sub(r"\n{3,}", "\n\n", re.sub(r"\nfiles \{\n\}\n", "\n", text)))


def declare(folder: Path, files: list[str], data: list[tuple[str, str]], client: str = "") -> None:
    """Add what the manifest lacks."""
    p = folder / "fxmanifest.lua"
    text, res = read_text(p), Resource(folder)
    sent = res.client_files()
    missing = [f for f in files if f not in sent]
    if missing:
        text = text.rstrip("\n") + "\n\nfiles {\n" + "\n".join(f"    '{f}'," for f in missing) + "\n}\n"
    have = {(e.value, e.extra) for e in res.manifest.meta.get("data_file", []) if isinstance(e.extra, str)}
    lines = [f"data_file '{ty}' '{path}'" for ty, path in data if (ty, path) not in have]
    if lines:
        text = text.rstrip("\n") + "\n" + "\n".join(lines) + "\n"
    if client and client not in {f["rel"] for f in res.script_files("client")}:
        text = text.rstrip("\n") + f"\nclient_script '{client}'\n"
    write_text(p, text)


# ---- an engine from loops ------------------------------------------------------------------------------------------------------

ENGINE = {"idle": "IdleEngineSimpleLoop", "low": "LowEngineLoop", "high": "HighEngineLoop", "off": "RevsOffLoop",
          "exhaust_idle": "IdleExhaustSimpleLoop", "exhaust_low": "LowExhaustLoop", "exhaust_high": "HighExhaustLoop"}
MEANING = {"idle": "engine standing", "low": "pulling at low revs", "high": "pulling at high revs", "off": "foot off the gas", "exhaust_idle": "the same at the exhaust",
           "exhaust_low": "", "exhaust_high": ""}
# Optional parts beyond the steady engine loops: (field, field after an engine upgrade, a loop, what the file is)
EXTRA = {
    "turbo": ("TurboWhine", "UpgradedTurboWhine", True, "the turbo or supercharger whine; steady, pitched with the boost"),
    "induction": ("InductionLoop", "UpgradedInductionLoop", True, "the intake roar under throttle; steady"),
    "gears": ("GearTransLoop", "UpgradedGearTransLoop", True, "the gearbox whine; steady"),
    "dump": ("DumpValve", "UpgradedDumpValve", False, "the blow-off valve when the foot leaves the gas, once"),
    "pops": ("ExhaustPops", "UpgradedExhaustPops", False, "exhaust pops and bangs, once"),
    "startup": ("EngineStartUp", None, False, "the engine catching, once"),
    "shutdown": ("EngineShutdown", None, False, "the engine turned off, once"),
}
# The game has one forced-induction whine: its supercharged cars use the turbo upgrade sound for the supercharger.
ALIASES = {"dump_valve": "dump", "blowoff": "dump", "blow_off": "dump", "exhaust_pops": "pops", "transmission": "gears",
           "gearbox": "gears", "start": "startup", "start_up": "startup",
           "supercharger": "turbo", "supercharger_whine": "turbo", "blower": "turbo", "charger": "turbo", "turbo_whine": "turbo"}


def _canonical(rows: dict[str, dict]) -> dict[str, Path]:
    """{canonical part name: file}; a file may only be named after one part."""
    parts, first = {}, {}
    for n, r in rows.items():
        c = ALIASES.get(n, n)
        if c in first:
            raise ForgeError(f"{first[c]} and {n} are both the {c} sound", "leave one of the two files away")
        first[c] = n
        parts[c] = r["files"][0]
    return parts


def engine(files: list[Path], dest: Path, like: str, lufs: float = -14.0, force: bool = False, plain: bool = False) -> dict:
    """A sound resource in the form the game's own trucks and utility cars use: a loop per engine state, pitched with the revs."""
    name = _check_name(dest.name)
    if dest.exists() and any(dest.iterdir()) and not force:
        raise ForgeError(f"{dest} exists", "choose another name, or add --force to write into it")
    parts = _canonical(collect(files))
    odd = [n for n in parts if n not in ENGINE and n not in EXTRA]
    if odd or not {"idle", "low", "high"} <= set(parts):
        raise ForgeError(f"cannot tell what {', '.join(odd)} is" if odd else f"missing: {', '.join(sorted({'idle', 'low', 'high'} - set(parts)))}",
                         "name the files idle.wav, low.wav, high.wav; optional off.wav and exhaust_idle, exhaust_low, exhaust_high; loops also for turbo, induction, gears; "
                         "one-shots dump, pops, startup, shutdown; each loop is a steady engine speed")
    car, motor = base.car(like)
    container, streams, said, pictures = f"dlc_{name}/{name}", {}, {}, []
    for n, f in parts.items():
        loop = n in ENGINE or EXTRA[n][2]
        s, said[n] = prepare(f, loop, lufs)
        if loop and s.seconds > 20:
            raise ForgeError(f"{f.name} lasts {s.seconds:.0f} s", "cut a steady piece of 1 to 6 seconds")
        streams[f"{name}_{n}"] = (s, loop)
        pictures.append((n, s))
    items = "".join(bank.simple(f"{name}_{n}", container, f"{name}_{n}", {"Volume": 0, "Category": "vehicles_engines"}) for n in parts)
    motor.update({field: f"{name}_{n}" if n in parts else SILENT_LOOP for n, field in ENGINE.items()})
    motor.update(MasterVolume="700", FXCompensation="900", NonPlayerFXComp="300", MinPitch="-600", MaxPitch="1200", IdleMinPitch="-200", IdleMaxPitch="1200")
    for n, (field, up, _, _) in EXTRA.items():
        if n not in parts:
            continue
        motor[field] = f"{name}_{n}"
        if up and up in motor:
            motor[up] = f"{name}_{n}"
    if "dump" in parts:
        motor["DumpValveProb"] = "100"
    if "turbo" in parts and "MasterTurboVolume" in motor:
        motor["MasterTurboVolume"] = "0"
    if "gears" in parts and "MasterTransmissionVolume" in motor:
        motor["MasterTransmissionVolume"] = "0"
    car.update(Engine=f"{name}_engine", GranularEngine="", AlternativeGranularEngineProbability="0")
    folder = f"audio/sfx/dlc_{name}"
    quality = bank.make_awc(streams, dest / folder / f"{name}.awc", plain)
    bank.write_rel("Dat54", items, [f"dlc_{name}\\{name}"], dest / "audio" / f"{name}_sounds.dat54.rel")
    out = dest / "audio" / f"{name}_game.dat151.rel"
    bank.write_rel("Dat151", base.xml("car", name, car) + base.xml("engine", f"{name}_engine", motor), [], out)
    back = bank.read_dat151(out)
    for item, want in ((name, car), (f"{name}_engine", motor)):
        got = back.get(base.key(item), {}).get("fields", {})
        lost = [f for f, v in want.items() if f in got and not _same(got[f], v)]
        if not got or lost:
            raise ForgeError(f"{out.name}: {', '.join(lost) or item} did not survive", "report it: a forge bug", code=3)
    write_text(dest / "fxmanifest.lua", f"""fx_version 'cerulean'
game 'gta5'

description 'Engine sound {name}'
version '1.0.0'

files {{
    'audio/*.rel',
    '{folder}/*.awc',
}}

data_file 'AUDIO_GAMEDATA' 'audio/{name}_game.dat'     -- on disk {name}_game.dat151.rel
data_file 'AUDIO_SOUNDDATA' 'audio/{name}_sounds.dat'  -- on disk {name}_sounds.dat54.rel
data_file 'AUDIO_WAVEPACK' '{folder}'
""")
    wave.picture(dest / PICTURE, pictures)
    write_text(dest / ".forge" / ".gitignore", "*\n")
    return {"sounds": said, "noise_db": quality, "files": sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file() and ".forge" not in p.parts),
            "silent": [n for n in ENGINE if n not in parts], "extra": sorted(n for n in parts if n in EXTRA),
            "others_from_like": sorted(n for n in EXTRA if n not in parts),
            "doors_horn_and_gears_from": like, "picture": str(dest / PICTURE)}
