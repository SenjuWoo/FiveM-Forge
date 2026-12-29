"""The rules behind `fivemforge check`. Every module in this package adds rules; nothing else needs editing.

    from . import checker, rule

    rule("EXPORT-DOT", "error", "exports.x.y(...) drops the first argument", "exports are called with a colon in Lua")

    @checker
    def exports(ctx):                       # once per resource; @server_checker runs once over all of them
        for f in ctx.lua:                   # parsed scripts: f.rel, f.sides, f.tree (None after a syntax error), f.walk("Call")
            ...
            ctx.report("EXPORT-DOT", f.rel, node.line, "exports.shop.buy(...) loses its first argument", "exports.shop:buy(...)")

Levels: error = does not work or is exploitable; warning = will bite later; info = polish. A rule must not fire on correct
code: the clean corpus test runs every rule over the pinned frameworks. Silence one place with `-- forge: ignore RULE` on the
line or the line above, a file with `-- forge: ignore-file RULE`, a resource with {"ignore": ["RULE"]} in .fivemforge.json.
Folders of third-party resources in a server are named in its .fivemforge.json (Report.set_aside_third_party).
"""
from __future__ import annotations

import gc
import importlib
import json
import pkgutil
import re
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Callable, Iterator

from .. import luaparse as lp
from .. import simbuild
from ..resources import Resource
from ..util import read_text, run_proc
from . import kept

LEVELS = ("error", "warning", "info")
RULES: dict[str, "Rule"] = {}
CHECKERS: list[tuple[str, Callable]] = []  # ("resource" | "server", fn)
_loaded = False


@dataclass
class Rule:
    id: str
    level: str
    summary: str
    why: str = ""


def rule(id: str, level: str, summary: str, why: str = "") -> str:
    if level not in LEVELS:
        raise ValueError(f"{id}: unknown level {level!r}")
    if id in RULES:
        raise ValueError(f"rule {id} is defined twice")
    RULES[id] = Rule(id, level, summary, why)
    return id


def checker(fn):
    CHECKERS.append(("resource", fn))
    return fn


def server_checker(fn):
    CHECKERS.append(("server", fn))
    return fn


def load() -> None:
    global _loaded
    if not _loaded:
        for m in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
            importlib.import_module(f"{__name__}.{m.name}")
        _loaded = True


# ---- what a checker sees ------------------------------------------------------------------------------------------

class LuaFile:
    def __init__(self, res: Resource, rel: str, sides: set[str]):
        self.res, self.rel, self.sides = res, rel, sides
        self.path = res.path / rel
        self.text = read_text(self.path)
        self.error: lp.LuaSyntaxError | None = None
        self.escrowed = self.text.startswith("FXAP") or "\0" in self.text[:200]

    @cached_property
    def tree(self) -> lp.Node | None:
        if self.escrowed:
            return None
        try:
            return lp.parse(self.text)
        except lp.LuaSyntaxError as e:
            self.error = e
            return None

    @cached_property
    def nodes(self) -> list[lp.Node]:
        return list(lp.walk(self.tree)) if self.tree else []

    def walk(self, *kinds: str) -> Iterator[lp.Node]:
        return (n for n in self.nodes if n.k in kinds) if kinds else iter(self.nodes)

    def calls(self, *names: str) -> Iterator[lp.Node]:
        """Call nodes whose callee has one of these dotted names (all calls without names)."""
        want = set(names)
        return (n for n in self.walk("Call", "Method") if not want or lp.callee(n) in want)

    @cached_property
    def ignores(self) -> tuple[dict[int, set[str]], set[str]]:
        return ignores(self.text)


def ignores(text: str) -> tuple[dict[int, set[str]], set[str]]:
    lines: dict[int, set[str]] = {}
    whole: set[str] = set()
    for i, line in enumerate(text.splitlines(), 1):
        m = re.search(r"forge:\s*ignore(-file)?\s+([A-Z0-9*_,\s-]+)", line)
        if m:
            ids = set(re.findall(r"[A-Z0-9*_-]+", m[2]))
            if m[1]:
                whole |= ids
            else:
                lines.setdefault(i, set()).update(ids)
                lines.setdefault(i + 1, set()).update(ids)
    return lines, whole


