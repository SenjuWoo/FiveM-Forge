"""native, data, search and sync: facts from pinned tables instead of memory."""
from __future__ import annotations

import re
from datetime import date

from .. import data, data_sources, natives, search, upstreams, vanilla
from ..registry import arg, command, component
from ..util import ForgeError, data_dir, fetch_bytes, joaat, short

LIMIT = 15


# ---- native ---------------------------------------------------------------------------------------------

@command("native", "Signature, side, traps and an example of a native, by name, words or hash", "look up",
         args=[arg("text", nargs="+", help="a name, words such as door lock, or 0xhash"),
               arg("--side", choices=["client", "server"], help="only natives that exist on this side"),
               arg("--full", action="store_true", help="whole description, JavaScript form, documented examples, old names"),
               arg("--limit", type=int, default=10, help="rows of a word search")],
         examples=["fivemforge native GetVehicleDoorLockStatus", 'fivemforge native "door lock"', "fivemforge native 0x3FEF770D40960D5A"])
def native(a) -> dict:
    text, side = " ".join(a.text), a.side and a.side[0]
    if not re.search(r"\w", text):
        raise ForgeError("no name or words given", "a name, a 0x hash, or what the native should do", next='fivemforge native "door lock"')
    rows, note = natives.find(text)
    if rows:
        here = [r for r in rows if not side or side in r["s"]]
        out = natives.card(here or rows, a.full)
        tables = _tables_for(rows)
        if tables:
            out["values"] = tables
        if note:
            out["note"] = note
        if not here:
            return {"ok": False, "note": f"{out['name']} does not exist on the {a.side}", "exists_on": natives.SIDES[rows[0]["s"]],
                    f"on_the_{a.side}": _lines(natives.search(text, side), 5)}
        if len(str(out)) > 7500 and not a.full:
            out["related"] = out.get("related", [])[:3]
        return out
    word = re.sub(r"\(.*", "", text).strip()
    for name in ("runtime-functions", "events"):
        t = data.table(name)
        hit = next((r for r in t.rows if str(r[0]).lower() == word.lower().removeprefix("citizen.")), None)
        if hit:
            kind = "one of FiveM's own Lua functions" if name == "runtime-functions" else "an event, not a function"
            return {"name": hit[0], "kind": f"{kind}, not a native", **{c: v for c, v in zip(t.columns[1:], hit[1:]) if v}}
    if natives.reported(word):
        return {
            "ok": False,
            "name": word,
            "note": "reported on servers of FiveM for GTAV Enhanced, but no signature is published, and Legacy does not have it",
            "watch": ["print what it returns on an Enhanced server before you build on it"],
            "nearest": _lines(_rows(natives.nearest(word)), 5),
        }
    if word in natives.unlisted():
        return {
            "ok": False,
            "name": word,
            "note": "a client native in FiveM's source code, but the published native list has no signature for it",
            "watch": ["read its declaration in citizenfx/fivem (ext/native-decls) or in the client's own typings before you call it"],
            "nearest": _lines(_rows(natives.nearest(word)), 5),
        }
    if " " not in word and re.search(r"[a-z][A-Z]|^0x|_", word):
        return {
            "ok": False,
            "note": f"there is no native {word}" + (f" on the {a.side}" if a.side else ""),
            "nearest": _lines(_rows(natives.nearest(word)), 5),
            "next": f'fivemforge search "{word if word[:2].lower() == "0x" else " ".join(natives.words(word)) or word}"',
        }
    found = natives.search(text, side)
    if not found:
        return {"ok": False, "note": f"no native fits {text!r}", "next": f'fivemforge search "{text}"'}
    lines = _lines(found, a.limit)
    out = {"natives": lines, "total": len({r["l"] for r in found}), "next": f"fivemforge native {lines[0]['name']}"}
    if out["total"] > len(lines):
        out["more"] = "add a word, or raise --limit"
    return out


