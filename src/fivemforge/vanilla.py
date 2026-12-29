"""Names from the user's own GTA V: files, archetypes, texture dictionaries, vehicles, peds, weapons and sounds of the installed build.

    vanilla.folder()                      # the Legacy game folder: `config gta`, else Steam, Rockstar Launcher or Epic
    vanilla.build_index()                 # read every archive once, into <home>/cache/vanilla; only changed archives the next time
    vanilla.ready()                       # is there an index
    vanilla.names(0x6BA514AC)             # [{"name", "kind"}]: what a hash can stand for
    vanilla.has("ytd", "vehshare")        # does the game have this file, archetype, vehicle ...
    vanilla.archetype("prop_bench_01a")   # LOD distance, box, texture dictionary, ytyp

The game folder is only read. What comes out are names, sizes and boxes, kept in the cache of this PC: no game file, no upload, nothing in the
repository. Everything works without the index, with the smaller tables the forge ships; the index adds the installed build and names for hashes.

Load order is the game's: base archives, update.rpf, then each pack of dlclist.xml with its dlc_patch on top. The last one wins.
"""

from __future__ import annotations

import difflib
import gzip
import json
import mmap
import os
import re
import sqlite3
import struct
import time
from collections import Counter
from functools import lru_cache
from pathlib import Path

from . import rage
from .util import ForgeError, config, home, joaat, load_json, read_text

EXE, EXE_ENHANCED = "GTA5.exe", "GTA5_Enhanced.exe"
FORMAT = 1  # of the database; a change makes the next `index` build it again
MODELS = ("ydr", "yft", "ydd")

# Which names a meta file defines: file name, kind, expression.
_METAS = (
    (r"vehicles\.", "vehicle", r"<modelName>\s*([^<\s]+)"),
    (r"handling\.", "handling", r"<handlingName>\s*([^<\s]+)"),
    (r"carcols\.", "mod kit", r"<kitName>\s*([^<\s]+)"),
    (r"vehiclelayouts", "vehicle layout", r"<Name>\s*(LAYOUT_[^<\s]+)"),
    (r"peds\.", "ped", r"<Name>\s*([^<\s]+)</Name>\s*<PropsName>"),
    (r"weapon", "weapon", r"<Name>\s*((?:WEAPON|GADGET|VEHICLE_WEAPON)_[^<\s]+)"),
    (r"weapon", "weapon component", r"<Name>\s*(COMPONENT_[^<\s]+)"),
    (r"weapon", "ammo", r"<Name>\s*(AMMO_[^<\s]+)"),
)


# ---- the game folder -------------------------------------------------------------------------------------------------------------------


def _registry(root: str, key: str, value: str) -> str:
    try:
        import winreg

        with winreg.OpenKey(getattr(winreg, root), key) as k:
            return str(winreg.QueryValueEx(k, value)[0])
    except (ImportError, OSError):
        return ""


def _places():
    """Folders where a launcher says it put the game."""
    steam = [Path(p) for p in (_registry("HKEY_CURRENT_USER", r"Software\Valve\Steam", "SteamPath"),) if p]
    steam += [Path.home() / p for p in (".steam/steam", ".local/share/Steam")]
    for root in steam:
        listed = root / "steamapps" / "libraryfolders.vdf"
        libraries = re.findall(r'"path"\s+"([^"]+)"', read_text(listed)) if listed.is_file() else []
        for library in (root, *(Path(p.replace("\\\\", "\\")) for p in libraries)):
            yield library / "steamapps" / "common" / "Grand Theft Auto V"
    rockstar = _registry("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\Rockstar Games\Grand Theft Auto V", "InstallFolder")
    if rockstar:
        yield Path(rockstar)
    for item in sorted(Path(os.environ.get("ProgramData") or "/nowhere").glob("Epic/EpicGamesLauncher/Data/Manifests/*.item")):
        try:
            yield Path(load_json(item)["InstallLocation"])
        except (OSError, ValueError, KeyError, TypeError):
            continue


def is_game(folder: Path) -> bool:
    return all((folder / f).is_file() for f in (EXE, "common.rpf", "update/update.rpf"))


