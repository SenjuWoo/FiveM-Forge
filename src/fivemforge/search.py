"""One ranked search over everything the forge knows, and the reverse lookup of name hashes.

A SQLite full-text index in <home>/search.db, built on first use and again when one of its sources changes. `docs` holds one row
per thing that can be opened with a command; `rows` holds the names inside the data tables, so that a hit names the table that
answers; `names` maps joaat hashes back to names and is filled by the first reverse lookup.
"""
from __future__ import annotations

import contextlib
import difflib
import os
import re
import sqlite3
import tempfile
from pathlib import Path

from . import data, data_sources, guides, natives, registry
from .route.reading import english, plain
from .util import KNOWLEDGE, PKG, TEMPLATES, ForgeError, home, joaat, load_json, replace_retry, short

VERSION = "5"
KINDS = ["route", "guide", "native", "framework", "function", "data", "error", "rule", "template", "recipe", "command", "concept"]
HANDLING = KNOWLEDGE / "data" / "vehicle_fields.json"
# Too many rows that say little; `data <table> <words>` searches them.
BULK = {"places", "strings", "speeches", "clothing", "entity-sets"}

def _files() -> list[Path]:
    folders = [(KNOWLEDGE, "**/*"), (TEMPLATES, "*/template.json"), (PKG / "lint", "*.py"), (data_sources.tables_dir(), "*.gz")]
    return [Path(__file__), PKG / "data.py", natives.source_file(), *(p for f, g in folders if f.is_dir() for p in sorted(f.glob(g)) if p.is_file())]


def stamp() -> str:
    """Changes whenever a source of the index changes."""
    out = [VERSION]
    for p in _files():
        s = p.stat()
        out.append(f"{p.name}:{s.st_size}:{s.st_mtime_ns}")
    return "|".join(out)


def path() -> Path:
    return home() / "search.db"


def _split(name: str) -> str:
    """The name plus its words, so that `door lock` finds GetVehicleDoorLockStatus."""
    return name + " " + " ".join(natives.words(name.replace(".", " ").replace(":", " ").replace("-", " ")))


def _strip(text: str) -> str:
    return re.sub(r"[`*|#>]+|\]\([^)]*\)|\[", " ", re.sub(r"^```\w*$", "", text, flags=re.M))


def _concepts():
    """The entries of the atlas: what a word means."""
    from . import atlas

    for e in atlas.entries().values():
        text = " ".join([e["plain"], e["how"], e["easy"], e["hard"], e["example"]])
        yield "concept", e["term"], " ".join([e["id"], *e["words"]]), text, short(e["plain"], 150), f"fivemforge atlas {e['id']}"


def documents():
    """(kind, title, names, body, about, open) of everything that has its own command."""
    for i in guides.intents():
        yield (
            "route",
            i["title"],
            " ".join(i["match"]),
            " ".join(s.get("why", "") for s in i.get("steps", [])),
            short(" / ".join(s.get("run") or s.get("do", "") for s in i.get("steps", [])), 150),
            f"fivemforge plan --route {i['id']}",
        )
    for topic, g in guides.guides().items():
        for n, (head, text) in enumerate(guides.sections(g["body"])):
            title = f"{g['title']}: {head}" if head else g["title"]
            yield (
                "guide",
                title,
                " ".join([topic, *g["keywords"]]) if not n else topic,
                _strip(text),
                g["summary"] if not n else _lead(text),
                f"fivemforge guide {topic}{'#' + guides.slug(head) if head else ''}",
            )
    yield from _concepts()
    for name, rows in natives.index()["by_lua"].items():
        old = " ".join(_split(a) for a in rows[0].get("a", []) if not a.startswith("N_0x"))
        text = " ".join([rows[0]["ns"], *(p[0] for p in rows[0]["p"]), *(natives.plain(r.get("d", "")) for r in rows)])
        yield "native", _split(name), old, text, native_line(rows), f"fivemforge native {name}"
    folder = KNOWLEDGE / "frameworks"
    if (folder / "ops.json").is_file():
        for o in load_json(folder / "ops.json")["ops"]:
            yield (
                "framework",
                o["title"],
                o.get("words", ""),
                " ".join(v for v in o.values() if isinstance(v, str)),
                "the call on ESX, QBCore, Qbox, ox_core and ND_Core",
                f'fivemforge api "{o["title"]}"',
            )
    if (folder / "index.json").is_file():
        for name, res in load_json(folder / "index.json")["resources"].items():
            for row in res["rows"]:
                yield "framework", _split(row[1]), name, row[3], f"{name}, {row[2]} {row[0]}: {short(row[3], 90)}", f"fivemforge api {name} {row[1]}"
    for name, kind in (("runtime-functions", "function"), ("events", "function")):
        t = data.table(name, False)
        for row in t.rows if t else []:
            yield (
                kind,
                _split(str(row[0])),
                name.replace("-", " "),
                " ".join(map(str, row[1:])),
                short(" ".join(str(c) for c in row[1:] if c), 140),
                f"fivemforge data {name} {row[0]}",
            )
    if HANDLING.is_file():
        for name, (_, unit, text) in load_json(HANDLING)["fields"].items():
            yield (
                "data",
                name,
                f"{_split(name)} handling",
                text,
                short(f"handling field, {unit}: {text}", 150),
                f"fivemforge vehicle handling adder {name}",
            )
    for e in guides.errors():
        plain = re.sub(r"\\[bwds][+*?]?|[\\^$()\[\]?+*|]+", " ", e["match"])
        means, fix = (re.sub(r"\{\d\}", "...", e[k]) if e.get("general") else e[k] for k in ("means", "fix"))
        yield (
            "error",
            means,
            plain,
            fix,
            short(fix, 150),
            f"fivemforge guide {e['guide']}" if e.get("guide") else f'fivemforge explain "{" ".join(plain.split())}"',
        )
    from . import lint
    lint.load()
    for r in lint.RULES.values():
        yield "rule", f"{r.id} {r.summary}", r.id.replace("-", " ").lower(), r.why, f"{r.level}: {short(r.why, 130)}", "fivemforge check <path>"
    for f in sorted(TEMPLATES.glob("*/template.json")) if TEMPLATES.is_dir() else []:
        t = load_json(f)
        text = " ".join(str(t.get(k, "")) for k in ("title", "summary", "help", "about", "description", "keywords"))
        yield (
            "template",
            f"{f.parent.name.replace('-', ' ')} template",
            f.parent.name,
            text,
            short(text, 150),
            f"fivemforge new {f.parent.name} <name>",
        )
    yield from _parts()


