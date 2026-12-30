"""audio: native sounds for scripts, guns and engines, built from ordinary sound files."""
from __future__ import annotations

import hashlib
import re
import tempfile
import unicodedata
from pathlib import Path

from .. import lint, reload
from ..audio import bank, check, effects, local, look, packs, radio, synth, wave
from ..registry import arg, command
from ..resources import locate
from ..util import ForgeError, clip, home, joaat, shell_word, short

ACTIONS = {
    "presets": "the ready sounds for some words: presets door police",
    "make": "a sound from nothing, by a model on this computer when there is one: make door-knock \"a rusty gate swings open\" --out wav; or a .json of your own (--show prints one to start from)",
    "say": "a voice line, a laugh or a scream by a model on this computer: say \"Hands where I can see them!\" \"(laughs)\" --voice \"a tired policeman\" --out wav",
    "edit": "change or mix sounds: edit a.wav b.wav@0.8 --do \"cut 0 2; pitch -3; room hall\" --out c.wav",
    "sounds": "a resource that plays your sound files in the world for everyone near: sounds <folder or files> --out resources/shop_sounds",
    "radio": "own stations on the radio wheel of every car: radio new resources/night_fm ./music --label \"Night FM\"; also radio add, talk (from a text), icon, remove, update, list",
    "gun": "own shot sounds for an add-on weapon: gun <weapon resource> <shot.wav ...>",
    "engine": "an engine sound from loops: engine <folder with idle, low, high, and any of turbo or supercharger, induction, gears, dump, pops, startup, shutdown> --out resources/v8_sound --like sultan",
    "siren": "own siren tones for a car: siren resources/patrol slow.wav fast.wav horn.wav",
    "room": "an interior that sounds like one: echo for each room and the way sound takes through its doors: room resources/my_mlo --like shop",
    "zone": "sounds that belong to an area, played by the game itself: zone resources/harbour gull_1.wav waves_loop.wav --at x,y,z --size 80,60,20",
    "emitter": "a sound at one point, always or now and then: emitter resources/shop fridge_loop.wav --at x,y,z --distance 8",
    "play": "the lines a script needs for a sound, a station or a game sound: play RADIO_02_POP",
    "extract": "sounds as .wav files, from a resource or from your own game: extract CHECKPOINT_PERFECT HUD_MINI_GAME_SOUNDSET --out wav",
    "car": "what a game car's sound settings are made of: car sultan; with part of a name it lists the cars that match",
    "check": "follow every sound of a resource from script to sample; a resources or server folder checks all in it",
    "scan": "measure a folder or file of loose sounds, NUI audio or .awc streams for bad levels, duplicates and clicks in loops",
    "info": "what is inside an .awc, .dat54.rel or .dat151.rel; of a sound file its loudness, the moments it strikes, and a picture to look at",
}


