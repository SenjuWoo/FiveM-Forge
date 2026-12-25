"""A MariaDB per server folder for development, and schema files checked against the simulator's dialect and the real thing.

The database listens on 127.0.0.1 only. Its data stands in <server>/mariadb, its user's password only in that
server's secrets.cfg. Commands that need a login read the connection string there and refuse any host but this PC.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.parse
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from pathlib import Path

from .. import simbuild
from ..util import NO_WINDOW, PKG, ForgeError, download, extract, home, read_text, replace_retry, run_proc, save_json, tail, tools_dir, write_text
from . import cfg, load_state, quote, save_settings, settings, state_dir
from .process import born, kill_tree

WINDOWS = os.name == "nt"
VERSION = "11.8.10"  # long-term support until 2028-06; the simulator's dialect follows 11.8
_BASE = f"https://archive.mariadb.org/mariadb-{VERSION}/"
PINS = {"nt": (_BASE + f"winx64-packages/mariadb-{VERSION}-winx64.zip", "05d04b46763ea3dc9111bfc82dc061e0a158c682a73d31ba34b13f2653c88d17"),
        "posix": (_BASE + f"bintar-linux-systemd-x86_64/mariadb-{VERSION}-linux-systemd-x86_64.tar.gz",
                  "15ca40274597af84fa8f89f8248b37740c5a712c003df80b4c7b32a4486e2027")}
USER = "fivem"
TAKEN = re.compile(r"Can't start server: Bind on TCP/IP port|Do you already have another (server|mysqld|mariadbd)", re.I)
LOOPBACK = ("127.0.0.1", "localhost", "::1")
CLIENTS = ("mariadb", "mariadb-dump", "mariadb-admin")
COLUMNS = ("SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT, COLUMN_KEY, EXTRA FROM information_schema.COLUMNS "
           "WHERE TABLE_SCHEMA = DATABASE() ORDER BY TABLE_NAME, ORDINAL_POSITION")
INDEXES = ("SELECT TABLE_NAME, INDEX_NAME, NON_UNIQUE, SEQ_IN_INDEX, COLUMN_NAME, SUB_PART FROM information_schema.STATISTICS "
           "WHERE TABLE_SCHEMA = DATABASE() ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX")
LINKS = ("SELECT TABLE_NAME, COLUMN_NAME, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME FROM information_schema.KEY_COLUMN_USAGE "
         "WHERE TABLE_SCHEMA = DATABASE() AND REFERENCED_TABLE_NAME IS NOT NULL ORDER BY TABLE_NAME, COLUMN_NAME")


class PortTaken(ForgeError):
    """Another program listens on the port."""


# ---- the component ---------------------------------------------------------------------------------------------------------

def folder() -> Path:
    return tools_dir() / "mariadb" / VERSION


def probe() -> dict:
    ready = (folder() / "bin" / ("mariadbd.exe" if WINDOWS else "mariadbd")).is_file()
    return {"ready": ready, "version": VERSION, **({"path": str(folder())} if ready else {})}


def install() -> dict:
    url, sha = PINS[os.name]
    dest = folder()
    if probe()["ready"]:
        return {"version": VERSION, "path": str(dest), "already_installed": True}
    archive = home() / "cache" / url.rsplit("/", 1)[1]
    download(url, archive, sha)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".new.", dir=dest.parent) as td:
        new = Path(td) / "mariadb"
        extract(archive, new, strip=1)
        if dest.exists():
            shutil.rmtree(dest)
        replace_retry(new, dest)
    if not probe()["ready"]:
        raise ForgeError(f"{archive.name} holds no database server", "its layout changed; report it")
    return {"version": VERSION, "path": str(dest), "source": url, "sha256": sha}


def tool(name: str) -> list[str]:
    """The command line of one MariaDB program."""
    if not probe()["ready"]:
        if name in CLIENTS and (own := shutil.which(name)):  # a machine with a database of its own, such as a rented Linux server
            return [own]
        raise ForgeError(
            "MariaDB is not installed",
            "it runs from the forge's own folder, without a service or administrator rights",
            next="fivemforge setup mariadb",
        )
    where = "scripts" if name == "mariadb-install-db" and not WINDOWS else "bin"
    return [str(folder() / where / (name + (".exe" if WINDOWS else "")))]


# ---- login ------------------------------------------------------------------------------------------------------------------


def parse_connection(text: str) -> dict:
    """{host, port, user, password, database} from either form oxmysql accepts."""
    text = text.strip()
    if re.match(r"(?i)(mysql|mariadb)://", text):
        u = urllib.parse.urlsplit(text)
        try:
            port = u.port or 3306
        except ValueError:
            raise ForgeError("the port in mysql_connection_string is not a number", "mysql://user:password@127.0.0.1:3306/database") from None
        return {
            "host": u.hostname or "127.0.0.1",
            "port": port,
            "user": urllib.parse.unquote(u.username or "root"),
            "password": urllib.parse.unquote(u.password or ""),
            "database": urllib.parse.unquote(u.path.lstrip("/")),
        }
    names = {
        "host": "host",
        "server": "host",
        "data source": "host",
        "ip": "host",
        "port": "port",
        "user": "user",
        "user id": "user",
        "userid": "user",
        "uid": "user",
        "username": "user",
        "user name": "user",
        "password": "password",
        "pwd": "password",
        "pass": "password",
        "database": "database",
        "initial catalog": "database",
    }
    out = {"host": "127.0.0.1", "port": 3306, "user": "root", "password": "", "database": ""}
    for part in text.split(";"):
        k, eq, v = part.partition("=")
        if eq and k.strip().lower() in names:
            out[names[k.strip().lower()]] = v.strip()
    try:
        out["port"] = int(out["port"])
    except ValueError:
        raise ForgeError(
            "the port in mysql_connection_string is not a number", "server=127.0.0.1;port=3306;uid=...;password=...;database=..."
        ) from None
    return out


def login(server: Path) -> dict | None:
    """The database this server's configuration names, or None when the setting is empty or missing."""
    text = cfg.parse(server).value("mysql_connection_string")
    return parse_connection(text) if text.strip() else None


