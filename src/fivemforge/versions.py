"""What a new version lost against the old one: both start in the simulator with a player, and what they have is compared.

The old one runs twice, the second time shorter. What differs between those two runs is chance (plates, ids, the order of a list) or grows
with time (measurements, players seen), and counts for nothing.
A name that is gone matters most when something still uses it, so the new files are searched for it.
"""
from __future__ import annotations

import difflib
import fnmatch
import json
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from . import frameworks, simrun, sqltables, staging
from .server import quote, startup
from .util import ForgeError, read_text, short

KINDS = ("resource", "command", "key", "export", "callback", "page callback", "event", "table", "column", "saved name", "blip", "setting")
CODE = {".lua", ".js", ".ts", ".html", ".vue", ".jsx", ".tsx"}
PAGE = CODE - {".lua"}
USED = {    # how a call of each kind looks: before the name, after it, in which files
    "event": (r"[\"'`]", r"[\"'`]", CODE), "callback": (r"[\"'`]", r"[\"'`]", CODE), "page callback": (r"[\"'`/]", r"[\"'`]", PAGE),
    "export": (r"\bexports\b.*[.:]\s*", r"\s*\(", CODE),
}
SKIP = {"node_modules", ".git", "tests", "stream"}
SAVED = re.compile(r"\b(?:Set|Get)ResourceKvp\w*\(\s*['\"]([^'\"]+)['\"]|\blocalStorage\.(?:get|set)Item\(\s*['\"]([^'\"]+)['\"]")
CHANCE = re.compile(r"\d{4}|[0-9a-f]{8}")          # a name with such a part may be made anew at every start
IN_CODE = re.compile(r"(CREATE\s+TABLE\b.+?)(?:\]\]|;|[\"']\s*[,)])", re.S | re.I)     # a table that a script creates at its start
MOST = 3_000_000    # bytes of one file; more is a bundle
SHOWN = 10


@dataclass
class Have:
    """What one version has. rows: {(kind, name): {resource, ...}}"""

    rows: dict[tuple[str, str], set[str]] = field(default_factory=lambda: defaultdict(set))
    values: dict[tuple[str, str], object] = field(default_factory=dict)
    errors: set[str] = field(default_factory=set)
    unheard: set[str] = field(default_factory=set)
    missing: set[str] = field(default_factory=set)
    cut: set[str] = field(default_factory=set)          # broke off at the start because something is missing: what comes after that nobody saw
    resources: list = field(default_factory=list)
    around: list = field(default_factory=list)          # what was started with them
    joined: int = 0


def start(path: Path, a, seconds: float, home: Path | None = None, also: list = ()) -> Have:
    """Starts one version, lets a player join and time pass, and writes down what is there."""
    _, found, plan = staging.plan(str(path), a.lib, a.framework, home=home, also=also)
    raw = simrun.run({"mode": "boot", **staging.world(plan, set()), "targets": {r.name: True for r in found}, "players": 1, "run": int(seconds * 1000),
                      "commands": [], "typed": [], "login": bool(plan["framework"]), "coverage": False, "logLines": 0, "have": True}, a.timeout)
    mine = {r.name for r in found}
    out = Have(resources=found, around=[r for r in plan["resources"] if r.name not in mine], missing=set(plan["missing"]), joined=raw.get("joined") or 0)
    seen = raw.get("have") or {}
    for kind, name, res, extra in seen.get("rows") or []:
        out.rows[kind, f"/{name}" if kind == "command" else name].add(res)
        if kind == "key":
            out.values[res, f"standard key of {name}"] = extra
    for res, side, text in seen.get("values") or []:
        for at, value in _flat(json.loads(text)):
            if out.values.setdefault((res, at), value) != value:
                out.values[res, f"{at} ({side})"] = value
    out.errors = {re.sub(r":\d+:", ":", str(e.get("message", "")))[:300] for e in raw.get("errors") or []}
    out.unheard = {str(x) for x in raw.get("unhandled") or []}
    out.cut = mine & {str(e.get("where")).split("@")[0] for e in raw.get("errors") or [] if out.missing or e.get("kind") == "load"}
    for res in found:
        out.rows["resource", res.name].add(res.name)
        _written(res, out)
    return out


def _flat(value, at: str = "") -> list[tuple[str, object]]:
    if isinstance(value, dict):
        return [x for k, v in value.items() for x in _flat(v, f"{at}.{k}" if at else str(k))]
    if isinstance(value, list):
        return [x for i, v in enumerate(value, 1) for x in _flat(v, f"{at}.{i}")]
    return [(at, value)]


