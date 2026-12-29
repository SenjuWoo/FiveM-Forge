"""Own siren sounds for a car: wail, yelp, warning, chirp and horn from sound files.

    siren(folder, "patrol", [Path("slow.wav"), Path("fast.wav")])

A car names its sound settings (audioNameHash), these name a sound set (SirenSounds), and the game plays entries of that set: slow is the
siren, fast what the horn key turns it into, warning the third tone, blip the short press, horn the horn. What has no file stays the game's.
"""
from __future__ import annotations

from pathlib import Path

from ..resources import Resource
from ..util import ForgeError, shell_word, write_text
from ..vehicles import edit
from . import bank, base, packs, rel, wave
from .base import key

TONES = {"slow": (True, "the siren, a slow wail"), "fast": (True, "a fast yelp"), "warning": (True, "the third tone"), "horn": (True, "the horn or air horn"),
         "blip": (False, "the chirp of a short press, once")}
ALIASES = {"wail": "slow", "siren": "slow", "yelp": "fast", "phaser": "warning", "priority": "warning", "airhorn": "horn", "air_horn": "horn", "chirp": "blip", "whoop": "blip"}
# The set 40 cars of the game share. The names of two entries are not known; they stay as they are.
SHARED = {"blip": "hash_975EE16D", "horn": "hash_D663D49C", "hash_4DD32855": "hash_C31C5274", "hash_5417639D": "hash_65410809", "fast": "hash_5AF9CDDA", "slow": "hash_6EDBCDE8",
          "horn_fast": "hash_C624EFAC", "hash_D91C6C0F": "hash_56603023", "warning": "hash_E6EA1F70"}
GAME_SETS = ("hash_49DF3CF8", "hash_18A2E680", "hash_510C71EE", "hash_B1FCB3CD", "hash_8E53EC78", "hash_62CB156B", "hash_9F4F8E73")  # of build 3889
KEEPER = "client/sirenbank.lua"
FAR = 300  # per cent of the game's distance curve, about 380 metres: what the horns of its emergency cars have