def _tables_for(rows: list[dict]) -> list[str]:
    """The data tables that hold values for this native: enums its text names, and tables whose usage line calls it."""
    text = " ".join(r.get("d", "") + " ".join(p[2] for p in r["p"]) for r in rows)
    by_enum = {e.enum: e.name for e in data.CATALOG.values() if e.enum}
    found = [by_enum.get(n, n) for n in data.enums() if re.search(rf"\b{n}\b", text)]
    found += [n for n, use in data.USE.items() if re.search(rf"\b{rows[0]['l']}\(", use)]
    return [f"fivemforge data {n}" for n in dict.fromkeys(found)][:3]


def _rows(names: list[str]) -> list[dict]:
    by = natives.index()["by_lua"]
    return [r for n in names for r in by[n]]


def _lines(rows: list[dict], limit: int) -> list[dict]:
    """One short line per name; the sides of a name are put together."""
    names = list(dict.fromkeys(r["l"] for r in rows))[:max(1, limit)]
    out = []
    for n in names:
        of = [r for r in natives.index()["by_lua"][n]]
        side, _, call = search.native_line(of).partition(": ")
        text = next((s for s in map(natives.summary, of) if s), "")
        out.append({"name": n, "side": side, "call": call, **({"does": text} if text else {})})
    return out


# ---- data -----------------------------------------------------------------------------------------------

@command(
    "data",
    "Game and platform tables: models, ids, flags, keys, sounds, interiors, hashes",
    "look up",
    args=[
        arg("table", nargs="?", help="a table, or hash; without one: the list"),
        arg("words", nargs="*", help="words, an id or a name; on a flag table a value or flag names"),
        arg("--near", nargs=3, type=float, metavar=("X", "Y", "Z"), help="sort by distance from a position"),
        arg("--limit", type=int, metavar="N", help=f"rows, exactly as many as you say (default {LIMIT}, fewer when they are long)"),
        arg("--full", action="store_true", help="every column and uncut cells; --limit for more rows"),
    ],
    examples=[
        "fivemforge data blips police",
        "fivemforge data handling-flags 440010",
        "fivemforge data anims sit chair",
        "fivemforge data places atm --near 200 -900 30",
        "fivemforge data hash adder",
    ],
    notes="The usual tables ship with the forge or are fetched once, pinned, when first asked. Flag tables work both ways: a number gives the "
          "names, names give the number.",
)
def data_(a) -> dict:
    if not a.table:
        groups: dict[str, list] = {}
        for e in data.CATALOG.values():
            groups.setdefault(data.GROUPS[e.group], []).append(f"{e.name}: {e.title}" if a.full else e.name)
        return {
            "tables": {g: v if a.full else ", ".join(v) for g, v in groups.items()},
            "more": "fivemforge data --full says what each holds; `data enums` lists the enums of the native docs",
            "next": "fivemforge data <table> [words]",
        }
    words = " ".join(a.words)
    if a.table.lower() in ("hash", "joaat"):
        return _hash(a.words)
    if a.table.lower() == "enums":
        return {"enums": {n: x["native"] for n, x in sorted(data.enums().items()) if words.lower() in n.lower()}, "next": "fivemforge data <enum>"}
    name = data.known(a.table)
    if not name:
        tab = next((w for w in a.words if data.known(w)), None)    # `data police blips`
        if tab:
            name, words = data.known(tab), " ".join([a.table, *(w for w in a.words if w is not tab)])
        else:
            tabs = sorted({tab for n, tab in data.names() if tab in data.CATALOG and n.lower() == a.table.lower()}, reverse=True)      # `data adder`
            if tabs:
                raise ForgeError(f"no table {a.table!r}", f"it is a name in {', '.join(tabs)}", next=f"fivemforge data {tabs[0]} {a.table}")
            name = data.resolve(a.table)
    t = data.table(name)
    out: dict = {"table": name, "what": t.title, "source": t.source}
    if t.build:
        out["game_build"] = t.build
    if t.downloaded:
        out["downloaded"] = "just now; it stays on this PC"
    if t.note:
        out["note"] = t.note
    if data.is_flags(t):
        flags = _flags(t, words.split())
        if flags:
            return {**out, **flags}
    if name in data.USE:
        out["use"] = data.USE[name]
    exact, rows, partial = data.search(t, words)
    if a.near:
        t.columns, rows = [*t.columns, "distance"], data.near(t, tuple(a.near), exact + rows)
        exact = []
    if words and not exact and not rows:
        near = data.suggest(t, words)
        out.pop("use", None)
        return {
            "ok": False,
            **out,
            "note": f"nothing in {name} fits {words!r}",
            **({"nearest": near} if near else {}),
            "next": f'fivemforge search "{words}"',
        }
    if 0 < len(exact) <= 3:
        items = [{c: _cut(v, words, 60 if a.full else 25) for c, v in zip(t.columns, r) if v not in ("", None, [])} for r in exact]
        out.update({"item": items[0]} if len(items) == 1 else {"items": items})
        if name == "handling-flags" or data.is_flags(t):
            out["value"] = [bit for s, bit, flag in data.bits(t) if flag == exact[0][t.columns.index("name")]][:1]
        for item in items if not a.full else []:
            item.update({c: short(v, 160) for c, v in item.items() if isinstance(v, str)})
        keys = data.key_columns(t)
        rows = [r for r in rows if all(w in " ".join(data._cell(r[i]) for i in keys).lower() for w in re.split(r"[\s_]+", words.lower()))]
        if rows:
            out["also"] = [short(" ".join(data._cell(r[i]) for i in keys if r[i] not in ("", None)), 80) for r in rows[:6]]
            out["also_total"] = len(rows)
        return _fit(out, "also", a)
    rows = exact + rows
    if partial:
        out["note"] = f"no row holds all of {words!r}; these hold some"
    show = list(range(len(t.columns)))
    if not a.full and t.entry and t.entry.brief:
        show = [t.columns.index(c) for c in [*t.entry.brief, *(["distance"] if a.near else [])] if c in t.columns]
        out["other_columns"] = [c for i, c in enumerate(t.columns) if i not in show]
    out["columns"] = [t.columns[i] for i in show]
    out["rows"] = [[_cell(r[i], words, a.full) for i in show] for r in rows[: max(1, LIMIT if a.limit is None else a.limit)]]
    out["total"] = len(rows)
    return _fit(out, "rows", a)


