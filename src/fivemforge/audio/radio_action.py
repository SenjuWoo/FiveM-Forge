"""`audio radio <verb>`: the answers of the command. The work is in radio.py and stations.py."""
from __future__ import annotations

from pathlib import Path

from .. import reload
from ..resources import locate
from ..util import ForgeError, clip, shell_word
from . import radio, stations

VERBS = {
    "new": "a station on the wheel of every car: radio new resources/night_fm ./music --label \"Night FM\"; folders called talk, ads and jingles inside it are used as such; --silent instead of music for a place on the wheel that a page fills",
    "add": "more tracks: radio add resources/night_fm new_song.mp3, or --as talk spot.wav",
    "talk": "a talk show, a DJ or an advert from a text, for a station or as a new one: radio talk resources/night_fm show.txt; lines like Anna (calm young woman): Good evening.",
    "icon": "a picture for the station on the wheel: radio icon resources/night_fm logo.png; with --remove without it again",
    "remove": "take tracks out by title or file: radio remove resources/night_fm \"North Star\"; or a whole station with --station",
    "update": "after a change in radio.json (titles, names, order): radio update resources/night_fm",
    "list": "the stations of a resource or server, their size and the places left on the wheel",
}
TRY = ["sit in a car, hold the radio key and choose the station: its name stands in the wheel and it plays",
       "let a song begin while you listen: title and artist appear",
       "with a programme: two players in two cars hear the same second"]


def run(a) -> dict:
    verb, *rest = a.what
    if verb not in VERBS:
        raise ForgeError(f"audio radio has no {verb!r}", "; ".join(f"{k}: {v}" for k, v in VERBS.items()),
                         next=f"fivemforge audio radio new resources/my_radio {shell_word(verb)}" if Path(verb).exists() else "fivemforge audio radio list .")
    if verb == "list":
        return _list(rest[0] if rest else ".", a.full)
    if not rest:
        raise ForgeError(f"audio radio {verb} needs the radio resource", VERBS[verb], next=f"fivemforge audio radio {verb} resources/my_radio" + (" ./music" if verb in ("new", "add") else ""))
    dest, more = Path(rest[0]), rest[1:]
    if verb == "talk":
        return _talk(a, dest, more)
    if verb == "icon":
        return _icon(a, dest, more)
    silent = verb == "new" and a.silent
    if silent and more:
        raise ForgeError("--silent is a station without music", "leave the files or the option away")
    if verb in ("new", "add") and not more and not silent:
        if verb == "new" and dest.exists() and not (dest / radio.FILE).is_file():
            raise ForgeError("which resource shall be made?", "first the resource, then the music", next=f"fivemforge audio radio new resources/my_radio {shell_word(dest)}")
        raise ForgeError("which songs?", "a folder or files: mp3, ogg, flac, wav and others", next=f"fivemforge audio radio {verb} {shell_word(dest)} ./music")
    if verb == "new":
        made = radio.new(dest, [Path(p) for p in more], a.label, a.genre, a.order, a.kind, a.loudness, a.only, a.force, silent)
    elif verb == "add":
        made = radio.add(dest, [Path(p) for p in more], a.station, a.kind)
    elif verb == "remove":
        made = radio.remove(dest, more, a.station)
    else:
        made = radio.update(dest)
    out = _answer(dest, verb, made, a.full)
    if silent:
        name = made["station"]["name"]
        return {**{k: v for k, v in out.items() if k not in ("look_at", "picture_shows", "programme", "programme_is")}, "sound": "none yet: a page plays while a driver has this station on",
                "try_in_game": ["sit in a car and choose the station on the wheel: after about a second the page plays", "choose another station: it stops"],
                "next": [f"fivemforge new radio my_radio --set wheel={name}", "then in its config: the web stream or file, and wheel = '" + name + "' at each station that has a place"]}
    return out


def _talk(a, dest: Path, more: list[str]) -> dict:
    from . import show, wave
    if len(more) != 1:
        raise ForgeError("which text?", VERBS["talk"], next=f"fivemforge audio radio talk {shell_word(dest)} show.txt")
    path = Path(more[0])
    script = show.read(path)
    station = radio.pick(radio.load(dest), a.station) if radio.started(dest, a.force) else None  # before the voices: they take minutes
    s, said = show.speak(script, path, a.language, a.seed - 1, a.engine)
    wav = path.with_name(show.file_name(script.title) + ".wav")
    if wav.exists() and not a.force and not wave.ours(wav):
        raise ForgeError(f"{wav} is there and was not made by the forge", "another title: in the text, or --force to write over it")
    wave.write(wav, s)
    old = [t["id"] for t in station["tracks"] if t.get("from") == wav.name] if station else []
    if station:
        made = radio.add(dest, [wav], station["id"], a.kind or "talk", tuple(old))
    else:
        made = radio.new(dest, [wav], a.label or script.title[:40], a.genre or "talk", a.order, a.kind or "talk", a.loudness, a.only, a.force)
    speakers = {p.who.lower(): p.who for p in script.lines if p.who}
    plain = [n for k, n in speakers.items() if not script.voices.get(k)]
    out = _answer(dest, "add" if station else "new", made, a.full)
    return {**out, "piece": str(wav), "spoken": clip(said, 10**6 if a.full else 20, "--full"),
            **({"replaced": old} if old else {}), **({"tip": f"describe the voice of {', '.join(plain)} once in brackets behind the name: {plain[0]} (warm low voice, tired): ..."} if plain and any(not p.file for p in script.lines) else {}),
            "listen": f"nobody has heard it: play {wav.name} once from beginning to end; to say one line another way change it and run this again, or add --seed 2"}


