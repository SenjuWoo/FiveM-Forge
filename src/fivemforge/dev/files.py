"""What changed in a server folder, and what it takes until the change runs.

    now = snapshot(server)                    {"resources/[local]/shop/server.lua": (time, size)}
    rows = compare(before, now)               {"resources/[local]/shop/server.lua": "changed" | "new" | "gone"}
    by_resource(rows, before, now)            {"resources/[local]/shop": {"server.lua": "changed"}}, "" for files of the server itself
    plan(resource, files)                     what to do: restart it, or say what a person has to do
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .. import reload
from ..resources import MANIFESTS, SKIP_DIRS, Resource
from ..util import ForgeError, read_text

DEPTH = 16
# What editors write beside a file for a moment.
PASSING = re.compile(r"(~|\.tmp|\.temp|\.swp|\.swx|\.swo|\.bak|\.orig|\.part|\.crdownload|\.lock|___)$|^(\.#|~\$|\.~|#.*#$|4913$)", re.I)
# Nothing of these runs in the game.
PAPER = re.compile(r"(\.(md|markdown|rst|d\.ts|map|psd|blend|xcf|log)|^(licen[cs]e|readme|changelog|credits)[^/]*|_spec\.lua|\.gitkeep)$", re.I)
APART = {"tests", "test", "spec", "docs", ".github", ".vscode", ".idea"}
CODE = (".lua", ".js", ".mjs", ".ts", ".cs", ".dll", ".html", ".css")
OWN_FILES = re.compile(r"SaveResourceFile|io\.open|writeFile|createWriteStream|File\.Write")
SCALE = {"ensure": 0, "leave": 1, "reconnect": 2, "restart": 3}


def snapshot(server: Path, left_out: tuple[str, ...] = (), root: Path | None = None) -> dict[str, tuple[int, int]]:
    """Time and size of every file that counts: the resources and the .cfg files of the server. The names begin with resources/ wherever that
    folder is: a project may be the resources folder itself."""
    server, out = Path(server), {}
    root = Path(root or server / "resources")
    with os.scandir(server) as entries:
        for e in entries:
            if e.name.endswith(".cfg") and e.is_file():
                s = e.stat()
                out[e.name] = (s.st_mtime_ns, s.st_size)
    stack = [("resources", 0)]
    while stack:
        rel, n = stack.pop()
        if rel in left_out or n > DEPTH:
            continue
        try:
            with os.scandir(root / rel[len("resources/"):]) as entries:
                for e in entries:
                    if e.is_dir():
                        if e.name not in SKIP_DIRS and not e.name.startswith("."):
                            stack.append((f"{rel}/{e.name}", n + 1))
                    elif not PASSING.search(e.name):
                        s = e.stat()
                        out[f"{rel}/{e.name}"] = (s.st_mtime_ns, s.st_size)
        except OSError:     # a folder that goes away while it is read is read again in a moment
            continue
    return out


def compare(before: dict, now: dict) -> dict[str, str]:
    rows = {p: "changed" if p in before else "new" for p, s in now.items() if before.get(p) != s}
    return {**rows, **{p: "gone" for p in before if p not in now}}


def home_of(path: str, *known: dict) -> str:
    """The folder of the resource a file belongs to: the first folder below resources/ that is no [category]. "" when it is in none."""
    parts = path.split("/")
    for i in range(1, len(parts) - 1):
        if not (parts[i].startswith("[") and parts[i].endswith("]")):
            for j in range(i, len(parts) - 1):      # a folder without a manifest is looked through as well
                folder = "/".join(parts[: j + 1])
                if any(f"{folder}/{m}" in k for m in MANIFESTS for k in known):
                    return folder
            return ""
    return ""


def by_resource(rows: dict[str, str], before: dict, now: dict) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for path, how in sorted(rows.items()):
        folder = home_of(path, now, before) if path.startswith("resources/") else ""
        out.setdefault(folder, {})[path[len(folder) + 1:] if folder else path] = how
    return out


# ---- what a change needs ------------------------------------------------------------------------------------


@dataclass
class Plan:
    """act: "ensure" restarts the resource, "stop" when its folder is gone, "" when nothing has to run again."""
    act: str = ""
    refresh: bool = False                   # the server reads its list of resources again first
    needs: str = ""                         # leave, reconnect or restart: what players or the server have to do as well
    why: str = ""
    notes: list[str] = field(default_factory=list)
    build: str = ""                         # the folder of a page that has to be built


def plan(res: Resource | None, files: dict[str, str], edition: str = "legacy") -> Plan:
    if res is None or not res.manifest_path:
        return Plan("stop", refresh=True, why="its fxmanifest.lua is gone")
    manifest = next((m for m in MANIFESTS if m in files), None)
    out = Plan(refresh=bool(manifest) or any(how != "changed" for how in files.values()))
    typed = _data_files(res)
    writes = None
    for file in files:
        if is_paper(file):
            continue
        if file.endswith(".sql"):
            out.notes.append(f"{file} was not run: `fivemforge db import` does that")
            continue
        if page := page_source(res, file):
            out.build = page
            continue
        kind = reload.kind(file, typed.get(file, "")) if file in typed or file.startswith(("stream/", "stream_enhanced/")) else None
        if kind and kind not in ("script", "manifest"):
            _asset(out, kind, edition)
            continue
        if not file.endswith(CODE) and file not in MANIFESTS and file not in _named(res):
            writes = _writes(res) if writes is None else writes
            if writes:
                continue        # a file the resource saves itself; a restart for each would never end
        out.act = "ensure"
    if not out.act:
        out.refresh = False
        out.why = out.why or ("" if out.notes or out.build else "nothing of it runs in the game")
    return out


def _asset(out: Plan, kind: str, edition: str) -> None:
    row = reload.rows()[kind]
    need = row["try"] if edition == "legacy" else "reconnect" if SCALE[row["try"]] < 2 else row["try"]
    out.act = "ensure"
    if need != "ensure" and SCALE[need] > SCALE.get(out.needs, 0):
        out.needs, out.why = need, f"{row['title']}: {row['why']}"


def is_paper(file: str) -> bool:
    """Notes, tests and settings of tools: the game never sees them."""
    folder, _, name = file.rpartition("/")
    return bool(PAPER.search(name)) or name.startswith(".") or bool(APART & set(folder.split("/")))


def page_source(res: Resource, file: str) -> str:
    """The folder of the page this file is built into, when the game loads the built page and not this file."""
    parts = file.split("/")
    for i in range(len(parts) - 1, 0, -1):
        folder = "/".join(parts[:i])
        if (res.path / folder / "package.json").is_file():
            built = [f for f in _loaded(res) if f.startswith(folder + "/")]
            return folder if built and file not in built and _builds(res.path / folder / "package.json") else ""
    return ""


def _builds(package: Path) -> bool:
    try:
        return bool(json.loads(read_text(package)).get("scripts", {}).get("build"))
    except (ValueError, AttributeError):
        return False


def _loaded(res: Resource) -> set[str]:
    page = [v for v in (*res.manifest.values("ui_page"), *res.manifest.values("loadscreen")) if "://" not in v]
    return res.client_files() | {f["rel"] for f in res.script_files("server") if f["owner"] == res.name} | set(page)


def _named(res: Resource) -> set[str]:
    return _loaded(res) | set(_data_files(res))


def _data_files(res: Resource) -> dict[str, str]:
    """file -> type of the data_file line that names it"""
    out = {}
    for e in res.manifest.meta.get("data_file", []):
        name = e.extra if isinstance(e.extra, str) else ""
        for f in res.expand(name) if name else ():
            out[f] = e.value
    return out


@lru_cache(maxsize=256)
def _saves(path: Path, stamp: int) -> bool:
    return bool(OWN_FILES.search(read_text(path)))


def _writes(res: Resource) -> bool:
    for f in res.files:
        if f.endswith((".lua", ".js", ".ts")) and not is_paper(f):
            p = res.path / f
            if p.stat().st_size < 1_000_000 and _saves(p, p.stat().st_mtime_ns):
                return True
    return False


def importers(name: str, files: dict[str, str], resources: list[Resource]) -> list[str]:
    """Resources that load one of these files as their own script, with '@name/file' in the manifest: they keep the old code until they start again."""
    out = []
    for r in resources:
        if r.name == name:
            continue
        try:
            lines = [e.value for side in ("server", "client") for e in r.scripts(side) if e.value.startswith(f"@{name}/")]
        except (ForgeError, SyntaxError):
            continue
        if any(line[len(name) + 2:] in files for line in lines):
            out.append(r.name)
    return out
