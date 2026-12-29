"""Places that sound like something: birds in a park, waves at a pier, a humming fridge. The game plays them by itself, no script starts them.

    put(folder, "harbour", [Path("gulls_1.wav"), Path("waves_loop.wav")], at=(x, y, z), size=(80, 60, 20), every=(10, 30))   a zone
    put(folder, "fridge", [Path("hum_loop.wav")], at=(x, y, z), distance=8)                                                  one point

What a resource has is written in its .fivemforge.json, and both files are made from that each time:
data/<resource>_places.dat54.rel with the sounds and data/<resource>_places.dat151.rel with a zone for each place.
The numbers that nobody chooses are those most of the 2,370 zones and 3,190 rules of the game have.
"""
from __future__ import annotations

from pathlib import Path

from ..resources import Resource
from ..util import ForgeError, joaat, save_json, shell_word, write_text
from ..weapons.pack import lua_string
from . import bank, packs, rel, wave
from .base import key

KEEPER = "client/placesounds.lua"
MARK = "places"
LIST = "ambient_zone_list"  # 21 files of the game have a list of this name each, so another one replaces none
RULES = 10                  # rules most zones of the game stay below
FIXED, AROUND, BED = "0xAA001100", "0xAA0011A8", "0xAA001168"  # a point in the world; now and then around the listener; fills the zone
CALM, PRECISE = "0xAA800424", "0xAA800425"  # zones of rules around the listener; zones with points
MANIFEST = "fx_version 'cerulean'\ngame 'gta5'\n\ndescription {}\nversion '1.0.0'\n"


def put(folder: Path, name: str, files: list[Path], at: tuple, size: tuple | None = None, distance: float | None = None, turn: float = 0.0, every: tuple | None = None,
        hours: tuple | None = None, volume: float = 0.0, lufs: float | None = None, plain: bool = False) -> dict:
    """Add a place or write the one of this name again. `size` makes a zone, `distance` a point."""
    folder, name = Path(folder), bank.ident(name)
    _check(at, size, distance, every, hours, volume)
    rows = packs.collect(files)
    if len(rows) > RULES:
        raise ForgeError(f"{len(rows)} sounds in one place", f"at most {RULES}; numbered files (gull_1.wav, gull_2.wav) are takes of one sound, or make two places")
    streams, sounds, said, pictures = {}, {}, {}, []
    for n, row in rows.items():
        loop = row["loop"]
        if loop and len(row["files"]) > 1:
            raise ForgeError(f"{n}: a loop has one file, not {len(row['files'])}", "give each loop its own name")
        if not size and not loop and not every:
            raise ForgeError(f"how often should {n} sound?", f"add --every 20-60 (seconds), or name the file {n}_loop.wav when it never stops")
        prepared = [packs.prepare(f, loop, lufs if lufs is not None else (-26.0 if size and loop else -20.0)) for f in row["files"]]
        names = bank.streams_of(n, prepared)
        for s_name, (s, _) in zip(names, prepared):
            if s.seconds > bank.LONGEST:
                raise ForgeError(f"{n} lasts {s.seconds:.0f} s", f"up to {bank.LONGEST:.0f} s; cut it: fivemforge audio edit {shell_word(row['files'][0])} --do \"cut 0 40\" --out {n}_loop.wav")
            streams[s_name] = (s, loop)
            pictures.append((s_name, s))
        sounds[n] = {"streams": names, "loop": loop}
        said[n] = {**prepared[0][1], "plays": "always" if loop else f"every {every[0] if every else 15:g} to {every[1] if every else 45:g} s"}
    new = not (folder / "fxmanifest.lua").is_file()
    if new:
        if folder.exists() and any(folder.iterdir()):
            raise ForgeError(f"{folder} is a folder without fxmanifest.lua", "name a resource, or a new folder")
        packs._check_name(folder.name)
        write_text(folder / "fxmanifest.lua", MANIFEST.format(lua_string(folder.name.replace("_", " ").capitalize())))
    own = packs.note(folder)
    places = own.get(MARK, {})
    old = places.get(name)
    places[name] = {"at": [round(v, 3) for v in at], **({"size": list(size), "turn": turn % 360} if size else {"distance": distance or 20.0}),
                    **({"every": list(every)} if every else {}), **({"hours": list(hours)} if hours else {}), **({"volume": volume} if volume else {}), "sounds": sounds}
    noise = bank.make_awc(streams, folder / bank.FOLDER / f"{_bank(folder, name)}.awc", plain)
    done = _write(folder, places)
    picture = folder / ".forge" / f"{name}.png"
    wave.picture(picture, pictures[:16])
    write_text(folder / ".forge" / ".gitignore", "*\n")
    return {"place": name, "is": "replaced" if old else "new", **({"new_resource": True} if new else {}), "sounds": said, "noise_db": noise, **done, "picture": str(picture), "picture_rows": [n for n, _ in pictures[:16]]}