def folder() -> Path:
    """The Legacy game folder. An Enhanced install does not count: its archives and files are other formats."""
    set_by_hand = config().get("gta")
    if set_by_hand:
        path = Path(set_by_hand)
        if is_game(path):
            return path.resolve()
        why = (
            "is GTA V Enhanced; the index needs a Legacy install"
            if (path / EXE_ENHANCED).is_file()
            else f"has no {EXE}, common.rpf and update/update.rpf"
        )
        raise ForgeError(
            f"the folder in the setting `gta` {why}",
            "set the folder of GTA V Legacy, or clear the setting to look for it: fivemforge config gta=",
            next='fivemforge config gta="<your Grand Theft Auto V folder>"',
        )
    for path in _places():
        if is_game(path):
            return path.resolve()
    raise ForgeError(
        "no GTA V Legacy found in the libraries of Steam, the Rockstar Launcher and Epic",
        "give the folder that holds GTA5.exe; without a game on this PC the forge uses the tables it ships",
        next='fivemforge config gta="<your Grand Theft Auto V folder>"',
    )


def found() -> Path | None:
    """The same without an error, for commands that can do without a game."""
    try:
        return folder()
    except ForgeError:
        return None


def game_build(game: Path) -> int:
    """3889 for 1.0.3889.0, from the version record of GTA5.exe."""
    try:
        with open(game / EXE, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
            at = m.find(b"\xbd\x04\xef\xfe\x00\x00\x01\x00")
            return struct.unpack("<HHHH", m[at + 8 : at + 16])[3] if at >= 0 else 0
    except (OSError, ValueError, struct.error):
        return 0


def archives(game: Path) -> list[Path]:
    """Every archive of the game, the largest first. The `mods` folder of OpenIV is not the game."""
    found = [p for p in game.rglob("*.rpf") if p.relative_to(game).parts[0].lower() != "mods"]
    return sorted(found, key=lambda p: (-p.stat().st_size, str(p)))


# ---- reading the archives ----------------------------------------------------------------------------------------------------------------


def _cache() -> Path:
    return home() / "cache" / "vanilla"


def _database() -> Path:
    return _cache() / "names.db"


def _scan_file(game: Path, archive: Path) -> Path:
    """Named after size and time of the archive, so an interrupted run and a game update both know what is still to do."""
    s = archive.stat()
    return _cache() / "scans" / f"{'~'.join(archive.relative_to(game).parts)}~{s.st_size:x}~{int(s.st_mtime):x}.gz"


def build_index(rebuild: bool = False) -> dict:
    game, began = folder(), time.monotonic()
    every = archives(game)
    scans = {p: _scan_file(game, p) for p in every}
    if rebuild:
        for f in scans.values():
            f.unlink(missing_ok=True)
    todo = [p for p in every if not scans[p].is_file()]
    marks = sorted(f.name for f in scans.values())
    if not todo and ready() and _about().get("scans") == marks and _about().get("format") == FORMAT:
        return {"changed": False, "archives": len(every), **about()}
    failed = {}
    for path, answer in zip(todo, rage.batch([["game-scan", p, scans[p], "--game", game] for p in todo])):
        if answer.get("ok"):
            continue
        if str(answer.get("error", "")).startswith("usage:"):
            raise ForgeError(
                "the installed asset converter cannot read the game yet: it is older than this checkout",
                "build it again, about 20 seconds",
                next="fivemforge setup rage",
            )
        failed[path.relative_to(game).as_posix()] = answer.get("error", "no answer")
    if len(failed) == len(every):
        raise ForgeError(
            f"no archive could be read: {next(iter(failed.values()))}", "check that the game starts, and that nothing is updating it now"
        )
    for old in set((_cache() / "scans").glob("*.gz")) - set(scans.values()):
        old.unlink()
    counts = _merge(
        {p.relative_to(game).as_posix(): f for p, f in scans.items() if f.is_file()},
        {"build": game_build(game), "folder": str(game), "scans": marks, "format": FORMAT, "failed": failed},
    )
    return {
        "changed": True,
        "archives": len(every),
        "read_now": len(todo) - len(failed),
        **about(),
        **({"failed": failed} if failed else {}),
        **({"unreadable_files": counts["unreadable"]} if counts["unreadable"] else {}),
        "took_s": round(time.monotonic() - began, 1),
    }


def _rows(path: Path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


def _packs(scans: dict[str, Path]) -> dict[str, int]:
    """DLC pack -> place in the load order."""
    text = (
        next((r[2] for r in _rows(scans["update/update.rpf"]) if r[0] == "m" and r[1].endswith("common/data/dlclist.xml")), "")
        if "update/update.rpf" in scans
        else ""
    )
    listed = [x.strip("/").split("/")[-1].lower() for x in re.findall(r"dlcpacks:/([^<\s]*)", text)]
    first = sorted({r[1].split("/")[1] for r in _rows(scans["x64w.rpf"]) if r[1].startswith("dlcpacks/")}) if "x64w.rpf" in scans else []
    return {name: i for i, name in enumerate([p for p in first if p not in listed] + listed)}


def _rank(archive: str, inner: str, packs: dict[str, int]) -> int | None:
    """Higher loads later; None: a pack the game does not list, so somebody added it."""
    whole = f"{archive}/{inner}".lower()
    pack = re.search(r"/dlc(packs|_patch)/([^/]+)/", whole)
    if pack:
        return 2 + 2 * packs[pack[2]] + (pack[1] == "_patch") if pack[2] in packs else None
    return int(whole.startswith("update/"))


def _file_name(inner: str) -> str:
    """Clothing of a ped lies in a folder of its name; everywhere else the game knows a file by its own name only."""
    parts = inner.rsplit("/", 2)
    stem = parts[-1].rpartition(".")[0]
    in_folder = len(parts) == 3 and parts[0].endswith(".rpf") and not parts[1].endswith(".rpf")
    return f"{parts[1]}^{stem}" if in_folder else stem


def _merge(scans: dict[str, Path], facts: dict) -> dict:
    packs = _packs(scans)
    files, archetypes, textures, words, unreadable = {}, {}, {}, {}, 0
    for archive, scan in scans.items():
        for row in _rows(scan):
            what, inner = row[0], row[1]
            if what == "n":
                for name in row[1:]:
                    words.setdefault((name.lower(), "sound"), (name, archive))
                continue
            if what == "e":
                unreadable += 1
                continue
            rank = _rank(archive, inner, packs)
            if rank is None:
                continue
            at = f"{archive}/{inner}"
            if what == "f":
                key = (_file_name(inner), row[2])
                if key not in files or files[key][0] < rank:
                    files[key] = (rank, at, row[3])
            elif what == "a":
                if row[2] not in archetypes or archetypes[row[2]][0] <= rank:
                    archetypes[row[2]] = (rank, at, *row[3:])
            elif what == "t":
                name = _file_name(inner)
                if name not in textures or textures[name][0] < rank:
                    textures[name] = (rank, at, [])
                if textures[name][1] == at:
                    textures[name][2].append(row[2:])
            elif what == "m":
                base = inner.rsplit("/", 1)[-1]
                for pattern, kind, rx in _METAS:
                    if re.match(pattern, base):
                        for name in re.findall(rx, row[2]):
                            if not name.startswith("hash_"):
                                words.setdefault((name.lower(), kind), (name, at))
    hashed = lru_cache(maxsize=None)(joaat)
    by_hash = {hashed(stem): stem for (stem, kind) in files if kind not in MODELS}
    by_hash.update((hashed(stem), stem) for (stem, kind) in files if kind in MODELS)
    dictionaries = {hashed(stem): stem for (stem, kind) in files if kind == "ytd"}
    part = _database().with_suffix(".part")
    part.unlink(missing_ok=True)
    db = sqlite3.connect(part)
    try:
        db.executescript("""PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
            CREATE TABLE files(name TEXT, kind TEXT, hash INTEGER, at TEXT, memory INTEGER, PRIMARY KEY(name, kind)) WITHOUT ROWID;
            CREATE TABLE words(name TEXT, kind TEXT, hash INTEGER, at TEXT);
            CREATE TABLE archetypes(hash INTEGER PRIMARY KEY, name TEXT, kind TEXT, flags INTEGER, lod REAL, txd TEXT, box TEXT, at TEXT);
            CREATE TABLE textures(dictionary TEXT, name TEXT, hash INTEGER, width INTEGER, height INTEGER, format TEXT, mips INTEGER);
            CREATE TABLE about(facts TEXT);""")
        db.executemany("INSERT INTO files VALUES (?,?,?,?,?)", ((n, k, hashed(n), at, size) for (n, k), (_, at, size) in sorted(files.items())))
        db.executemany("INSERT INTO words VALUES (?,?,?,?)", ((name, kind, hashed(name), at) for (_, kind), (name, at) in sorted(words.items())))
        db.executemany(
            "INSERT INTO archetypes VALUES (?,?,?,?,?,?,?,?)",
            (
                (h, by_hash.get(h), kind, flags, lod, dictionaries.get(txd) or (f"0x{txd:08X}" if txd else None), json.dumps(box), at)
                for h, (_, at, kind, flags, lod, txd, _, _, box) in sorted(archetypes.items())  # in order of the key: a hard disk reads it in one go
            ),
        )
        db.executemany(
            "INSERT INTO textures VALUES (?,?,?,?,?,?,?)",
            ((d, name, hashed(name), w, h, fmt, mips) for d, (_, _, rows) in sorted(textures.items()) for name, w, h, fmt, mips in rows),
        )
        db.executescript("""CREATE INDEX file_hash ON files(hash); CREATE INDEX word_hash ON words(hash); CREATE INDEX texture_hash ON textures(hash);
            CREATE INDEX in_dictionary ON textures(dictionary);""")
        counts = {
            "files": len(files),
            "archetypes": len(archetypes),
            "archetypes_named": sum(h in by_hash for h in archetypes),
            "textures": sum(len(t[2]) for t in textures.values()),
            "packs": len(packs),
            "names": dict(Counter(kind for _, kind in words)),
        }
        db.execute("INSERT INTO about VALUES (?)", (json.dumps({**facts, "counts": counts}),))
        db.commit()
    finally:
        db.close()
    close()
    try:
        os.replace(part, _database())
    except PermissionError:
        raise ForgeError(
            "the index is in use by another fivemforge command",
            "run it again when that one is done; what was read is kept",
            next="fivemforge vanilla index",
        ) from None
    return {**counts, "unreadable": unreadable}


# ---- asking the index --------------------------------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _open(path: str, stamp: int):
    return sqlite3.connect(f"{Path(path).as_uri()}?mode=ro", uri=True, check_same_thread=False)


def close() -> None:
    """Let go of the file, so that it can be replaced."""
    if _open.cache_info().currsize:
        connection = _db()
        _open.cache_clear()
        if connection:
            connection.close()


def _db():
    p = _database()
    try:
        return _open(str(p), 0)
    except sqlite3.Error:
        return None


def ready() -> bool:
    return _database().is_file()


def _ask(sql: str, *values) -> list[tuple]:
    if not ready():
        return []
    try:
        return _db().execute(sql, values).fetchall()
    except (sqlite3.Error, AttributeError):
        return []


def _about() -> dict:
    rows = _ask("SELECT facts FROM about")
    return json.loads(rows[0][0]) if rows else {}


def about() -> dict:
    """{"build", "folder", counts}: what the index holds."""
    a = _about()
    return {"build": a["build"], "folder": a["folder"], **a["counts"]} if a else {}


def outdated() -> bool:
    """Did the game change since the index was made? Looks at size and time of the archives only."""
    a = _about()
    game = Path(a.get("folder", ""))
    return bool(a) and is_game(game) and sorted(_scan_file(game, p).name for p in archives(game)) != a["scans"]


def names(h: int) -> list[dict]:
    """What a joaat can stand for in the installed game."""
    h &= 0xFFFFFFFF
    found: dict[str, list] = {}
    for name, kind in (
        *_ask("SELECT name, kind FROM words WHERE hash = ? ORDER BY kind DESC", h),
        *_ask("SELECT name, 'archetype' FROM archetypes WHERE hash = ? AND name IS NOT NULL", h),
        *_ask("SELECT name, kind || ' file' FROM files WHERE hash = ?", h),
        *_ask("SELECT DISTINCT name, 'texture' FROM textures WHERE hash = ?", h),
    ):
        found.setdefault(name.lower(), []).append((name, kind))
    return [{"name": rows[0][0], "in": list(dict.fromkeys(k for _, k in rows))} for rows in found.values()]


def has(kind: str, name: str) -> bool:
    """A file by its type (ytd, ydr ...), or a vehicle, ped, weapon ... by its kind."""
    return bool(
        _ask("SELECT 1 FROM files WHERE name = ? AND kind = ?", name.lower(), kind)
        or _ask("SELECT 1 FROM words WHERE hash = ? AND kind = ?", joaat(name), kind)
    )


def folder_of_clothes(name: str) -> bool:
    """Does the game have clothes in a folder of this name, such as mp_m_freemode_01_mp_m_2023_02?"""
    name = name.lower()
    return bool(_ask("SELECT 1 FROM files WHERE name >= ? AND name < ? LIMIT 1", f"{name}^", f"{name}_"))


def archetype(model: str | int) -> dict | None:
    rows = _ask(
        "SELECT hash, name, kind, flags, lod, txd, box, at FROM archetypes WHERE hash = ?",
        model & 0xFFFFFFFF if isinstance(model, int) else joaat(model),
    )
    if not rows:
        return None
    h, name, kind, flags, lod, txd, box, at = rows[0]
    box = json.loads(box)
    return {
        "name": name or (model if isinstance(model, str) else f"0x{h:08X}"),
        "hash": h,
        "kind": kind,
        "flags": flags,
        "lod": lod,
        "txd": txd,
        "lo": box[:3],
        "hi": box[3:],
        "at": at,
    }


def textures(dictionary: str) -> list[dict]:
    return [
        dict(zip(("name", "width", "height", "format", "mips"), row))
        for row in _ask("SELECT name, width, height, format, mips FROM textures WHERE dictionary = ? ORDER BY name", dictionary.lower())
    ]


def dictionaries_with(texture: str) -> list[str]:
    return [r[0] for r in _ask("SELECT DISTINCT dictionary FROM textures WHERE hash = ? ORDER BY dictionary", joaat(texture))]


def search(text: str, kind: str | None = None, limit: int = 20) -> tuple[list[dict], int]:
    """Names that hold every word of the text, the shortest first."""
    parts = [w.replace("%", "").replace("_", r"\_") for w in text.lower().split()] or [""]
    like = " AND ".join(["name LIKE ? ESCAPE '\\'"] * len(parts))
    rows = []
    for table, label, more, at in (
        ("words", "kind", "", "at"),
        ("archetypes", "'archetype'", "name IS NOT NULL AND ", "at"),
        ("files", "kind", "", "at"),
        ("textures", "'texture'", "", "'in ' || dictionary"),
    ):
        if kind and label != "kind" and label != f"'{kind}'":
            continue  # millions of rows that cannot be of this kind
        only = "kind = ? AND " if kind and label == "kind" else ""
        rows += _ask(f"SELECT name, {label}, {at} FROM {table} WHERE {only}{more}{like} ORDER BY 2 DESC", *([kind] if only else []), *(f"%{p}%" for p in parts))
    found: dict[str, dict] = {}
    for name, k, where in rows:
        one = found.setdefault(name.lower(), {"name": name, "kinds": [], "at": where})
        if k not in one["kinds"]:
            one["kinds"].append(k)
    out = sorted(found.values(), key=lambda r: (len(r["name"]), r["name"]))
    return out[:limit], len(out)


def kinds() -> list[str]:
    return sorted(
        {r[0] for r in _ask("SELECT DISTINCT kind FROM words")} | {r[0] for r in _ask("SELECT DISTINCT kind FROM files")} | {"archetype", "texture"}
    )


def file(name: str, kind: str) -> dict | None:
    rows = _ask("SELECT at, memory FROM files WHERE name = ? AND kind = ?", name.lower(), kind)
    return {"at": rows[0][0], "memory": rows[0][1]} if rows else None


def near(text: str, count: int = 5) -> list[str]:
    """Names close to a misspelled one: same beginning, or all but one of its words."""
    text = text.lower().replace(" ", "_")
    pool = {r[0].lower() for r in _ask("SELECT name FROM files WHERE name >= ? AND name < ? AND instr(name, '^') = 0", text[:3], text[:3] + "\x7f")}
    pool |= {r[0].lower() for r in _ask("SELECT name FROM words WHERE kind != 'sound'")}
    return difflib.get_close_matches(text, pool, count, 0.75)