class Report:
    """One run: findings, options and what the checkers share."""

    def __init__(self, resources: list[Resource], others: list[Resource], edition: str = "legacy", root: Path | None = None):
        self.resources, self.edition, self.root = resources, edition, root
        self.others = {r.name: r for r in [*others, *resources]}  # everything known by name, dependencies included
        self.findings: list[dict] = []
        self.suppressed = 0
        self.third_party: dict[str, int] = {}
        self.third_party_errors: set[str] = set()     # the resources of others that have errors
        self._lua: dict[tuple, LuaFile] = {}
        self._listed: dict[Path, list[LuaFile]] = {}

    def set_aside_third_party(self) -> None:
        """In a server folder that lists {"server": {"third_party": ["[ox]"]}}, only count what is found in code of others there.
        Security advisories and syntax errors still show, and what breaks a caller outside of it is listed at that caller;
        checking such a folder by itself shows everything."""
        p = self.root / ".fivemforge.json" if self.root else None
        try:
            names = set(json.loads(read_text(p))["server"]["third_party"]) if p and p.is_file() else set()
        except (ValueError, KeyError, TypeError):
            names = set()
        theirs = {r.name for r in self.resources if names & set(r.path.relative_to(self.root).parts)} if names else set()
        keep = []
        for f in self.findings:
            here = (
                next((m for m in re.finditer(r"([\w-]+)/([\w./-]+):(\d+) reads", f["message"]) if m[1] not in theirs), None)
                if f["resource"] in theirs
                else None
            )
            if here:
                keep.append(
                    {
                        **f,
                        "resource": here[1],
                        "file": here[2],
                        "line": int(here[3]),
                        "level": "warning",
                        "message": f"{f['resource']}/{f['file']}:{f['line']}: {f['message']}",
                        "fix": "their code: do without the missing value here",
                    }
                )
            elif f["resource"] in theirs and f["rule"] not in ("ADVISORY", "SYNTAX"):
                self.third_party[f["level"]] = self.third_party.get(f["level"], 0) + 1
                if f["level"] == "error":
                    self.third_party_errors.add(f["resource"])
            else:
                keep.append(f)
        self.findings = keep

    def lua(self, res: Resource) -> list[LuaFile]:
        """The resource's own Lua scripts, each once with the sides that load it."""
        if res.path not in self._listed:
            self._listed[res.path] = self._list(res)
        return self._listed[res.path]

    def _list(self, res: Resource) -> list[LuaFile]:
        sides: dict[str, set[str]] = {}
        for side in ("client", "server"):
            for f in res.script_files(side, self.others):
                if f["owner"] == res.name and not f.get("missing") and f["rel"].endswith(".lua"):
                    sides.setdefault(f["rel"], set()).add(side)
        for rel in res.files:  # modules loaded by require or LoadResourceFile
            if rel.endswith(".lua") and rel not in sides and rel != "fxmanifest.lua" and not re.search(r"(^|/)(tests?|spec|types?|\.)/|_spec\.lua$", rel):
                side = {"client"} if re.search(r"(^|/)(client|cl_)", rel) else {"server"} if re.search(r"(^|/)(server|sv_)", rel) else set()
                sides[rel] = side
        out = []
        for rel, s in sorted(sides.items()):
            key = (res.path, rel)
            if key not in self._lua:
                self._lua[key] = LuaFile(res, rel, s)
            out.append(self._lua[key])
        return out


class Ctx:
    """A checker's view of one resource."""

    def __init__(self, report: Report, res: Resource):
        self.run, self.res, self.name, self.manifest = report, res, res.name, res.manifest
        self.others, self.edition = report.others, report.edition
        self.enhanced = report.edition in ("enhanced", "both")
        self.legacy = report.edition in ("legacy", "both")
        try:
            own = json.loads(read_text(res.path / ".fivemforge.json")) if (res.path / ".fivemforge.json").is_file() else {}
        except ValueError:
            own = {}
        self.settings = own if isinstance(own, dict) else {}
        self._off = set(self.settings.get("ignore") or [])

    @cached_property
    def lua(self) -> list[LuaFile]:
        return self.run.lua(self.res)

    def report(self, id: str, file: str = "", line: int = 0, message: str = "", fix: str = "", level: str | None = None, **more) -> None:
        """more: `also`, further places of the same mistake; `edit`, see repair.py."""
        r = RULES[id]
        if id in self._off or "*" in self._off or (file and self._silenced(id, file, line)):
            self.run.suppressed += 1
            return
        self.run.findings.append({"rule": id, "level": level or r.level, "resource": self.name, "file": file, "line": line,
                                  "message": message or r.summary, **({"fix": fix} if fix else {}), **{k: v for k, v in more.items() if v}})

    def _silenced(self, id: str, file: str, line: int) -> bool:
        known = next((f for f in self.__dict__.get("lua", []) if f.rel == file), None)
        if known:
            lines, whole = known.ignores
        else:
            p = self.res.path / file
            if not p.is_file() or p.stat().st_size > 2_000_000 or p.suffix.lower() not in (".lua", ".js", ".ts", ".html", ".css", ".meta", ".xml", ".cfg", ".sql"):
                return False
            lines, whole = ignores(read_text(p))
        return bool({id, "*"} & (whole | lines.get(line, set())))


