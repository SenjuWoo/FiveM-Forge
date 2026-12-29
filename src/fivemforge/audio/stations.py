"""Radio stations in any resource, read and checked: from the list the game looks for to the wave.

    radio_stations_dlc -> RadioStationSettings -> RadioStationTrackList -> StreamingSound -> SimpleSound -> .awc

A link that is missing is silent in the game: no error, no station, or a station that says nothing. Findings are tuples as in check.py.
"""
from __future__ import annotations

from pathlib import Path

from ..resources import Resource
from ..util import KNOWLEDGE, joaat, load_json, read_text
from . import bank, rel, songbank
from .base import key

LIST = "radio_stations_dlc"                    # the only name of a list the game looks for in added files
WARN, FULL = 8, 11                             # added stations of a whole server
SLOTS, TAKEN = 96, 85                          # places in the game, and entries in its own lists on build 3889
HEAVY = 150_000_000


def game() -> list[str]:
    """The names of the game's own stations on the wheel."""
    return [row[2] for row in load_json(KNOWLEDGE / "data" / "radio-stations.json")["rows"] if row[2].startswith("RADIO_")]


def read(res: Resource) -> dict:
    """{"stations": {hash: {...}}, "lists": {hash: {...}}, "listed": {hash}, "wrong": [list hashes], "files": {hash: file}} of the game settings of a resource."""
    from .check import declared
    out = {"stations": {}, "lists": {}, "listed": [], "wrong": [], "files": {}}
    for r in declared(res):
        for f in r["files"] if r["type"] == "AUDIO_GAMEDATA" else []:
            for name, kind, body in rel.items(res.path / f):
                if kind == rel.STATION_LIST:
                    if name == joaat(LIST):
                        out["listed"] += rel.hashes(body, 0)
                    else:
                        out["wrong"].append((name, f))
                elif kind == rel.STATION:
                    out["stations"][name] = rel.station(body)
                    out["files"][name] = f
                elif kind == rel.TRACK_LIST:
                    out["lists"][name] = rel.track_list(body)
                    out["files"].setdefault(name, f)
    return out


def own(res: Resource) -> list[dict]:
    """The stations a resource adds."""
    game_names = set(game())
    return [s for s in read(res)["stations"].values() if s["name"] not in game_names]


def findings(res: Resource, scripts: str | None = None) -> list[tuple]:
    """What the files say without converting them. `scripts`: all client Lua, to look for the names on the wheel."""
    d, out = read(res), []
    if not d["stations"] and not d["listed"]:
        return out
    if d["wrong"] and not d["listed"]:
        out.append(("AUDIO-RADIO", d["wrong"][0][1], 1, f"the list of stations is not called {LIST}, so the game never finds them", f"name the RadioStationList {LIST}"))
    ours = game()
    names: dict[str, int] = {}
    for h, s in d["stations"].items():
        f, name = d["files"][h], s["name"]
        if d["listed"] and h not in d["listed"]:
            out.append(("AUDIO-RADIO", f, 1, f"{name} is not in the list {LIST}, so it never appears", "add it to the Stations of that list"))
        for x in s["lists"]:
            if x in d["lists"] and not d["lists"][x]["sounds"]:
                out.append(("AUDIO-RADIO", f, 1, f"a track list of {name} is empty", "take the list out or give it tracks; an empty one is said to crash the game"))
            elif x not in d["lists"] and name not in ours:
                out.append(("AUDIO-RADIO", f, 1, f"{name} names a track list that no file of this resource defines", "define the RadioStationTrackList, or take it out"))
        if not s["lists"]:
            out.append(("AUDIO-RADIO", f, 1, f"{name} has no track list, so it is silent", "add one of category 2 with the songs"))
        if name in names:
            out.append(("AUDIO-RADIO-NAME", f, 1, f"two stations are called {name}", "natives and the wheel find a station by this name: change one"))
        names[name] = h
        if name != name.upper():
            out.append(("AUDIO-RADIO-NAME", f, 1, f"the station {name} is written in small letters", "the game compares RadioName letter by letter with capitals: write it again with this version of the forge"))
        if scripts is not None and name not in ours and name not in scripts:
            out.append(("AUDIO-RADIO-TEXT", f, 1, f"no script gives {name} a name, so the wheel shows nothing or the raw name", f"in a client script: AddTextEntry('{name}', 'My FM')"))
    for h in d["listed"]:
        if h not in d["stations"]:
            out.append(("AUDIO-RADIO", next(iter(d["files"].values()), res.manifest_path.name), 1, f"the list {LIST} names a station (hash_{h:08X}) that no file of this resource defines", "define it, or take it out"))
    return out