def siren(folder: Path, car: str | None, files: list[Path], like: str | None = None, lufs: float = -12.0, plain: bool = False) -> dict:
    res = Resource(Path(folder))
    _, item = edit.pick(res, car)
    name = item.name.lower()
    parts = _parts(files)
    now = (item.text("audioNameHash") or name).lower()
    settings_name = f"{bank.ident(name)}_siren"
    origin = like or packs.note(folder).get("sirens", {}).get(name) or now
    if origin.lower() not in base.bundled()["cars"]:
        raise ForgeError(f"{name} uses the sound {now}, which is no car of the game", "add --like with a game car whose engine, doors and horn it shall keep, for example --like police3; "
                         "an own engine sound cannot be kept together with an own siren", next=f"fivemforge audio siren {shell_word(folder)} <files> --like police3")
    settings, _ = base.car(origin)
    stem = settings_name if bank.ident(res.name) == bank.ident(name) else f"{bank.ident(res.name)}_{settings_name}"[:48]
    container = f"{bank.FOLDER}/{stem}"
    streams, said, pictures = {}, {}, []
    for tone, f in parts.items():
        s, said[tone] = packs.prepare(f, TONES[tone][0], lufs)
        if s.seconds > 20:
            raise ForgeError(f"{f.name} lasts {s.seconds:.0f} s", "cut one round of the tone, 1 to 10 seconds; it is repeated without a gap")
        streams[tone] = (s, TONES[tone][0])
        pictures.append((tone, s))
    items = "".join(bank.simple(f"{stem}_{t}", container, t, {"Volume": 0, "Category": "vehicles_sirens", "VolumeCurveScale": FAR, **({"AttackTime": 20, "ReleaseTime": 80} if TONES[t][0] else {})}) for t in parts)
    entries = {**SHARED, **{t: f"{stem}_{t}" for t in parts}}
    if "horn" in parts:
        entries["horn_fast"] = f"{stem}_horn"
    rows = "".join(f"<Item><ScriptName>{n}</ScriptName><ChildSound>{c}</ChildSound></Item>" for n, c in sorted(entries.items(), key=lambda e: key(e[0])))
    items += f'<Item type="SoundSet"><Name>{stem}_set</Name><Header><Flags value="0xAAAAAAAA"/></Header><SoundSets>{rows}</SoundSets></Item>\n'
    noise = bank.make_awc(streams, folder / bank.FOLDER / f"{stem}.awc", plain)
    sounds = folder / "data" / f"{stem}_sounds.dat54.rel"
    bank.write_rel("Dat54", items, [f"{bank.FOLDER}\\{stem}"], sounds)
    back = {key(n): {key(a): key(b) for a, b in v.items()} for n, v in bank.read_dat54(sounds)["sets"].items()}
    if back.get(key(f"{stem}_set")) != {key(a): key(b) for a, b in entries.items()}:
        raise ForgeError(f"{sounds.name} does not read back as it was written", "report it: a forge bug", code=3)
    settings["SirenSounds"] = f"{stem}_set"
    game = folder / "data" / f"{stem}_game.dat151.rel"
    bank.write_rel("Dat151", base.xml("car", stem, settings), [], game)
    read = bank.read_dat151(game).get(key(stem), {}).get("fields", {})
    lost = [f for f, v in settings.items() if f in read and not packs._same(read[f], v)]
    if not read or lost:
        raise ForgeError(f"{game.name}: {', '.join(lost) or stem} did not survive", "report it: a forge bug", code=3)
    node = item.item.get("audioNameHash")
    if node is None:
        raise ForgeError(f"{name} has no <audioNameHash> in vehicles.meta", f"add <audioNameHash>{origin}</audioNameHash> to its item")
    if node.value.lower() != stem:
        item.meta.set(node, stem)
        item.meta.save()
    packs.keep(folder, container, KEEPER, "The game loads the banks of its own sirens only. This one stays loaded, so the siren of another player's car is heard too.")
    packs.declare(folder, [f"{bank.FOLDER}/{stem}.awc", f"data/{sounds.name}", f"data/{game.name}"],
                  [("AUDIO_WAVEPACK", bank.FOLDER), ("AUDIO_SOUNDDATA", f"data/{stem}_sounds.dat"), ("AUDIO_GAMEDATA", f"data/{stem}_game.dat")], KEEPER)
    packs.remember(folder, "sirens", {name: origin})
    picture = folder / ".forge" / f"{stem}.png"
    wave.picture(picture, pictures)
    write_text(folder / ".forge" / ".gitignore", "*\n")
    return {"car": name, "tones": said, "noise_db": noise, "still_the_game's": [t for t in TONES if t not in parts], "engine_doors_and_rest_from": origin,
            "changed": [f"audioNameHash of {name} in {item.file}: {now} -> {stem}"] if now != stem else [], "set": f"{stem}_set",
            "files": [f"{bank.FOLDER}/{stem}.awc", f"data/{sounds.name}", f"data/{game.name}", KEEPER], "picture": str(picture), "picture_rows": [n for n, _ in pictures], "names": {t: f"{stem}_set, {t}" for t in parts}}


def _parts(files: list[Path]) -> dict[str, Path]:
    out = {}
    for name, row in packs.collect(files).items():
        tone = ALIASES.get(name, name)
        if tone not in TONES:
            raise ForgeError(f"cannot tell what {name} is", "name the files " + "; ".join(f"{k}.wav ({v[1]})" for k, v in TONES.items()) + "; also " + ", ".join(ALIASES))
        if tone in out or len(row["files"]) > 1:
            raise ForgeError(f"two files are the {tone} tone", "one file for each tone")
        out[tone] = row["files"][0]
    return out


def names(res: Resource) -> set[str]:
    """What `siren` calls things, so that a check can say it in words."""
    stems = [f"{Path(f).name.removesuffix('_sounds.dat54.rel')}" for f in res.files if f.endswith("_siren_sounds.dat54.rel")]
    return {n for s in stems for n in (s, f"{s}_set", *(f"{s}_{t}" for t in TONES))} | {*TONES, "horn_fast"} if stems else set()


def findings(res: Resource) -> list[tuple]:
    """Cars of this resource with a siren set that neither it nor the game has."""
    from .check import declared
    named, sets = {}, set()
    for r in declared(res):
        for f in r["files"]:
            if r["type"] == "AUDIO_SOUNDDATA":
                sets |= {n for n, k, _ in rel.items(res.path / f) if k == rel.SOUND_SET}
            elif r["type"] == "AUDIO_GAMEDATA":
                named |= {n: (f, body) for n, k, body in rel.items(res.path / f) if k == rel.CAR}
    known = sets | {key(s) for s in GAME_SETS} | {0, key("null_sound")}
    return [("AUDIO-SIREN", f, 1, f"the car settings hash_{n:08X} name the siren set hash_{rel.siren_set(body):08X}, which is neither here nor in the game", "load the .dat54.rel with the set, or build it: fivemforge audio siren")
            for n, (f, body) in named.items() if rel.siren_set(body) not in known]