def _cell(v, words: str, full: bool):
    if isinstance(v, str):
        return short(v, 600 if full else 140)
    return _cut(v, words, 40 if full else 5)


def _cut(v, words: str, n: int):
    """A long list as the entries that fit the words, or its first ones."""
    if not isinstance(v, list) or len(v) <= n:
        return v
    want = [w for w in re.split(r"[\s_@]+", words.lower()) if len(w) > 1]
    pick = [x for x in v if any(w in str(x).lower() for w in want)] or v
    return [*pick[:n], f"+{len(v) - min(n, len(pick))} more"]


def _fit(out: dict, key: str, a) -> dict:
    """Keep the default answer below 8 KB, and say how to see the rest. Whoever names a number of rows gets them."""
    rows = out.get(key) or []
    full = len(rows)
    while not a.full and a.limit is None and len(rows) > 3 and len(str(out)) > 7000:
        rows.pop()
    total = out.get("total", full)
    if key == "rows" and total > len(rows):
        out["more"] = f"{total - len(rows)} more: add words, or --limit {min(total, 100)}"
    return out


def _flags(t, words: list[str]) -> dict | None:
    """Decode numbers or encode names on a flag table; None when the words are a normal search."""
    field = ""
    if "field" in t.columns and words:
        fields = sorted({r[t.columns.index("field")] for r in t.rows})
        field = next((f for f in fields if f.lower() in (words[0].lower(), "str" + words[0].lower())), "")
        words = words[1:] if field else words
    words = [w for x in words for w in re.split(r"[|,+]", x) if w]
    if len(words) == 1:
        text, radix = words[0].strip("`'\""), t.entry.radix if t.entry else 10
        rx = r"(0x)?[0-9a-fA-F]+" if radix == 16 and re.search(r"\d", text) or text.lower().startswith("0x") else r"\d+"
        if re.fullmatch(rx, text):
            out = data.decode(t, int(text, 16 if radix == 16 or text.lower().startswith("0x") else 10), field)
            if radix == 16:
                out["read_as"] = "hexadecimal, as handling.meta writes it"
            if len(out.get("sets", {})) > 1:
                out["next"] = f"fivemforge data {t.name} {next(iter(out['sets']))} {text}    (one field only)"
            return out
    if len(words) > 1:
        return data.encode(t, words)
    return None