def names(res: Resource) -> set[str]:
    """What the places of a resource are called in its files, so that a check can say it in words."""
    out = set()
    for name, p in listed(res.path).items():
        b = _bank(res.path, name)
        out |= {b, f"{b}_zone", LIST} | {f"{b}_{n}{more}" for n in p["sounds"] for more in ("", "_rule")} | {f"{b}_{n}_take{i}" for n, s in p["sounds"].items() for i in range(1, len(s["streams"]) + 1)}
    return out


def drop(folder: Path, name: str) -> dict:
    """Take a place away again; the last one takes its files, script and manifest lines with it."""
    folder = Path(folder)
    places = packs.note(folder).get(MARK, {})
    if name not in places:
        raise ForgeError(f"{folder.name} has no place called {name}", f"it has {', '.join(places)}" if places else "it has none made by the forge")
    del places[name]
    awc = folder / bank.FOLDER / f"{_bank(folder, name)}.awc"
    awc.unlink(missing_ok=True)
    left = list(awc.parent.glob("*.awc"))
    packs.undeclare(folder, [f"{bank.FOLDER}/{awc.name}", *([] if left else [bank.FOLDER])])
    out = {"removed": name, **_write(folder, places)}
    for d in (awc.parent, folder / "data", folder / "client"):
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
    return out


def listed(folder: Path) -> dict[str, dict]:
    return packs.note(Path(folder)).get(MARK, {})


def _bank(folder: Path, name: str) -> str:
    return bank.ident(f"{folder.name}_{name}")


def _check(at, size, distance, every, hours, volume) -> None:
    if any(abs(v) > 16000 for v in at):
        raise ForgeError(f"--at {at} is outside the world", "x, y, z as a script or `coords` prints them")
    if size and not all(1 <= v <= 2000 for v in size):
        raise ForgeError(f"a zone of {size}", "length, width and height in metres, 1 to 2000 each: --size 60,40,20")
    if distance is not None and not 1 <= distance <= 500:
        raise ForgeError(f"--distance {distance:g}", "1 to 500 metres")
    if every and not 1 <= every[0] <= every[1] <= 3600:
        raise ForgeError(f"--every {every[0]:g}-{every[1]:g}", "seconds, the shorter time first: --every 20-60")
    if hours and not all(0 <= h <= 24 for h in hours):
        raise ForgeError(f"--hours {hours}", "hours of the game's clock, 0 to 24: --hours 21-5 is the night")
    if not -40 <= volume <= 12:
        raise ForgeError(f"volume {volume:g}", "dB, -40 to 12")


