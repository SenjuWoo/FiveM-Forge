"""What the files of a framework nobody documented say about it: how it hands out its core, what a player object is outside of the core,
which tables exist and who writes them, where settings live, and who uses which routing buckets.

Every statement names the line it comes from, because code can do what no reader of files sees. `survey` shows it, `survey --map` writes it down.
"""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from . import luaparse as lp
from . import sqltables
from .constants import UNKNOWN, Constants
from .util import read_text

WORTH = re.compile(r"RoutingBucket|SaveResourceFile|SetResourceKvp|(?i:sql|query|execute)|"
                   r"\b(?:SELECT|INSERT|UPDATE|DELETE|REPLACE|CREATE|ALTER|TRUNCATE|DROP|WITH)\s")
SQL_CALL = re.compile(r"(?i)sql|query|execute|insert|update|scalar|single|prepare|transaction|fetch")
UPPER = re.compile(rf"\s*\(?\s*(?:{'|'.join(sqltables.VERBS)})\b")
TABLE_NAME = re.compile(r"[A-Za-z_\0][\w\0-]*\Z")
# Files a resource keeps for another framework than the one that runs: bridge/esx/server.lua, database/esx.lua.
BRIDGE = re.compile(r"(?i)(?:^|/)(?:esx|es_extended|qb|qbcore|qb-core|qbx|qbox|qbx_core|nd|nd_core|ox_core|vrp|standalone)(?:/|\.lua:)")
JS_TEXT = re.compile(r"""`((?:[^`\\]|\\.)*)`|"((?:[^"\\\n]|\\.)*)"|'((?:[^'\\\n]|\\.)*)'""")


def _shown(name: str) -> str:
    return re.sub(r"\0+", "*", name)


def _add(rows: list, at: str) -> None:
    if at not in rows:
        rows.append(at)


class Table:
    """Where one table is created, written and read: {resource: [file:line]}."""

    def __init__(self):
        self.created, self.written, self.read = defaultdict(list), defaultdict(list), defaultdict(list)
        self.columns: dict[str, tuple[str, ...]] = {}

    def places(self) -> list[str]:
        return [at for rows in (self.created, self.written, self.read) for ats in rows.values() for at in ats]

    def users(self) -> set[str]:
        return {*self.created, *self.written, *self.read}