def _hash(words: list[str]) -> dict:
    if not words:
        raise ForgeError("no name given", "a name gives its hash, a number gives the name", next="fivemforge data hash adder")
    out = []
    for w in words[:20]:
        text = w.strip("`'\"")
        n = data._number(text)
        if n is None and re.fullmatch(r"[0-9a-fA-F]{8}", text) and re.search(r"\d", text):
            n = int(text, 16)
        if n is None:
            h = joaat(text)
            seen = sorted({tab for name, tab in data.names() if name.lower() == text.lower()})
            seen += [f"your game: {k}" for r in vanilla.names(h) if r["name"].lower() == text.lower() for k in r["in"]]
            out.append(
                {"name": text, **data.hash_forms(h), "lua": f"`{text}`", "known_in": seen or "no table on this PC; the hash is right all the same"}
            )
            continue
        if not -(1 << 31) <= n < 1 << 32:
            rows, _ = natives.find(text)
            out.append(
                {"native": rows[0]["l"], "next": f"fivemforge native {rows[0]['l']}"}
                if rows
                else {"value": text, "note": "not a 32-bit name hash and no native has it"}
            )
            continue
        found = search.reverse(n) or vanilla.names(n)
        for more in (install_gamedata, lambda: data.table("strings")) if not found else ():    # 100,000 more names, fetched once
            if (_gamedata_probe()["ready"] if more is install_gamedata else "strings" in data.available()):
                continue
            try:
                more()
                found = search.reverse(n)
            except ForgeError:
                break
            if found:
                break
        out.append(
            {
                **data.hash_forms(n & 0xFFFFFFFF),
                "names": found
                or "unknown: a hash cannot be turned back, only compared with known names (your own streamed files are not in the tables)",
                **({"next": "fivemforge vanilla index"} if not found and not vanilla.ready() and vanilla.found() else {}),
            }
        )
    known = any(x.get("names") and not isinstance(x["names"], str) or "lua" in x or "native" in x for x in out)
    return {**({} if known else {"ok": False}), **(out[0] if len(out) == 1 else {"hashes": out})}


# ---- search ---------------------------------------------------------------------------------------------

@command(
    "search",
    "One search over guides, routes, natives, tables, framework API, errors, rules and templates",
    "look up",
    args=[
        arg("words", nargs="+", help="what you look for"),
        arg("--kind", choices=search.KINDS, help="only this kind"),
        arg("--limit", type=int, default=12, help="hits"),
    ],
    examples=['fivemforge search "door lock"', 'fivemforge search "state bag" --kind guide'],
    notes="Every hit carries the command that opens it.",
)
def search_(a) -> dict:
    text = " ".join(a.words)
    if len(a.words) == 1 and re.fullmatch(r"-?\d{8,10}|0x[0-9a-fA-F]{8}", text):
        names = _hash([text]).get("names")
        if isinstance(names, list):
            return {
                "hits": [
                    {
                        "kind": "data",
                        "title": n["name"],
                        "about": f"the name with the hash {text}, in {', '.join(n['in'])}",
                        "open": f"fivemforge data {n['in'][0]} {n['name']}",
                    }
                    for n in names
                ]
            }
        return {"ok": False, "note": f"no known name has the hash {text}", "next": f"fivemforge data hash {text}"}
    out = search.find(text, max(1, a.limit), a.kind)
    if not out["hits"]:
        return {"ok": False, "note": f"nothing found for {text!r}", "next": f'fivemforge plan "{text}"'}
    return out


