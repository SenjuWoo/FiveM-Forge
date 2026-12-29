"""`audio radio <verb>`: the answers of the command. The work is in radio.py and stations.py."""
from __future__ import annotations

from pathlib import Path

from .. import reload
from ..resources import locate
from ..util import ForgeError, clip, shell_word
from . import radio, stations

VERBS = {
    "new": "a station on the wheel of every car: radio new resources/night_fm ./music --label \"Night FM\"; folders called talk, ads and jingles inside it are used as such",
    "add": "more tracks: radio add resources/night_fm new_song.mp3, or --as talk spot.wav",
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
    if verb in ("new", "add") and not more:
        if verb == "new" and dest.exists() and not (dest / radio.FILE).is_file():
            raise ForgeError("which resource shall be made?", "first the resource, then the music", next=f"fivemforge audio radio new resources/my_radio {shell_word(dest)}")
        raise ForgeError("which songs?", "a folder or files: mp3, ogg, flac, wav and others", next=f"fivemforge audio radio {verb} {shell_word(dest)} ./music")
    if verb == "new":
        made = radio.new(dest, [Path(p) for p in more], a.label, a.genre, a.order, a.kind, a.loudness, a.only, a.force)
    elif verb == "add":
        made = radio.add(dest, [Path(p) for p in more], a.station, a.kind)
    elif verb == "remove":
        made = radio.remove(dest, more, a.station)
    else:
        made = radio.update(dest)
    return _answer(dest, verb, made, a.full)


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
    return {**out, "change_names": f"{radio.FILE} in the resource: titles, artists, label, genre, order; then fivemforge audio radio update {shell_word(dest)}",
            "server_cfg": f"ensure {dest.name}", "checked": "every file read back and followed from the wheel to the samples",
            "try_in_game": TRY, "no_picture": "the wheel shows the name without a picture",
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