def _parts():
    """The recipes, and every command with each of its actions."""
    for f in sorted((KNOWLEDGE / "recipes").glob("*/recipe.json")):
        r, name = load_json(f), f.parent.name
        text = f"{r['title']}: {r['summary']}"
        yield "recipe", f"{name.replace('-', ' ')} recipe", " ".join([name, *r["words"]]), text, short(text, 150), f"fivemforge recipe {name}"
    registry.load()
    for c in registry.COMMANDS.values():
        for action in [""] if c.open else ["", *c.actions]:
            does = c.does(action) if action else f"{c.help}. {c.notes}"
            call = f"{c.name} {action}".strip()
            yield "command", f"{call} command", call.replace("-", " "), does, short(does, 150), f"fivemforge capabilities {call}"


def native_line(rows: list[dict]) -> str:
    """`client and server: Name(a: integer) -> number` for all rows of one name."""
    sides = "".join(r["s"] for r in rows)
    return f"{natives.SIDES['cs' if 'c' in sides and 's' in sides else sides[0]]}: {short(natives.signature(rows[0]), 130)}"


def _lead(text: str) -> str:
    """The first sentence of a section, without code and tables."""
    lines = [x.strip() for x in re.sub(r"```.*?```", "", text, flags=re.S).split("\n")]
    return short(_strip(" ".join(x for x in lines if x and not x.startswith("|"))), 150)


def table_rows():
    """(table, name, text) for the names inside the data tables."""
    here = set(data.available())
    for name, e in data.CATALOG.items():
        yield name, name.replace("-", " "), f"{name.replace('-', ' ')} {e.title} {e.aliases.replace('-', ' ')}"
        t = data.table(name, False) if name in here and name not in BULK and name not in ("events", "runtime-functions") else None
        if t is None:
            continue
        keys = [i for i in data.key_columns(t) if t.columns[i] not in ("id", "value", "bit", "hash", "hex", "file_prefix")]
        for row in t.rows:
            text = " ".join(data._cell(row[i]) for i in keys)
            yield name, short(text, 60), re.sub("[_@]", " ", text)


def _fill(db: sqlite3.Connection) -> sqlite3.Connection:
    mark = stamp()
    try:
        db.executescript("""PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
            CREATE VIRTUAL TABLE docs USING fts5(title, names, body, kind UNINDEXED, about UNINDEXED, open UNINDEXED,
                tokenize='porter unicode61', prefix='3');
            CREATE VIRTUAL TABLE rows USING fts5(text, name UNINDEXED, tab UNINDEXED, tokenize='porter unicode61');
            CREATE TABLE meta(stamp TEXT);""")
        db.executemany("INSERT INTO docs(kind, title, names, body, about, open) VALUES (?,?,?,?,?,?)", documents())
        db.executemany("INSERT INTO rows(tab, name, text) VALUES (?,?,?)", table_rows())
        db.execute("INSERT INTO meta VALUES (?)", (mark,))
        db.commit()
    except sqlite3.OperationalError as e:
        raise ForgeError(
            f"the search index cannot be built: {e}", "Python's SQLite needs FTS5; guide, native, data and api work without it"
        ) from e
    return db