@command("audio", "Native sounds: " + ", ".join(ACTIONS), "assets",
         args=[arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
               arg("what", nargs="*", metavar="PATH", help="sound files, folders or a resource, as the action needs; make: names of ready sounds, .json files, or a sound in your own words; say: lines to speak"),
               arg("--out", metavar="PATH", help="sounds, engine: the resource to make, for example resources/shop_sounds; make, say, extract: the folder for the .wav files; edit: the .wav file"),
               arg("--do", metavar="STEPS", help="edit, make, say: steps separated by ; : " + ", ".join(effects.STEPS)),
               arg("--takes", type=int, metavar="N", help="make, say: so many different takes, name_1.wav, name_2.wav; the game picks one at random"),
               arg("--seed", type=int, default=1, metavar="N", help="make, say, radio talk: another number gives another version of the same sound"),
               arg("--engine", choices=["auto", "local", "synth", *local.SPEAKERS], default="auto", help="make: auto asks a local model through AssetForge and falls back to the synthesizer; local, synth: only that one. say, radio talk: which voice model (auto: qwen3-tts for words, the effect model for (laughs))"),
               arg("--seconds", type=float, metavar="S", help="make: length to ask a local model for, 0.5 to 30"),
               arg("--loop", action="store_true", help="make: a sound in your own words as a loop"),
               arg("--voice", default="", metavar="WORDS", help="say: how the voice sounds, for example \"calm young woman, radio dispatcher\"; kokoro: takes a ready voice for man or woman, or the one you name (af_heart)"),
               arg("--language", default="English", metavar="NAME", help="say, radio talk: the language of the lines"),
               arg("--show", action="store_true", help="make: print the description of a ready sound, to change it in a .json file"),
               arg("--distance", type=float, metavar="M", help="sounds, emitter: metres until a sound is silent (40; emitter 20)"),
               arg("--at", metavar="X,Y,Z", help="zone, emitter: the place; a zone has its middle there"),
               arg("--size", metavar="L,W,H", help="zone: length, width and height in metres"),
               arg("--turn", type=float, metavar="DEGREES", help="zone: turned around its middle, as a heading"),
               arg("--every", metavar="A-B", help="zone, emitter: seconds between two plays of a sound that is no loop, for example 20-60"),
               arg("--hours", metavar="A-B", help="zone, emitter: only at these hours of the game, for example 21-5"),
               arg("--name", metavar="NAME", help="zone, emitter: what the place is called; the same name replaces it"),
               arg("--remove", action="store_true", help="zone, emitter, radio icon: take it away again"),
               arg("--car", metavar="MODEL", help="siren: which car of a resource with several"),
               arg("--category", metavar="NAME", help=f"sounds: mixer category (scripted): {', '.join(bank.CATEGORIES)}"),
               arg("--set", action="append", default=[], metavar="SOUND.OPTION=VALUE", dest="values", help="room: the kind of one room, --set bar=hall; sounds: for one sound, for example --set bell.distance=80,bell.volume=3; "
                   f"options: {', '.join(packs.OPTIONS)}, category"),
               arg("--loudness", type=float, metavar="LUFS", help="level all files are brought to; sounds -16, gun and siren -12, engine -14, zone -26 to -20, radio -10 as the game's own songs"),
               arg("--pcm", action="store_true", help="sounds, gun, engine, siren, zone, emitter: store the samples without the game's 4-bit coding: no hiss, four times the size"),
               arg("--label", metavar="NAME", help="radio new: the name on the wheel"),
               arg("--genre", choices=list(radio.GENRES), help="radio new: what kind of music it is; the game picks stations for cars by it"),
               arg("--order", choices=list(radio.ORDERS), help="radio new: programme (everybody hears the same second, talk and adverts between the songs) or shuffle (the game picks for each car)"),
               arg("--as", choices=list(radio.KINDS), dest="kind", help="radio new, add, talk: what the files are, when their folder does not say it"),
               arg("--station", metavar="NAME", help="radio add, talk, icon, remove: which station of a resource with several"),
               arg("--silent", action="store_true", help="radio new: a place on the wheel without sound, for a web stream that a page plays"),
               arg("--only", action="store_true", help="radio new: hide the stations of the game, so the wheel shows only added ones"),
               arg("--weapon", metavar="WEAPON", help="gun: which weapon of a resource with several"),
               arg("--like", metavar="NAME", help="room: dry, room, shop, office, garage or hall for all rooms (default: by name and size of each); siren: game car whose engine and doors it keeps; gun: vanilla gun the other sounds come from (default: its base weapon); engine: car whose sounds you did not give it keeps (doors, horn, gearbox, turbo and exhaust parts)"),
               arg("--full", action="store_true", help="every row of a long answer"),
               arg("--force", action="store_true", help="write into an existing folder, over edited scripts too")],
         examples=["fivemforge audio make door-knock keys --out wav", "fivemforge audio edit wav/door_knock_1.wav --do \"muffled 0.6; room hall\" --out wav/knock_far.wav", "fivemforge audio sounds ./wav --out resources/shop_sounds --distance 25", "fivemforge audio gun resources/viper shot_1.wav shot_2.wav tail.wav",
                   "fivemforge audio engine ./v8 --out resources/v8_sound --like dominator", "fivemforge audio info shot.wav",
                   "fivemforge audio radio new resources/night_fm ./music --label \"Night FM\"", "fivemforge audio room resources/my_mlo", "fivemforge audio siren resources/patrol slow.wav fast.wav",
                   "fivemforge audio zone resources/harbour waves_loop.wav --at -1850.2,-1248.5,8.6 --size 80,60,20", "fivemforge audio extract CHECKPOINT_PERFECT HUD_MINI_GAME_SOUNDSET --out wav",
                   "fivemforge audio scan resources/shop_sounds"],
         notes="File names carry meaning: bell.wav; step_1.wav and step_2.wav are takes of one sound; hum_loop.wav is a loop. "
               "Music, web radio and long tracks go through NUI instead: fivemforge guide audio#choose")
def audio(a) -> dict:
    if a.action == "presets":
        return _presets(a)
    if a.action == "car":
        return _car(a)
    if not a.what:
        raise ForgeError(f"audio {a.action} needs a path", ACTIONS[a.action], next="fivemforge audio --help")
    if a.action == "radio":
        from ..audio import radio_action
        return radio_action.run(a)
    if a.action in ("room", "zone", "emitter", "siren", "play", "extract"):
        from ..audio import world_action
        return world_action.run(a)
    if a.action == "scan":
        from ..audio.scan import scan
        if len(a.what) != 1:
            raise ForgeError("audio scan needs one path", "name a file or their common folder", next="fivemforge audio --help")
        return scan(Path(a.what[0]), a.full)
    return {"make": _make, "say": _say, "edit": _edit, "sounds": _sounds, "gun": _gun, "engine": _engine, "check": _check, "info": _info}[a.action](a)