def _written(res, out: Have) -> None:
    """What only the files say: tables of the database, and names under which something is kept on the PC of a player."""
    for f in _files(res.path):
        text = read_text(f)
        for table, columns in sqltables.read(text if f.suffix == ".sql" else ";".join(m[1] for m in IN_CODE.finditer(text))).created.items():
            out.rows["table", table].add(res.name)
            for column in columns:              # "amount int"
                out.rows["column", f"{table}.{column.split()[0]}"].add(res.name)
        for m in SAVED.finditer(text):
            out.rows["saved name", m[1] or m[2]].add(res.name)


def _files(root: Path) -> list[Path]:
    return [f for f in sorted(root.rglob("*")) if (f.suffix in CODE or f.suffix == ".sql") and f.is_file() and f.stat().st_size < MOST
            and not SKIP.intersection(f.relative_to(root).parts[:-1])]


def both(new: Path, old: Path, a) -> tuple[Have, Have]:
    """(new, old), the old one without what was different in a second run of it."""
    home = startup.server_of(new)
    home = home if home != new else None
    have = start(new, a, a.seconds)
    with ThreadPoolExecutor(2) as pool:     # what the new one ran with, the old one gets too: an old state on its own has no neighbours
        was, twin = pool.map(lambda seconds: start(old, a, seconds, home, have.around), (a.seconds, a.seconds * 0.4))
    if len(have.resources) == len(was.resources) == 1:
        _same_name(was, was.resources[0].name, have)
        _same_name(twin, twin.resources[0].name, have)
    was.rows = {k: v for k, v in was.rows.items() if k in twin.rows or not CHANCE.search(k[1])}
    was.values = {k: v for k, v in was.values.items() if k in twin.values and twin.values[k] == v}
    return have, was


def _same_name(h: Have, name: str, now: Have) -> None:
    """An old copy often has another folder name, and names made from it follow. That is no difference."""
    wanted = now.resources[0].name
    if name == wanted:
        return

    def new(x):
        return x.replace(name, wanted) if isinstance(x, str) else x

    h.rows = {(k, new(n) if (k, n) not in now.rows and (k, new(n)) in now.rows else n): {wanted} for k, n in h.rows}    # else the name the code says
    h.values = {(wanted, new(at) if (wanted, at) not in now.values and (wanted, new(at)) in now.values else at): v for (_, at), v in h.values.items()}
    h.values = {at: v if now.values.get(at) == v else new(v) for at, v in h.values.items()}
    h.cut = {new(x) for x in h.cut}
    h.errors, h.unheard = {new(x) for x in h.errors}, {new(x) for x in h.unheard}


def compare(new: Path, old: Path, a, words: str) -> dict:
    now, was = both(new, old, a)
    meant = _meant(new)
    gone: dict[str, list[dict]] = defaultdict(list)
    accepted = 0
    fresh = [k for k in now.rows if k not in was.rows]
    uses = _uses(now.resources, [x for x in was.rows if x not in now.rows and x[0] in USED])
    for (kind, name), where in sorted(was.rows.items()):
        if (kind, name) in now.rows or kind == "column" and ("table", name.rsplit(".", 1)[0]) not in now.rows:
            continue                            # the row of a table that is gone says it for its columns
        if _is_meant(meant, kind, name):
            accepted += 1
            continue
        row: dict = {"name": name, "was_in": ", ".join(sorted(where))}
        if used := uses.get((kind, name)):
            row["still_used"] = used[:3]
        if near := difflib.get_close_matches(name, [n for k, n in fresh if k == kind], 1, 0.75):
            row["perhaps_now"] = near[0]
        gone[kind].append(row)
    changed, tops = [], {(res, at.split(".")[0]) for res, at in now.values}
    for (res, at), value in sorted(was.values.items(), key=lambda x: str(x[0])):
        if (res, at) not in now.values:
            if (res, at.split(".")[0]) in tops and not _is_meant(meant, "setting", at):     # else the whole table is gone: one row says so
                gone["setting"].append({"name": at, "was_in": res, "was": _said(value)})
        elif now.values[res, at] != value and not _is_meant(meant, "setting", at):
            changed.append({"name": at, "in": res, "was": _said(value), "is": _said(now.values[res, at])})
    gone["setting"] = _tables_gone(now, was, meant) + gone["setting"]
    return _answer(a, words, now, was, {k: gone[k] for k in KINDS if gone.get(k)}, changed, accepted, new)


