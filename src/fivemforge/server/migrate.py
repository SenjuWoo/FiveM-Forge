"""The numbered .sql files of a resource, looked at the way its runner will run them on servers with data in them.

The runner is server/migrate.lua of `recipe migrations`, also in the framework template; a core made with an older forge may
have one without checksums. The first keeps a line for every statement with a checksum; split() and checksum() here give the same as its Lua, and tests/test_operations.py compares both.
"""

from __future__ import annotations

import re
from pathlib import Path

from ..lint import ignores
from ..resources import is_resource
from ..util import ForgeError, clip, read_text, write_text
from . import database, quote

LIST = re.compile(r"(Migrate\.up\s*\(\s*\{|\bFILES\s*(?:<const>\s*)?=\s*\{)([^}]*)\}")
NAME = re.compile(r"\d{4,}_[a-z0-9_]+")
ROWS = ("INSERT", "UPDATE", "DELETE", "REPLACE")
# What a database answers when a change is there already: the same two lists as in the recipe.
THERE = (
    "already exists",
    "Duplicate column",
    "Duplicate key",
    "Duplicate foreign key",
    "Duplicate CHECK",
    "Multiple primary key",
    "Can't DROP",
    "Unknown table",
    "Unknown VIEW",
)
RENAMED = ("doesn't exist", "Unknown column")
QUOTED = r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"|`[^`]*`"
TOKEN = re.compile(
    rf"(?P<quoted>{QUOTED})|(?P<gap>\s+|/\*(?![!M+]).*?\*/)|(?P<remark>#[^\n]*|--(?=\s)[^\n]*)|(?P<end>;)|[^;\s#\-/'\"`]+|.", re.S | re.A
)

RULES = [  # (rule, level, what it looks like with quoted text blanked, message, fix); lint/migrations.py gives them to `check`
    (
        "MIGRATION-BODY",
        "error",
        r"^DELIMITER\b|^CREATE\b.*\b(TRIGGER|PROCEDURE|FUNCTION|EVENT)\b.*\bBEGIN\b",
        "a body with semicolons is cut in pieces at each of them",
        "a trigger with one statement needs no BEGIN; do anything longer in Lua",
    ),
    (
        "MIGRATION-DATABASE",
        "error",
        r"^(USE|(CREATE|DROP)\s+(DATABASE|SCHEMA))\b",
        "names a database; it has another name on every server",
        "leave it out",
    ),
    (
        "MIGRATION-CONNECTION",
        "error",
        r"^(START\s+TRANSACTION|BEGIN|COMMIT|ROLLBACK|SAVEPOINT|LOCK|UNLOCK|SET)\b",
        "holds for one connection only, and oxmysql may take another one for the next statement",
        "leave it out; each change of rows has its own transaction",
    ),
    ("MIGRATION-EXPORT", "warning", r"^/\*M?!", "is a line of a database export, not a change", "leave it out"),
    ("MIGRATION-ENGINE", "warning", r"\bENGINE\s*=?\s*MyISAM\b", "MyISAM has no transactions, so half a change can stay behind", "ENGINE = InnoDB"),
    (
        "MIGRATION-CHARSET",
        "warning",
        r"^CREATE\s+(OR\s+REPLACE\s+)?TABLE\b(?!.*(utf8mb4|\bLIKE\b))",
        "takes the character set of the server; with the old utf8 a name with an emoji is refused",
        "DEFAULT CHARSET = utf8mb4 after the closing bracket",
    ),
    (
        "MIGRATION-DIALECT",
        "warning",
        r"^ALTER\b.*\b(ADD|DROP|MODIFY|CHANGE)\s+(\w+\s+){0,2}IF\s+(NOT\s+)?EXISTS\b|^(CREATE\s+(UNIQUE\s+)?|DROP\s+)INDEX\s+IF\b",
        "MariaDB knows this IF, MySQL 8 refuses the statement",
        "leave the IF out; a change that a crash left behind is recognised",
    ),
    (
        "MIGRATION-UNNAMED",
        "warning",
        r"\bADD\s+((UNIQUE|FULLTEXT|SPATIAL)(\s+(INDEX|KEY))?|INDEX|KEY|FOREIGN\s+KEY|(CONSTRAINT\s+)?CHECK)\s*\(",
        "adds a key without a name, so after a crash it would be there twice",
        "give it a name: ADD INDEX idx_owner (owner)",
    ),
    (
        "MIGRATION-SELECT",
        "warning",
        r"^CREATE\s+TABLE\b.*\bSELECT\b",
        "makes and fills a table in one statement; a crash can leave it half full",
        "CREATE TABLE first, then INSERT INTO ... SELECT as a statement of its own",
    ),
    (
        "MIGRATION-LOSS",
        "info",
        r"^(DROP\s+TABLE|TRUNCATE|DELETE\s+FROM\s+\S+$)|^ALTER\b.*\bDROP\s+(?!INDEX|KEY|PRIMARY|FOREIGN|CONSTRAINT|CHECK|DEFAULT)\w",
        "takes data away for good, and the version before this one may still need it",
        "drop in a later release than the one that stopped using it",
    ),
]