def _out(a) -> Path:
    if not a.out:
        raise ForgeError("where should the resource go?", f"add --out, for example --out resources/my_{'engine' if a.action == 'engine' else 'sounds'}")
    return Path(a.out)


def _loudness(a, usual: float) -> float:
    v = usual if a.loudness is None else a.loudness
    if not -40 <= v <= -6:
        raise ForgeError(f"--loudness {v:g} is outside -40 to -6 LUFS", f"the usual value here is {usual:g}")
    return v


def _option(key: str, raw) -> object:
    if key == "category":
        if raw not in bank.CATEGORIES:
            raise ForgeError(f"no category {raw!r}", "; ".join(f"{k}: {v}" for k, v in bank.CATEGORIES.items()))
        return raw
    if key not in packs.OPTIONS:
        raise ForgeError(f"no option {key!r}", f"options: {', '.join(packs.OPTIONS)}, category")
    low, high = packs.OPTIONS[key]
    try:
        value = float(raw)
    except ValueError:
        value = float("nan")
    if not low <= value <= high:
        raise ForgeError(f"{key}={raw} has to be a number from {low:g} to {high:g}", {"distance": "metres", "near": "metres at full volume", "volume": "dB", "pitch": "semitones of random detune"}[key])
    return value


# ---- making and changing ---------------------------------------------------------------------------------------------------

def _presets(a) -> dict:
    found = synth.matching(a.what)
    if not found:
        raise ForgeError(f"no ready sound for {' '.join(a.what)!r}", "other words, or describe your own", next="fivemforge audio make door-knock --show")
    if not a.what:
        return {"ok": True, "count": len(found), "sounds": " ".join(r["name"] for r in found), "loops": "as x_loop.wav: " + " ".join(r["name"] for r in found if r.get("loop")), "next": "fivemforge audio make <name> --out wav"}
    rows = clip([{"name": r["name"], "is": r["about"], **({"loop": True} if r.get("loop") else {}), **({"takes": r["takes"]} if r.get("takes") else {})} for r in found], 100 if a.full else 12, "--full")
    return {"ok": True, "sounds": rows, "next": f"fivemforge audio make {found[0]['name']} --out wav"}


def _wanted(name: str) -> list[tuple[str, dict, Path]]:
    """Descriptions behind a word of the command line: (name, description, folder its files are seen from)."""
    if name.lower().endswith(".json"):
        p = Path(name)
        if not p.is_file():
            raise ForgeError(f"no file {p}", "check the path; --show prints a description to put into it", next="fivemforge audio make door-knock --show")
        return [(n, r, p.parent) for n, r in synth.load(p)]
    known = synth.library()
    if name not in known and " " in name.strip():
        return [(name, {}, Path("."))]
    if name not in known:
        near = [r["name"] for r in synth.matching([name])[:5]]
        raise ForgeError(f"no ready sound {name!r}", (f"near it: {', '.join(near)}; " if near else "") + "or say it in several words for a local model, or describe it in a .json file", next=f"fivemforge audio presets {shell_word(name)}" if near else "fivemforge audio presets")
    return [(name, known[name], Path("."))]


def _own(path: Path, force: bool) -> Path:
    if path.exists() and not force and not wave.ours(path):
        raise ForgeError(f"{path} is there and was not made by the forge", "another --out, or --force to write over it")
    return path