def _tables_gone(now: Have, was: Have, meant: dict) -> list[dict]:
    def tops(h: Have) -> dict[tuple[str, str], int]:
        out: dict[tuple[str, str], int] = defaultdict(int)
        for res, at in h.values:
            out[res, at.split(".")[0]] += 1
        return out
    new = tops(now)
    return [{"name": top, "was_in": res, "values": n} for (res, top), n in sorted(tops(was).items())
            if (res, top) not in new and ("resource", res) in now.rows and not top.startswith("standard key") and not _is_meant(meant, "setting", top)]


def _said(value) -> object:
    return short(value, 80) if isinstance(value, str) else value


def _uses(resources: list, gone: list[tuple[str, str]]) -> dict[tuple[str, str], list[str]]:
    """{(kind, name): [file:line]} where the new files still call what nobody has any more. A variable of that name is no call, a comment neither."""
    out: dict[tuple[str, str], list[str]] = defaultdict(list)
    for kind in {k for k, _ in gone}:
        before, after, suffixes = USED[kind]
        rx = re.compile(f"{before}({'|'.join(re.escape(n) for k, n in sorted(gone) if k == kind)}){after}")
        for res in resources:
            for f in _files(res.path):
                if f.suffix not in suffixes:
                    continue
                for i, line in enumerate(read_text(f).splitlines(), 1):
                    if len(line) < 5000 and not line.lstrip().startswith(("--", "//", "*")):
                        for m in rx.finditer(line):
                            out[kind, m[1]].append(f"{res.name}/{f.relative_to(res.path).as_posix()}:{i}")
    return out


def _meant(new: Path) -> dict:
    profile, _ = staging.profile_of(new)
    rows = (profile.get("compare") or {}).get("meant") if isinstance(profile.get("compare"), dict) else None
    if rows is not None and not isinstance(rows, dict):
        raise ForgeError('"compare": {"meant": ...} in .fivemforge.json is no list of names with reasons', '{"compare": {"meant": {"command /oldshop": "now /shop"}}}')
    return rows or {}


def _is_meant(meant: dict, kind: str, name: str) -> bool:
    return any(fnmatch.fnmatchcase(f"{kind} {name}", x) for x in meant)


def _answer(a, words: str, now: Have, was: Have, gone: dict, changed: list, accepted: int, new: Path) -> dict:
    most = 10**6 if a.full else SHOWN
    broken = [{"kind": k, **r} for k, rows in gone.items() for r in rows if r.get("still_used")]
    n = sum(len(v) for v in gone.values())
    errors, unheard = sorted(now.errors - was.errors), sorted(now.unheard - was.unheard)
    if now.joined < was.joined:
        errors.insert(0, "a player can no longer join")
    blind = sorted(was.cut)
    parts = [f"{len(v)} {k}{'s' if len(v) > 1 else ''}" for k, v in gone.items()]
    out: dict = {"ok": not (n or errors or unheard or blind), "says": (f"compared only in part, because {', '.join(blind)} broke off at the start: something is missing here. " if blind else "")
                 + (f"gone since {words}: {', '.join(parts)}" if n else f"{'Of the rest ' if blind else ''}nothing is lost against {words}")
                 + (f"; {len(changed)} settings have another value" if changed else "")}
    if broken:
        out["first"] = {"means": "gone, and the new files still use it: this is broken now", "rows": broken[:most]}
    for key, rows in (("new_errors", errors), ("nobody_listens_any_more", unheard), ("changed_settings", changed)):
        if rows:
            out[key] = rows[:most]
    out["gone"] = {k: [r for r in v if not r.get("still_used")][:most] for k, v in gone.items()}
    out["gone"] = {k: v for k, v in out["gone"].items() if v}
    hidden = {k: len(v) - most for k, v in {**gone, "changed settings": changed}.items() if len(v) > most}
    if hidden:
        out["not_shown"], out["more"] = hidden, "--full"
    if accepted:
        out["meant"] = accepted
    if lost := sorted(now.missing | was.missing):
        out["dependencies_not_found"] = lost
    if not out["gone"]:
        del out["gone"]
    out["not_seen"] = ["settings in a local table of a script", "names a script puts together only later", "how it looks and feels: fivemforge ui <resource> --baseline <old pictures>"]
    if n:
        out["when_meant"] = 'in .fivemforge.json: {"compare": {"meant": {"command /oldshop": "why"}}}; * stands for anything'
    if blind:
        out["next"] = frameworks.missing_hint(lost) or ("pass --lib <folder that holds what is missing>" if lost else f"fivemforge boot {quote(str(new))}")
        return out
    out["next"] = f"fivemforge check {quote(str(new))} --run" if out["ok"] else "put back what is gone, or write down that it is meant; then the same command again"
    return out