def _icon(a, dest: Path, more: list[str]) -> dict:
    from . import icon
    station = radio.pick(radio.load(dest), a.station)
    if a.remove:
        return {"resource": str(dest), **icon.drop(dest, station["name"]), "next": f"fivemforge check {shell_word(dest)}", **reload.note("audio")}
    if len(more) != 1:
        raise ForgeError("which picture?", "a square .png", next=f"fivemforge audio radio icon {shell_word(dest)} logo.png")
    made = icon.put(dest, station["name"], Path(more[0]))
    return {"resource": str(dest), "label": station["label"], **made, "checked": "both files were read again: the new picture is there and everything else is as it was",
            "try_in_game": ["reconnect, open the radio wheel: the picture stands at the station, those of the game are still there", "without it: fivemforge audio radio icon " + shell_word(dest) + " --remove"],
            "watch": ["one resource of a server can stream hud.gfx and hud.ytd", "after an update of the game make it again: these are copies of the files of your build", "GTA V Legacy only"],
            "next": f"fivemforge check {shell_word(dest)}", **reload.note("audio"), "not_tested": "that the wheel shows it: only the game can"}


def _minutes(seconds: float) -> str:
    return f"{int(seconds // 60)}:{int(seconds % 60):02d}"


def _row(s: dict) -> dict:
    count = {k: sum(1 for t in s["tracks"] if t["kind"] == k) for k in radio.KINDS}
    return {"label": s["label"], "name": s["name"], "genre": s["genre"], "order": s["order"], **{f"{k}s": n for k, n in count.items() if n}, "length": _minutes(sum(t["seconds"] for t in s["tracks"]))}


def _answer(dest: Path, verb: str, made: dict, full: bool) -> dict:
    size = made["bytes"]
    warnings = [f"{n['track']}: {w}" for n in made.get("added", []) for w in n.pop("warnings", [])]
    if size > stations.HEAVY:
        warnings.append(f"{size / 1e6:.0f} MB: every player downloads all of it before the first join; long programmes belong on a page: fivemforge new radio <name>")
    out = {"resource": str(dest), "stations": [_row(s) for s in made["stations"]], "download": f"{size / 1e6:.1f} MB for every player"}
    if made.get("removed"):
        out["removed"] = made["removed"]
    if made.get("added"):
        out["added"] = clip(made["added"], 10**6 if full else 12, "--full")
        out["look_at"] = str(dest / radio.PICTURE)
        out["picture_shows"] = "each track to one scale: waveform, and in yellow how loud it is"
    order = [p for p in made["programme"] if p]
    if order and (made.get("added") or verb == "update"):
        out["programme"] = clip(order[-1], 10**6 if full else 24, "--full")
        out["programme_is"] = "two songs, then a break with talk or adverts and a jingle; it repeats, and everybody hears the same second. --order shuffle leaves the choice to the game"
    if warnings:
        out["warnings"] = warnings[:12]
    from . import icon
    bare = [s["label"] for s in made["stations"] if s["name"] not in icon.have(dest)]
    return {**out, "change_names": f"{radio.FILE} in the resource: titles, artists, label, genre, order; then fivemforge audio radio update {shell_word(dest)}",
            "server_cfg": f"ensure {dest.name}", "checked": "every file read back and followed from the wheel to the samples",
            "try_in_game": TRY, **({"no_picture_on_the_wheel": f"{', '.join(bare)}: the name stands alone; fivemforge audio radio icon {shell_word(dest)} logo.png adds one"} if bare else {}),
            "next": [f"fivemforge check {shell_word(dest)}", f"fivemforge test {shell_word(dest)}"], **reload.note("audio")}


def _list(where: str, full: bool) -> dict:
    every = locate(where)[1]
    rows, count = [], 0
    for res in every:
        mine = stations.own(res)
        count += len(mine)
        made = radio.load(res.path)["stations"] if (res.path / radio.FILE).is_file() else []
        known = {s["name"]: s for s in made}
        size = stations.weight(res) if mine else 0
        for s in mine:
            row = {"resource": res.name, "name": s["name"], "wheel": s["wheel"]}
            if s["name"] in known:
                row = {"resource": res.name, "wheel": s["wheel"], **_row(known[s["name"]])}
                if len(every) == 1:
                    row["tracks"] = clip([{"title": t.get("title") or t["id"], **({"artist": t["artist"]} if t.get("artist") else {}), "kind": t["kind"], "length": _minutes(t["seconds"])} for t in known[s["name"]]["tracks"]],
                                         10**6 if full else 40, "--full")
            rows.append({**row, "resource_mb": round(size / 1e6, 1)})
    rows.sort(key=lambda r: r["wheel"])
    left = stations.WARN - count
    return {"ok": True, "added_stations": count, "stations": clip(rows, 10**6 if full else 30, "--full"),
            "places": f"{max(0, left)} more are safe; the game has {stations.SLOTS} places and fills {stations.TAKEN} itself" + ("" if left >= 0 else f": this is {-left} above the safe number"),
            "game_stations": "fivemforge data radio-stations", "next": f"fivemforge audio check {shell_word(where)}" if count else "fivemforge audio radio new resources/my_radio ./music --label \"My FM\""}