def _write(folder: Path, places: dict) -> dict:
    stem = bank.ident(folder.name)
    sounds, game = folder / "data" / f"{stem}_places.dat54.rel", folder / "data" / f"{stem}_places.dat151.rel"
    own = packs.note(folder)
    if places:
        own[MARK] = places
    else:
        own.pop(MARK, None)
        for f in (sounds, game, folder / KEEPER):
            f.unlink(missing_ok=True)
        packs.undeclare(folder, [f"data/{sounds.name}", f"data/{game.name}", KEEPER, f"data/{stem}_places.dat"])
        save_json(folder / ".fivemforge.json", own, indent=2)
        return {"places": []}
    dat54, dat151, banks = [], [], []
    for name, p in places.items():
        container = f"{bank.FOLDER}/{_bank(folder, name)}"
        banks.append(container)
        rules = []
        for n, s in p["sounds"].items():
            called = f"{_bank(folder, name)}_{n}"
            reach = p.get("distance") or max(30.0, min(max(p["size"][:2]) / 2, 120.0))
            dat54.append(bank.sound(called, container, s["streams"], {"Volume": round(p.get("volume", 0) * 100), "Category": "ambience_general", "VolumeCurveScale": bank.scale(reach),
                                                                    **({"AttackTime": 800, "ReleaseTime": 1200} if s["loop"] else {})}))
            rules.append(f"{called}_rule")
            dat151.append(_rule(rules[-1], called, p, s["loop"], reach))
        dat151.append(_zone(f"{_bank(folder, name)}_zone", p, rules))
    dat151.append(f'<Item type="AmbientZoneList"><Name>{LIST}</Name><Zones>{"".join(f"<Item>{_bank(folder, n)}_zone</Item>" for n in places)}</Zones></Item>\n')
    bank.write_rel("Dat54", "".join(dat54), [b.replace("/", "\\") for b in banks], sounds)
    bank.write_rel("Dat151", "".join(dat151), [], game)
    _same(folder, places, sounds, game)
    _keeper(folder, places)
    packs.declare(folder, [*(f"{b}.awc" for b in banks), f"data/{sounds.name}", f"data/{game.name}"],
                  [("AUDIO_WAVEPACK", bank.FOLDER), ("AUDIO_SOUNDDATA", f"data/{stem}_places.dat"), ("AUDIO_GAMEDATA", f"data/{stem}_places.dat")], KEEPER)
    save_json(folder / ".fivemforge.json", own, indent=2)
    return {"places": list(places), "files": [*(f"{b}.awc" for b in banks), f"data/{sounds.name}", f"data/{game.name}", KEEPER]}


def _xyz(tag: str, v) -> str:
    return f'<{tag} x="{v[0]:g}" y="{v[1]:g}" z="{v[2]:g}"/>' if all(float(f"{c:g}") == c for c in v) else f'<{tag} x="{v[0]}" y="{v[1]}" z="{v[2]}"/>'


def _rule(name: str, sound: str, p: dict, loop: bool, reach: float) -> str:
    point = "distance" in p
    low, high = (0, 0) if loop else p.get("every", (15, 45))
    start, end = (round(h * 60) for h in p.get("hours", (0, 24)))
    flags = FIXED if point else BED if loop else AROUND
    # around the listener: not on top of him, and not further away than the zone or the sound reaches
    near, far = (0, reach + 5) if point else (0, reach) if loop else (min(8, reach / 4), reach * 0.7)
    return (f'<Item type="AmbientRule"><Name>{name}</Name><Flags value="{flags}"/>{_xyz("Position", p["at"] if point else (0, 0, 0))}<ChildSound>{sound}</ChildSound>'
            f'<Category>hash_44E21C90</Category><LastPlayTime value="0"/><DynamicBankID value="-1"/><DynamicSlotType value="0"/><Weight value="1"/><MinDist value="{near:g}"/>'
            f'<MaxDist value="{far:g}"/><MinTimeMinutes value="{start % 1440}"/><MaxTimeMinutes value="{end % 1440 or 1440}"/><MinRepeatTime value="{round(low)}"/>'
            f'<MinRepeatTimeVariance value="{round(high - low)}"/><SpawnHeight value="0"/><ExplicitSpawn>{"WorldRelative" if point else "Disabled"}</ExplicitSpawn>'
            '<MaxLocalInstances value="1"/><MaxGlobalInstances value="1"/><BlockabilityFactor value="100"/><MaxPathDepth value="3"/><Conditions/></Item>\n')


def _zone(name: str, p: dict, rules: list[str]) -> str:
    size = p.get("size") or [2 * (p["distance"] + 5)] * 3
    box = "".join(f'{_xyz(f"{part}ZoneCentre", p["at"])}{_xyz(f"{part}ZoneSize", size)}{_xyz(f"{part}ZonePostRotationOffset", (0, 0, 0))}{_xyz(f"{part}ZoneSizeScale", (1, 1, 1))}'
                  f'<{part}ZoneRotationAngle value="{round(p.get("turn", 0)) % 360}"/>' for part in ("Activation", "Positioning"))
    return (f'<Item type="AmbientZone"><Name>{name}</Name><Flags value="{PRECISE if "distance" in p else CALM}"/><Shape>Box</Shape>{box}<BuiltUpFactor value="0"/><MinPedDensity value="0"/>'
            '<MaxPedDensity value="1"/><PedDensityTOD/><PedDensityScalar value="1"/><MaxWindInfluence value="-1"/><MinWindInfluence value="-1"/><WindElevationSounds/>'
            f'<EnvironmentRule/><AudioScene/><UnderwaterCreakFactor value="-1"/><PedWallaSettings/><RandomisedRadioSettings/><NumRulesToPlay value="{max(4, len(rules))}"/>'
            f'<ZoneWaterCalculation value="1"/><Rules>{"".join(f"<Item>{r}</Item>" for r in rules)}</Rules><DirAmbiences/></Item>\n')