def _make(a) -> dict:
    wanted = [w for name in dict.fromkeys(a.what) for w in _wanted(name)]
    twice = next((n for i, (n, *_) in enumerate(wanted) if n in [w[0] for w in wanted[:i]]), None)
    if twice:
        raise ForgeError(f"two sounds are called {twice!r}", "give one another name, or make them in two calls")
    if a.show:
        if not wanted[0][1].get("layers"):
            raise ForgeError("--show prints ready sounds", "name one", next="fivemforge audio presets")
        return {"ok": True, "file": f"{wanted[0][0]}.json", "description": synth.shown(wanted[0][1]), "a_layer": {k: list(v) for k, v in synth.KINDS.items()}, "every_layer": list(synth.COMMON), "materials": list(synth.MATERIALS),
                "means": "at and seconds are seconds, level is dB below the loudest, hz, from and to are Hz", "next": f"fivemforge audio make {wanted[0][0]}.json --out wav"}
    out, more = _folder(a), effects.parse(a.do)
    if a.takes is not None and not 1 <= a.takes <= 20:
        raise ForgeError(f"--takes {a.takes} is outside 1 to 20", "3 or 4 are enough for steps and blows")
    if a.engine in local.SPEAKERS:
        raise ForgeError(f"--engine {a.engine} speaks", "for a voice: audio say", next="fivemforge audio say \"(laughs)\" --out wav")
    jobs, wishes = [], []
    looping = {name: bool(recipe.get("loop") or a.loop and not recipe.get("layers")) for name, recipe, _ in wanted}
    names = _names(list(looping), "sound", {n for n, loop in looping.items() if loop or _loops(more)}, {n for n, recipe, _ in wanted if recipe})
    for name, recipe, folder in wanted:
        loop = looping[name]
        takes = 1 if loop else a.takes or recipe.get("takes", 1)
        wish = _wish(a, name, recipe, min(takes, local.TAKES), loop)
        wishes += [wish] if wish else []
        for t in range(1, min(takes, 20) + 1):
            jobs.append((name, recipe, folder, t, _own(out / f"{names[name]}{f'_{t}' if takes > 1 else ''}{'_loop' if loop or _loops(more) else ''}.wav", a.force), loop))
    model, fell = {}, ""
    if wishes:
        try:
            model = local.make(wishes)
        except ForgeError as e:
            if a.engine == "local" or any(not r.get("layers") for _, r, _ in wanted):
                raise
            fell = f"the local model failed, so the synthesizer made them: {e}"
        if any((w.takes == local.TAKES) and (a.takes or 0) > local.TAKES for w in wishes):
            fell = fell or f"a model makes {local.TAKES} takes at once; --seed 2 gives others"
    made = []
    for name, recipe, folder, take, path, loop in jobs:
        takes = model.get(name)
        if takes and take > len(takes):
            continue
        if takes:
            s, said = takes[take - 1]
            s = wave.looped(s, 0.4) if loop else s
        else:
            s, said = synth.render(recipe, a.seed, take, folder, name), {"made_by": "synthesizer"}
        made.append((path, s, loop, said))
    return {**_finished(a, out, made, more), **({"note": fell} if fell else {}), "next": [f"fivemforge audio sounds {shell_word(out)} --out resources/my_sounds", "another version: --seed 2, more --takes, or other words"]}


def _folder(a) -> Path:
    out = Path(a.out or "")
    if not a.out:
        raise ForgeError("where should the files go?", "add --out with a folder, for example --out wav")
    if out.exists() and not out.is_dir():
        raise ForgeError(f"{out} is a file", "--out takes a folder, for example --out wav")
    return out


def _loops(steps: list) -> bool:
    return any(name == "loop" for name, _ in steps)


def _names(texts: list[str], usual: str, loops: set[str] = frozenset(), given: set[str] = frozenset()) -> dict[str, str]:
    """A file name for each text, no two alike, without the _loop that a loop gets.

    `audio sounds` reads a number at the end as a take and _loop as a loop. A name somebody gave means that; words that end so do not.
    Words that do not fit into the name leave a few letters of their own, so that two calls do not write to one file.
    """
    out: dict[str, str] = {}
    for text in texts:
        plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
        stem = bank.ident("_".join(re.findall(r"[A-Za-z0-9]+", plain)[:6])[:40] or usual)
        if len(stem.replace("_", "")) < sum(c.isalnum() for c in text):
            stem = stem.rstrip("_") + "_" + "".join(chr(97 + b % 16) for b in hashlib.sha256(text.encode()).digest()[:4])
        if text in loops:
            stem = stem.removesuffix("_loop") or usual
        else:
            stem = re.sub(r"_loop$", "_looped", stem)
        if text not in given:
            stem = re.sub(r"_(\d+)$", r"_no\1", stem)
        name, n = stem, 0
        while name in out.values():
            name, n = f"{stem}_{'bcdefghijklmnopqrstuvwxyz'[n % 25] * (1 + n // 25)}", n + 1
        out[text] = name
    return out


def _wish(a, name: str, recipe: dict, takes: int, loop: bool) -> local.Wish | None:
    """What a local model is asked for this sound; None leaves it to the synthesizer."""
    if a.engine == "synth":
        if not recipe.get("layers"):
            raise ForgeError(f"the synthesizer knows no {name!r}", "it makes ready sounds and .json descriptions with layers; words need a local model", next="fivemforge audio presets")
        return None
    known = recipe is synth.library().get(name)
    row = local.prompts().get(name) if known else {"prompt": recipe["prompt"], "seconds": recipe.get("seconds", 3)} if isinstance(recipe.get("prompt"), str) else None if recipe else {"prompt": name}
    if not row and a.engine == "local":
        row = {"prompt": recipe.get("about") or name}
    if not row or a.engine == "auto" and recipe.get("layers") and not local.ready().get("sfx"):
        return None
    seconds = a.seconds or row.get("seconds") or (10 if loop else 3)
    return local.Wish(name, row["prompt"] + (", steady, without a pause" if loop else ", close, dry recording"), seconds, takes, a.seed - 1, single=bool(row.get("single")), deep=bool(row.get("deep")), once=not (loop or a.seconds) and bool(row.get("once") or not recipe and re.search(r"\b(once|single)\b", name)))


