"""Builds the plan the engine runs and turns its answer into a short report."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from . import simbuild, simnatives
from .resources import Resource, find_resources, load_order
from .util import PKG, ForgeError, dumps, run_proc, tail

SIM = PKG / "sim"


def encrypted(path: str) -> bool:
    """A script under the asset escrow: only a server with the buyer's key can read it."""
    with open(path, "rb") as f:
        return f.read(4) == b"FXAP"


def resource_def(r: Resource, others: dict[str, Resource], cover: bool = False, system: bool = False) -> dict:
    m = r.manifest
    shim = SIM / "shims" / r.name
    if shim.is_dir():  # a stand-in replaces the scripts; files such as @oxmysql/lib/MySQL.lua stay the resource's own
        scripts = {side: [{"path": (shim / f"{side}.lua").as_posix(), "chunk": f"@{r.name}/{side}.lua"}] if (shim / f"{side}.lua").is_file() else []
                   for side in ("server", "client")}
        return {"name": r.name, "path": r.path.as_posix(), "system": True, "shimmed": True, "cover": False, "meta": {k: [e.value for e in v] for k, v in m.meta.items()},
                **scripts, "clientFiles": {f: True for f in r.client_files()} or {"": True}, "uiPage": None, "provides": m.values("provide")}
    rows = {side: r.script_files(side, others, repeats=True) for side in ("server", "client")}
    open_rows = {side: [x for x in xs if x.get("missing") or not encrypted(x["path"])] for side, xs in rows.items()}
    locked = sum(map(len, rows.values())) - sum(map(len, open_rows.values()))
    return {
        "name": r.name, "path": r.path.as_posix(), "system": system, "cover": cover, "encrypted": locked,
        "meta": {k: [e.value for e in v] for k, v in m.meta.items()}, **open_rows,
        "clientFiles": {f: True for f in r.client_files()} or {"": True},
        "uiPage": m.first("ui_page"),
        "provides": m.values("provide"),
    }


def with_dependencies(targets: list[Resource], search: list[Path], extra: list[str] = ()) -> tuple[list[Resource], list[str]]:
    """The targets plus everything they depend on, found next to them or in `search`; and the names not found."""
    pool: dict[str, Resource] = {}
    for base in search:
        for r in find_resources(base) if Path(base).is_dir() else []:
            pool.setdefault(r.name, r)
            for p in (r.manifest.values("provide") if r.manifest_path else []):
                pool.setdefault(p, r)
    have = {r.name: r for r in targets}
    first = [pool[n] for n in extra if n in pool and n not in have]
    have.update({r.name: r for r in first})
    missing, queue = [], first + list(targets)
    while queue:
        r = queue.pop(0)
        if not r.manifest_path:
            continue
        for d in r.dependencies():
            if d in have:
                continue
            if hit := pool.get(d) or beside(r, d):
                have[d] = hit
                have.setdefault(hit.name, hit)
                queue.append(hit)
            elif d not in missing:
                missing.append(d)
    return load_order(list({id(r): r for r in [*first, *have.values()]}.values())), missing


def beside(res: Resource, name: str, more: list[Path] = ()) -> Resource | None:
    """A resource in the same folder or in a [category] next to it: a project that is no server yet has no `resources` folder. `more`: folders
    to look into as well. Upper and lower case do not matter, as in FiveM."""
    top = res.path.parent
    while top.name.startswith("["):
        top = top.parent
    for place in dict.fromkeys([res.path.parent, top, *top.glob("[[]*"), *(q for p in map(Path, more) for q in (p, *p.glob("[[]*")))]):
        folder = place / name
        if not folder.is_dir():
            folder = next((p for p in place.iterdir() if p.name.lower() == name.lower()), folder) if place.is_dir() else folder
        if folder.is_dir() and (hit := [r for r in find_resources(folder) if r.path == folder.resolve() and r.manifest_path]):
            return hit[0]
    return None


class Running(dict):
    """name -> resource, for the resources of a page. In the game every resource that runs hands out its files, whether a manifest names it
    or not: `at` also finds what lies beside the tested one or in a folder of `more`."""

    def __init__(self, res: Resource, others: list[Resource], more: list[str] = ()):
        super().__init__({r.name: r for r in [*others, res]})
        self.res, self.more, self.found = res, more, {n.lower(): r for n, r in self.items()}

    def at(self, host: str) -> Resource | None:
        if host not in self.found:
            self.found[host] = beside(self.res, host, self.more)
        return self.found[host]


def sql_files(resources: list[Resource], framework: str | None, others: bool = True) -> list[dict]:
    """Schemas a test may need: the resources' own .sql files, then the framework's. The engine loads one when a table is missing.
    `others`: with no framework named, look into all of them; a whole server has what it has."""
    from . import frameworks
    rows, seen = [], set()
    dirs = [(r.name, r.path, 6) for r in resources]
    dirs += [
        (n, frameworks.root() / n, 3)
        for n in ([framework] if framework else frameworks.FRAMEWORKS if others else [])
        if (frameworks.root() / n).is_dir()
    ]
    for label, base, depth in dirs:
        for p in sorted(base.rglob("*.sql"), key=lambda p: (len(p.parts), "localization" in p.parts, str(p))):
            if p not in seen and len(p.relative_to(base).parts) <= depth and "node_modules" not in p.parts:
                seen.add(p)
                rows.append({"path": p.as_posix(), "name": f"{label}/{p.relative_to(base).as_posix()}"})
    return rows