def split(text: str) -> list[tuple[int, str]]:
    """[(line, statement)] without comments and with single spaces outside of quotes."""
    out, parts, line, first = [], [], 1, 1
    for m in TOKEN.finditer(text.replace("\r\n", "\n").replace("\r", "\n") + "\n;"):
        piece = m[0]
        if m["end"]:
            if parts and parts[-1] == " ":
                parts.pop()
            if parts:
                out.append((first, "".join(parts)))
            parts = []
        elif m["gap"]:
            if parts and parts[-1] != " ":
                parts.append(" ")
        elif not m["remark"]:
            if piece in ("'", '"', "`"):
                raise ForgeError(f"line {line}: a quote is never closed", "close it")
            if not parts:
                first = line
            parts.append(piece)
        line += piece.count("\n")
    return out


def checksum(text: str) -> str:
    h = 0xCBF29CE484222325
    for b in text.encode("utf-8"):
        h = (h ^ b) * 0x100000001B3 & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


# ---- the resource -----------------------------------------------------------------------------------------------------------------


class Plan:
    """The files, the list that says their order, and the runner."""

    def __init__(self, folder: Path):
        self.folder = Path(folder).resolve()
        if not self.folder.is_dir():
            raise ForgeError(f"no such folder: {folder}", "give the folder of a resource")
        if not is_resource(self.folder):
            raise ForgeError(f"{self.folder} is not a resource: no fxmanifest.lua in it", "give the folder of the script whose tables change")
        code = {p: read_text(p) for p in sorted(self.folder.glob("server/**/*.lua"))}
        self.files = {p.stem: p for p in sorted((self.folder / "migrations").glob("*.sql"))}
        self.at = next((p for p, text in code.items() if LIST.search(text)), None)
        if not self.at:
            raise ForgeError(
                f"{self.folder.name} has no runner for numbered .sql files",
                "the recipe adds one with its spec; the statements then go into migrations/0001_init.sql",
                next=f"fivemforge recipe migrations --into {quote(self.folder)}",
            )
        self.listed = re.findall(r"['\"]([^'\"]+)['\"]", re.sub(r"--[^\n]*", "", LIST.search(code[self.at])[2]))
        runner = "\n".join(text for text in code.values() if "_migrations" in text)
        m = re.search(r"\bFROM\s+`?(\w+_migrations)\b", runner)
        self.table = m[1] if m else None
        self.lines = "done_at" in runner  # one line for each statement, so a crash in the middle of one is noticed

    def rel(self, p: Path) -> str:
        return p.relative_to(self.folder).as_posix()


# ---- check --------------------------------------------------------------------------------------------------------------------------


def _finding(rule: str, level: str, file: str, line: int, message: str, fix: str) -> dict:
    return {
        "rule": f"MIGRATION-{rule}" if not rule.startswith("MIGRATION-") else rule,
        "level": level,
        "file": file,
        "line": line,
        "message": message,
        "fix": fix,
    }


def _order(plan: Plan) -> list[dict]:
    out, where = [], plan.rel(plan.at)
    for n in plan.listed:
        if n not in plan.files:
            out.append(
                _finding(
                    "LIST",
                    "error",
                    where,
                    0,
                    f"'{n}' is in the list, and migrations/{n}.sql is not there",
                    "write the file, or take it out of the list",
                )
            )
    for n in plan.files:
        if n not in plan.listed:
            out.append(
                _finding(
                    "LIST", "error", f"migrations/{n}.sql", 0, "is not in the list, so it never runs", f"add '{n}' at the end of the list in {where}"
                )
            )
        if not NAME.fullmatch(n):
            out.append(
                _finding(
                    "NAME",
                    "warning",
                    f"migrations/{n}.sql",
                    0,
                    "the name does not say its place",
                    "a number with four digits and what it does: 0002_add_fuel.sql",
                )
            )
    if plan.listed != sorted(plan.listed):
        message = "the list is not in the order of the numbers; servers that ran a part of it get another result than new ones"
        out.append(_finding("LIST", "error", where, 0, message, "oldest first"))
    numbers = [n[:4] for n in plan.files]
    if twice := sorted({n for n in plan.files if numbers.count(n[:4]) > 1}):
        out.append(_finding("LIST", "error", where, 0, f"the same number twice: {', '.join(twice)}", "give the newer one the next number"))
    return out