class Reading:
    """The facts that need a syntax tree, from the server files that hold them. {tables, buckets, saves, kvp}"""

    def __init__(self, report, resources: list, root: Path):
        self.report, self.root = report, Path(root)
        self.tables: dict[str, Table] = {}
        self.unnamed: list[str] = []  # statements whose table no constant names
        self.buckets: dict[str, list[dict]] = {}
        self.saves: dict[str, dict[str, str]] = {}  # resource -> {file: place}
        self.kvp: dict[str, str] = {}
        self.constants: dict[str, Constants] = {}
        for r in resources:
            self._resource(r)
        for p in self._loose_sql(resources):
            self._sql(read_text(p), "(sql file)", lambda line, p=p: f"{p.relative_to(self.root).as_posix()}:{line}")
        names = {n.lower(): n for n in self.tables}
        for name in [n for n in self.tables if names[n.lower()] != n]:  # Players and players are one table to the reader
            one, two = self.tables[names[name.lower()]], self.tables.pop(name)
            for a, b in ((one.created, two.created), (one.written, two.written), (one.read, two.read)):
                for k, v in b.items():
                    a[k] += v
            for k, v in two.columns.items():
                one.columns.setdefault(k, v)

    # -- files
    def _loose_sql(self, resources) -> list[Path]:
        """.sql files beside the resources: in the server folder and one folder below it."""
        inside = {r.path for r in resources}
        rows = [p for p in [*self.root.glob("*.sql"), *self.root.glob("*/*.sql")] if p.stat().st_size < 5_000_000]
        return sorted(p for p in rows if not any(d in inside for d in p.parents))

    def _resource(self, r) -> None:
        files = [f for f in self.report.lua(r) if not f.escrowed and (f.sides != {"client"})]
        worth = [f for f in files if WORTH.search(f.text)]
        if worth:
            c = self.constants[r.name] = Constants(files)
            for f in worth:
                self._lua(r, f, c)
        for rel in r.files:
            if rel.endswith(".sql") and (r.path / rel).stat().st_size < 5_000_000:
                self._sql(read_text(r.path / rel), r.name, lambda line, rel=rel: f"{r.name}/{rel}:{line}")
        if not r.manifest_path:
            return
        for f in r.script_files("server"):
            if f["rel"].endswith((".js", ".ts")) and not f.get("missing") and Path(f["path"]).stat().st_size < 2_000_000:
                self._js(r, f["rel"], read_text(Path(f["path"])))

    def _js(self, r, rel: str, text: str) -> None:
        for m in JS_TEXT.finditer(text):
            sql = next(x for x in m.groups() if x is not None)
            if UPPER.match(sql):
                sql = re.sub(r"\$\{[^{}]*\}", UNKNOWN, sql).replace("\\n", "\n").replace("\\`", "`").replace("\\'", "'").replace('\\"', '"')
                line = text.count("\n", 0, m.start()) + 1
                self._note(sqltables.read(sql), r.name, f"{r.name}/{rel}:{line}")

    def _sql(self, text: str, owner: str, at) -> None:
        """A file of statements, each with the line it starts on."""
        found = sqltables.read(text)
        for name in found.names():
            m = re.search(rf"(?i)\bTABLE\b[^;(]*?`?{re.escape(name)}\b", text) or re.search(rf"\b{re.escape(name)}\b", text)
            one = sqltables.Tables()
            for part in ("created", "written", "read"):
                if name in getattr(found, part):
                    if part == "created":
                        one.created[name] = found.created[name]
                    elif part == "written" or name not in found.created:
                        getattr(one, part).add(name)
            self._note(one, owner, at(text.count("\n", 0, m.start()) + 1 if m else 1), file=True)

    def _note(self, found: sqltables.Tables, owner: str, at: str, file: bool = False) -> None:
        for name in found.names():
            if not TABLE_NAME.match(name):
                continue
            if not name.replace(UNKNOWN, "").strip("_"):
                self.unnamed.append(at)
                continue
            t = self.tables.setdefault(_shown(name), Table())
            if name in found.created:
                _add(t.created[owner], at)
                if found.created[name] and UNKNOWN not in "".join(found.created[name]):
                    t.columns.setdefault(owner, found.created[name])
            if name in found.written and not file:  # what an import writes once is no writer of the running server
                _add(t.written[owner], at)
            if name in found.read:
                _add(t.read[owner], at)

    # -- Lua
    @staticmethod
    def _head(n) -> str:
        """The text an expression begins with."""
        while True:
            if n.k == "Str":
                return n.value
            if n.k == "Paren":
                n = n.e
            elif n.k == "Bin" and n.op == "..":
                n = n.l
            elif n.k == "Method" and n.name in ("format", "gsub"):
                n = n.obj
            elif n.k == "Call" and n.args and lp.callee(n) in ("string.format", "table.concat"):
                n = n.args[0]
                if n.k == "Table":
                    if not n.items:
                        return ""
                    n = n.items[0][1]
            else:
                return ""

    def _lua(self, r, f, c: Constants) -> None:
        inner, loose = set(), set()
        for n in f.nodes:
            if n.k in ("Call", "Method") and n.args and SQL_CALL.search((lp.callee(n) or getattr(n, "name", "") or "")):
                loose.add(id(n.args[0]))  # select * from x, in lower case, is SQL only here
            if n.k in ("Str", "Bin", "Method", "Call", "Paren") and id(n) not in inner:
                head = self._head(n)
                if head and (UPPER.match(head) or id(n) in loose and sqltables.START.match(head)):
                    inner.update(id(x) for x in lp.walk(n))
                    found = sqltables.Tables()
                    for sql in c.texts(n, f):
                        sqltables.read(sql, found)
                    self._note(found, r.name, f"{r.name}/{f.rel}:{n.line}")
            if n.k != "Call":
                continue
            name, at = lp.callee(n) or "", f"{r.name}/{f.rel}:{n.line}"
            if name in ("SetPlayerRoutingBucket", "SetEntityRoutingBucket") and len(n.args) > 1:
                for base, by in _bucket(n.args[1], f, c):
                    row = {"base": base, "by": by, "at": at}
                    if (base, by) != (0, "") and not any((x["base"], x["by"]) == (base, by) for x in self.buckets.get(r.name, [])):
                        self.buckets.setdefault(r.name, []).append(row)
            elif name == "SaveResourceFile" and len(n.args) > 1:
                for path in c.texts(n.args[1], f) or [UNKNOWN]:
                    self.saves.setdefault(r.name, {}).setdefault(_shown(path), at)
            elif name.startswith("SetResourceKvp"):
                self.kvp.setdefault(r.name, at)