def placeholder(who: dict | None) -> bool:
    """A login out of an example, such as mysql://user:password@localhost/name: nobody's database."""
    return bool(who) and who["user"].lower() in ("user", "username") and who["password"].lower() in ("", "password", "pass")


def _login_here(server: Path) -> dict:
    who = login(server)
    if not who:
        raise ForgeError(
            "this server names no database yet: mysql_connection_string is empty",
            "fivemforge db start creates one and fills it in",
            next=f"fivemforge db start {quote(server)}",
        )
    if who["host"] not in LOOPBACK:
        raise ForgeError(
            f"the database of this server is on another machine ({who['host']})",
            "the forge only works on databases on this PC; use the host's own tools",
        )
    if not who["database"]:
        raise ForgeError("mysql_connection_string names no database", "mysql://user:password@127.0.0.1:3306/database")
    if _port_free(who["port"]):
        ours = settings(server).get("local_database") == who["database"] or placeholder(who)
        raise ForgeError(
            f"no database answers on 127.0.0.1:{who['port']}: it is not running",
            f"fivemforge db start {quote(server)}" if ours else "start the database program this server uses (XAMPP, MariaDB or MySQL as a service)",
            next=f"fivemforge db start {quote(server)}" if ours else f"fivemforge db status {quote(server)}",
        )
    return who


def _write_login(server: Path, who: dict) -> None:
    text = f'set mysql_connection_string "mysql://{who["user"]}:{who["password"]}@127.0.0.1:{who["port"]}/{who["database"]}"'
    p = server / "secrets.cfg"
    old = read_text(p) if p.is_file() else ""
    line = re.compile(r"(?im)^[ \t]*(set[ \t]+)?mysql_connection_string\b.*$")
    write_text(p, line.sub(lambda _: text, old, count=1) if line.search(old) else old.rstrip("\n") + ("\n\n" if old.strip() else "") + text + "\n")


# ---- programs --------------------------------------------------------------------------------------------------------------------


def _client(who: dict, *extra: str, program: str = "mariadb") -> list[str]:
    return [*tool(program), "--no-defaults", "--protocol=tcp", "--host=127.0.0.1", f"--port={who['port']}", f"--user={who['user']}", *extra]