# ---- sync and the components ------------------------------------------------------------------------------

BUILDS_URL = "https://raw.githubusercontent.com/citizenfx/fivem/master/code/components/citizen-server-impl/include/GameBuilds.h"
DEFAULT_URL = "https://raw.githubusercontent.com/citizenfx/fivem/master/code/client/shared/CrossBuildRuntime.h"
PARTS = {
    "natives": "the native list",
    "builds": "game builds a server can choose",
    "docs": "tables of the FiveM docs",
    "gamedata": "game dumps and enums",
    "pools": "pool size limits",
}


@command(
    "sync",
    "Refresh natives, game data and builds from their sources and say what changed",
    "look up",
    args=[
        arg("parts", nargs="*", metavar="part", help="natives, builds, docs, gamedata, pools; default: all. upstreams compares the forge's own pins"),
        arg("--force", action="store_true", help="accept a table that lost more than a tenth of its rows"),
    ],
    examples=["fivemforge sync", "fivemforge sync natives", "fivemforge sync upstreams"],
    notes="Newer data goes into the forge's data folder; what ships stays as it is. `fivemforge setup gamedata --force` goes back to the pinned "
          "state.",
)
def sync(a) -> dict:
    if a.parts == ["upstreams"]:
        return upstreams.drift()
    wrong = [p for p in a.parts if p not in PARTS]
    if wrong:
        raise ForgeError(f"unknown part {wrong[0]!r}", "parts: " + ", ".join(PARTS) + "; or upstreams alone", next="fivemforge sync")
    out, failed = {}, {}
    for part in a.parts or list(PARTS):
        try:
            out[part] = {
                "natives": _sync_natives,
                "builds": _sync_builds,
                "pools": lambda f: _sync_tables("pools", f),
                "docs": lambda f: _sync_tables("docs", f),
                "gamedata": lambda f: _sync_tables("dumps", f),
            }[part](a.force)
        except ForgeError as e:
            failed[part] = f"{e}; {e.fix}"
    data.forget()
    return {**({"ok": False, "failed": failed} if failed else {}), **out}


def _some(names: list, n: int = 12) -> list | str:
    return names if len(names) <= n else [*names[:n], f"+{len(names) - n} more"]


def _sync_natives(force: bool) -> dict:
    r = natives.refresh()
    diff = {k: _some(r[k]) for k in ("added", "removed", "changed") if r[k]}
    return {"natives": r["natives"], **(diff or {"changed": "nothing"})}


def _sync_builds(force: bool) -> dict:
    """The list and the default live in FiveM's source; a build the forge does not know is reported, not guessed at."""
    text = fetch_bytes(BUILDS_URL).decode("utf-8", "replace")
    listed = {int(b): n for n, b in re.findall(r'_stricmp\(inputStr\.c_str\(\), "(\w+)"\) == 0\)\s*\{\s*\*out = "(\d+)"', text)}
    default = re.search(r"GetMandatedDefaultGTA5Build\(\)\s*\{\s*return (\d+)", fetch_bytes(DEFAULT_URL).decode("utf-8", "replace"))
    if len(listed) < 10 or not default:
        raise ForgeError("the build list of FiveM's source has a new shape", "nothing was changed; look at the server release notes")
    t = data.table("game-builds")
    known = {r[0] for r in t.rows}
    new = [[b, n, "new; the forge's own notes do not cover it yet"] for b, n in sorted(listed.items()) if b not in known]
    if new:
        source = data_sources.Source("builds", "citizenfx/fivem CrossBuildRuntime.h and GameBuilds.h")
        data_sources.save("game-builds", t.columns, sorted(t.rows + new), source, "", date.today().isoformat())
    gone = sorted(known - listed.keys())
    return {
        "newest": max(listed),
        "server_default": int(default[1]),
        **({"new": [r[:2] for r in new]} if new else {}),
        **({"no_longer_listed": gone} if gone else {}),
    }


