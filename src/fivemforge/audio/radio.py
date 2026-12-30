"""Own stations on the radio wheel of every car, from ordinary sound files.

    new(dest, files, "Night Drive FM", ...)     a resource with a station, or one more station in a resource made here
    add(dest, files) / remove(dest, names) / update(dest)

`radio.json` in the resource describes it: names, titles, order. Everything the game reads is made from that file, so a change is an edit
there and `audio radio update`. Two ways to run a station:

    programme   the forge puts songs, talk, jingles and adverts into one order; every player hears the same second of it
    shuffle     the game picks, as it does for its own stations; every car is somewhere else
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import scaffold
from ..util import TEMPLATES, ForgeError, joaat, load_json, save_json, shell_word, write_bytes, write_text
from ..weapons.pack import lua_string
from . import bank, songbank, stations, tracks
from .wave import FORMATS

FILE = "radio.json"
PICTURE = ".forge/radio.png"
GENRES = {"rock": 1, "pop": 3, "hiphop": 4, "punk": 6, "talk": 7, "country": 9, "dance": 10, "latin": 11, "reggae": 12, "jazz": 13, "funk": 14, "other": 16}
# kind -> (category of its track list when the game picks, channels): talk and adverts of the game have one channel, half the download
KINDS = {"song": (2, 2), "talk": (5, 1), "jingle": (1, 2), "advert": (0, 1)}
FOLDERS = {"song": "songs music tracks musik lieder musica canciones", "talk": "talk dj host moderation show shows news weather voice wetter nachrichten locutor noticias",
           "jingle": "jingles jingle idents ident ids sweepers stings", "advert": "adverts advert ads ad commercials commercial werbung anuncios publicidad"}
ORDERS = ("programme", "shuffle")
MIX, PICKED = 0xAA9009AA, 0xAA800A0A    # flags of the game's own media player station, and of its stations without news and weather
JINGLES_ONLY = 0x00000C00               # "idents instead of adverts": two bits, 2 means unset and 1 yes
EVERY = 2                               # songs between two breaks of a programme


def kind_of(path: Path, root: Path | None) -> str:
    """A folder called jingles, ads or talk says what its files are; everything else is a song."""
    parts = path.relative_to(root).parts[:-1] if root else ()
    for part in (*reversed(parts), *([root.name] if root else [])):
        word = re.sub(r"[^a-z]", "", part.lower())
        for kind, words in FOLDERS.items():
            if word in words.split():
                return kind
    return "song"


def collect(paths: list[Path], kind: str | None = None) -> list[tuple[Path, str]]:
    found = []
    for p in map(Path, paths):
        if p.is_dir():
            found += [(f, kind or kind_of(f, p)) for f in sorted(p.rglob("*"), key=lambda f: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", f.as_posix().lower())])
                      if f.suffix.lower() in FORMATS]
        elif p.is_file() and p.suffix.lower() in FORMATS:
            found.append((p, kind or kind_of(p, p.parent)))
        else:
            raise ForgeError(f"{p} is neither a sound file nor a folder", f"sound files are {', '.join(FORMATS)}")
    if not found:
        raise ForgeError("no sound file there", f"looked for {', '.join(FORMATS)}")
    return found


# ---- radio.json ---------------------------------------------------------------------------------------------------------------

def load(dest: Path) -> dict:
    p = dest / FILE
    if not p.is_file():
        raise ForgeError(f"{dest.name} has no {FILE}: it is no radio made by the forge", "make one", next=f"fivemforge audio radio new {shell_word(dest)} <folder with music>")
    try:
        data = load_json(p)
        if isinstance(data["stations"], list) and all(isinstance(t["id"], str) for s in data["stations"] for t in s["tracks"]):
            return _checked(data)
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    raise ForgeError(f"{FILE} cannot be read", "undo the last change in it: a comma or a quote is missing, or a line that has to stay")


def _checked(data: dict) -> dict:
    """What a person may have typed into the file."""
    for s in data["stations"]:
        where = f"{FILE}, station {s.get('id')}"
        if s.get("genre") not in GENRES:
            raise ForgeError(f"{where}: no genre {s.get('genre')!r}", f"choose from {', '.join(GENRES)}")
        if s.get("order") not in ORDERS:
            raise ForgeError(f"{where}: no order {s.get('order')!r}", f"choose from {', '.join(ORDERS)}")
        if not isinstance(s.get("wheel"), int) or not 0 < s["wheel"] < 1_000_000:
            raise ForgeError(f"{where}: wheel has to be a whole number", "the game's own stations have 1000 to 22000; a higher number stands later in the wheel")
        if not str(s.get("label") or "").strip():
            raise ForgeError(f"{where}: it needs a label", "the name players see")
        for t in s["tracks"]:
            if t.get("kind") not in KINDS:
                raise ForgeError(f"{where}, {t['id']}: no kind {t.get('kind')!r}", f"choose from {', '.join(KINDS)}")
    return data


def station_name(ident: str) -> str:
    """What natives and the wheel call the station: up to 31 letters, in capitals."""
    return f"RADIO_{ident.upper()}"[:31].rstrip("_")


def pick(data: dict, wanted: str | None) -> dict:
    if not wanted:
        if len(data["stations"]) == 1:
            return data["stations"][0]
        raise ForgeError("which station?", "add --station: " + ", ".join(s["label"] for s in data["stations"]))
    word = re.sub(r"[^a-z0-9]", "", wanted.lower())
    hit = [s for s in data["stations"] if word in {re.sub(r"[^a-z0-9]", "", str(x).lower()) for x in (s["id"], s["label"], s["name"])}]
    if not hit:
        raise ForgeError(f"no station {wanted!r}", "it has " + ", ".join(s["label"] for s in data["stations"]))
    return hit[0]


# ---- changing it --------------------------------------------------------------------------------------------------------------

def started(dest: Path, force: bool = False) -> bool:
    """Whether there is a radio already; refuses a folder that cannot become one."""
    if not re.fullmatch(r"[a-z][a-z0-9_-]{2,31}", dest.name):
        raise ForgeError(f"{dest.name!r} cannot be the name of the resource", "3 to 32 characters: a-z, 0-9, _ and -, starting with a letter; the name on the wheel is --label")
    if (dest / FILE).is_file():
        return True
    if dest.exists() and any(dest.iterdir()) and not force:
        raise ForgeError(f"{dest} exists and is not a radio of the forge", "choose another name, or add --force to write into it")
    return False


def new(dest: Path, files: list[Path], label: str | None, genre: str | None = None, order: str | None = None, kind: str | None = None, lufs: float | None = None,
        only: bool = False, force: bool = False, silent: bool = False) -> dict:
    if started(dest, force):
        data = load(dest)
    else:
        h = joaat(dest.name)
        # The game tells folders apart by eight letters, and keeps the number of a title as a float: whole up to 16,777,216.
        data = {"hide_game_stations": False, "loudness": tracks.LOUDNESS, "folder": f"{h % 0xFFFFFFF:07x}_radio", "ids": 100_000 + h % 16_000 * 1000, "next": 0, "stations": []}
    label = (label or dest.name.replace("_", " ").replace("-", " ").title()).strip()
    if not label or len(label) > 40:
        raise ForgeError("the name on the wheel has 1 to 40 letters", '--label "Night Drive FM"')
    ident = bank.ident(label)[:25].strip("_")
    if any(s["name"] == station_name(ident) for s in data["stations"]):
        raise ForgeError(f"{dest.name} has a station {label!r} already", "another --label makes a second station; to put songs into this one: audio radio add",
                         next=f"fivemforge audio radio add {shell_word(dest)} <files>")
    s = {"id": ident, "name": station_name(ident), "label": label, "genre": genre or "other", "order": order or "programme",
         "wheel": 30_000 + joaat(dest.name) % 900 * 10 + len(data["stations"]), "tracks": []}
    data["stations"].append(s)
    data["loudness"] = lufs if lufs is not None else data["loudness"]
    data["hide_game_stations"] = only or data["hide_game_stations"]
    return _with(dest, _checked(data), s, [(None, "talk")] if silent else collect(files, kind))


def add(dest: Path, files: list[Path], station: str | None = None, kind: str | None = None, instead: tuple = ()) -> dict:
    """`instead`: ids of tracks that go when the new ones are in."""
    data = load(dest)
    return _with(dest, data, pick(data, station), collect(files, kind), instead)


def remove(dest: Path, wanted: list[str], station: str | None = None) -> dict:
    """Take tracks out, or with no track named a whole station."""
    data = load(dest)
    where = [pick(data, station)] if station else data["stations"]
    if not wanted:
        if not station or len(data["stations"]) == 1:
            raise ForgeError("what shall go?", "name songs by title or file; or --station for a whole station; the last station goes with the resource")
        data["stations"].remove(where[0])
        return {"removed": [where[0]["label"]], **_build(dest, data, {})}
    gone = []
    for word in wanted:
        plain = re.sub(r"[^a-z0-9]", "", Path(word).stem.lower() if Path(word).suffix.lower() in FORMATS else word.lower())
        hits = [(s, t) for s in where for t in s["tracks"] if plain and plain in {re.sub(r"[^a-z0-9]", "", str(x).lower()) for x in (t["id"], t.get("title"), Path(t["from"]).stem)}]
        if not hits:
            near = [t.get("title") or t["id"] for s in where for t in s["tracks"]]
            raise ForgeError(f"nothing called {word!r}", f"it plays {', '.join(near[:12])}", next=f"fivemforge audio radio list {shell_word(dest)}")
        for s, t in hits:
            s["tracks"].remove(t)
            gone.append(t.get("title") or t["id"])
    empty = [s["label"] for s in data["stations"] if not s["tracks"]]
    if empty:
        raise ForgeError(f"{', '.join(empty)} would have nothing left to play", "add other tracks first, or remove the station: --station with no title; an empty station can crash the game")
    return {"removed": gone, **_build(dest, data, {})}


def update(dest: Path) -> dict:
    return _build(dest, load(dest), {})


def _with(dest: Path, data: dict, station: dict, files: list[tuple[Path | None, str]], instead: tuple = ()) -> dict:
    """Bring the files into banks, a few at a time, then everything that names them. No file: a few seconds of silence."""
    used = {t["id"] for s in data["stations"] for t in s["tracks"]}
    rows, jobs = [], []
    for f, kind in files:
        title, artist = tracks.tags(f) if f else ("silence", "")
        stem = bank.ident(re.sub(r"[^A-Za-z0-9]+", "_", f.stem if f else title).strip("_")[:36] or kind)
        ident, n = stem, 2
        while ident in used:
            ident, n = f"{stem}_{n}", n + 1
        used.add(ident)
        row = {"id": ident, "kind": kind, "title": title, "artist": artist, "from": f.name if f else ""}
        if kind == "song":
            if data["next"] >= 1000:
                raise ForgeError("a resource can name 1000 songs", "make a second radio resource")
            row["text"] = data["ids"] + data["next"]
            data["next"] += 1
        jobs.append((f, row))
        rows.append(row)
    folder, curves, notes, written = dest / data["folder"], {}, [], []

    def one(job) -> None:
        f, row = job
        t = tracks.read(f, data["loudness"], KINDS[row["kind"]][1]) if f else tracks.silence()
        out = folder / f"{row['id']}.awc"
        written.append(out)
        noise = songbank.write(t, row["id"], out, row.get("text"))
        row.update(seconds=round(t.seconds, 3), channels=len(t.channels), lufs=t.lufs[1])
        curves[row["id"]] = songbank.curve(t)
        notes.append({"track": row["id"], "kind": row["kind"], "was": t.was, "lufs": t.lufs, "noise_db": noise, **({"cut_s": t.cut} if t.cut else {}), **({"warnings": t.warnings} if t.warnings else {})})
    try:
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(one, jobs))
        place = next((i for i, t in enumerate(station["tracks"]) if t["id"] in instead), len(station["tracks"]))
        station["tracks"][place:place] = rows
        station["tracks"] = [t for t in station["tracks"] if t["id"] not in instead]
        built = _build(dest, data, curves)
    except BaseException:
        for p in written:  # a half made station is worse than none
            p.unlink(missing_ok=True)
        for empty in (folder, dest):
            if empty.is_dir() and not any(empty.iterdir()):
                empty.rmdir()
        raise
    order = {r["id"]: i for i, r in enumerate(rows)}
    return {**built, "station": station, "added": sorted(notes, key=lambda n: order[n["track"]])}


# ---- the order of a programme ---------------------------------------------------------------------------------------------------

def programme(all_tracks: list[dict]) -> list[dict]:
    """Two songs, then a break: talk in one, adverts in the next, a jingle leads back to the music. Everything is heard at least once a round."""
    songs, talk, jingles, adverts = ([t for t in all_tracks if t["kind"] == k] for k in ("song", "talk", "jingle", "advert"))
    if not songs:
        songs, talk = talk, []
    if not songs:
        return all_tracks
    breaks = max(1, -(-len(songs) // EVERY))
    talks = -(-len(talk) // max(1, breaks if not adverts else (breaks + 1) // 2))
    ads = -(-len(adverts) // max(1, breaks if not talk else max(1, breaks // 2)))
    out, n, a = [], 0, 0
    for b in range(breaks):
        out += songs[b * EVERY:(b + 1) * EVERY]
        spoken = bool(talk) and (not adverts or b % 2 == 0)
        if spoken:
            out += talk[n:n + talks]
            n += talks
        if adverts and (not spoken or breaks == 1):
            out += adverts[a:a + ads]
            a += ads
        if jingles:
            out.append(jingles[b % len(jingles)])
    return out + [t for t in all_tracks if t not in out]


# ---- the files the game reads -----------------------------------------------------------------------------------------------------

def _build(dest: Path, data: dict, curves: dict) -> dict:
    res = bank.ident(dest.name)
    folder, have = dest / data["folder"], {t["id"]: t for s in data["stations"] for t in s["tracks"]}
    lost = [n for n in have if not (folder / f"{n}.awc").is_file()]
    if lost:
        raise ForgeError(f"the bank of {', '.join(lost[:5])} is missing", f"it belongs into {data['folder']}; take the track out of {FILE}, or add the song again")
    sounds, settings, names, said = [], [], [], []
    for t in have.values():
        sounds.append(_sound(f"{res}_{t['id']}", data["folder"], t))
    for s in data["stations"]:
        lists = _lists(res, s, sounds)
        settings += [_track_list(name, category, rows) for name, category, rows in lists]
        settings.append(_station(s, [name for name, *_ in lists]))
        names.append(s["name"].lower())
        said.append(lists)
    settings.insert(0, f"<Item type=\"RadioStationList\"><Name>{stations.LIST}</Name><Stations>{''.join(f'<Item>{n}</Item>' for n in names)}</Stations></Item>\n")
    bank.write_rel("Dat54", "".join(sounds), [f"{data['folder']}\\{n}" for n in have], dest / "data" / f"{res}_sounds.dat54.rel")
    bank.write_rel("Dat151", "".join(settings), [], dest / "data" / f"{res}_game.dat151.rel")
    write_text(dest / "data/radio.lua", _lua(res, data, said))
    values = {"name": dest.name, "res": res, "title": data["stations"][0]["label"]}
    for rel, raw in scaffold.folder_files(TEMPLATES / "_parts" / "radio-wheel", {}, values).items():
        if not (dest / rel).is_file():
            write_bytes(dest / rel, raw)
    if not (dest / "fxmanifest.lua").is_file():
        write_text(dest / "fxmanifest.lua", _manifest(res, data))
    save_json(dest / FILE, data, indent=2)
    write_text(dest / ".forge" / ".gitignore", "*\n")
    if curves:
        songbank.picture(dest / PICTURE, [(n, have[n]["seconds"], have[n]["lufs"], curves[n]) for n in have if n in curves][:24])
    for p in folder.glob("*.awc"):
        if p.stem not in have:
            p.unlink()
    size = sum(p.stat().st_size for p in folder.glob("*.awc"))
    problems = stations.verify(dest, data)
    if problems:
        raise ForgeError(f"the station does not read back as it was written: {problems[0]}", "report it: a forge bug", code=3)
    return {"stations": data["stations"], "bytes": size, "programme": [[t for _, _, rows in lists for t, _ in rows] if s["order"] == "programme" else [] for s, lists in zip(data["stations"], said)]}


def _lists(res: str, s: dict, sounds: list[str]) -> list[tuple[str, int, list[tuple[str, str]]]]:
    """(name, category, [(track, sound)]) of the track lists of a station."""
    if s["order"] == "shuffle" and any(t["kind"] == "song" for t in s["tracks"]):
        return [(f"{res}_{s['id']}_{kind}s", category, [(t["id"], f"{res}_{t['id']}") for t in s["tracks"] if t["kind"] == kind])
                for kind, (category, _) in KINDS.items() if any(t["kind"] == kind for t in s["tracks"])]
    rows, seen = [], {}
    for t in programme(s["tracks"]) if s["order"] == "programme" else s["tracks"]:
        n = seen[t["id"]] = seen.get(t["id"], 0) + 1
        name = f"{res}_{t['id']}" + (f"_again{n}" if n > 1 else "")
        if n > 1:  # a jingle that comes again is a track of its own to the game, which counts by name
            sounds.append(_streaming(name, f"{res}_{t['id']}", t))
        rows.append((t["id"], name))
    return [(f"{res}_{s['id']}_programme", 2, rows)]


def _streaming(name: str, parts: str, t: dict) -> str:
    flags = "0xAA90A6AA" if t["kind"] == "advert" else "0xAA90AAAA"
    return (f'<Item type="StreamingSound"><Name>{name}</Name><Header><Flags value="0x0180C001"/><Flags2 value="{flags}"/><DopplerFactor value="0"/><Category>radio_front_end</Category>'
            f'<SpeakerMask value="0"/><EffectRoute value="1"/></Header><Duration value="{round(t["seconds"] * 1000)}"/><ChildSounds><Item>{parts}_l</Item><Item>{parts}_r</Item></ChildSounds></Item>\n')


def _sound(name: str, folder: str, t: dict) -> str:
    files = songbank.sides(t["channels"], t["id"])
    return _streaming(name, name, t) + "".join(
        f'<Item type="SimpleSound"><Name>{name}_{side}</Name><Header><Flags value="0x00800040"/><Pan value="{pan}"/><SpeakerMask value="0"/></Header>'
        f'<ContainerName>{folder}/{t["id"]}</ContainerName><FileName>{file}</FileName><WaveSlotIndex value="0"/></Item>\n' for side, pan, file in (("l", 307, files[0]), ("r", 53, files[-1])))


def _track_list(name: str, category: int, rows: list) -> str:
    return (f'<Item type="RadioStationTrackList"><Name>{name}</Name><Flags value="0xAAAAAAA0"/><Category value="{category}"/><NumHistorySpaceElems value="10"/><Tracks>'
            + "".join(f"<Item><Context/><SoundRef>{sound}</SoundRef></Item>" for _, sound in rows) + "</Tracks></Item>\n")


def _station(s: dict, lists: list[str]) -> str:
    kinds = {t["kind"] for t in s["tracks"]}
    flags = MIX if len(lists) == 1 and lists[0].endswith("_programme") else PICKED ^ (JINGLES_ONLY if "jingle" in kinds and "advert" not in kinds else 0)
    return (f'<Item type="RadioStationSettings"><Name>{s["name"].lower()}</Name><Flags value="0x{flags:08X}"/><WheelPosition value="{s["wheel"]}"/><Genre value="{GENRES[s["genre"]]}"/>'
            f'<AmbientRadioVol value="0"/><RadioName>{s["name"]}</RadioName><TrackList>{"".join(f"<Item>{n}</Item>" for n in lists)}</TrackList></Item>\n')


def _lua(res: str, data: dict, said: list) -> str:
    out = ["-- Written by `fivemforge audio radio`. Change names and titles in radio.json, then: fivemforge audio radio update <resource>", "Radio = {"]
    hide = data["hide_game_stations"]
    out.append(f"    hide = {'{ ' + ', '.join(lua_string(str(n)) for n in (stations.game() if hide is True else hide or [])) + ' }'},")
    out.append("    stations = {")
    for s, lists in zip(data["stations"], said):
        together = f"list = {lua_string(lists[0][0])}, " if lists[0][0].endswith("_programme") else ""
        out.append(f"        {{ name = {lua_string(s['name'])}, label = {lua_string(s['label'])}, {together}titles = {{")
        out += [f"            [{t['text']}] = {{ {lua_string(t.get('title') or t['id'])}, {lua_string(t.get('artist') or '')} }}," for t in s["tracks"] if t.get("text")]
        out.append("        } },")
    return "\n".join([*out, "    },", "}", ""])


def _manifest(res: str, data: dict) -> str:
    return f"""fx_version 'cerulean'
game 'gta5'

description {lua_string(data['stations'][0]['label'] + ' on the radio wheel')}
version '1.0.0'

client_scripts {{
    'data/radio.lua',
    'client/main.lua',
}}

files {{
    'data/*.rel',
    '{data['folder']}/*.awc',
}}

data_file 'AUDIO_WAVEPACK' '{data['folder']}'
data_file 'AUDIO_SOUNDDATA' 'data/{res}_sounds.dat' -- the file on disk is {res}_sounds.dat54.rel
data_file 'AUDIO_GAMEDATA' 'data/{res}_game.dat' -- the file on disk is {res}_game.dat151.rel
"""