def _env(who: dict) -> dict:
    return {"MYSQL_PWD": who["password"]}  # never on a command line, where every process can read it


def _failed(r: dict) -> str:
    text = " ".join(tail(re.sub(r"(?m)^(mariadb|mysql|mariadb-dump|mariadb-admin)(\.exe)?: (\[Warning\].*)?", "", r["stderr"] or r["stdout"]), 3))
    return cfg.mask(text) or f"exit code {r['code']}"


def _rows(who: dict, sql: str) -> list[list[dict]]:
    """Every result set of a script as a list of rows. NULL is None, everything else text."""
    r = run_proc(_client(who, "--xml", "--default-character-set=utf8mb4", f"--database={who['database']}"), timeout=120, env=_env(who), input=sql)
    if r["timed_out"]:
        raise ForgeError("the query ran longer than two minutes", "narrow it with WHERE or LIMIT")
    if r["code"] != 0:
        raise ForgeError(f"the database refused: {_failed(r)}", "SHOW TABLES and DESCRIBE <table> show what there is")
    body = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "\ufffd", re.sub(r"<\?xml[^>]*\?>", "", r["stdout"]))
    nil = "{http://www.w3.org/2001/XMLSchema-instance}nil"
    return [
        [{f.get("name"): None if f.get(nil) == "true" else f.text or "" for f in row} for row in result]
        for result in ET.fromstring(f"<all>{body}</all>")
    ]


def _port_free(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) != 0