# ---- what is worth a word about the tables ---------------------------------------------------------------------------

def table_notes(tables: dict[str, Table]) -> dict:
    """Several writers, definitions that differ, and tables nobody creates."""
    out: dict = {}
    several = {n: sorted(t.written) for n, t in tables.items() if len(t.written) > 1}
    if several:
        out["written_by_several"] = dict(sorted(several.items(), key=lambda x: (-len(x[1]), x[0])))
    differ = {}
    for n, t in tables.items():
        sets = {o: set(c) for o, c in t.columns.items() if o != "(sql file)"}
        if len(sets) > 1 and len({frozenset(x) for x in sets.values()}) > 1:
            common = set.intersection(*sets.values())
            differ[n] = {o: sorted(x - common)[:8] for o, x in sorted(sets.items())}
    if differ:
        note = "CREATE TABLE IF NOT EXISTS: the resource that starts first decides, the others meet its columns"
        out["defined_differently"] = {"note": note, **differ}
    lost = {n: t.places()[0] for n, t in sorted(tables.items()) if not t.created and "*" not in n}
    bridges = [n for n, at in lost.items() if all(BRIDGE.search(p) for p in tables[n].places())]
    if bridges:
        out["only_in_code_for_other_frameworks"] = bridges
    lost = {n: at for n, at in lost.items() if n not in bridges}
    if lost:
        out["used_but_created_nowhere_here"] = lost
    joined = [n for n in sorted(tables) if "*" in n]
    if joined:
        out["names_put_together_at_runtime"] = joined
    return out


# ---- routing buckets ---------------------------------------------------------------------------------------------------------------------------

PLAYER = re.compile(r"(?i)(?:src|source|playerid|player|target|serverid|sid|pid)\Z")


def _number(n):
    v = n.value if n.k == "Num" else None
    return int(v) if isinstance(v, (int, float)) and v == int(v) else None


def _bucket(n, f, c: Constants, depth: int = 0, seen: frozenset = frozenset()) -> list[tuple[int | None, str]]:
    """[(first number, what is added to it)] a bucket expression can be; (0, "") is the world, (None, "") is not known."""
    unknown = [(None, "")]
    if depth > 8 or id(n) in seen:
        return []
    seen = seen | {id(n)}

    def again(x, g=f):
        return _bucket(x, g, c, depth + 1, seen)

    if n.k == "Num":
        return [(_number(n), "")] if _number(n) is not None else unknown
    if n.k == "Paren":
        return again(n.e)
    if n.k == "Bin" and n.op in ("or", "and"):
        return _unique([*(again(n.l) if n.op == "or" else ()), *again(n.r)])
    if n.k == "Bin" and n.op == "+":
        out = []
        for base, by in again(n.l) or unknown:
            for more, what in again(n.r) or unknown:
                if base is None and more is None:
                    out.append((None, ""))
                elif base is None or more is None:
                    out.append(((base or 0) + (more or 0), by or what or "a number"))
                else:
                    out.append((base + more, by or what))
        return _unique(out)
    if n.k == "Call":
        name = lp.callee(n) or ""
        if name in ("tonumber", "math.floor", "math.tointeger") and n.args:
            return again(n.args[0])
        if "GetPlayerRoutingBucket" in name or "GetEntityRoutingBucket" in name:
            return []  # a bucket somebody else gave
        rows = [x for fn, g in c.functions(n.fn, f) for v in c.file(g).returns[id(fn)] for x in again(v, g)]
        return _unique(rows) or unknown
    if n.k == "Name":
        if n.decl is None:
            return [(0, "player id")] if n.name == "source" else unknown
        one = c.file(f)
        values = one.assigned.get(id(n.decl), [])
        if values and not (len(values) == 1 and values[0].k == "Nil"):
            rows = _unique([x for v in values if v.k != "Nil" for x in again(v)])
            counts = any(v.k == "Bin" and v.op == "+" and v.l.k == "Name" and v.l.decl is n.decl for v in values)
            starts = [b for b, by in rows if by == "" and b is not None]
            if counts and starts:
                return [(min(starts), "a running number")]
            if rows:
                return rows
        return [(0, "player id")] if PLAYER.match(n.name) else unknown
    if n.k == "Index":
        one = c.file(f)
        hits = c.literals(n, f) if n.key.k == "Str" else [(v, f) for v in one.slots.get(one.key(n.obj), [])]
        if hits:
            return _unique([x for v, g in hits for x in again(v, g)])
        return [(0, "player id")] if n.key.k == "Str" and PLAYER.match(n.key.value) else unknown
    return unknown