def static(plan: Plan) -> tuple[list[dict], dict[str, list[tuple[int, str]]]]:
    """What can be said without a database: (findings, {file: [(line, statement)]})."""
    findings, files = _order(plan), {}
    for name in dict.fromkeys([n for n in plan.listed if n in plan.files] + list(plan.files)):
        rel = f"migrations/{name}.sql"
        try:
            text = plan.files[name].read_text(encoding="utf-8-sig")
            found = split(text)
        except UnicodeDecodeError:
            findings.append(_finding("FILE", "error", rel, 0, "is not UTF-8", "save it as UTF-8"))
            continue
        except ForgeError as e:
            findings.append(_finding("FILE", "error", rel, 0, str(e), e.fix))
            continue
        if not found:
            findings.append(
                _finding(
                    "FILE", "error", rel, 0, "holds no statement, and the runner stops here", "write one, or remove the file and its line in the list"
                )
            )
        files[name] = found
        lines, whole = ignores(text)
        for line, sql in found:
            bare = re.sub(QUOTED, lambda m: "``" if m[0][0] == "`" else "''", sql, flags=re.S)
            rows = [_finding(rule, level, rel, line, message, fix) for rule, level, rx, message, fix in RULES if re.search(rx, bare, re.I | re.S)]
            if "?" in sql:
                rows.append(
                    _finding(
                        "QUESTION", "error", rel, line, "oxmysql takes a question mark for a parameter, in quotes too", "CONCAT('why', CHAR(63))"
                    )
                )
            findings += [f for f in rows if f["rule"] not in whole | lines.get(line, set())]
    return findings, files


def _there(message: str, sql: str) -> bool:
    return any(x in message for x in THERE) or bool(re.search(r"RENAME|CHANGE", sql, re.I)) and any(x in message for x in RENAMED)