def _finished(a, out: Path, made: list, more: list) -> dict:
    """The steps of --do, the files, and what can be measured about them."""
    rows, seen = [], []
    for path, s, loop, said in made:
        if more:
            c = effects.apply(effects.opened(s), more)
            s, loop = effects.closed(c), loop or c.loop
        if said["made_by"] != "synthesizer":
            s = wave.normalise(s, -16, wave.stats(s), -1.0)[0]
        wave.write(path, s, loop)
        seen.append((path.stem, s))
        rows.append({"file": path.name, "length_s": round(s.seconds, 2), "strikes_at": [b["at"] for b in look.beats(s, 8)], **look.nature(s), **said})
    picture = _look(out.resolve().name, seen[:8])
    return {"ok": True, "folder": str(out), "sounds": clip(rows, 10**6 if a.full else 20, "--full"), "look_at": picture, "picture_shows": "waveform, below it deep to high frequencies over time; yellow: where it strikes",
            "not_tested": "nobody has heard it: play the files once"}


def _say(a) -> dict:
    out, more = _folder(a), effects.parse(a.do)
    voice, language = " ".join(a.voice.replace('"', "'").split()), a.language.strip()
    if not re.fullmatch(r"[^\W\d_][\w -]{1,30}", language):
        raise ForgeError(f"--language {language!r}", "the name of a language in English, for example German")
    if a.engine in ("local", "synth"):
        raise ForgeError(f"--engine {a.engine} is for make", f"say takes auto, {', '.join(local.SPEAKERS)}")
    takes = min(max(a.takes or 1, 1), local.TAKES)
    wishes, parts, made = [], {}, []
    for line in a.what:
        parts[line] = []
        for part in filter(re.compile(r"\w").search, re.split(r"(\([a-z ]+\))", line) if a.engine == "auto" else [line]):
            noise = re.fullmatch(r"\(([a-z ]+)\)", part)
            called = f"{line} {len(parts[line])}"
            parts[line].append(called)
            if noise and a.engine == "auto":  # a voice model reads words; the effect model laughs, gasps and screams
                wishes.append(local.Wish(called, f"{voice or 'a person'} {noise[1]}, close, dry recording", 2 if part != line else 3, takes, a.seed - 1, once=True))
            else:
                speaker = "qwen3-tts" if a.engine == "auto" else a.engine
                wishes.append(local.Wish(called, part.strip(), takes=takes, seed=a.seed - 1, speaker=speaker, voice=voice if speaker != "dia" else "", language=language))
        if not parts[line]:
            raise ForgeError(f"nothing to say in {line!r}", 'words, or a noise in brackets: "(laughs) Not today."')
    names = _names(list(parts), "line", set(parts) if _loops(more) else set())
    paths = {line: [_own(out / f"{names[line]}{f'_{t}' if takes > 1 else ''}{'_loop' if _loops(more) else ''}.wav", a.force) for t in range(1, takes + 1)] for line in parts}
    model = local.make(wishes)
    for line, files in paths.items():
        for path, *row in zip(files, *(model[n] for n in parts[line])):
            by = " + ".join(dict.fromkeys(said["made_by"].removesuffix(" on this computer") for _, said in row)) + " on this computer"
            worst = next((said["judged"] for _, said in row if said.get("judged") not in (None, "PASS")), row[0][1].get("judged"))
            made.append((path, _joined([s for s, _ in row]), False, {"line": short(line, 80), "made_by": by, **({"judged": worst} if worst else {})}))
    return {**_finished(a, out, made, more), "next": [f"fivemforge audio sounds {shell_word(out)} --out resources/my_voices", "over a radio or telephone: --do radio, --do phone"]}


def _joined(sounds: list[wave.Sound]) -> wave.Sound:
    """One after the other at one loudness, a short breath between them."""
    if len(sounds) == 1:
        return sounds[0]
    x: list = []
    for s in sounds:
        s = wave.normalise(s, -18, wave.stats(s), -1.0)[0]
        c = effects.opened(s)
        x += [0.0] * int(0.12 * wave.RATE) * bool(x) + (c.x if c.rate == wave.RATE else effects.resampled(c.x, c.rate / wave.RATE))
    return effects.closed(effects.Clip(wave.RATE, x))