# ---- running ------------------------------------------------------------------------------------------------------

def exact_syntax(files: list[LuaFile]) -> dict[Path, tuple[int, str]]:
    """Syntax errors from FiveM's own compiler when the test engine is built, else from our parser."""
    files = [f for f in files if not f.escrowed]
    if simbuild.probe().get("ready") and files:
        r = run_proc([simbuild.exe(), "syntax"], input="\n".join(f.path.as_posix() for f in files) + "\n", timeout=120)
        rows = [json.loads(x) for x in r["stdout"].splitlines() if x.startswith("{")]
        if len(rows) == len(files):
            hits = {f.path: re.match(r"(?:.*?:(\d+): )?(.*)", x["error"], re.S) for f, x in zip(files, rows) if x.get("error")}
            return {path: (int(m[1] or 0), m[2]) for path, m in hits.items()}
    return {f.path: (f.error.line, f.error.message) for f in files if f.tree is None and f.error}


rule("SYNTAX", "error", "the file does not compile in FiveM's Lua", "a script with a syntax error never runs; the other scripts of the resource still do")


@contextmanager
def quick():
    """Syntax trees and traces are millions of small objects that all stay to the end: searching them for garbage took a quarter of a check."""
    was = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if was:
            gc.enable()


FIELDS = ("findings", "suppressed", "third_party", "third_party_errors")


def run(resources: list[Resource], others: list[Resource] = (), edition: str = "legacy", root: Path | None = None) -> Report:
    """The findings of every rule. A run over files that have not changed since the last one is read from the cache."""
    load()
    rep = Report(resources, list(others), edition, Path(root).resolve() if root else None)
    k = kept.key(resources, list(others), edition, rep.root)
    if known := kept.recall(k):
        for name in FIELDS:
            setattr(rep, name, type(getattr(rep, name))(known[name]))
        return rep
    began = time.perf_counter()
    _run(rep)
    if time.perf_counter() - began > kept.WORTH:
        kept.store(k, {name: sorted(v) if isinstance(v := getattr(rep, name), set) else v for name in FIELDS})
    return rep


def _read_ahead(rep: Report) -> ThreadPoolExecutor:
    """Opens the scripts in the background, eight at a time: on a hard disk or behind a virus scanner the first check mostly waits for files."""
    pool = ThreadPoolExecutor(8)
    for res in {r.path: r for r in [*rep.resources, *rep.others.values()]}.values():
        for rel in res.files if len(res.files) < 3000 else ():
            if rel.endswith((".lua", ".js", ".html", ".sql")) and "node_modules/" not in rel:
                pool.submit(_open, res.path / rel)
    return pool


def _open(path: Path) -> None:
    try:
        with path.open("rb") as f:
            f.read(4_000_000)
    except OSError:
        pass  # whoever needs it says so


@quick()
def _run(rep: Report) -> None:
    resources, pool = rep.resources, _read_ahead(rep)
    ctxs = [Ctx(rep, r) for r in resources]
    every = [(c, f) for c in ctxs for f in c.lua]
    bad = exact_syntax([f for _, f in every])
    for c, f in every:
        if f.path in bad:
            line, message = bad[f.path]
            c.report("SYNTAX", f.rel, line, message)
    for kind, fn in CHECKERS:
        if kind == "resource":
            for c in ctxs:
                fn(c)
        else:
            fn(rep)
    rep.set_aside_third_party()
    order = {lv: i for i, lv in enumerate(LEVELS)}
    seen, out = set(), []
    for f in sorted(rep.findings, key=lambda f: (order[f["level"]], f["resource"], f["file"], f["line"], f["rule"])):
        key = (f["rule"], f["resource"], f["file"], f["line"], f["message"])
        if key[0] == "SQL-CONCAT" and ("CLIENT-SQL", *key[1:4]) in seen:
            continue  # errors come first: the same text in the same line, and it is worse than pasted
        if key not in seen:
            seen |= {key, key[:4]}
            out.append(f)
    rep.findings = out
    pool.shutdown(wait=False, cancel_futures=True)