def _unique(rows: list) -> list:
    return list(dict.fromkeys(rows))


REACH = 2000  # how far a range is taken to grow: server ids count every join since the start


def buckets(rows: dict[str, list[dict]], libraries: set[str] = frozenset()) -> dict:
    """{"ranges": [...], "overlaps": [...]}: a range starts at its base and grows with what is added to it."""
    flat = [{"resource": name, **x} for name, xs in rows.items() for x in xs if x["base"] is not None and (x["base"] or x["by"])]
    flat.sort(key=lambda x: (x["base"], x["resource"]))
    out = {"ranges": [{"resource": x["resource"], "at": x["at"],
                       "buckets": f"{x['base']} + {x['by']}" if x["by"] and x["base"] else x["by"] or str(x["base"])} for x in flat]}
    known = {x["resource"] for x in flat} | set(libraries)
    unknown = [x["at"] for name, xs in rows.items() for x in xs if x["base"] is None and name not in known]
    if unknown:
        out["not_readable"] = unknown
    pairs = []
    for i, a in enumerate(flat):
        for b in flat[i + 1 :]:
            gap = b["base"] - a["base"]
            if a["resource"] == b["resource"] or gap and (not a["by"] or gap >= REACH) or a["by"] == b["by"] == "player id" and not gap:
                continue
            pairs.append(f"{a['resource']} and {b['resource']} both count from {a['base']}: players of the one can meet those of the other" if not gap
                         else f"{a['resource']} counts up from {a['base']} and reaches {b['resource']}, which starts at {b['base']}, after {gap}")
    if pairs:
        out["overlaps"] = pairs
    return out


# ---- the core ------------------------------------------------------------------------------------------------------------------------------------

LIBRARY_ROLES = {"library", "database", "target", "voice", "notifications", "anticheat", "admin"}
OBJECT = re.compile(r"(?i)^get(?:core|shared)?object$|^get\w*core\w*$|^getframework$")
GETTER = re.compile(r"(?i)^(?:get|fetch|find)(?!\w*resource)\w*(?:player|character|char|user|source|citizen)\w*$")
MANY = re.compile(r"(?i)players$|characters$|users$|count|name$|names$|job|gang|money|coords|ped")


def import_users(resources: list, provides: dict[str, str]) -> dict[str, dict[str, set]]:
    """{owner: {file: users}} for the `@owner/file` lines of the manifests."""
    out: dict[str, dict[str, set]] = defaultdict(lambda: defaultdict(set))
    for r in resources:
        for key in ("shared_script", "client_script", "server_script"):
            for v in r.manifest.values(key) if r.manifest_path else []:
                m = re.fullmatch(r"@([^/]+)/(.+)", v)
                if m and m[1] != r.name:
                    out[provides.get(m[1], m[1])][m[2]].add(r.name)
    return out