def _look(name: str, sounds: list) -> str:
    return str(look.picture(home() / "audio" / f"{name}.png", sounds, seconds=max(s.seconds for _, s in sounds)))


def _source(text: str) -> tuple[str, list, float, float]:
    """file.wav, file.wav@0.8 (starts there) or file.wav@0.8:-6 (and is 6 dB quieter); a ready sound works by its name."""
    m = re.fullmatch(r"(.+?)(?:@(\d+(?:\.\d+)?)(?::(-?\d+(?:\.\d+)?))?)?", text)
    name, at, db = m[1], float(m[2] or 0), float(m[3] or 0)
    if name in synth.library() and not Path(name).exists():
        s = synth.render(synth.library()[name], where=name)
    else:
        s, _ = wave.read(Path(name))
    x = effects.opened(s).x
    return name, x if s.rate == wave.RATE else effects.resampled(x, s.rate / wave.RATE), at, db


def _edit(a) -> dict:
    steps = effects.parse(a.do)
    if not steps and len(a.what) == 1:
        raise ForgeError("nothing to do", "add --do with steps: " + "; ".join(x[4] for x in effects.STEPS.values()), next=f'fivemforge audio edit {shell_word(a.what[0])} --do "fade 0.01 0.2" --out new.wav')
    if not a.out or Path(a.out).suffix.lower() != ".wav":
        raise ForgeError("where should the sound go?", "add --out with the name of a .wav file")
    path = Path(a.out)
    if _loops(steps) and not path.stem.endswith("_loop"):
        path = path.with_name(path.stem + "_loop.wav")
    _own(path, a.force)
    parts = [_source(w) for w in a.what]
    if max(at + len(x) / wave.RATE for _, x, at, _ in parts) > 120:
        raise ForgeError("the mix is longer than two minutes", "long things belong into NUI", next="fivemforge guide audio#choose")
    c = effects.apply(effects.Clip(wave.RATE, effects.mixed([(x, at, db) for _, x, at, db in parts], wave.RATE)), steps)
    s = effects.closed(c)
    wave.write(path, s, c.loop)
    now = wave.stats(s)
    return {"ok": True, "file": str(path), "from": [n for n, *_ in parts], "length_s": round(s.seconds, 3), "lufs": now["lufs"], "peak_db": now["peak_db"], "strikes_at": [b["at"] for b in look.beats(s)], **look.nature(s),
            **({"loop_step": wave.seam(s)} if c.loop else {}), "look_at": _look(path.stem, [(path.stem, s)]), "not_tested": "nobody has heard it: play the file once", "next": f"fivemforge audio sounds {shell_word(path)} --out resources/my_sounds"}


def _sounds(a) -> dict:
    every = {k: _option(k, v) for k, v in (("distance", a.distance), ("category", a.category)) if v is not None}
    each: dict[str, dict] = {}
    for pair in (p for v in a.values for p in v.split(",") if p.strip()):
        name, dot, rest = pair.strip().partition(".")
        key, eq, raw = rest.partition("=")
        if not dot or not eq:
            raise ForgeError(f"cannot read {pair!r}", "write sound.option=value, for example bell.distance=80")
        each.setdefault(bank.ident(name), {})[key.strip()] = _option(key.strip(), raw.strip())
    dest = _out(a)
    made = packs.sounds([Path(p) for p in a.what], dest, every, each, _loudness(a, packs.LOUDNESS), a.force, a.pcm)
    name, rows = dest.name, made.pop("sounds")
    one = next((n for n, r in rows.items() if not r["loop"]), None)
    loop = next((n for n, r in rows.items() if r["loop"]), None)
    use = {}
    if one:
        use["everyone near, at a place"] = f"exports['{name}']:playAt('{one}', coords)"
        use["everyone near, on a ped, car or object"] = f"exports['{name}']:playOn('{one}', entity)"
        use["one player"] = f"exports['{name}']:playFor('{one}', source)"
    if loop:
        use["a loop"] = f"local id = exports['{name}']:loopAt('{loop}', coords)  -- or loopOn('{loop}', entity); exports['{name}']:stop(id)"
    use["in a client script, only for this player"] = f"exports['{name}']:play('{one or loop}')"
    warnings = [f"{n}: {w}" for n, r in rows.items() for w in r.pop("warnings", [])] + bank.hiss(made["noise_db"], "--pcm stores it without")
    return {"resource": str(dest), "sounds": clip([{"name": n, **r} for n, r in rows.items()], 10**6 if a.full else 20,
                                                       "--full; all are in data/sounds.lua"), "banks": made["banks"],
            "server_lua": use, "listen": f"/{name} {one or loop}  -- in the game, with the ace command.{name}", **({"warnings": warnings[:12]} if warnings else {}),
            "picture": made["picture"], "picture_rows": made["picture_rows"], "noise_db": {"worst": min(made["noise_db"].values()), "means": "signal over coding noise after reading the bank back; vanilla uses the same 4-bit coding"},
            "next": [f"fivemforge check {shell_word(dest)}", f"fivemforge test {shell_word(dest)}"], **reload.note("audio"),
            "not_tested": "distances and mix are the game's own rules for these numbers; listen once in the game"}


