"""A server folder and its database in one zip, proven before it counts, and the way back.

    backup.json    what is inside: names, rows per table, what could not be saved and why
    database.sql   a dump that is consistent while the server runs
    server/**      the folder without caches and without database files
    txdata/**      admins, settings and player list of txAdmin

A file of a running database is never copied. MariaDB is dumped, SQLite files go through SQLite's own backup, and a key-value
store (db/, what SetResourceKvp writes on Legacy) is saved only while no server holds its lock.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import tempfile
import time
import zipfile
import zlib
from contextlib import closing
from pathlib import Path

from .. import __version__
from ..util import ForgeError, clip, load_json, read_text, replace_retry, save_json, write_text
from . import cfg, database, is_server, process, quote, settings, state_dir

LEFT = {  # below the server folder: never saved, never touched by a restore
    ".fivemforge": "state, logs and earlier backups of the forge",
    ".git": "Git's own history: push it",
    "mariadb": "files of a running database; its content is in database.sql",
    "cache": "made again at the next start",
    "crashes": "crash reports",
    "logs": "logs",
    "profiler": "profiler recordings",
}
PACKED = {
    ".ydr",
    ".ydd",
    ".yft",
    ".ytd",
    ".ybn",
    ".ycd",
    ".ypt",
    ".rpf",
    ".awc",
    ".ogg",
    ".mp3",
    ".webm",
    ".mp4",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".zip",
    ".gz",
    ".woff2",
}
SQLITE = b"SQLite format 3\0"
BY_HAND = "mariadb-dump --single-transaction --quick --routines --events <database> > database.sql"


# ---- what is there -------------------------------------------------------------------------------------------------------------


def _held(store: Path) -> bool:
    """Whether a server has this key-value store open. RocksDB locks the file LOCK for as long as it runs."""
    try:
        with open(store / "LOCK", "r+b") as f:
            if os.name != "nt":
                import fcntl

                fcntl.lockf(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except OSError:
        return True


def _walk(server: Path, resources: bool) -> dict:
    """{files, sqlite: relative paths, held: {path: why it cannot be read now}, left: {path: reason}, bytes}"""
    out: dict = {"files": [], "sqlite": [], "held": {}, "left": {}, "bytes": 0}
    for top, dirs, files in os.walk(server):
        here = Path(top)
        rel = here.relative_to(server).as_posix()
        at = "" if rel == "." else rel + "/"
        for d in sorted(dirs):
            if not at and d in LEFT:
                out["left"][d] = LEFT[d]
            elif not at and d == "resources" and not resources:
                out["left"][d] = "left out as asked"
            elif d == ".git":
                out["left"][at + d] = LEFT[".git"]
            elif (here / d).is_symlink() or getattr(os.path, "isjunction", lambda _: False)(here / d):
                out["left"][at + d] = "a link to another folder; save that one by itself"
        dirs[:] = sorted(d for d in dirs if at + d not in out["left"])
        if "CURRENT" in files and "LOCK" in files and _held(here):
            out["held"][rel] = "a server has this key-value store open; it can be saved while the server is stopped"
            dirs[:] = []
            continue
        if at and not dirs and not files:
            out["files"].append(at)  # an empty category such as [local]/ is named in server.cfg
        bases = set()
        for name in sorted(files):
            try:
                with open(here / name, "rb") as f:
                    if f.read(16) == SQLITE:
                        bases.add(name)
            except OSError:
                out["held"][at + name] = "another program has it open"
        for name in sorted(files):
            if at + name in out["held"]:
                continue
            if any(name == b + end for b in bases for end in ("-wal", "-shm", "-journal")):
                continue
            out["sqlite" if name in bases else "files"].append(at + name)
            out["bytes"] += (here / name).stat().st_size
    return out


def _txdata(server: Path, given: str | None) -> tuple[Path | None, list[str]]:
    """The folder txAdmin keeps its data in, and the files worth saving. A server made by txAdmin lies inside of it."""
    if given and not (Path(given) / "admins.json").is_file():
        raise ForgeError(f"{given} is not the data folder of txAdmin: no admins.json in it", "it is called txData, or what TXHOST_DATA_PATH says")
    base = Path(given).resolve() if given else server.parent
    if not (base / "admins.json").is_file():
        return None, []
    found = [base / "admins.json", *sorted(base.glob("*/config.json")), *sorted(base.glob("*/data/playersDB.json"))]
    return base, [p.relative_to(base).as_posix() for p in found if server not in p.parents]


def _login(server: Path, skipped: bool) -> dict | None:
    """The database to dump, reachable from here. None when the server has none, or when it was left out on purpose."""
    who = None if skipped else database.login(server)
    if not who:
        return None
    again = f"fivemforge server backup {quote(server)} --without database"
    if who["host"] not in database.LOOPBACK:
        raise ForgeError(
            f"the database is on another machine ({who['host']}); the forge does not reach out to it",
            f"dump it there: {BY_HAND}. Then save the rest here with --without database",
            next=again,
        )
    if database._port_free(who["port"]):
        raise ForgeError(
            f"the database of this server does not answer on port {who['port']}",
            "start it, or leave it out on purpose with --without database",
            next=f"fivemforge db start {quote(server)}",
        )
    return database._login_here(server)


# ---- saving ---------------------------------------------------------------------------------------------------------------------


def _copy_sqlite(src: Path, dest: Path) -> None:
    """A copy through SQLite itself, whole also while a server writes; the copy is checked."""
    with closing(sqlite3.connect(f"{src.resolve().as_uri()}?mode=ro", uri=True, timeout=20)) as a, closing(sqlite3.connect(dest)) as b:
        a.backup(b)
        b.execute("PRAGMA journal_mode = DELETE")
        state = b.execute("PRAGMA integrity_check").fetchone()[0]
    if state != "ok":
        raise ForgeError(f"{src.name} is damaged: {state}", "stop the server and look at that database first")


def _whole_json(p: Path) -> tuple[bytes, str | None]:
    """The content, and what is wrong with it. txAdmin rewrites these files while it runs, so one that does not read as JSON gets a second look."""
    own_copy = p.with_name(p.stem + ".backup.json")  # txAdmin makes one of its player list
    for file in [*[p] * 8, own_copy]:
        try:
            data = file.read_bytes()
            json.loads(data)
            return data, f"{p} is damaged; {own_copy.name} was saved in its place" if file == own_copy else None
        except (OSError, ValueError):
            time.sleep(0.2)
    return p.read_bytes(), f"{p} is damaged, and was saved as it is"


def _prove(dump: Path, live: dict) -> tuple[dict | None, str]:
    """Load the dump into an empty throwaway database: ({table: rows}, what that showed)."""
    if not database.probe()["ready"]:
        return None, "not loaded anywhere: `fivemforge setup mariadb` lets the forge try each dump in an empty database"
    with database.scratch() as who:
        database.source(who, dump)
        got = database.contents(who)
    gone = sorted({*live["tables"], *live["views"]} - {*got["tables"], *got["views"]})
    if gone:
        raise ForgeError(f"the dump lacks {', '.join(gone[:8])}", "nothing was saved; the login may see less than the whole database")
    return got["tables"], f"loaded into an empty database: {len(got['tables'])} tables, {sum(got['tables'].values())} rows"


def _name(server: Path) -> str:
    return re.sub(r"[^\w-]+", "_", server.name).strip("_") or "server"


def _made_from(archive: Path) -> str | None:
    """The folder a backup was made from: two servers may have the same name and one folder for their backups."""
    try:
        with zipfile.ZipFile(archive) as z:
            return json.loads(z.read("backup.json")).get("folder")
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        return None


def _target(server: Path, out: str | None) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    if out and out.lower().endswith(".zip"):
        p = Path(out).resolve()
    else:
        p = (Path(out).resolve() if out else server / ".fivemforge" / "backups") / f"{_name(server)}-{stamp}.zip"
    if server in p.parents and server / ".fivemforge" not in p.parents:
        raise ForgeError(f"{p.parent} is inside the server folder and would be saved with it", "--out <folder outside of it>, best on another disk")
    if p.exists():
        raise ForgeError(f"{p} exists", "name a new file, or a folder")
    return p


def backup(
    server: Path, out: str | None = None, without: list[str] = (), txdata: str | None = None, keep: int | None = None, dry: bool = False
) -> dict:
    if keep is not None and keep < 1:
        raise ForgeError(f"--keep {keep} would delete every backup", "1 or more")
    target = _target(server, out)
    who = _login(server, "database" in without)
    found = _walk(server, "resources" not in without)
    base, tx = _txdata(server, txdata)
    plan = {
        "server": str(server),
        "zip": str(target),
        "database": who["database"] if who else None,
        "files": len(found["files"]) + len(found["sqlite"]),
        "bytes": found["bytes"],
        **({"sqlite": found["sqlite"]} if found["sqlite"] else {}),
        **({"txadmin": tx} if tx else {}),
        **({"not_saved": found["held"]} if found["held"] else {}),
        "left_out": found["left"],
    }
    if dry:
        return {**plan, "dry_run": True, "next": f"fivemforge server backup {quote(server)}"}

    target.parent.mkdir(parents=True, exist_ok=True)
    if not out:
        state_dir(server)  # with its .gitignore
    t = time.time()
    with tempfile.TemporaryDirectory(prefix=".backup-", dir=target.parent, ignore_cleanup_errors=True) as td:
        tmp, about, proof, damaged = Path(td), {}, None, []
        if who:
            live = database.contents(who)
            database.dump(server, tmp / "database.sql")
            rows, proof = _prove(tmp / "database.sql", live)
            about = {
                "name": who["database"],
                "tables": rows or dict.fromkeys(live["tables"]),
                **({"not_innodb": live["others"]} if live["others"] else {}),
            }
        part = tmp / "part.zip"
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=4, strict_timestamps=False) as z:
            if who:
                z.write(tmp / "database.sql", "database.sql")
            for name in found["files"]:
                kind = zipfile.ZIP_STORED if Path(name).suffix.lower() in PACKED else None
                z.write(server / name, f"server/{name}", kind)
            for i, name in enumerate(found["sqlite"]):
                _copy_sqlite(server / name, tmp / f"{i}.db")
                z.write(tmp / f"{i}.db", f"server/{name}")
            for name in tx:
                data, wrong = _whole_json(base / name)
                z.writestr(f"txdata/{name}", data)
                damaged += [wrong] if wrong else []
            z.writestr(
                "backup.json",
                json.dumps(
                    {
                        "format": 1,
                        "forge": __version__,
                        "server": server.name,
                        "folder": str(server),
                        "made": time.strftime("%Y-%m-%d %H:%M:%S"),
                        "edition": settings(server)["edition"],
                        "database": about or None,
                        "left_out": found["left"],
                        "not_saved": found["held"],
                    },
                    indent=2,
                ),
            )
        with zipfile.ZipFile(part) as z:
            if bad := z.testzip():
                raise ForgeError(f"{bad} does not read back from the zip", "check the disk; nothing was kept")
        replace_retry(part, target)
    out_row = {
        **plan,
        "zip_bytes": target.stat().st_size,
        "proven": ["every file in the zip reads back", *([proof] if proof and proof.startswith("loaded") else [])],
        "took_seconds": round(time.time() - t, 1),
    }
    if proof and not proof.startswith("loaded"):
        out_row["not_proven"] = [proof]
    if damaged:
        out_row["damaged"] = damaged
    if about.get("not_innodb"):
        out_row["watch"] = f"not InnoDB, so rows written during the dump can be torn: {', '.join(about['not_innodb'][:8])}"
    if keep:
        rx = re.compile(rf"{re.escape(_name(server))}-\d{{8}}-\d{{6}}\.zip")
        mine = sorted(p for p in target.parent.iterdir() if rx.fullmatch(p.name) and _made_from(p) == str(server))
        for p in mine[:-keep]:
            p.unlink()
        out_row["deleted_old"] = [p.name for p in mine[:-keep]]
    out_row["private"] = "the zip holds secrets.cfg, so the licence key and the database login: never share it or put it into Git"
    out_row["then"] = "copy it to another machine" + ("" if out else "; this one lies on the same disk as the server")
    out_row["next"] = f"fivemforge server restore {quote(server)} --from {quote(target)} --dry-run"
    return out_row


# ---- the way back -----------------------------------------------------------------------------------------------------------------


def _open(archive: Path) -> dict:
    """backup.json of a zip whose every byte was read."""
    try:
        with zipfile.ZipFile(archive) as z:
            about = json.loads(z.read("backup.json"))
            bad = z.testzip()
    except FileNotFoundError:
        raise ForgeError(f"no such file: {archive}", "give the zip that `server backup` wrote") from None
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as e:
        raise ForgeError(f"{archive} is not a whole backup of the forge: {e}", "give a zip that `server backup` wrote") from e
    if bad:
        raise ForgeError(f"{archive} is damaged at {bad}", "use another backup")
    if about.get("format") != 1:
        raise ForgeError(f"{archive} has the format {about.get('format')}, this forge knows 1", "update the forge")
    return about


def _tops(server: Path, keep: set[str]) -> list[Path]:
    """What a restore replaces: everything at the top of the server folder except what is left alone."""
    return sorted(p for p in server.iterdir() if p.name not in LEFT and p.name not in keep)


def _move_all(rows: list[tuple[Path, Path]]) -> None:
    """Every rename or none."""
    done = []
    try:
        for a, b in rows:
            b.parent.mkdir(parents=True, exist_ok=True)
            replace_retry(a, b)
            done.append((a, b))
    except OSError as e:
        for a, b in reversed(done):
            replace_retry(b, a)
        raise ForgeError(
            f"{rows[len(done)][0]} cannot be moved, nothing was changed: {e.strerror}",
            "close the program that uses it: the server, txAdmin, an editor",
        ) from e


def _keep_login(server: Path, value: str) -> None:
    """The restored settings with the database login of today: password and port may have changed since."""
    line = cfg.parse(server).get("mysql_connection_string")
    if not line or line.convar[1] == value:
        return
    p = server / line.file
    text = read_text(p).split("\n")
    text[line.line - 1] = f'set mysql_connection_string "{value}"'
    write_text(p, "\n".join(text))


def _crc(p: Path) -> int:
    n = 0
    with open(p, "rb") as f:
        while chunk := f.read(1 << 20):
            n = zlib.crc32(chunk, n)
    return n


def _same(server: Path, z: zipfile.ZipFile, keep: set[str], limit: int) -> dict:
    """How many files a restore changes, brings back and takes away."""
    inside = {n[7:]: z.getinfo(n) for n in z.namelist() if n.startswith("server/") and not n.endswith("/") and n[7:].split("/")[0] not in keep}
    out = {"same": 0, "changed": [], "comes_back": [], "goes_away": []}
    for name, info in inside.items():
        p = server / name
        if not p.is_file():
            out["comes_back"].append(name)
        elif p.stat().st_size == info.file_size and _crc(p) == info.CRC:
            out["same"] += 1
        else:
            out["changed"].append(name)
    for top in _tops(server, keep):
        for p in sorted(top.rglob("*")) if top.is_dir() else [top]:
            if p.is_file() and p.relative_to(server).as_posix() not in inside:
                out["goes_away"].append(p.relative_to(server).as_posix())
    return {k: v if k == "same" else clip(v, limit, "--full") for k, v in out.items()}


def _apply(server: Path, files: Path | None, sql: Path | None, keep: set[str], missing: list[str]) -> dict:
    """Put `files` and `sql` in the place of today's, which go to a folder of their own. A failure brings today's back."""
    now = time.time()
    before = state_dir(server) / f"before-restore-{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}-{int(now * 1000) % 1000:03}"
    before.mkdir()
    save_json(before / "restore.json", {"keep": sorted(keep), "stays": missing})
    who, login = database._login_here(server) if sql else None, cfg.parse(server).value("mysql_connection_string")
    if who:
        database.dump(server, before / "database.sql")
    out: dict = {"before": str(before)}
    moved: list[tuple[Path, Path]] = []
    if files:
        rows = [(p, before / "files" / p.name) for p in _tops(server, keep)] + [
            (p, server / p.name) for p in sorted(files.iterdir()) if p.name not in keep
        ]
        _move_all(rows)
        moved = rows
    try:
        if files:
            for name in missing:  # the backup says itself that it could not save these: today's copy stays
                old = before / "files" / name
                if old.exists() and not (server / name).exists():
                    (server / name).parent.mkdir(parents=True, exist_ok=True)
                    replace_retry(old, server / name)
                    moved.append((old, server / name))
            if login:
                _keep_login(server, login)
        if who:
            database.wipe(who)
            database.source(who, sql)
            out["rows"] = database.contents(who)["tables"]
    except BaseException:
        for a, b in reversed(moved):
            replace_retry(b, a)
        if who:
            database.wipe(who)
            database.source(who, before / "database.sql")
        shutil.rmtree(before, ignore_errors=True)
        raise
    return out


def _stopped(server: Path) -> None:
    if process.state(server)["running"] or _walk(server, False)["held"]:
        raise ForgeError("the server is running", "stop it first; under txAdmin stop it there", next=f"fivemforge server stop {quote(server)}")


def restore(server: Path, archive: str | None, without: list[str] = (), dry: bool = False, full: bool = False) -> dict:
    server = Path(server).resolve()
    if not archive:
        have = sorted((server / ".fivemforge" / "backups").glob("*.zip"), reverse=True)
        raise ForgeError(
            "which backup?",
            "--from <zip>" + (f"; the newest of this server is {have[0]}" if have else ", or --undo after a restore"),
            next=f"fivemforge server restore {quote(server)} --from {quote(have[0]) if have else '<zip>'} --dry-run",
        )
    zip_path = Path(archive).resolve()
    about = _open(zip_path)
    fresh = not server.exists() or server.is_dir() and not any(server.iterdir())
    if not fresh and not is_server(server):
        raise ForgeError(f"{server} holds something else than a server", "a server folder, or a new one")
    db, tx = about["database"] if "database" not in without else None, []
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        tx = [n for n in names if n.startswith("txdata/")]
        has_resources = any(n.startswith("server/resources/") for n in names) and "resources" not in without
        keep = set() if has_resources else {"resources"}
        out = {
            "server": str(server),
            "backup": str(zip_path),
            "made": about["made"],
            "database": db and {"name": db["name"], "tables": len(db["tables"])},
        }
        if tx:
            out["txadmin"] = {"files": tx, "note": "not put back by itself: stop txAdmin and copy them from the zip into txData"}
        if not fresh:
            who = database.login(server) if db else None
            if db and not who:
                raise ForgeError(
                    "this server names no database to restore into",
                    "fivemforge db start, or --without database",
                    next=f"fivemforge db start {quote(server)}",
                )
            out["files"] = _same(server, z, keep, 10**6 if full else 12)
            if n := out["files"]["goes_away"]["total"]:
                out["newer"] = f"{n} files came after the backup and are not in it. They stay in <before>/files: copy back what you still want"
            if about["not_saved"]:
                out["stays_as_it_is"] = list(about["not_saved"])
        if dry:
            return {
                **out,
                "changed": False,
                "dry_run": True,
                "first": "stop the server",
                "way_back": "today's files and database are kept in .fivemforge/before-restore-<time>; --undo puts them back",
            }
        if not fresh:
            _stopped(server)
            _login(server, not db)
        server.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="restore-", dir=state_dir(server), ignore_cleanup_errors=True) as td:
            for n in names:
                if n == "database.sql" and db or n.startswith("server/") and n[7:].split("/")[0] not in keep:
                    z.extract(n, td)
            files, sql = Path(td) / "server", Path(td) / "database.sql" if db else None
            if fresh:
                _move_all([(p, server / p.name) for p in sorted(files.iterdir())])
                return {**out, **_fresh_database(server, sql, db)}
            got = _apply(server, files, sql, keep, list(about["not_saved"]))
    return {
        **out,
        "changed": True,
        **_judge(db, got.get("rows")),
        "before": got["before"],
        "undo": f"fivemforge server restore {quote(server)} --undo",
        "next": f"fivemforge server start {quote(server)}",
    }


def _judge(db: dict | None, rows: dict | None) -> dict:
    if not db:
        return {}
    now = rows or {}
    differ = {t: [n, now.get(t)] for t, n in db["tables"].items() if t not in now or n is not None and now[t] != n}
    if differ:
        return {"ok": False, "differs": dict(list(differ.items())[:10]), "note": "[rows in the backup, rows now]"}
    counted = all(n is not None for n in db["tables"].values())
    return {"proven": f"{len(db['tables'])} tables, {sum(now[t] for t in db['tables'])} rows" + (", as recorded in the backup" if counted else "")}


def _fresh_database(server: Path, sql: Path | None, db: dict | None) -> dict:
    """A backup in a new folder: the forge's own database is made again and filled; any other is left to a person."""
    todo = {"changed": True, "next": f"fivemforge server scan {quote(server)}"}
    if not db:
        return todo
    who = database.login(server)
    if not (settings(server).get("local_database") and who and database.probe()["ready"]):
        kept = state_dir(server) / "database.sql"
        replace_retry(sql, kept)
        return {
            **todo,
            "ok": False,
            "note": "the files are there, the database is not: this server used one the forge did not make",
            "a_person_must": "create an empty database and its user, and write the login into secrets.cfg",
            "next": f"fivemforge db import {quote(server)} {quote(kept)}",
        }
    port = who["port"] if database._port_free(who["port"]) else next((p for p in range(3306, 3330) if database._port_free(p)), None)
    started = database.start(server, port)
    here = database._login_here(server)
    database.source(here, sql)
    return {**todo, "database_port": started["port"], **_judge(db, database.contents(here)["tables"])}


def undo(server: Path, dry: bool = False) -> dict:
    """Back to what stood here before the last restore."""
    rows = sorted((server / ".fivemforge").glob("before-restore-*"))
    if not rows:
        raise ForgeError(
            "there is no restore to undo",
            "`server restore --from <zip>` keeps what it replaces",
            next=f"fivemforge server backup {quote(server)} --dry-run",
        )
    last = rows[-1]
    files, sql = last / "files", last / "database.sql"
    out = {"server": str(server), "from": str(last), "files": files.is_dir(), "database": sql.is_file()}
    if dry:
        return {**out, "changed": False, "dry_run": True, "first": "stop the server"}
    _stopped(server)
    then = load_json(last / "restore.json")
    got = _apply(server, files if files.is_dir() else None, sql if sql.is_file() else None, set(then["keep"]), then["stays"])
    shutil.rmtree(last, ignore_errors=True)
    return {**out, "changed": True, "before": got["before"], "next": f"fivemforge server start {quote(server)}"}