def _launch(data: Path, port: int, who: dict, grants: list[str], state: Path) -> dict:
    """Create the data folder when it is new, start the server program, wait until the user can log in."""
    fresh = not (data / "mysql").is_dir()
    if fresh:
        data.parent.mkdir(parents=True, exist_ok=True)
        argv = [*tool("mariadb-install-db"), f"--datadir={data}"]
        if not WINDOWS:
            argv[1:1] = ["--no-defaults", f"--basedir={folder()}", "--auth-root-authentication-method=normal", "--skip-test-db"]
        r = run_proc(argv, timeout=300)
        if r["code"] != 0 or not (data / "mysql").is_dir():
            raise ForgeError(f"MariaDB could not create its files: {_failed(r)}", f"the folder must be empty and writable: {data}")
    # accounts are set from a file the server reads before it accepts connections, so there is no moment with an open login
    init, log = state / "db-init.sql", state / "database.log"
    lines = [f"CREATE DATABASE IF NOT EXISTS `{who['database']}` CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;"]
    for host in ("localhost", "127.0.0.1"):
        account = f"'{who['user']}'@'{host}'"
        lines += [
            f"CREATE USER IF NOT EXISTS {account};",
            f"ALTER USER {account} IDENTIFIED BY '{who['password']}';",
            *(f"GRANT {g} TO {account};" for g in grants),
        ]
    lines.append(f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{secrets.token_hex(24)}';")
    fd = os.open(init, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    argv = [
        *tool("mariadbd"),
        "--no-defaults",
        f"--datadir={data}",
        f"--port={port}",
        "--bind-address=127.0.0.1",
        f"--log-error={log}",
        f"--init-file={init}",
        "--character-set-server=utf8mb4",
        "--collation-server=utf8mb4_general_ci",
        "--local-infile=0",
        *([] if WINDOWS else [f"--basedir={folder()}", f"--socket={data / 'mariadb.sock'}"]),
    ]
    log.unlink(missing_ok=True)
    flags = {"creationflags": NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {"start_new_session": True}
    proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=data, **flags)
    row = {"pid": proc.pid, "born": born(proc.pid), "port": port, "started": time.strftime("%Y-%m-%d %H:%M:%S")}
    try:
        until, why = time.time() + 90, ""
        while time.time() < until:
            if proc.poll() is not None:
                text = read_text(log) if log.is_file() else ""
                said = [x for x in tail(text, 40) if "[ERROR]" in x][-3:]
                if TAKEN.search(text):
                    raise PortTaken(f"port {port} is taken")
                raise ForgeError(f"MariaDB stopped while starting: {' '.join(said) or f'exit code {proc.returncode}'}", f"the whole log: {log}")
            if not _port_free(port):
                r = run_proc(_client(who, "--execute=SELECT 1"), timeout=20, env=_env(who))
                if r["code"] == 0:
                    proc.returncode = 0  # it goes on without us; keeps Popen from warning about a running child
                    return row
                why = _failed(r)
            time.sleep(0.25)
        raise ForgeError(f"MariaDB did not accept a login within 90 s{': ' + why if why else ''}", f"the log: {log}")
    except BaseException:
        kill_tree(row["pid"], row["born"])
        raise
    finally:
        init.unlink(missing_ok=True)


def _launch_on(ports: range, data: Path, who: dict, grants: list[str], state: Path) -> dict:
    """_launch on the first free port, which goes into `who`. Another program may take it between the look and the start: then the next one."""
    for port in ports:
        if _port_free(port):
            who["port"] = port
            try:
                return _launch(data, port, who, grants, state)
            except PortTaken:
                pass
    raise ForgeError(
        f"no free port between {ports[0]} and {ports[-1]}" if len(ports) > 1 else f"port {ports[0]} is taken",
        "end the program that uses it, or give another port",
    )


def _end(row: dict, who: dict, seconds: float = 20) -> bool:
    """Shut down in order, so nothing has to be repaired at the next start. False when it had to be killed."""
    run_proc(_client(who, "shutdown", program="mariadb-admin"), timeout=30, env=_env(who))
    until = time.time() + seconds
    while time.time() < until:
        if born(row["pid"]) != row["born"]:
            return True
        time.sleep(0.1)
    kill_tree(row["pid"], row["born"])
    return False


# ---- the database of a server folder ----------------------------------------------------------------------------------------------


def _running(server: Path) -> dict:
    s = load_state(server, "database")
    return s if s.get("pid") and born(s["pid"]) == s.get("born") else {}


def start(server: Path, port: int | None = None) -> dict:
    data, state = server / "mariadb", state_dir(server)
    who, on = login(server), _running(server)
    if on:
        return {"running": True, "already": True, "port": on["port"], "database": who["database"] if who else None}
    ours = settings(server).get("local_database")
    if placeholder(who):
        who = None  # the line of a README: it is replaced
    if who and not (ours and who["host"] in LOOPBACK and who["user"] == USER and who["database"] == ours):
        raise ForgeError(
            f"this server already uses the database {who['database'] or '?'} on {who['host']}:{who['port']}",
            "nothing was changed. Empty mysql_connection_string to let the forge run one here, or keep using yours",
            next=f"fivemforge db status {quote(server)}",
        )
    if data.is_dir() and any(data.iterdir()) and not (data / "mysql").is_dir():
        raise ForgeError(f"{data} holds something else than a database", "move it away first")
    tool("mariadbd")
    port = port or (who["port"] if who else None)
    if port and not _port_free(port):
        raise ForgeError(
            f"port {port} is taken", "stop the other database, or choose another port", next=f"fivemforge db start {quote(server)} --port {port + 1}"
        )
    name = ours or re.sub(r"\W+", "_", server.name.lower(), flags=re.ASCII).strip("_")[:48] or "fivem"
    # letters and digits only: valid in a connection URL and inside quotes without any escaping
    fresh, password = not data.is_dir(), who["password"] if who else secrets.token_hex(16)
    who = {"host": "127.0.0.1", "user": USER, "database": name, "password": password}
    row = _launch_on(range(port, port + 1) if port else range(3306, 3330), data, who, [f"ALL PRIVILEGES ON `{name}`.*", "SHUTDOWN ON *.*"], state)
    port = who["port"]
    save_json(state / "database.json", row)
    save_settings(server, local_database=name)
    _write_login(server, who)
    todo = [quote(p.relative_to(server)) for p in sorted((server / "sql").glob("*.sql"))] if fresh else []
    return {
        "running": True,
        "port": port,
        "database": name,
        "user": USER,
        "data": str(data),
        "login": "written into secrets.cfg as mysql_connection_string",
        "seen_by_server": bool(login(server)),
        "next": f"fivemforge db import {quote(server)} {' '.join(todo)}" if todo else f"fivemforge db status {quote(server)}",
    }


def stop(server: Path) -> dict:
    on = _running(server)
    if not on:
        return {"running": False, "note": "it was not running, or the forge did not start it"}
    clean = _end(on, _login_here(server))
    (server / ".fivemforge" / "database.json").unlink(missing_ok=True)
    return {"running": False, "clean": clean}


def status(server: Path) -> dict:
    on, who = _running(server), login(server)
    out: dict = {"running": bool(on), "installed": probe()["ready"]}
    if who:
        out.update(host=who["host"], port=who["port"], database=who["database"], user=who["user"])
    if on:
        out.update(pid=on["pid"], since=on["started"], data=str(server / "mariadb"))
    if who and who["host"] in LOOPBACK and probe()["ready"] and not _port_free(who["port"]):
        rows = _rows(
            _login_here(server), "SELECT TABLE_NAME AS t, TABLE_ROWS AS n FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() ORDER BY 1"
        )[0]
        out["tables"] = {x["t"]: int(x["n"] or 0) for x in rows[:80]}
        out["note"] = "row counts are estimates"
    elif not on:
        out["next"] = f"fivemforge db start {quote(server)}"
    return out


def query(server: Path, sql: str, limit: int = 50) -> dict:
    who = _login_here(server)
    sets = _rows(who, sql.rstrip().rstrip(";") + ";\nSELECT ROW_COUNT() AS changed, LAST_INSERT_ID() AS id;")
    last = sets.pop()[0]
    out: dict = {"database": who["database"]}
    if not sets:
        out["changed"] = int(last["changed"] or 0)
        if last["id"] not in (None, "0"):
            out["insert_id"] = int(last["id"])
    for i, rows in enumerate(sets):
        cut = [{k: v if v is None or len(v) <= 300 else v[:300] + "..." for k, v in r.items()} for r in rows[:limit]]
        out["rows" if len(sets) == 1 else f"rows_{i + 1}"] = cut
        if len(rows) > limit:
            out["more"] = f"{len(rows) - limit} rows not shown; --limit shows more"
    return out


def load(server: Path, files: list[Path]) -> dict:
    who, done = _login_here(server), []
    for p in files:
        text, dropped = portable(read_text(p))
        r = run_proc(_client(who, "--default-character-set=utf8mb4", f"--database={who['database']}"), timeout=1800, env=_env(who), input=text)
        if r["code"] != 0:
            m = re.search(r"ERROR (\d+) \(\w+\) at line (\d+): (.*)", r["stderr"])
            raise ForgeError(
                f"{p.name}:{m[2]}: {m[3].strip()} (MariaDB error {m[1]})" if m else f"{p.name}: {_failed(r)}",
                "the statements before it are done; make the file safe to run twice (IF NOT EXISTS), fix the line and import again",
                next=f"fivemforge db check {quote(p)}",
                imported=done,
            )
        done.append({"file": str(p), **({"left_out": dropped} if dropped else {})})
    return {"database": who["database"], "imported": done, "next": f"fivemforge db status {quote(server)}"}


def _drop_definers(dump_file: Path) -> None:
    """Triggers, views, routines and events name the account that made them; another account may not load them. Data lines stay as they are."""
    rx = re.compile(rb" ?DEFINER=`[^`]*`@`[^`]*`")
    with open(dump_file, "rb") as f:
        if not any(line.startswith((b"/*!5", b"CREATE ")) and rx.search(line) for line in f):
            return
    tmp = dump_file.with_name(dump_file.name + ".part")
    with open(dump_file, "rb") as f, open(tmp, "wb") as t:
        t.writelines(rx.sub(b"", line) if line.startswith((b"/*!5", b"CREATE ")) else line for line in f)
    replace_retry(tmp, dump_file)


def source(who: dict, file: Path) -> None:
    """Run a dump from disk, whatever its size. The client reads it itself and stops at the first error."""
    r = run_proc(_client(who, "--default-character-set=utf8mb4", f"--database={who['database']}", f"--execute=source {Path(file).as_posix()}"),
                 timeout=7200, env=_env(who))
    if r["code"] != 0 or re.search(r"^ERROR \d+", r["stderr"], re.M):  # `source` ends with code 0 after an error
        raise ForgeError(f"the database refused {Path(file).name}: {_failed(r)}", "fivemforge db check <file.sql> names the line")


def contents(who: dict) -> dict:
    """{tables: {name: rows}, others: [names of tables that a dump of a running server may tear], views: [...]}. Rows are counted, not estimated."""
    found = _rows(who, "SELECT TABLE_NAME AS n, TABLE_TYPE AS t, ENGINE AS e FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() ORDER BY 1")
    found = found[0] if found else []
    names = [x["n"] for x in found if x["t"] == "BASE TABLE"]
    rows = _rows(who, " UNION ALL ".join(f"SELECT {i} AS i, COUNT(*) AS n FROM `{n}`" for i, n in enumerate(names)))[0] if names else []
    return {
        "tables": {names[int(x["i"])]: int(x["n"]) for x in rows},
        "others": [x["n"] for x in found if x["t"] == "BASE TABLE" and x["e"] != "InnoDB"],
        "views": [x["n"] for x in found if x["t"] == "VIEW"],
    }


def wipe(who: dict) -> None:
    """Drop everything in this one database, so that a dump finds it empty."""
    drops = _rows(who, """SELECT CONCAT('DROP ', IF(TABLE_TYPE = 'VIEW', 'VIEW', 'TABLE'), ' IF EXISTS `', TABLE_NAME, '`') AS q
        FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()
        UNION ALL SELECT CONCAT('DROP ', ROUTINE_TYPE, ' IF EXISTS `', ROUTINE_NAME, '`') FROM information_schema.ROUTINES WHERE ROUTINE_SCHEMA = DATABASE()
        UNION ALL SELECT CONCAT('DROP EVENT IF EXISTS `', EVENT_NAME, '`') FROM information_schema.EVENTS WHERE EVENT_SCHEMA = DATABASE()""")
    lines = [x["q"] for x in drops[0]] if drops else []
    if lines:
        _rows(who, "SET FOREIGN_KEY_CHECKS = 0;\n" + ";\n".join(lines) + ";")


def dump(server: Path, out: Path | None) -> dict:
    who = _login_here(server)
    out = Path(out).resolve() if out else state_dir(server) / "dumps" / f"{who['database']}-{time.strftime('%Y%m%d-%H%M%S')}.sql"
    if out.exists():
        raise ForgeError(f"{out} exists", "name a new file")
    out.parent.mkdir(parents=True, exist_ok=True)
    r = run_proc(
        _client(
            who,
            "--single-transaction",
            "--no-tablespaces",
            "--quick",
            "--routines",
            "--events",
            "--triggers",
            "--hex-blob",
            "--default-character-set=utf8mb4",
            f"--result-file={out}",
            who["database"],
            program="mariadb-dump",
        ),
        timeout=1800,
        env=_env(who),
    )
    if r["code"] != 0 or not out.is_file():
        out.unlink(missing_ok=True)
        raise ForgeError(
            f"the dump failed: {_failed(r)}", "fivemforge db status shows whether the database runs", next=f"fivemforge db status {quote(server)}"
        )
    _drop_definers(out)
    return {
        "database": who["database"],
        "file": str(out),
        "bytes": out.stat().st_size,
        "restore": f"fivemforge db import {quote(server)} {quote(out)}",
    }


# ---- schema files ------------------------------------------------------------------------------------------------------------------


def statements(text: str) -> list[tuple[int, int, int, str]]:
    """[(line, start, end, sql)] of a script, split the way the client does it: quotes, comments and DELIMITER are respected."""
    out, i, n, line, mark = [], 0, len(text), 1, ";"
    begin, first = 0, 0  # start of the statement, and the line of its first real character
    token = re.compile(r"'(?:[^'\\]|\\.|'')*'|\"(?:[^\"\\]|\\.|\"\")*\"|`[^`]*`|/\*.*?\*/|--(?=\s|\Z)[^\n]*|#[^\n]*|\s+", re.S)
    while i < n:
        if not first:
            m = re.compile(r"DELIMITER[ \t]+(\S+)[^\n]*", re.I).match(text, i)
            if m:
                mark, i = m[1], m.end()
                begin = i
                continue
        if text.startswith(mark, i):
            if first:
                out.append((first, begin, i, text[begin:i].strip()))
            i += len(mark)
            begin, first = i, 0
            continue
        m = token.match(text, i)
        piece = m[0] if m else text[i]
        if not first and not re.match(r"\s|--|#|/\*(?![!M])", piece):
            begin, first = i, line
        line += piece.count("\n")
        i += len(piece)
    if first:
        out.append((first, begin, n, text[begin:].strip()))
    return out


def portable(text: str) -> tuple[str, list[str]]:
    """The script without its own CREATE DATABASE, ALTER DATABASE and USE, which would leave the server's database. Line numbers stay."""
    gone = [(a, b, s) for _, a, b, s in statements(text) if re.match(r"(?i)((CREATE|ALTER)\s+(DATABASE|SCHEMA)|USE)\b", s)]
    for a, b, _ in reversed(gone):
        text = text[:a] + "\n" * text[a:b].count("\n") + text[b + 1 :]
    return text, [" ".join(s.split())[:80] for _, _, s in gone]


def _simulated(rows: list[tuple[int, str]]) -> dict:
    with tempfile.TemporaryDirectory(prefix="fivemforge-") as td:
        plan = Path(td) / "plan.json"
        plan.write_text(
            json.dumps(
                {
                    "mysql": (PKG / "sim" / "mysql.lua").as_posix(),
                    "statements": [{"line": a, "sql": b} for a, b in rows],
                    "columns": COLUMNS,
                    "indexes": INDEXES,
                    "links": LINKS,
                }
            ),
            encoding="utf-8",
        )
        r = run_proc([simbuild.require(), "run", PKG / "sim" / "dbcheck.lua", plan], timeout=120)
    last = next((x for x in reversed(r["stdout"].splitlines()) if x.startswith("{")), None)
    if r["code"] != 0 or not last:
        raise ForgeError("the SQL dialect of the simulator stopped", " ".join(tail(r["stderr"] or r["stdout"], 4)) or f"exit code {r['code']}")
    return json.loads(last)


@contextmanager
def scratch():
    """A throwaway MariaDB with an empty database, away from every server folder."""
    with tempfile.TemporaryDirectory(prefix="fivemforge-db-", ignore_cleanup_errors=True) as td:
        who = {"host": "127.0.0.1", "user": USER, "password": secrets.token_hex(16), "database": "forge_check"}
        row = _launch_on(range(33060, 33100), Path(td) / "data", who, ["ALL PRIVILEGES ON `forge_check`.*", "SHUTDOWN ON *.*"], Path(td))
        try:
            yield who
        finally:
            _end(row, who)


def run_script(who: dict, text: str) -> tuple[list[dict], str]:
    """The errors of a script, which goes on after each of them, and what it printed."""
    r = run_proc(_client(who, "--force", "--default-character-set=utf8mb4", f"--database={who['database']}"), timeout=600, env=_env(who), input=text)
    return [{"line": int(a), "message": b.strip()} for a, b in re.findall(r"ERROR \d+ \(\w+\) at line (\d+): (.*)", r["stderr"])], r["stdout"]


def _real(text: str) -> dict:
    with scratch() as who:
        errors, _ = run_script(who, text)
        twice, _ = run_script(who, text)
        columns, indexes, links = (_rows(who, q)[0] for q in (COLUMNS, INDEXES, LINKS))
    return {"errors": errors, "twice": twice, "columns": columns, "indexes": indexes, "links": links}


def compare(sim: dict, real: dict) -> list[str]:
    """Where the two disagree, in words."""

    def text(v):
        return None if v is None else str(v)

    out = []
    for word, what, keys in (
        ("column", "columns", ("TABLE_NAME", "COLUMN_NAME")),
        ("index", "indexes", ("TABLE_NAME", "INDEX_NAME", "SEQ_IN_INDEX")),
        ("link", "links", ("TABLE_NAME", "COLUMN_NAME")),
    ):
        a, b = ({tuple(str(r[k]).lower() for k in keys): r for r in side[what]} for side in (sim, real))
        for k in sorted(set(a) | set(b)):
            label = ".".join(k)
            if k not in a or k not in b:
                out.append(f"{word} {label}: only in {'MariaDB' if k not in a else 'the simulator'}")
            else:
                out += [f"{word} {label} {f}: simulator {a[k][f]!r}, MariaDB {b[k][f]!r}" for f in a[k] if f not in keys and text(a[k][f]) != text(b[k].get(f))]
    return out


def check(files: list[Path]) -> dict:
    """Run the files one after the other in the dialect, and in MariaDB when it is installed."""
    texts, dropped, spans, line = [], [], [], 1
    for p in files:
        text, gone = portable(read_text(p).rstrip("\n") + "\n")
        texts.append(text)
        dropped += [f"{p.name}: {x}" for x in gone]
        spans.append((line, p))
        line += text.count("\n")
    whole = "".join(texts)

    def at(no: int) -> str:
        first, p = next((a, p) for a, p in reversed(spans) if a <= no)
        return f"{p.name}:{no - first + 1}"

    found = statements(whole)
    rows = [(a, s) for a, _, _, s in found]
    if not rows:
        raise ForgeError("no SQL statement in " + ", ".join(p.name for p in files), "give a .sql file with CREATE TABLE statements")
    sim = _simulated(rows)
    true = _real(whole) if probe()["ready"] else None
    if true:  # the client may count from the comment above a statement; name the statement's own line
        for e in [*true["errors"], *true["twice"]]:
            e["line"] = next((a for a, begin, _, _ in reversed(found) if whole.count("\n", 0, begin) < e["line"]), e["line"])
    judge = true or sim  # the real server decides; the dialect stands in for it
    tables: dict[str, list[str]] = {}
    for c in judge["columns"]:
        tables.setdefault(c["TABLE_NAME"], []).append(c["COLUMN_NAME"])
    indexed = {(r["TABLE_NAME"].lower(), r["COLUMN_NAME"].lower()) for r in judge["indexes"]}
    hints = [
        f"{c['TABLE_NAME']}.{c['COLUMN_NAME']} has no index; lookups by it read the whole table"
        for c in judge["columns"]
        if re.fullmatch(r"(?i)identifier|citizenid|charid|license|plate|owner|stateid", c["COLUMN_NAME"])
        and (c["TABLE_NAME"].lower(), c["COLUMN_NAME"].lower()) not in indexed
    ]
    out: dict = {
        "ok": not judge["errors"],
        "engine": f"MariaDB {VERSION}" if true else "the simulator's dialect",
        "statements": len(rows),
        "tables": {t: len(c) for t, c in sorted(tables.items())},
        "errors": [{"at": at(e["line"]), "message": e["message"]} for e in judge["errors"]][:30],
    }
    if sim["skipped"]:
        out["not_simulated"] = sim["skipped"][:10]
    if dropped:
        out["left_out"] = dropped
    known = {(e["line"], e["message"]) for e in judge["errors"]}
    twice = [{"at": at(e["line"]), "message": e["message"]} for e in judge["twice"] if (e["line"], e["message"]) not in known]
    if twice:
        out["second_run"] = {
            "fails": twice[:8],
            "fix": "CREATE TABLE IF NOT EXISTS, INSERT IGNORE: people import a file twice",
        }
    if hints:
        out["hints"] = hints[:10]
    if true:
        said = [{e["line"]: e["message"] for e in x["errors"]} for x in (sim, true)]
        only = [
            f"{at(n)}: fails only in " + (f"the simulator: {said[0][n]}" if n in said[0] else f"MariaDB: {said[1][n]}")
            for n in sorted(said[0].keys() ^ said[1].keys())
        ]
        diff = only + compare(sim, true)
        out["simulator_agrees"] = not diff
        if diff:
            out["differences"] = diff[:30]
    else:
        out["note"] = "`fivemforge setup mariadb` adds the real database to this check"
    return out