def _gun(a) -> dict:
    folder, *files = a.what
    if not files:
        raise ForgeError("which sound files?", "fivemforge audio gun <weapon resource> shot_1.wav shot_2.wav [suppressed.wav] [tail.wav]")
    made = packs.gun(Path(folder), a.weapon, [Path(f) for f in files], a.like, _loudness(a, -12.0), a.pcm)
    warnings = bank.hiss(made["noise_db"], "--pcm stores it without")
    return {**made, **({"warnings": warnings} if warnings else {}), "next": f"fivemforge audio check {shell_word(folder)}", **reload.note("weapon"),
            "not_tested": "the mix with the distant echo of the base weapon has to be heard in the game"}


def _engine(a) -> dict:
    dest = _out(a)
    if not a.like:
        raise ForgeError("which car should doors, horn and gearbox come from?", "add --like with the model name of a similar game car, for example --like dominator", next="fivemforge audio car")
    made = packs.engine([Path(p) for p in a.what], dest, a.like, _loudness(a, -14.0), a.force, a.pcm)
    warnings = [f"{n}: {w}" for n, r in made["sounds"].items() for w in r.pop("warnings", [])] + bank.hiss(made["noise_db"], "--pcm stores it without")
    return {"resource": str(dest), **made, **({"warnings": warnings} if warnings else {}), "use": {"in vehicles.meta": f"<audioNameHash>{dest.name}</audioNameHash>", "on a car that is there, in a client script": f"ForceUseAudioGameObject(vehicle, '{dest.name}')"},
            "server_cfg": f"ensure {dest.name}  -- before the cars that use it", "next": [f"fivemforge audio check {shell_word(dest)}", f"fivemforge check {shell_word(dest)}"],
            **reload.note("audio"), "not_tested": "the layout is the one 61 vanilla cars use (trucks, tractors, scooters) with the fields the game's own turbo and sports cars use; read back without loss, it was not heard in the game"}


def _car(a) -> dict:
    """A vanilla car's sound settings: what each part audio engine can replace plays now."""
    from ..audio import base
    rows = base.bundled()["cars"]
    q = " ".join(a.what).strip().lower()
    if not q:
        return {"ok": True, "count": len(rows), "examples": ["sultan", "dominator", "tezeract", "police"], "means": "the sound settings of every game car that has its own; `audio engine --like` takes them",
                "next": "fivemforge audio car sultan"}
    if q not in rows:
        near = [m for m in rows if q in m][:30] or __import__("difflib").get_close_matches(q, list(rows), 6)
        if near:
            return {"ok": True, "query": q, "matches": [{"model": m, "engine_settings": rows[m]["engine"]} for m in near], "next": f"fivemforge audio car {near[0]}"}
        raise ForgeError(f"no game car {q!r} with its own sound settings", "use the model name of a game car, for example sultan; fivemforge data vehicles <word> lists them", next="fivemforge audio car")
    _, motor = base.car(q)
    sounds = {n: motor[f] for n, f in packs.ENGINE.items()}
    sounds.update({n: motor[field] for n, (field, _up, _loop, _) in packs.EXTRA.items()})
    upgraded = {n: motor[up] for n, (_field, up, _loop, _) in packs.EXTRA.items() if up and up in motor}
    return {"ok": True, "model": q, "engine_settings": rows[q]["engine"], "car_changes": rows[q]["car"],
            "engine_changes": base.bundled()["engines"].get(rows[q]["engine"], {}), "sounds": sounds, "upgraded": upgraded,
            "means": "sounds: what the game plays now for each part `audio engine` can replace; hash_ names are sounds of the game's own files, null_sound is silence; "
                     "upgraded: what plays once a turbo or other engine upgrade is installed, which a file of your own goes into as well; "
                     "the turbo whine is also the supercharger whine: the game has one, and its supercharged cars use the turbo upgrade sound for it",
            "next": [f"fivemforge audio engine <folder with loops> --out resources/<name>_sound --like {q}", "fivemforge guide engine-sound"]}


