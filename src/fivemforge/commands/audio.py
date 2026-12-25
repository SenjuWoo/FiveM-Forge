"""audio: native sounds for scripts, guns and engines, built from ordinary sound files."""
from __future__ import annotations

import tempfile
from pathlib import Path

from .. import lint, reload
from ..audio import bank, check, packs, wave
from ..registry import arg, command
from ..resources import locate
from ..util import ForgeError, clip, short

ACTIONS = {
    "sounds": "a resource that plays your sound files in the world for everyone near: sounds <folder or files> --out resources/shop_sounds",
    "gun": "own shot sounds for an add-on weapon: gun <weapon resource> <shot.wav ...>",
    "engine": "an engine sound from loops: engine <folder with idle, low, high> --out resources/v8_sound --like sultan",
    "check": "follow every sound of a resource from script to sample; a resources or server folder checks all in it",
    "info": "what is inside an .awc, .dat54.rel or .dat151.rel, or how loud a sound file is",
}


@command("audio", "Native sounds: " + ", ".join(ACTIONS), "assets",
         args=[arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
               arg("what", nargs="*", metavar="PATH", help="sound files, folders or a resource, as the action needs"),
               arg("--out", metavar="DIR", help="sounds, engine: the resource to make, for example resources/shop_sounds"),
               arg("--distance", type=float, metavar="M", help="sounds: metres until a sound is silent (40)"),
               arg("--category", metavar="NAME", help=f"sounds: mixer category (scripted): {', '.join(bank.CATEGORIES)}"),
               arg("--set", action="append", default=[], metavar="SOUND.OPTION=VALUE", dest="values", help="sounds: for one sound, for example --set bell.distance=80,bell.volume=3; "
                   f"options: {', '.join(packs.OPTIONS)}, category"),
               arg("--loudness", type=float, metavar="LUFS", help="level all files are brought to; sounds -16, gun -12, engine -14"),
               arg("--weapon", metavar="WEAPON", help="gun: which weapon of a resource with several"),
               arg("--like", metavar="NAME", help="gun: vanilla gun the other sounds come from (default: its base weapon); engine: car whose doors, horn and gears it keeps"),
               arg("--full", action="store_true", help="sounds, info: every sound and stream"),
               arg("--force", action="store_true", help="write into an existing folder, over edited scripts too")],
         examples=["fivemforge audio sounds ./wav --out resources/shop_sounds --distance 25", "fivemforge audio gun resources/viper shot_1.wav shot_2.wav tail.wav",
                   "fivemforge audio engine ./v8 --out resources/v8_sound --like dominator", "fivemforge audio check resources/shop_sounds", "fivemforge audio info shot.wav"],
         notes="File names carry meaning: bell.wav; step_1.wav and step_2.wav are takes of one sound; hum_loop.wav is a loop. "
               "Music, web radio and long tracks go through NUI instead: fivemforge guide audio#choose")
def audio(a) -> dict:
    if not a.what:
        raise ForgeError(f"audio {a.action} needs a path", ACTIONS[a.action], next="fivemforge audio --help")
    return {"sounds": _sounds, "gun": _gun, "engine": _engine, "check": _check, "info": _info}[a.action](a)


def _q(p) -> str:
    return f'"{p}"' if " " in str(p) else str(p)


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
    made = packs.sounds([Path(p) for p in a.what], dest, every, each, _loudness(a, packs.LOUDNESS), a.force)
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
    warnings = [f"{n}: {w}" for n, r in rows.items() for w in r.pop("warnings", [])]
    return {"resource": str(dest), "sounds": clip([{"name": n, **r} for n, r in rows.items()], 10**6 if a.full else 20,
                                                       "--full; all are in data/sounds.lua"), "banks": made["banks"],
            "server_lua": use, "listen": f"/{name} {one or loop}  -- in the game, with the ace command.{name}", **({"warnings": warnings[:12]} if warnings else {}),
            "picture": made["picture"], "picture_rows": made["picture_rows"], "noise_db": {"worst": min(made["noise_db"].values()), "means": "signal over coding noise after reading the bank back; vanilla uses the same 4-bit coding"},
            "next": [f"fivemforge check {_q(dest)}", f"fivemforge test {_q(dest)}"], **reload.note("audio"),
            "not_tested": "distances and mix are the game's own rules for these numbers; listen once in the game"}


def _gun(a) -> dict:
    folder, *files = a.what
    if not files:
        raise ForgeError("which sound files?", "fivemforge audio gun <weapon resource> shot_1.wav shot_2.wav [suppressed.wav] [tail.wav]")
    made = packs.gun(Path(folder), a.weapon, [Path(f) for f in files], a.like, _loudness(a, -12.0))
    return {**made, "next": f"fivemforge audio check {_q(folder)}", **reload.note("weapon"),
            "not_tested": "the mix with the distant echo of the base weapon has to be heard in the game"}


def _engine(a) -> dict:
    dest = _out(a)
    if not a.like:
        raise ForgeError("which car should doors, horn and gearbox come from?", "add --like with the model name of a similar game car, for example --like dominator")
    made = packs.engine([Path(p) for p in a.what], dest, a.like, _loudness(a, -14.0), a.force)
    return {"resource": str(dest), **made, "use": {"in vehicles.meta": f"<audioNameHash>{dest.name}</audioNameHash>", "on a car that is there, in a client script": f"ForceUseAudioGameObject(vehicle, '{dest.name}')"},
            "server_cfg": f"ensure {dest.name}  -- before the cars that use it", "next": [f"fivemforge audio check {_q(dest)}", f"fivemforge check {_q(dest)}"],
            **reload.note("audio"), "not_tested": "the layout is the one 61 vanilla cars use (trucks, tractors, scooters), read back without loss; it was not heard in the game"}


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
    if not p.is_file():
        raise ForgeError(f"no file {p}", "give an .awc, a .rel or a sound file")
    low = p.name.lower()
    if low.endswith(".awc"):
        with tempfile.TemporaryDirectory(prefix="forge-audio-") as td:
            rows = bank.read_awc(p, Path(td))
        return {"file": p.name, "bytes": p.stat().st_size, "streams": clip([{"name": r["name"], "codec": r["codec"], "loop": r["loop"] >= 0, **(wave.stats(r["sound"]) if r["sound"] else {})}
                                                                          for r in rows.values()], 10**6 if a.full else 30, "--full")}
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
    return {"file": p.name, **was, **now, "loop_step": wave.seam(s), "means": "lufs: loudness, about -16 for effects; peak_db above -1 or clipped above 0: too hot; loop_step above 3: a click when it loops"}
