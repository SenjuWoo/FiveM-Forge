"""db: the database of a server folder on this PC."""
from __future__ import annotations

from pathlib import Path

from ..registry import arg, command
from ..server import database, is_server, locate_server, quote
from ..util import ForgeError


@command(
    "db",
    "A local MariaDB for a server folder, and a check for .sql files",
    "server",
    args=[
        arg("action", choices=["check", "start", "stop", "status", "import", "query", "dump"]),
        arg("words", nargs="*", metavar="folder | file.sql | SQL", help="check: .sql files in import order; import: the files; query: one SQL text"),
        arg("--server", metavar="DIR", help="server folder (default: the one you are in, else the one started last)"),
        arg("--port", type=int, metavar="N", help="start: port (default the first free one from 3306)"),
        arg("--out", metavar="FILE", help="dump: file to write"),
        arg("--limit", type=int, default=50, metavar="N", help="query: rows to print (default 50)"),
    ],
    examples=[
        "fivemforge db check sql/shop.sql",
        "fivemforge db start myserver",
        "fivemforge db import myserver sql/01_qbox.sql",
        'fivemforge db query "SELECT * FROM players LIMIT 5" --server myserver',
        "fivemforge db dump myserver",
    ],
    notes="The database listens on 127.0.0.1 with a generated password that stands only in the server's secrets.cfg. "
    "Databases on other machines are never touched. check needs no database: it runs the file in the simulator, and in MariaDB "
    "when that is installed.",
)
def db(a) -> dict:
    words = list(a.words)
    if a.action == "check":
        if not words:
            raise ForgeError("no .sql file", "fivemforge db check sql/shop.sql", next="fivemforge db check <file.sql>")
        return database.check([_sql_file(w) for w in words])
    named = a.server or (words.pop(0) if words and (is_server(Path(words[0])) or a.action not in ("import", "query")) else None)
    folder = locate_server(named)
    if a.action == "import":
        if not words:
            raise ForgeError("no .sql file", "fivemforge db import <server> <file.sql> ...", next=f"fivemforge db status {quote(folder)}")
        return database.load(folder, [_sql_file(w, folder) for w in words])
    if a.action == "query":
        if len(words) != 1:
            raise ForgeError("one SQL text in quotes", 'fivemforge db query "SHOW TABLES"', next='fivemforge db query "SHOW TABLES"')
        return database.query(folder, words[0], max(1, a.limit))
    if words:
        raise ForgeError(f"not understood: {' '.join(words)}", f"fivemforge db {a.action} <server folder>; quote a path with spaces")
    if a.action == "start":
        return database.start(folder, a.port)
    if a.action == "dump":
        return database.dump(folder, Path(a.out) if a.out else None)
    return {"stop": database.stop, "status": database.status}[a.action](folder)


def _sql_file(name: str, folder: Path | None = None) -> Path:
    for p in (Path(name), *([folder / name] if folder else [])):
        if p.is_file():
            return p.resolve()
    raise ForgeError(f"no such file: {name}", "give the path of a .sql file")