def _try(before: list[str], rows: list[str]) -> tuple[str, dict[int, str], dict[int, str]]:
    """Run all statements in order, and every change of a table a second time right after the first, as after a crash.
    Returns the engine and {number of the statement: message} for the first and for the second time."""
    steps = [(-1, s) for s in before]
    for i, sql in enumerate(rows):
        steps.append((2 * i, sql))
        if sql.split(" ")[0].upper() not in ROWS:
            steps.append((2 * i + 1, sql))
    if database.probe()["ready"]:
        engine, starts, line = f"MariaDB {database.VERSION}", [], 1
        for _, sql in steps:
            starts.append(line)
            line += sql.count("\n") + 1
        with database.scratch() as who:
            found, _ = database.run_script(who, "".join(f"{sql};\n" for _, sql in steps))
        said = [(max(i for i, a in enumerate(starts) if a <= e["line"]), e["message"]) for e in found]
    else:
        engine = "the simulator's dialect of MySQL"
        found = database._simulated([(i, sql) for i, (_, sql) in enumerate(steps)])["errors"]
        said = [(e["line"], e["message"]) for e in found]
    first: dict[int, str] = {}
    second: dict[int, str] = {}
    for i, message in said:
        no = steps[i][0]
        if no >= 0:
            (second if no % 2 else first).setdefault(no // 2, message)
    return engine, first, second


def check(folder: Path, schema: list[Path] = (), limit: int = 30) -> dict:
    plan = Plan(folder)
    findings, files = static(plan)
    rows = [(f"migrations/{name}.sql", line, sql) for name, found in files.items() for line, sql in found]
    out: dict = {"resource": plan.folder.name, "files": {n: len(found) for n, found in files.items()}, "statements": len(rows)}
    if rows and not any(f["rule"] in ("MIGRATION-BODY", "MIGRATION-DATABASE", "MIGRATION-FILE") for f in findings):
        before = [s for p in schema for _, _, _, s in database.statements(database.portable(read_text(p))[0])]
        out["engine"], first, second = _try(before, [sql for _, _, sql in rows])
        for i, message in first.items():
            missing = re.search(r"Table '(?:\w+\.)?(\w+)' doesn't exist", message)
            fix = (
                f"when another script makes {missing[1]}: --schema <its .sql file>" if missing and not schema else "correct it; the runner stops here"
            )
            findings.append(_finding("FAILS", "error", *rows[i][:2], message, fix))
        bad = {i: m for i, m in second.items() if i not in first and not (plan.lines and _there(m, rows[i][2]))}
        for i, message in bad.items():
            fix = (
                "CREATE TABLE IF NOT EXISTS"
                if "already exists" in message
                else "make it safe to run twice, or take the runner of `fivemforge recipe migrations`"
            )
            findings.append(_finding("TWICE", "warning", *rows[i][:2], f"after a crash the next start stops here: {message}", fix))
        if not first and not bad:
            out["after_a_crash"] = "each change of a table was run a second time right after the first; the runner goes on after all of them"
    order = {"error": 0, "warning": 1, "info": 2}
    findings.sort(key=lambda f: (order[f["level"]], f["file"], f["line"]))
    out["findings"] = clip(findings, limit, "--full")
    out["ok"] = not any(f["level"] == "error" for f in findings)
    if "dialect" in out.get("engine", ""):
        out["note"] = "`fivemforge setup mariadb` adds the real database to this check"
    out["next"] = f"fivemforge {'test' if out['ok'] else 'migrate check'} {quote(plan.folder)}"
    return out


# ---- new and status -------------------------------------------------------------------------------------------------------------------


def new(folder: Path, words: list[str], sql: str | None) -> dict:
    """The next numbered file, and its line in the list."""
    plan = Plan(folder)
    what = re.sub(r"[^a-z0-9]+", "_", " ".join(words).lower()).strip("_")
    if not what:
        raise ForgeError(
            "no name for the change", "say in a few words what it does", next=f"fivemforge migrate new {quote(plan.folder)} add fuel to vehicles"
        )
    last = max([int(m[0]) for n in [*plan.files, *plan.listed] if (m := re.match(r"\d+", n))], default=0)
    name = f"{last + 1:04}_{what[:60]}"
    if sql and not split(sql):
        raise ForgeError("--sql holds no statement", '--sql "ALTER TABLE ... ADD COLUMN ..."')
    text = read_text(plan.at)
    m = LIST.search(text)
    inner = m[2]
    if "\n" in inner:
        indent = (re.findall(r"\n([ \t]*)['\"]", inner) or ["    "])[-1]
        body = inner.rstrip()
        last_code = re.sub(r"--[^\n]*", "", body.split("\n")[-1]).rstrip()
        comma = "" if not last_code or last_code.endswith(",") else ","
        if comma:  # before a remark that ends the line
            body = re.sub(r"(['\"])([^'\"\n]*)\Z", r"\1,\2", body)
        inner = f"{body}\n{indent}'{name}',{inner[len(inner.rstrip()) :]}"
    else:
        have = inner.strip().rstrip(",")
        inner = f" {have + ', ' if have else ''}'{name}' "
    write_text(plan.at, text[: m.start(2)] + inner + text[m.end(2) :])
    path = plan.folder / "migrations" / f"{name}.sql"
    write_text(path, (sql.strip().rstrip(";") + ";\n") if sql else f"-- {' '.join(words)}\n")
    out = {"file": str(path), "listed_in": plan.rel(plan.at)}
    if not sql:
        out["write"] = "the statements, each with a semicolon at its end; until then the resource stops at this empty file"
    return {**out, "next": f"fivemforge migrate check {quote(plan.folder)}"}


def status(folder: Path, server: Path) -> dict:
    """What the database of a server knows of these files."""
    plan = Plan(folder)
    if not plan.table:
        raise ForgeError(
            f"the name of the table is not to be found in {plan.rel(plan.at)}", "the runner reads it with SELECT ... FROM <resource>_migrations"
        )
    who = database._login_here(server)
    there = database._rows(who, f"SELECT 1 AS x FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = '{plan.table}'")
    columns = "file, step, checksum, done_at AS at" if plan.lines else "id AS file, steps AS step, finished_at AS at"
    rows = (database._rows(who, f"SELECT {columns} FROM `{plan.table}`") or [[]])[0] if there and there[0] else []
    out, trouble = {}, []
    for name in plan.listed:
        mine = {int(r["step"]): r for r in rows if r["file"] == name}
        found = split(plan.files[name].read_text(encoding="utf-8-sig")) if name in plan.files else []
        if not mine:
            out[name] = "waits for the next start"
        elif not plan.lines:
            step, r = next(iter(mine.items()))
            out[name] = f"done {r['at']}" if r["at"] else f"stopped after statement {step} of {len(found)}"
        else:
            whole = mine.get(0)
            edited = whole and whole["checksum"] != checksum(";".join(s for _, s in found))
            for step, r in mine.items():
                if not whole and r["at"] and (step > len(found) or r["checksum"] != checksum(found[step - 1][1])):
                    edited = True
            ran = sum(1 for step, r in mine.items() if step and r["at"])
            out[name] = "edited after it ran" if edited else f"done {whole['at']}" if whole else f"stopped after statement {ran} of {len(found)}"
        if out[name].startswith(("edited", "stopped")):
            trouble.append(name)
    gone = sorted({r["file"] for r in rows} - set(plan.listed))
    return {
        "ok": not trouble,
        "resource": plan.folder.name,
        "table": plan.table,
        "files": out,
        **({"not_in_this_version": gone} if gone else {}),
        **(
            {"fix": "put an edited file back as it was and write the change into a new one; a stopped one says why in the log of the server"}
            if trouble
            else {}
        ),
    }