def _check(a) -> dict:
    from ..lint.audio import RULES
    every = locate(a.what[0])[1]
    mine = [r for r in every if check.declared(r)] if len(every) > 1 else every
    report = lint.run(mine, [r for r in every if r not in mine])
    found = [f for f in report.findings if f["rule"] in RULES]
    if not any(check.declared(r) for r in mine) and not found:
        raise ForgeError(f"{mine[0].name if mine else a.what[0]} has no native sounds", "its manifest needs AUDIO_WAVEPACK and AUDIO_SOUNDDATA lines",
                         next="fivemforge audio sounds <folder> --out <resource>")
    infos = {}
    for res in mine:
        infos[res.name], more = check.contents(res)
        more += check.names(lint.Ctx(report, res), infos[res.name].pop("known"))
        found += [{"rule": r, "level": lv[0] if lv else lint.RULES[r].level, "resource": res.name, "file": f, "line": n, "message": m, "fix": x}
                  for r, f, n, m, x, *lv in more]
    info = {"resource": mine[0].name, **infos[mine[0].name]} if len(mine) == 1 else {"resources": dict(list(infos.items())[:20])}
    found.sort(key=lambda f: lint.LEVELS.index(f["level"]))
    return {"ok": not any(f["level"] == "error" for f in found), **info, "findings": [{**f, "message": short(f["message"], 240)} for f in found[:25]],
            **({"more": len(found) - 25} if len(found) > 25 else {}), "limits_of_this_check": "files only; how it sounds has to be heard in the game"}


def _info(a) -> dict:
    p = Path(a.what[0])
    if p.is_dir():
        if (p / "fxmanifest.lua").is_file() or (p / "__resource.lua").is_file():
            return {**_check(a), "note": "a resource: this is what audio check says; audio info looks into one file of it"}
        raise ForgeError(f"{p} is a folder", "audio info looks into one file; audio scan measures all sounds of a folder", next=f"fivemforge audio scan {shell_word(p)}")
    if not p.is_file():
        raise ForgeError(f"no file {p}", "give an .awc, a .rel or a sound file")
    low = p.name.lower()
    if low.endswith(".awc"):
        return {"file": p.name, "bytes": p.stat().st_size, **_bank(p, a.full)}
    if low.endswith(".dat54.rel"):
        d = bank.read_dat54(p)
        return {"file": p.name, "banks": d["containers"][:20], "sets": {n: dict(list(s.items())[:20]) for n, s in list(d["sets"].items())[:10]},
                "sounds": clip([{"name": n, **{k: v for k, v in s.items() if v}} for n, s in d["sounds"].items()], 10**6 if a.full else 15,
                               "--full, or as XML: fivemforge asset convert")}
    if low.endswith(".dat151.rel"):
        d = bank.read_dat151(p)
        return {"file": p.name, "items": clip([{"type": v["type"], "name": v["name"], **{f: x for f, x in v["fields"].items() if x not in ("", "0", "null_sound") and "Slow" not in f}}
                                              for v in d.values()], 10**6 if a.full else 6, "--full, or as XML: fivemforge asset convert")}
    s, was = wave.read(p)
    now = wave.stats(s)
    now["length_s"] = now.pop("seconds")  # `seconds` of an answer is how long the command took
    return {"file": p.name, **was, **now, "loop_step": wave.seam(s), "strikes_at": [b["at"] for b in look.beats(s)], **look.nature(s), "look_at": _look(p.stem, [(p.stem, s)]),
            "means": "lufs: loudness, about -16 for effects; peak_db above -1 or clipped above 0: too hot; loop_step above 3: a click when it loops; strikes_at: seconds at which something starts, to line it up with an animation"}


MARKS = {f"hash_{joaat(n):08X}": n for n in ("trackid", "beat", "dj", "rockout")}


def _bank(p: Path, full: bool) -> dict:
    """What an .awc holds. A long track is read without its samples: ten million of them say nothing more than its length."""
    rows = bank.read_awc(p)
    if any(r["channel"] for r in rows.values()):
        one = next(iter(rows.values()))
        marks = [{"at_s": round(at / one["rate"], 1), "mark": MARKS.get(name, name), "value": value} for r in rows.values() for name, value, at in r["markers"]] if one["rate"] else []
        return {"is": "one long track, played while it loads: radio songs, talk and music are stored so", "channels": "stereo" if len(rows) == 2 else "mono" if len(rows) == 1 else len(rows),
                "codec": one["codec"], "rate": one["rate"], "length_s": round(one["samples"] / (one["rate"] or 1), 2), "streams": [r["name"] for r in rows.values()],
                **({"marks": clip(marks, 10**6 if full else 12, "--full")} if marks else {})}
    with tempfile.TemporaryDirectory(prefix="forge-audio-") as td:
        rows = bank.read_awc(p, Path(td))
    return {"streams": clip([{"name": r["name"], "codec": r["codec"], "loop": r["loop"] >= 0, **(wave.stats(r["sound"]) if r["sound"] else {})} for r in rows.values()],
                            10**6 if full else 30, "--full")}
