"""Which tables an SQL text creates, writes and reads.

A statement is read by its grammar, not searched for words: `ON DUPLICATE KEY UPDATE balance`, `EXTRACT(DAY FROM born)`, JSON_TABLE(...),
aliases, WITH names and comments name no table. `\\0` stands for a part of the text that is not known; a name keeps it.
"""
from __future__ import annotations

import re

VERBS = ("SELECT", "INSERT", "UPDATE", "DELETE", "REPLACE", "CREATE", "ALTER", "DROP", "TRUNCATE", "RENAME", "WITH", "SHOW", "DESCRIBE")
START = re.compile(rf"\s*(?:--[^\n]*\n\s*|/\*.*?\*/\s*)*\(?\s*({'|'.join(VERBS)})\b", re.S | re.I)
SYSTEM = {"information_schema", "mysql", "performance_schema", "sys"}
FROM_ARGUMENT = {"EXTRACT", "TRIM", "SUBSTRING", "SUBSTR", "MID", "OVERLAY"}  # functions with a FROM between their arguments
# Words that can follow a table and are no alias.
AFTER = set("WHERE SET ON USING JOIN LEFT RIGHT INNER OUTER CROSS NATURAL STRAIGHT_JOIN ORDER GROUP HAVING LIMIT UNION EXCEPT INTERSECT "
            "VALUES VALUE SELECT FOR LOCK USE FORCE IGNORE PARTITION WINDOW RETURNING LIKE WITH ADD DROP MODIFY CHANGE RENAME CONVERT ENGINE TO".split())
NO_COLUMN = {"PRIMARY", "UNIQUE", "KEY", "INDEX", "CONSTRAINT", "FOREIGN", "FULLTEXT", "SPATIAL", "CHECK"}
_TOKEN = re.compile(
    r"""(?P<space>\s+|--(?=\s|$)[^\n]*|\#[^\n]*|/\*.*?(?:\*/|\Z))"""
    r"""|(?P<text>'(?:[^'\\]|\\.|'')*'|"(?:[^"\\]|\\.|"")*")"""
    r"""|`(?P<name>[^`]*)`|(?P<word>[A-Za-z_\0$][\w$\0]*)|(?P<number>\d[\w.]*)|(?P<sign>.)""", re.S)


class Tables:
    """created: {table: (columns, options)}; written, read: names as the text has them."""

    def __init__(self):
        self.created: dict[str, tuple[str, ...]] = {}
        self.written: set[str] = set()
        self.read: set[str] = set()

    def names(self) -> set[str]:
        return {*self.created, *self.written, *self.read}


def _tokens(sql: str) -> list[tuple[str, str]]:
    """[(kind, value)]: word (upper case is up to the reader), name (in backticks), text, number, sign."""
    return [(m.lastgroup, m[m.lastgroup]) for m in _TOKEN.finditer(sql) if m.lastgroup != "space"]


def read(sql: str, into: Tables | None = None) -> Tables:
    out, start, depth = into or Tables(), 0, 0
    toks = _tokens(sql)
    for i, (kind, value) in enumerate([*toks, ("sign", ";")]):
        if kind != "sign":
            continue
        depth += (value == "(") - (value == ")")
        if value == ";" and depth <= 0:
            _Statement(toks[start:i], out).run()
            start, depth = i + 1, 0
    return out


