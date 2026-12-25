"""Run a recipe of txAdmin into a folder, step by step and without the network, and look at the server that comes out.

A download is served from the pinned sources the forge already has, or from a folder the caller names for a repository. What
neither has stays a hole: the steps that touch it are counted as not run, and nothing is claimed about them.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .. import frameworks
from ..resources import find_resources
from ..util import ForgeError, extract, read_text, write_text
from . import cfg, database, quote, txrecipe
from .txrecipe import GITHUB, Map, Recipe

SKIP = shutil.ignore_patterns(".git", ".commit", ".pins")
RELEASE = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/releases/(?:download/([^/]+)|latest/download)/([^/?#]+)$")
# What a person types into txAdmin, with values that do nothing.
INPUTS = {
    "svLicense": "",
    "maxClients": "48",
    "addPrincipalsMaster": "# add_principal identifier.fivem:1 group.admin",
    "serverName": "recipe-test",
    "serverEndpoints": 'endpoint_add_tcp "0.0.0.0:30120"\nendpoint_add_udp "0.0.0.0:30120"',
    "deploymentID": "recipe_000000",
    "steam_webApiKey": "",
    "dbHost": "127.0.0.1",
    "dbPort": "3306",
    "dbUsername": "fivem",
    "dbPassword": "",
    "dbName": "recipe",
    "dbDelete": "false",
    "dbConnectionString": "mysql://fivem@127.0.0.1/recipe?charset=utf8mb4",
}


class Stop(Exception):
    """txAdmin would stop here and mark the folder as failed."""


class Hole(Exception):
    """The step needs something that was not downloaded."""


@dataclass(frozen=True)
class Source:
    """One pinned download that is on disk. An archive is spread over `root`; `names` are the folders that came out of it."""

    repo: str
    pin: tuple
    root: Path
    names: tuple[str, ...] = ()

    def folders(self) -> list[Path]:
        return [self.root / n for n in self.names] or [self.root]


BESIDE = {"ox_lib": ("cfxlua-require",)}  # its archive holds a second resource


def sources() -> list[Source]:
    out = []
    for name, spec in frameworks.SETS.items():
        root = frameworks.root() / name
        for part, pin in spec["parts"].items() if frameworks.probe(name)["ready"] else ():
            if pin[0] == "git":
                out.append(Source(pin[1], pin, root / part))
            else:
                out.append(Source(RELEASE.match(pin[1])[1], pin, root, (part, *BESIDE.get(part, ()))))
    return [x for x in out if all(f.is_dir() for f in x.folders())]


class Run:
    def __init__(self, recipe: Recipe, base: Path, own: dict[str, Path]):
        self.r, self.base, self.own = recipe, base, own
        self.vars = {
            **INPUTS,
            "recipeName": str(recipe.data.get("name") or "unnamed"),
            "recipeAuthor": str(recipe.data.get("author") or "unknown"),
            "recipeDescription": str(recipe.data.get("description") or ""),
            **{k: str(v) for k, v in (recipe.data.get("variables") or {}).items()},
        }
        self.holes: dict[str, str] = {}  # path below the base -> what is missing there
        self.stands_in: list[str] = []
        self.sql: list[tuple[int, str, str]] = []
        self.connected, self.waited = False, 0

    # ---- paths ----

    def at(self, p: str) -> Path:
        return self.base / txrecipe._plain(p)

    def rel(self, p: Path) -> str:
        return p.relative_to(self.base).as_posix()

    def need(self, p: Path) -> Path:
        """The path, when it is there. A hole at, above or below it is not a mistake of the recipe."""
        if not p.exists():
            here = self.rel(p)
            for hole, what in self.holes.items():
                if here == hole or here.startswith(hole + "/") or hole == ".":
                    raise Hole(what)
            raise Stop(f"{here} does not exist at this step")
        return p

    def fill(self, text: str) -> str:
        for k, v in self.vars.items():
            text = text.replace("{{" + k + "}}", v)
        return text

    # ---- one method for each action ----

    def download_github(self, t: Map) -> None:
        m = GITHUB.match(t["src"])
        repo, ref, sub = f"{m[1]}/{m[2]}", str(t.get("ref") or ""), (t.get("subpath") or "").strip("/")
        dest = self.at(t["dest"])
        source = self.own.get(repo.lower())
        inner = source / sub if source else None
        if not source:
            for x in sources():
                pin = x.pin
                if pin[0] != "git" or x.repo.lower() != repo.lower():
                    continue
                kept = pin[3] if len(pin) > 3 else ""  # the forge keeps this folder of the repository only
                if kept and not (sub + "/").startswith(kept + "/"):
                    continue
                inner = x.root / sub[len(kept) :].strip("/")
                if ref != pin[2]:
                    self.stands_in.append(f"line {t.line}: {repo} at {pin[2][:12]} for {ref or 'its main branch'}")
                break
        if inner is None:
            self.holes[self.rel(dest)] = repo
            raise Hole(repo)
        if not inner.is_dir():
            raise Stop(f"{repo} has no folder {sub}")
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copytree(inner, dest, dirs_exist_ok=True, ignore=SKIP)

    def download_file(self, t: Map) -> None:
        dest, m = self.at(t["path"]), RELEASE.match(t["url"])
        for x in sources() if m else ():
            mine = RELEASE.match(x.pin[1]) if x.names else None
            if mine and (mine[1].split("/")[0].lower(), mine[3]) == (m[1].split("/")[0].lower(), m[3]):  # repositories get merged and renamed
                if mine[0] != m[0]:
                    self.stands_in.append(f"line {t.line}: {mine[1]} {mine[2]} for {m[1]} {m[2] or 'latest'}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(dest, "w") as z:
                    for p in (p for f in x.folders() for p in sorted(f.rglob("*")) if p.is_file()):
                        z.write(p, p.relative_to(x.root).as_posix())
                return
        self.holes[self.rel(dest)] = f"{m[1]}: {m[3]}" if m else t["url"]
        raise Hole(self.holes[self.rel(dest)])

    def unzip(self, t: Map) -> None:
        dest = self.at(t["dest"])
        try:
            src = self.need(self.at(t["src"]))
        except Hole as e:
            self.holes[self.rel(dest)] = str(e)
            raise
        if not zipfile.is_zipfile(src):
            raise Stop(f"{self.rel(src)} is no zip archive")
        extract(src, dest)

    def move_path(self, t: Map) -> None:
        self._put(t, move=True)

    def copy_path(self, t: Map) -> None:
        self._put(t, move=False)

    def _put(self, t: Map, move: bool) -> None:
        dest, over = self.at(t["dest"]), t.get("overwrite") in (True, "true")
        try:
            src = self.need(self.at(t["src"]))
        except Hole as e:
            self.holes[self.rel(dest)] = str(e)
            raise
        if src == dest or src in dest.parents:
            raise Stop(f"{self.rel(dest)} lies inside of what is moved or copied")
        if move:
            if dest.exists():
                if not over:
                    raise Stop(f"{self.rel(dest)} exists already; move_path needs overwrite: true")
                shutil.rmtree(dest) if dest.is_dir() else dest.unlink()
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(src, dest)
            for hole in [h for h in self.holes if h.startswith(self.rel(src) + "/")]:
                self.holes[self.rel(dest) + hole[len(self.rel(src)) :]] = self.holes.pop(hole)
            return
        pairs = [(src, dest)] if src.is_file() else [(p, dest / p.relative_to(src)) for p in sorted(src.rglob("*"))]
        if dest.exists() and src.is_dir() != dest.is_dir():
            raise Stop(f"{self.rel(src)} and {self.rel(dest)}: one is a file and the other a folder")
        for a, b in pairs:
            if a.is_dir():
                b.mkdir(parents=True, exist_ok=True)
            elif over or not b.exists():
                b.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(a, b)

    def remove_path(self, t: Map) -> None:
        p = self.at(t["path"])
        if p.exists():
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        for hole in [h for h in self.holes if h == self.rel(p) or h.startswith(self.rel(p) + "/")]:
            del self.holes[hole]

    def ensure_dir(self, t: Map) -> None:
        self.at(t["path"]).mkdir(parents=True, exist_ok=True)

    def write_file(self, t: Map) -> None:
        p = self.at(t["file"])
        if t.get("append") in (True, "true"):
            if not p.parent.is_dir():
                raise Stop(f"{self.rel(p.parent)} does not exist; append makes no folder")
            old = p.read_bytes() if p.is_file() else b""
            p.write_bytes(old + t["data"].encode())
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(t["data"].encode())

    def replace_string(self, t: Map) -> None:
        mode = t.get("mode", "template")
        for name in t["file"] if isinstance(t["file"], list) else [t["file"]]:
            p = self.need(self.at(name))
            text = read_text(p)
            if mode == "all_vars":
                new = self.fill(text)
            else:
                instead = self.fill(t["replace"]) if mode == "template" else t["replace"]
                new, n = re.subn(t["search"], lambda _, instead=instead: instead, text)
                if not n:
                    raise Stop(f"{t['search']!r} does not occur in {self.rel(p)}, so nothing is replaced")
            write_text(p, new)

    def connect_database(self, t: Map) -> None:
        self.connected = True

    def query_database(self, t: Map) -> None:
        if not self.connected:
            raise Stop("no connect_database before it")
        self.sql.append((t.line, t.get("file", "query"), read_text(self.need(self.at(t["file"]))) if "file" in t else t["query"]))

    def load_vars(self, t: Map) -> None:
        try:
            got = json.loads(read_text(self.need(self.at(t["src"]))))
            self.vars.update({k: v if isinstance(v, str) else json.dumps(v) for k, v in got.items()})
        except (ValueError, AttributeError) as e:
            raise Stop(f"{t['src']} is no JSON object: {e}") from e

    def waste_time(self, t: Map) -> None:
        self.waited += t["seconds"]

    def fail_test(self, t: Map) -> None:
        raise Stop("fail_test always fails")

    def dump_vars(self, t: Map) -> None:
        pass


def _database(run: Run, tmp: Path) -> dict | None:
    """All SQL of the recipe in one go, in the order of its steps."""
    if not run.sql:
        return None
    files = []
    for i, (line, name, text) in enumerate(run.sql):
        p = tmp / f"line {line} {Path(name).name}"
        write_text(p, text)
        if database.statements(database.portable(text)[0]):
            files.append(p)
    if not files:
        return None
    r = database.check(files)
    return {k: r[k] for k in ("ok", "engine", "statements", "errors", "note") if k in r} | {"tables": len(r["tables"])}


def _judge(run: Run) -> tuple[list[dict], dict]:
    """What txAdmin and the server look at when all steps are done."""
    base, out = run.base, []

    def add(level, message, fix):
        out.append({"level": level, "message": message, "fix": fix})

    if not (base / "resources").is_dir():
        add("error", "no folder resources/ at the end, and txAdmin marks the server as failed", "put them below ./resources")
    if not (base / "server.cfg").is_file():
        hole = next((w for h, w in run.holes.items() if h in ("server.cfg", ".")), None)
        if not hole:
            add("error", "no server.cfg at the end, and txAdmin marks the server as failed", "write_file to ./server.cfg")
        return out, {}
    write_text(base / "server.cfg", run.fill(read_text(base / "server.cfg")))
    found = {r.name: r for r in find_resources(base / "resources")} if (base / "resources").is_dir() else {}
    c = cfg.parse(base, resources=found)
    for name in c.files:
        for x in dict.fromkeys(txrecipe.VARIABLE.findall(read_text(base / name))):
            add(
                "error",
                f"{{{{{x}}}}} is left in {name}",
                "the exact name of a variable, or replace_string with mode: all_vars for another file than server.cfg",
            )
    both = {k: {a.args[0] for a in c.commands(f"endpoint_add_{k}") if a.args} for k in ("tcp", "udp")}
    if not both["tcp"] & both["udp"]:
        add(
            "error",
            "no address with both endpoint_add_tcp and endpoint_add_udp; txAdmin does not accept the server.cfg",
            "{{serverEndpoints}} on a line of its own",
        )
    for x in c.lines:
        if x.convar and x.convar[0].lower() in ("onesync", "sv_allowlistinstructions", "sv_appearallowlisted"):
            add(
                "warning",
                f"{x.file}:{x.line} sets {x.convar[0]}, and txAdmin comments the line out",
                "$onesync: on at the top of the recipe" if x.convar[0].lower() == "onesync" else "remove it",
            )
        if x.name in ("ensure", "start", "stop") and x.args and x.args[0].lower() in ("txadmin", "txadminclient", "monitor"):
            add("warning", f"{x.file}:{x.line} touches a resource of txAdmin, and txAdmin comments the line out", "remove it")
    if not c.get("sv_licenseKey"):
        add("error", "server.cfg does not take the licence key", 'sv_licenseKey "{{svLicense}}"')
    if run.connected and not c.get("mysql_connection_string"):
        add(
            "warning",
            "the recipe fills a database, and server.cfg does not say how to reach it",
            'set mysql_connection_string "{{dbConnectionString}}"',
        )
    folders = {p.name for p in (base / "resources").rglob("[[]*[]]") if p.is_dir()} if (base / "resources").is_dir() else set()
    for x in c.commands("ensure", "start"):
        if x.args and x.args[0] in ("sessionmanager", "hardcap") and x.args[0] not in found:
            add("warning", f"{x.file}:{x.line} starts {x.args[0]}, which is no longer part of the default resources", "remove the line")
    gone = [
        x
        for x in c.commands("ensure", "start")
        if x.args
        and x.args[0] not in found
        and x.args[0] not in folders
        and x.args[0].lower() not in cfg.SYSTEM_RESOURCES | {"sessionmanager", "hardcap"}
    ]
    if gone:
        where = ", ".join(f"{x.args[0]} ({x.file}:{x.line})" for x in gone[:15])
        if any(h == "." or h.split("/")[0] in ("resources", "tmp") for h in run.holes):
            add(
                "info",
                f"not there, perhaps because of what was not downloaded: {where}",
                "missing says what this machine does not have; --use <owner/name>=<folder> gives it",
            )
        else:
            add("error", f"server.cfg starts what the recipe does not bring: {where}", "a download for it, or no ensure line")
    return out, {"resources": len(found)}


def run(path: Path, out: Path | None = None, own: dict[str, Path] | None = None) -> dict:
    recipe = txrecipe.read(path)
    static = [f for f in txrecipe.check(recipe) if f["level"] == "error"]
    if static:
        raise ForgeError(
            f"txAdmin refuses this recipe: line {static[0]['line']}: {static[0]['message']}",
            static[0]["fix"],
            next=f"fivemforge txrecipe check {quote(path)}",
        )
    if out and out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ForgeError(f"{out} is not empty", "name a new folder; txAdmin starts with an empty one too")
    with tempfile.TemporaryDirectory(prefix="forge-recipe-", ignore_cleanup_errors=True) as td:
        base = Path(td) / "server"
        base.mkdir()
        r, missing, done, no_sql, failed = Run(recipe, base, own or {}), {}, 0, False, None
        for i, t in enumerate(recipe.tasks, 1):
            try:
                getattr(r, t["action"])(t)
                done += 1
            except Hole as e:
                missing[str(e)] = missing.get(str(e), 0) + 1
                no_sql |= t["action"] == "query_database"
            except (Stop, OSError, re.error) as e:
                failed = {"step": i, "line": t.line, "action": t["action"], "message": str(e)}
                break
        result = {"recipe": str(path), "steps": len(recipe.tasks), "ran": done}
        if failed:
            return {
                **result,
                "ok": False,
                "failed": failed,
                "note": "txAdmin stops here and leaves a folder marked as failed",
                "next": f"fivemforge txrecipe run {quote(path)}",
            }
        sql = _database(r, Path(td))
        findings, facts = _judge(r)
        if sql and not sql["ok"] and no_sql:
            findings.append(
                {
                    "level": "info",
                    "message": "the database refused a statement, perhaps because an earlier .sql file was not downloaded",
                    "fix": "--use <owner/name>=<folder> gives what is missing",
                }
            )
        if out:
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(base, out, dirs_exist_ok=True)
    good = not any(f["level"] == "error" for f in findings) and (not sql or sql["ok"] or no_sql)
    here = quote(out) if out else quote(path)
    return {
        "ok": good,
        **result,
        **facts,
        **({"database": sql} if sql else {}),
        "findings": findings,
        **({"stands_in": r.stands_in} if r.stands_in else {}),
        **({"not_run": sum(missing.values()), "missing": list(missing)} if missing else {}),
        **({"waits_seconds": r.waited} if r.waited else {}),
        "not_checked": "the downloads themselves and the run inside txAdmin, which needs a licence key and a person",
        **({"server": str(out)} if out else {}),
        "next": [f"fivemforge check {here}", f"fivemforge server scan {here}"] if out else f"fivemforge txrecipe run {here} --out <new folder>",
    }