def build(target: Path | None = None) -> Path:
    """Write the index next to its final place, then swap it in."""
    target = target or path()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="search.", suffix=".tmp", dir=target.parent)
    os.close(fd)
    try:
        with contextlib.closing(sqlite3.connect(tmp)) as db:
            _fill(db)
        replace_retry(Path(tmp), target)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return target


def _current() -> sqlite3.Connection | None:
    """The index on the disk, None when it is missing, damaged or older than its sources."""
    if not path().is_file():
        return None
    db = sqlite3.connect(path())
    try:
        if db.execute("SELECT stamp FROM meta").fetchone()[0] == stamp():
            return db
    except (sqlite3.DatabaseError, TypeError):
        pass
    db.close()
    return None


def connect() -> sqlite3.Connection:
    """An index that is up to date; when another command holds the old file open, this one makes its own in memory."""
    if db := _current():
        return db
    with contextlib.suppress(PermissionError):
        build()
    return _current() or _fill(sqlite3.connect(":memory:"))


def terms(text: str) -> list[list[str]]:
    """The words to look for, each with what guides and tables call the same thing: `cop` also finds `police`. One table for this and for
    `plan`: knowledge/route/english.json. A question in another language is translated first."""
    said, lang, _ = plain(text)
    text, words = text if lang == "en" else said, english()
    out = []
    for w in dict.fromkeys(re.findall(r"[a-z0-9]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text).lower())):
        if w not in guides.STOP and w not in natives.FILLER:
            idea = words["same"].get(w, w)
            out.append(list(dict.fromkeys([w, idea, *words["texts"].get(idea, ())])))
    return out


def _match(words: list[list[str]], joiner: str) -> str:
    """A long word also finds longer ones (`garag`); a short one would find too much (`cook`, cookie)."""
    return f" {joiner} ".join("(" + " OR ".join(f'"{v}"*' if len(v) > 4 else f'"{v}"' for v in group) + ")" for group in words)


def _known(db: sqlite3.Connection, group: list[str]) -> list[str]:
    """The group, or the nearest indexed word when nothing holds any of it."""
    w, query = group[0], _match([group], "OR")
    if len(w) < 4 or db.execute("SELECT 1 FROM rows WHERE rows MATCH ? LIMIT 1", (query,)).fetchone():
        return group
    inside = db.execute("SELECT 1 FROM docs WHERE docs MATCH ? LIMIT 5", (query,)).fetchall()
    if len(inside) == 5 or inside and db.execute("SELECT 1 FROM docs WHERE docs MATCH ? LIMIT 1", ("{title names} : " + query,)).fetchone():
        return group  # a word that is only in the text of a few is a typing error of theirs
    vocabulary = {
        x
        for row in db.execute("SELECT title, names FROM docs WHERE kind != 'framework'")
        for x in re.findall(r"[a-z]{4,}", " ".join(row).lower())
        if x[0] == w[0]
    }
    longer = sorted((x for x in vocabulary if x.startswith(w)), key=len)[:3] if len(w) == 4 else []
    return difflib.get_close_matches(w, vocabulary, 1, 0.84) or longer or group


def find(text: str, limit: int = 12, kind: str | None = None) -> dict:
    """Ranked hits {kind, title, about, open}; `note` says when words had to be dropped or corrected."""
    asked = terms(text)
    if not asked:
        raise ForgeError(f"nothing to search for in {text!r}", 'give the thing you look for: fivemforge search "door lock"')
    db = connect()
    try:
        words = [_known(db, g) for g in asked]
        notes = [f"{a[0]} read as {b[0]}" for a, b in zip(asked, words) if a[0] not in b]
        hits = _docs(db, words, kind, "AND")
        if len(hits) < 3 and len(words) > 1:
            more = _docs(db, words, kind, "OR")
            if not hits and more:
                notes.append("nothing holds all the words; these hold some")
            hits += more
        if kind in (None, "data"):
            hits += _tables(db, words)
        if kind in (None, "native"):
            hits = _natives(text if not notes else " ".join(g[0] for g in words), hits)
    finally:
        db.close()
    best: dict[str, dict] = {}
    for h in sorted(hits, key=lambda h: h["rank"]):
        best.setdefault(h["open"], h)
    picked, per = [], {}
    for h in best.values():
        if per.get(h["kind"], 0) < (limit if kind else max(3, limit // 3)):
            per[h["kind"]] = per.get(h["kind"], 0) + 1
            picked.append(h)
    return {
        "hits": [{k: v for k, v in h.items() if k != "rank" and v} for h in picked[:limit]],
        "found": len(best),
        **({"note": "; ".join(notes)} if notes else {}),
    }


# A guide or a route answers more of a question than one native does.
_BOOST = {"guide": 1.4, "route": 1.3, "function": 1.25, "recipe": 1.2, "template": 1.1, "command": 1.0, "rule": 0.8}


def _docs(db: sqlite3.Connection, words: list[list[str]], kind: str | None, joiner: str) -> list[dict]:
    sql = (
        "SELECT kind, title, about, open, bm25(docs, 10, 6, 1) AS r FROM docs WHERE docs MATCH ?"
        + (" AND kind = ?" if kind else "")
        + " ORDER BY r LIMIT 80"
    )
    asked, out = {w for g in words for w in g}, []
    for k, title, about, open_, r in db.execute(sql, (_match(words, joiner), *([kind] if kind else []))):
        have = set(re.findall(r"[a-z0-9]+", title.lower()))
        name = title.split()[0]
        if _split(name) == title:   # stored as name plus its words
            title = name
        flat = re.sub(r"[^a-z0-9]", "", title.lower())
        whole = flat.endswith("".join(g[0] for g in words)) and len(flat) < 40
        out.append(
            {
                "kind": k,
                "title": short(title, 110),
                "about": about,
                "open": open_,
                "rank": r * _BOOST.get(k, 1.0) - 1.5 * len(asked & have) + (5 if joiner == "OR" else 0) - (3 if whole else 0),
            }
        )
    return out


def _natives(text: str, hits: list[dict]) -> list[dict]:
    """Natives in the order of `fivemforge native`, which knows what they are used for; an exact name goes first."""
    exact, _ = natives.find(text)
    ranks = sorted(h["rank"] for h in hits if h["kind"] == "native")
    start = ranks[0] if ranks else -12.0
    found = natives.search(text)[:20]
    names = list(dict.fromkeys(r["l"] for r in [*exact, *found]))
    by = natives.index()["by_lua"]
    return [h for h in hits if h["kind"] != "native" or h["title"] not in names] + [
        {
            "kind": "native",
            "title": n,
            "about": native_line(by[n]),
            "open": f"fivemforge native {n}",
            "rank": -99.0 if exact and n == exact[0]["l"] else start + 0.7 * i,
        }
        for i, n in enumerate(names)
    ]


def _tables(db: sqlite3.Connection, words: list[list[str]]) -> list[dict]:
    """One hit per data table that has rows with all the words; a word that names a table (`police ped`) narrows to it."""
    sql, hits = "SELECT tab, name, bm25(rows) AS r FROM rows WHERE rows MATCH ? {} ORDER BY r LIMIT 4000", []
    jobs = [(words, None)]
    for g in words:
        tab = data.known(g[0]) or data.known(g[-1])
        rest = [w for w in words if w is not g]
        if tab and rest and not (len(rest) == 1 and data.known(rest[0][0]) == tab):
            jobs.append((rest, tab))
    for group, only in jobs:
        out: dict[str, dict] = {}
        for tab, name, r in db.execute(sql.format("AND tab = ?" if only else ""), (_match(group, "AND"), *([only] if only else []))):
            h = out.setdefault(tab, {"n": 0, "names": [], "rank": r, "whole": False})
            if name == tab.replace("-", " "):
                h["whole"] = True
                continue
            h["n"] += 1
            h["exact"] = h.get("exact") or name.lower().split(" ")[0].replace("_", " ") == " ".join(g[0] for g in group)
            if len(h["names"]) < 3:
                h["names"].append(name)
        for tab, h in out.items():
            whole = h["whole"] and not only
            if h["whole"] and only and not h["n"]:
                continue
            about = data.CATALOG[tab].title if whole else f"{h['n']} row{'s' if h['n'] != 1 else ''}: {', '.join(h['names'])}"
            hits.append(
                {
                    "kind": "data",
                    "title": tab,
                    "about": short(about, 160),
                    "open": f"fivemforge data {tab}" + ("" if whole else " " + " ".join(g[0] for g in group)),
                    "rank": h["rank"] * (1.6 if whole else 1.4 if only else 0.7) - (4 if whole or only else 0) - (25 if h.get("exact") else 0),
                }
            )
    return hits


def reverse(h: int) -> list[dict]:
    """Known names with this joaat, with the tables they are in."""
    db = connect()
    try:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'names'").fetchone():
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE names(hash INTEGER, name TEXT, tab TEXT)")
                db.executemany("INSERT INTO names VALUES (?,?,?)", ((joaat(n), n, t) for n, t in data.names()))
                db.execute("CREATE INDEX by_hash ON names(hash)")
        out: dict[str, list] = {}
        for name, tab in db.execute("SELECT name, tab FROM names WHERE hash = ?", (h & 0xFFFFFFFF,)):
            out.setdefault(name.lower(), []).append(tab)
        return [{"name": n, "in": sorted(set(t))} for n, t in out.items()]
    finally:
        db.close()