class _Statement:
    def __init__(self, toks: list, out: Tables):
        self.t, self.i, self.out = toks, 0, out
        self.local: set[str] = set()  # names that live only in this statement

    def word(self, at: int | None = None) -> str:
        at = self.i if at is None else at
        return self.t[at][1].upper() if 0 <= at < len(self.t) and self.t[at][0] == "word" else ""

    def sign(self, at: int | None = None) -> str:
        at = self.i if at is None else at
        return self.t[at][1] if 0 <= at < len(self.t) and self.t[at][0] == "sign" else ""

    def skip(self, *words: str) -> bool:
        hit = False
        while self.word() in words:
            self.i += 1
            hit = True
        return hit

    def table(self, function: bool = False) -> str | None:
        """The table that stands here, with its alias passed over; None for a system table, and for a table function where one can stand."""
        t, start = self.t, self.i
        if start >= len(t) or t[start][0] not in ("word", "name") or t[start][0] == "word" and self.word() in AFTER:
            return None
        parts = [t[start][1]]
        self.i += 1
        while self.sign() == "." and self.i + 1 < len(t) and t[self.i + 1][0] in ("word", "name"):
            parts.append(t[self.i + 1][1])
            self.i += 2
        if function and self.sign() == "(" and t[start][0] == "word":  # JSON_TABLE(...)
            self.close()
            self.alias()
            return None
        self.alias()
        if len(parts) > 1 and parts[0].lower() in SYSTEM or parts[-1].lower() in self.local or parts[-1].upper() == "DUAL" or not parts[-1].strip():
            return None
        return parts[-1]

    def alias(self) -> None:
        self.skip("AS")
        if self.i < len(self.t) and self.t[self.i][0] in ("word", "name") and self.word() not in AFTER:
            self.i += 1

    def close(self) -> None:
        """From an opening bracket to behind the one that closes it."""
        depth = 0
        while self.i < len(self.t):
            depth += (self.sign() == "(") - (self.sign() == ")")
            self.i += 1
            if depth <= 0:
                return

    def tables(self, into: set[str]) -> None:
        """`a x, (SELECT ...) y, b`: every table of a list."""
        while True:
            if self.sign() == "(":
                at = self.i
                self.close()
                end, self.i = self.i, at + 1
                if self.word() not in ("SELECT", "WITH", ""):
                    self.tables(into)
                self.inside(end)
                self.i = end
                self.alias()
                name = None
            else:
                name = self.table(function=True)
            if name:
                into.add(name)
            if self.sign() != ",":
                return
            self.i += 1

    def run(self) -> None:
        while self.sign() == "(":
            self.i += 1
        verb = self.word()
        self.i += 1
        if verb == "WITH":
            self.skip("RECURSIVE")
            while self.i < len(self.t):
                self.local.add(self.t[self.i][1].lower())
                self.i += 1
                if self.sign() == "(":
                    self.close()
                self.skip("AS")
                at = self.i
                self.close()
                end, self.i = self.i, at
                self.inside(end)
                self.i = end
                if self.sign() != ",":
                    break
                self.i += 1
            verb = self.word()
            self.i += 1
        getattr(self, "do_" + verb.lower(), self.nothing)()

    def nothing(self) -> None:
        pass

    def inside(self, end: int | None = None) -> None:
        """Every FROM and JOIN from here on, subqueries included."""
        end, open_ = len(self.t) if end is None else end, []
        while self.i < end:
            w, s = self.word(), self.sign()
            if s == "(":
                open_.append(self.word(self.i - 1))
            elif s == ")" and open_:
                open_.pop()
            self.i += 1
            if w == "SELECT" and open_:
                open_[-1] = ""  # a subquery has a FROM of its own
            elif w == "FROM" and not (open_ and open_[-1] in FROM_ARGUMENT) and self.word(self.i - 2) != "DISTINCT":
                self.tables(self.out.read)
            elif w in ("JOIN", "STRAIGHT_JOIN"):
                self.tables(self.out.read)

    do_select = inside

    def do_insert(self) -> None:
        self.skip("LOW_PRIORITY", "HIGH_PRIORITY", "DELAYED", "IGNORE")
        self.skip("INTO")
        name = self.table()
        if name:
            self.out.written.add(name)
        self.inside()

    do_replace = do_insert

    def do_update(self) -> None:
        self.skip("LOW_PRIORITY", "IGNORE")
        name = self.table()
        if name:
            self.out.written.add(name)
        if self.sign() == ",":
            self.i += 1
            self.tables(self.out.read)
        self.inside()

    def do_delete(self) -> None:
        self.skip("LOW_PRIORITY", "QUICK", "IGNORE")
        if self.word() != "FROM":  # DELETE t FROM players t JOIN ...
            while self.i < len(self.t) and self.word() != "FROM":
                self.i += 1
        self.i += 1
        name = self.table()
        if name:
            self.out.written.add(name)
        self.inside()

    def do_truncate(self) -> None:
        self.skip("TABLE")
        self.tables(self.out.written)

    def do_show(self) -> None:
        if self.skip("FULL", "EXTENDED", "COLUMNS", "FIELDS", "INDEX", "INDEXES", "KEYS") and self.skip("FROM", "IN"):
            self.tables(self.out.read)

    def do_describe(self) -> None:
        self.tables(self.out.read)

    def do_drop(self) -> None:
        if self.skip("TABLE"):
            self.skip("IF", "EXISTS")
            self.tables(self.out.written)

    def do_alter(self) -> None:
        if self.skip("TABLE"):
            self.skip("IF", "EXISTS")
            self.tables(self.out.written)

    def do_rename(self) -> None:
        while self.skip("TABLE", "TO") or self.sign() == ",":
            if self.sign() == ",":
                self.i += 1
            name = self.table()
            if name:
                self.out.written.add(name)

    def do_create(self) -> None:
        self.skip("OR", "REPLACE")
        temporary = self.skip("TEMPORARY")
        if not self.skip("TABLE"):
            return
        self.skip("IF", "NOT", "EXISTS")
        if self.i >= len(self.t) or self.t[self.i][0] not in ("word", "name"):
            return
        parts = [self.t[self.i][1]]
        self.i += 1
        while self.sign() == "." and self.i + 1 < len(self.t):
            parts.append(self.t[self.i + 1][1])
            self.i += 2
        if temporary or not parts[-1].strip():
            return
        self.out.created.setdefault(parts[-1], self.columns() if self.sign() == "(" else ())
        self.inside()  # CREATE TABLE ... AS SELECT

    def columns(self) -> tuple[str, ...]:
        """`citizenid varchar(50)`: names and types, in lower case, in their order."""
        begin = self.i
        self.close()
        rows, row, depth = [], [], 0
        for kind, value in self.t[begin + 1 : self.i]:
            if kind == "sign":
                depth += (value == "(") - (value == ")")
            if kind == "sign" and (value == "," and depth == 0 or depth < 0):
                rows.append(row)
                row = []
            else:
                row.append((kind, value))
            if depth < 0:
                break
        out = []
        for r in rows:
            if len(r) < 2 or r[0][0] == "word" and r[0][1].upper() in NO_COLUMN:
                continue
            size = ""
            if len(r) > 2 and r[2] == ("sign", "("):
                stop = next((i for i, x in enumerate(r) if x == ("sign", ")")), len(r) - 1)
                size = "".join(v for _, v in r[2 : stop + 1])
            out.append(f"{r[0][1]} {r[1][1]}{size}".lower())
        return tuple(out)