def find_core(resources: list, roles: dict[str, str], provides: dict[str, str], users: dict[str, set]) -> str | None:
    """The resource the others stand on: the one that answers under a framework's name, else the one most resources use."""
    by = {r.name: r for r in resources}
    named = next((n for n in by if roles.get(n.lower()) == "framework"), None) or next(
        (owner for name, owner in provides.items() if roles.get(name.lower()) == "framework" and owner in by), None)
    if named:
        return named
    rows = [(len(u), n) for n, u in users.items() if n in by and roles.get(n.lower()) not in LIBRARY_ROLES | {"inventory"}]
    best = max(rows, default=(0, ""))
    return best[1] if best[0] >= max(3, len(by) // 10) else None


def core(report, resources: list, name: str, facts: dict, provides: dict[str, str], imports: dict) -> dict:
    """How other resources get at the core, and what a player object is once it has left it."""
    r = next(x for x in resources if x.name == name)
    names = {name, *(p for p, owner in provides.items() if owner == name)}
    calls: dict[str, set] = defaultdict(set)
    aliases: dict[str, set] = defaultdict(set)
    for user, f in facts.items():
        if user == name:
            continue
        for target, used in f["uses"].items():
            if target in names:
                for x in used:
                    calls[x].add(user)
                if target != name:
                    aliases[target].add(user)
    ways: dict = {}
    ranked = sorted(imports.get(name, {}).items(), key=lambda x: -len(x[1]))
    gives = {}
    for rel, who in ranked[:3]:
        f = next((x for x in report.lua(r) if x.rel == rel), None)
        gives[rel] = (f, _globals(f) if f else [])
        ways.setdefault("import_file", []).append({"line": f"shared_script '@{name}/{rel}'", "used_by": len(who),
                                                   **({"gives_the_global": ", ".join(gives[rel][1][:4])} if gives[rel][1] else {})})
    objects = sorted((x for x in {*calls, *facts[name]["exports"]} if OBJECT.match(x)), key=lambda x: -len(calls[x]))
    if objects:
        ways["core_object"] = [f"exports['{name}']:{x}()" + (f", used by {len(calls[x])}" if calls[x] else "") for x in objects[:2]]
    top = sorted(((x, who) for x, who in calls.items() if x not in objects), key=lambda x: (-len(x[1]), x[0]))
    if top:
        ways["exports"] = {x: len(who) for x, who in top}
    if len(names) > 1:
        ways["answers_as"] = {p: len(aliases[p]) for p in sorted(names - {name})}
    asked = sorted({e for f in facts.values() for e in (*f["sends"], *f["listens"]) if re.search(r"(?i)get(?:shared|core)object$", e)})
    if asked:
        ways["by_event"] = asked
    users = {u for who in (*calls.values(), *imports.get(name, {}).values()) for u in who}
    out = {"resource": name, "used_by": len(users), "users": sorted(users), "ways_in": ways}
    out["player_object"] = _player(name, gives, sorted({x for x in {*calls, *facts[name]["exports"]} if GETTER.match(x) and not MANY.search(x)},
                                                       key=lambda x: (-len(calls[x]), x)))
    return out


def _globals(f) -> list[str]:
    """Names a file defines for the resource that imports it."""
    out = []
    for n in f.nodes:
        for t in n.targets if n.k == "Assign" else [n.target] if n.k == "Function" else []:
            if t.k == "Name" and t.decl is None and t.name not in out:
                out.append(t.name)
    return out


def _player(name: str, gives: dict, getters: list[str]) -> dict:
    """Data that crosses an export is always a copy; what differs is whether the import file puts something live around it."""
    for rel, (f, _) in gives.items():
        if not f:
            continue
        metas = [n for n in f.nodes if n.k == "Call" and lp.callee(n) == "setmetatable"]
        asks = [n for n in f.nodes if n.k == "Method" and GETTER.match(n.name)
                or n.k == "Call" and GETTER.match((lp.callee(n) or "").rpartition(".")[2])]
        if metas and asks:
            return {"outside_the_core": "a copy with methods: the import file fetches the data once and sends every method call to the core. "
                    "The data does not change by itself, so get the player again after a wait or a change",
                    "read": [f"{name}/{rel}:{metas[0].line}", f"{name}/{rel}:{asks[0].line}"]}
    if getters:
        return {"outside_the_core": "a copy: what an export returns is copied, so its data stays as it was at the call. Functions in it still run in "
                "the core. Get the player again after a wait or a change", "exports": getters[:6]}
    return {"outside_the_core": "no export hands out a player, as far as the names say: ask the core for single values"}


# ---- settings ---------------------------------------------------------------------------------------------------------

CONFIG_FILE = re.compile(r"(?i)(?:^|/)(?:\w*config\w*|settings)(?:/[^/]+)?\.(?:lua|json)$")
SETTINGS_TABLE = re.compile(r"(?i)(?:^|_)(?:settings?|configs?|configuration|options|variables)$")


def settings(resources: list, reading: Reading) -> dict:
    """Files, database, or both; and what the server writes into its own folders."""
    files = [r.name for r in resources if any(CONFIG_FILE.search(f) for f in r.files)]
    out: dict = {"config_files_in": len(files)}
    rows = []
    for table, t in sorted(reading.tables.items()):
        if not SETTINGS_TABLE.search(table):
            continue
        for owner in sorted(set(t.read)):
            seeds = [x for x in t.written.get(owner, []) if x.rpartition(":")[0] in {y.rpartition(":")[0] for y in t.read[owner]}]
            rows.append({"table": table, "resource": owner, "read_at": t.read[owner][0],
                         "wins": "database, as it looks" if seeds and owner in files else "not clear"})
    if rows:
        out["database"] = rows
    if reading.saves:
        out["files_the_server_writes"] = {k: list(v) for k, v in sorted(reading.saves.items())}
    if reading.kvp:
        out["key_value_store"] = sorted(reading.kvp)
    return out