def _same(folder: Path, places: dict, sounds: Path, game: Path) -> None:
    """From the list to the sound: every link is in the files that were written."""
    have, made = {n: (k, b) for n, k, b in rel.items(game)}, {n for n, _, _ in rel.items(sounds)}
    zones = set(rel.hashes(have.get(joaat(LIST), (0, b"\0\0\0\0"))[1], 0))
    for name, p in places.items():
        zone = joaat(f"{_bank(folder, name)}_zone")
        called = [f"{_bank(folder, name)}_{n}" for n in p["sounds"]]
        if (zone not in zones or have.get(zone, (0, b""))[0] != rel.ZONE or any(have.get(joaat(f"{c}_rule"), (0, b""))[0] != rel.RULE or joaat(c) not in made for c in called)
                or not all(joaat(f"{c}_rule").to_bytes(4, "little") in have[zone][1] for c in called)):
            raise ForgeError(f"{game.name}: {name} does not read back as it was written", "report it: a forge bug", code=3)


def _keeper(folder: Path, places: dict) -> None:
    rows = "\n".join(f"    {{ bank = '{bank.FOLDER}/{_bank(folder, n)}', at = vector3({', '.join(f'{v:.2f}' for v in p['at'])}), "
                     f"reach = {(max(p['size']) if 'size' in p else p['distance']) + 60:.1f} }}," for n, p in places.items())
    write_text(folder / KEEPER, f"""-- Written by `fivemforge audio zone` and `audio emitter`. The game plays these places by itself, but loads no banks of a resource:
-- each is loaded here while the player is near it.
local places = {{
{rows}
}}
local loaded = {{}}

CreateThread(function()
    while true do
        local here = GetEntityCoords(PlayerPedId())
        for _, place in ipairs(places) do
            local far = #(here - place.at)
            if far < place.reach then
                loaded[place.bank] = RequestScriptAudioBank(place.bank, false) or loaded[place.bank]
            elseif loaded[place.bank] and far > place.reach + 40.0 then
                ReleaseNamedScriptAudioBank(place.bank)
                loaded[place.bank] = nil
            end
        end
        Wait(1500)
    end
end)

AddEventHandler('onResourceStop', function(name)
    if name ~= GetCurrentResourceName() then return end
    for bank in pairs(loaded) do ReleaseNamedScriptAudioBank(bank) end
end)
""")


def follow(res: Resource, sounds: set[int]) -> list[tuple]:
    """Broken links of the zones of a resource. `sounds`: hashes of the sounds it defines."""
    from .check import declared
    out = []
    for f in [f for r in declared(res) if r["type"] == "AUDIO_GAMEDATA" for f in r["files"]]:
        have = {n: (k, b) for n, k, b in rel.items(res.path / f)}
        listed_zones = {h for _, (k, b) in have.items() if k == rel.ZONE_LIST for h in rel.hashes(b, 0)}
        own = f.endswith("_places.dat151.rel")  # files of other makers may play sounds of the game
        for n, (k, b) in have.items():
            if k == rel.ZONE and n not in listed_zones:
                out.append(("AUDIO-PLACE", f, 1, f"the zone hash_{n:08X} is in no AmbientZoneList of the file, so the game never plays it", "add it to a list"))
            if k == rel.RULE and own and rel.rule_sound(b) not in sounds:
                out.append(("AUDIO-PLACE", f, 1, f"the rule hash_{n:08X} plays a sound that no file of this resource defines", "write the places again: fivemforge audio zone or emitter with the same --name"))
    return out