def follow(res: Resource, sounds: dict, banks: dict) -> tuple[list[dict], list[tuple]]:
    """(stations with what they play, findings): from each track through its sounds into the banks. `sounds` as in check.contents, `banks`: {hash: (name, stream ids)}."""
    d, rows, out = read(res), [], []
    ours = set(game())
    for h, s in d["stations"].items():
        every = [x for n in s["lists"] for x in d["lists"].get(n, {}).get("sounds", [])]
        rows.append({"station": s["name"], "tracks": len(every)})
        lost: dict[str, int] = {}
        for x in every:
            top = sounds.get(x)
            parts = ([sounds.get(key(c)) for c in top[1]["children"]] or [top]) if top else []
            gone = next((p for p in parts if p and key(p[1]["container"]) not in banks), None)
            if not top or not all(parts):
                why = "a sound that no file of this resource defines"
            elif gone:
                why = f"the bank {gone[1]['container']}, which this resource does not have"
            elif any(bank.stream_id(p[1]["file"]) not in banks[key(p[1]["container"])][1] for p in parts):
                why = "a wave that its bank does not hold"
            else:
                continue
            lost[why] = lost.get(why, 0) + 1
        for why, n in lost.items():
            out.append(("AUDIO-RADIO", d["files"][h], 1, f"{n} of {len(every)} tracks of {s['name']} lead to {why}",
                        "make the radio again, or add what is missing", "warning" if s["name"] in ours else "error"))
    return rows, out


def weight(res: Resource) -> int:
    """Bytes of sound a player downloads."""
    from .check import banks
    return sum((res.path / f).stat().st_size for f in banks(res).values())


def across(resources: list[Resource]) -> list[tuple]:
    """(resource, *finding) that only the whole server shows."""
    out, seen, many = [], {}, []
    for res in resources:
        mine = own(res)
        many += [(res, s) for s in mine]
        for s in mine:
            other = seen.setdefault(s["name"], res.name)
            if other != res.name:
                out.append((res.name, "AUDIO-RADIO-NAME", res.manifest_path.name, 1, f"the station {s['name']} exists in {other} too", "natives and the wheel find a station by its name: change one"))
        size = weight(res) if mine else 0
        if size > HEAVY:
            out.append((res.name, "AUDIO-RADIO-SIZE", res.manifest_path.name, 1, f"its radio is {size / 1e6:.0f} MB, which every player downloads before the first join",
                        "talk and adverts in one channel are half the size; long programmes belong on a page: fivemforge new radio <name>"))
    if len(many) > WARN:
        last = many[-1][0]
        holders = ", ".join(f"{r.name} {n}" for r, n in {r: sum(1 for q, _ in many if q is r) for r, _ in many}.items())
        out.append((last.name, "AUDIO-RADIO-SLOTS", last.manifest_path.name, 1, f"{len(many)} stations are added ({holders}); the game has {SLOTS} places and fills {TAKEN} itself",
                    f"up to {WARN} are safe; more than {FULL} are reported to crash or to be missing", "error" if len(many) > FULL else "warning"))
    return out


def verify(dest: Path, data: dict) -> list[str]:
    """Read the files of a radio made here back and follow every station to its waves."""
    res, out = Resource(dest), []
    out += [m for _, _, _, m, _ in findings(res, read_text(dest / "data/radio.lua"))]
    d, ident = read(res), bank.ident(dest.name)
    sounds = {key(n): s for n, s in bank.read_dat54(dest / "data" / f"{ident}_sounds.dat54.rel")["sounds"].items()}
    by_id = {t["id"]: t for s in data["stations"] for t in s["tracks"]}
    for s in data["stations"]:
        got = d["stations"].get(joaat(s["name"]))
        if not got or got["name"] != s["name"] or got["wheel"] != s["wheel"]:
            out.append(f"{s['name']} came back as {got}")
            continue
        heard = set()
        for x in got["lists"]:
            for h in d["lists"][x]["sounds"]:
                stream = sounds.get(h)
                parts = [sounds.get(key(c)) for c in stream["children"]] if stream else []
                if len(parts) != 2 or not all(parts):
                    out.append(f"a track of {s['name']} leads to no sound")
                    continue
                heard |= {(key(p["container"]), key(p["file"])) for p in parts}
        want = {(joaat(f"{data['folder']}/{t['id']}"), joaat(side)) for t in s["tracks"] for side in songbank.sides(by_id[t["id"]]["channels"], t["id"])}
        if heard != want:
            out.append(f"{s['name']} plays {len(heard)} channels, {len(want)} were meant")
    return out