def write_plan(plan: dict, folder: str) -> Path:
    full = {"dir": SIM.as_posix(), "system": (simbuild.sim_dir() / "lua").as_posix(), "nativesFile": simnatives.sim_file().as_posix(),
            "temp": Path(folder).as_posix(), **plan}
    pf = Path(folder) / "plan.json"
    pf.write_text(dumps(full), encoding="utf-8")
    return pf


def run(plan: dict, timeout: float = 300) -> dict:
    exe = simbuild.require()
    with tempfile.TemporaryDirectory(prefix="fivemforge-") as td:
        pf = write_plan(plan, td)
        r = run_proc([exe, "run", SIM / "main.lua", pf], timeout=timeout)
    if r["timed_out"]:
        raise ForgeError(f"the simulation ran longer than {timeout:.0f} s", "a test waits on real work or loops; narrow it with --filter")
    lines = r["stdout"].splitlines()
    at = next((i for i in range(len(lines) - 1, -1, -1) if lines[i].startswith("{")), None)
    if at is None:
        raise ForgeError("the test engine stopped", "\n".join(tail(r["stderr"] or r["stdout"], 12)) or f"exit code {r['code']}")
    out = json.loads(lines[at])
    noise = [x for x in lines[:at] if x]  # what a spec printed
    if noise:
        out["output"] = noise[:20]
    return out


def spec_files(targets: list[Path]) -> list[Path]:
    out = []
    for t in targets:
        t = Path(t)
        if t.is_file():
            out.append(t.resolve())
            continue
        for p in sorted(t.rglob("*_spec.lua")):
            if not any(x in ("node_modules", ".git") for x in p.relative_to(t).parts):
                out.append(p.resolve())
    return list(dict.fromkeys(out))


def callback_bodies(targets: list[Resource], resources: list[Resource]) -> list[dict]:
    """Server callbacks by the lines of their functions, for registries the engine does not know: [{name, resource, chunk, first, last}].
    A function on one line is left out: whether it ran cannot be told from its lines."""
    from .flow import Code
    from .luaparse import walk
    from .util import read_text
    rows, code = [], None
    for r in targets:
        if not any(f["rel"].endswith(".lua") and not f.get("missing") and "allback" in read_text(Path(f["path"])) for f in r.script_files("server")):
            continue
        code = code or Code(targets, resources)
        for e in code.entries(r):
            if e.kind != "callback" or e.side != "server" or e.fn is None or e.note == "lib.callback.register":
                continue
            inside = [n.line for s in e.fn.body for n in walk(s) if e.fn.line < n.line < e.fn.end]
            if inside:
                owner = e.script.res
                rows.append({"name": e.name, "resource": r.name, "chunk": f"@{owner.name}/{e.script.rel}", "first": min(inside), "last": max(inside)})
    return rows


KINDS = (("server", "events", "server events"), ("server", "callbacks", "server callbacks"), ("server", "commands", "server commands"),
         ("client", "events", "client events"), ("client", "commands", "client commands"), ("client", "nui", "NUI callbacks"))


def not_run(raw: dict, bodies: list[dict], full: bool) -> dict:
    """{what: "190 of 205"} for everything that was registered and never entered, with the names when they are few or asked for."""
    own = {f"{b['name']} ({b['resource']})": ran for b, ran in zip(bodies, raw.get("bodies") or [])}
    out, names = {}, {}
    for side, kind, label in KINDS:
        rows = dict((raw.get(side) or {}).get(kind) or {})  # an empty table of the engine arrives as a list
        if label == "server callbacks":
            rows.update(own)
        never = sorted(k for k, ran in rows.items() if not ran)
        if never:
            out[label] = f"{len(never)} of {len(rows)}"
            names[label] = never
    if names:
        out["means"] = "registered, but nobody triggered it: ok says nothing about this code"
        if full or sum(map(len, names.values())) <= 40:
            out["names"] = names
    return out


def coverage_report(raw: dict) -> list[dict]:
    """[{file, percent, lines, missing: "3-7, 12"}] from the engine's line lists."""
    rows = []
    for chunk, active in sorted((raw.get("active") or {}).items()):
        hit = set((raw.get("coverage") or {}).get("@" + chunk) or (raw.get("coverage") or {}).get(chunk) or [])
        lines = [x for x in active if x]
        miss = [x for x in lines if x not in hit]
        spans, i = [], 0
        while i < len(miss):
            j = i
            while j + 1 < len(miss) and lines.index(miss[j + 1]) == lines.index(miss[j]) + 1:
                j += 1
            spans.append(str(miss[i]) if i == j else f"{miss[i]}-{miss[j]}")
            i = j + 1
        rows.append({"file": chunk.lstrip("@"), "percent": round(100 * (len(lines) - len(miss)) / max(1, len(lines)), 1), "lines": len(lines),
                     "missing": ", ".join(spans[:20]) + (", ..." if len(spans) > 20 else "")})
    return rows


def rel_to(path: str, base: Path) -> str:
    try:
        return os.path.relpath(path, base).replace("\\", "/")
    except ValueError:
        return path