def _sync_tables(source: str, force: bool) -> dict:
    ids = [source, "enums"] if source == "dumps" else [source]
    commits = {"enums": ("", date.today().isoformat())}
    if source in ("docs", "dumps"):
        commits[source] = data_sources.latest(data_sources.SOURCES[source])
    elif source == "pools":
        commits[source] = ("", date.today().isoformat())
    here = set(data.available())
    jobs = [b for b in data_sources.BUILDS if b.source in ids and (not b.large or here & set(b.tables))]
    before = {n: data.table(n, download=False) for b in jobs for n in b.tables}
    old = {n: (t.source.partition(" of ")[0], {_key(r) for r in t.rows}) for n, t in before.items() if t}
    got = data_sources.fetch(jobs, commits, keep={} if force else {n: len(t.rows) for n, t in before.items() if t})
    data.forget()
    changes, first = {}, []
    for n in got:
        t = data.table(n, download=False)
        name, was = old.get(n, ("", set()))
        rows = {_key(r) for r in t.rows}
        if t.source.partition(" of ")[0] != name:
            first.append(n)
        elif rows != was:
            changes[n] = {k: _some([x for x in v if x], 6) for k, v in (("added", sorted(rows - was)), ("removed", sorted(was - rows))) if v}
    out = {"tables": len(got), "changed": changes or "nothing", **({"first_download": ", ".join(first)} if first else {})}
    if commits.get(source, ("",))[0]:
        out["at"] = f"{commits[source][0][:12]} of {commits[source][1]}"
    refused = [n for b in jobs for n in b.tables if n not in got and data_sources.build_for(n) is b]
    if refused:
        out["kept_old"] = f"{', '.join(refused)}: the new version lost more than a tenth of its rows; --force takes it anyway"
    return out


def _key(row: list) -> str:
    return " ".join(str(c) for c in row[:2] if isinstance(c, (str, int)))


def _natives_probe() -> dict:
    p = natives.source_file()
    return {"ready": p.is_file(), "path": str(p), "version": "downloaded" if p.parent == data_dir() else "bundled"}


@component("natives", "the native list at its newest state; a tested one is bundled", _natives_probe, size="2 MB")
def install_natives() -> dict:
    return _sync_natives(False)


def _gamedata_probe() -> dict:
    want = [n for b in data_sources.default_jobs() if b.source not in data_sources.EXTRA for n in b.tables]
    missing = [n for n in want if not (data_sources.tables_dir() / f"{n}.json.gz").is_file()]
    if missing:
        return {"ready": False, "fix": f"{len(missing)} of {len(want)} tables are not on this PC; they are also fetched one by one when asked"}
    return {"ready": True, "path": str(data_sources.tables_dir()), "version": data_sources.SOURCES["dumps"].commit[:12]}


@component(
    "gamedata",
    "tables of the game files: vehicles, peds, weapons, props, sounds, particles, tattoos, handling",
    _gamedata_probe,
    size="3 MB",
    default=True,
)
def install_gamedata() -> dict:
    got, later = {}, []
    jobs = data_sources.default_jobs()
    for extra in (False, True):
        some = [b for b in jobs if (b.source in data_sources.EXTRA) == extra]
        try:
            got |= data_sources.fetch(some)
        except ForgeError:
            if not extra:
                raise
            later = [n for b in some for n in b.tables]
    data.forget()
    note = {"later": f"{', '.join(later)}: that site did not answer; they are fetched when somebody asks for them"} if later else {}
    return {"tables": len(got), "rows": sum(len(t["rows"]) for t in got.values()), **note}
