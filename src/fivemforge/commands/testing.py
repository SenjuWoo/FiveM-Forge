"""test and boot: resources executed offline in FiveM's own Lua runtime."""
from __future__ import annotations

import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import drive, frameworks, lint, repair, simbuild, simrun, verdict
from ..flow import Code
from ..lint import rank
from ..registry import arg, command, component
from ..resources import MANIFESTS, find_resources, is_category, locate
from ..server import changes, quote, startup
from ..server.libraries import LIBRARIES
from ..util import ForgeError, clip, dumps, fitting, read_text

component("sim", "test, boot, exact syntax checks: run resources offline in FiveM's own Lua", simbuild.probe,
          size="20 MB", needs=["zig"], default=True)(simbuild.install)

for _name, _set in frameworks.SETS.items():
    component(_name, _set["unlocks"], lambda n=_name: frameworks.probe(n), size=_set["size"], default=_set.get("default", False))(
        lambda n=_name, **_: frameworks.install(n))

FRAMEWORK_ARG = arg("--framework", choices=frameworks.FRAMEWORKS,
                    help="start this framework before the resource; left out: the one of its server, of its .fivemforge.json or of its dependencies")
LIB_ARG = arg("--lib", action="append", default=[], metavar="DIR", help="folder with dependencies (ox_lib, a framework); repeat it")
SET_ARG = arg("--set", action="append", default=[], metavar="NAME=VALUE", help="convar, also instead of the one in server.cfg; repeat it")
CORES = frameworks.CORES
# A resource needs a framework when it calls one, or when its specs take a helper of the simulator that gives a character, money, items or a job.
# To listen to its events or to ask whether it runs is no need.
SPEAKS = re.compile(
    r"""\bexports\s*(?:\.|\[\s*['"])(?:es_extended|qb-core|qbx_\w+|ox_core|ND_Core|ox_inventory|qb-inventory)\b|\bESX\.|\bQBCore\.|\bQBX\.|\bOx\."""
    r"""|@(?:es_extended|qb-core|qbx_core|ox_core|ND_Core)\b|:(?:login|setJob|setMoney|give)\s*[({]"""
)


CALLS = re.compile(r"""\bexports\s*(?:\.\s*|\[\s*['"])(es_extended|qb-core|qbx_\w+|ox_core|ND_Core)\b""")


def pairs(rows: list[str]) -> dict:
    out = {}
    for row in rows:
        name, eq, value = row.partition("=")
        if not eq or not re.fullmatch(r"[\w:.\-]+", name):
            raise ForgeError(f"--set {row}: NAME=VALUE is needed", 'for example --set shop:tax=10')
        out[name] = value
    return out


def framework_of(found: list, root: Path | None = None) -> str | None:
    """The framework a resource is written for: the core in its server, "framework" in its .fivemforge.json, else the core it depends on."""
    inside = next((CORES[r.name] for r in found if r.name in CORES), None)
    server = startup.server_of(root) if root else None
    if inside or server and server == root:  # outside a server the framework itself is what is being tested
        return inside if server and server == root else None
    if server:
        there = next((CORES[r.name] for r in find_resources(server / "resources") if r.name in CORES), None)
        if there:
            return there
    written = [r for r in found if r.manifest_path]
    for r in written:
        own = r.path / ".fivemforge.json"
        try:
            named = json.loads(read_text(own)).get("framework") if own.is_file() else None
        except (ValueError, AttributeError):
            named = None
        for name in [named, *(CORES.get(d) for d in r.dependencies())]:
            if name in frameworks.FRAMEWORKS:
                return name
    called = spoken(written)
    return called[0] if len(called) == 1 else None


def spoken(found: list) -> list[str]:
    """The frameworks whose exports the code calls. More than one: a script that works with several and asks which one runs."""
    names = [m for r in found for p in sorted(r.path.rglob("*.lua")) if "node_modules" not in p.parts for m in CALLS.findall(read_text(p))]
    return list(dict.fromkeys(CORES.get("qbx_core" if n.startswith("qbx_") else n) for n in names))


def _alone(found: list, search: list[Path]) -> bool:
    """Neither the resources nor what they depend on has to do with a framework."""
    ordered, _ = simrun.with_dependencies(found, search, [])
    return not any(r.name in CORES or r.name == "ox_inventory" for r in ordered) and not any(
        SPEAKS.search(read_text(p)) for r in found for p in r.path.rglob("*.lua") if "node_modules" not in p.parts)


def _profile(root: Path) -> tuple[dict, Path | None]:
    """Read optional .fivemforge.json from root, its server folder or parent."""
    server = startup.server_of(root)
    for folder in dict.fromkeys([d for d in (root, server) if d]):
        p = folder / ".fivemforge.json"
        if p.is_file():
            try:
                data = json.loads(read_text(p))
                if isinstance(data, dict):
                    return data, folder
            except (OSError, ValueError):
                pass
    return {}, None


def _has_scripts(res) -> bool:
    try:
        m = res.manifest
    except ForgeError:
        return False
    return bool(m.meta.get("shared_script") or m.meta.get("server_script") or m.meta.get("client_script"))


def _is_escrowed(res) -> bool:
    return (res.path / ".fxap").is_file()


def _skip_match(res, base: Path | None, pattern: str) -> bool:
    """`[maps]` and `[maps]/*` mean the folder of that name, with or without `resources/` in front."""
    rel = res.path.relative_to(base).as_posix() if base and base in res.path.parents else res.name
    return any(changes.owned(x, [pattern]) for x in {rel, rel.removeprefix("resources/"), res.name})


def _filter_scripts(resources: list, profile: dict, profile_dir: Path | None, scripts_only: bool) -> tuple[list, list[str]]:
    skip_pats = profile.get("skip") or []
    if isinstance(skip_pats, str):
        skip_pats = [skip_pats]
    if not isinstance(skip_pats, list) or not all(isinstance(x, str) for x in skip_pats):
        raise ForgeError('"skip" in .fivemforge.json is no list of texts', '"skip": ["[maps]/*"]')
    only = bool(scripts_only or profile.get("scripts_only"))
    kept, dropped, used = [], [], set()
    for r in resources:
        hits = [p for p in skip_pats if _skip_match(r, profile_dir, p)]
        used.update(hits)
        if hits or only and (not _has_scripts(r) or _is_escrowed(r)):
            dropped.append(r.name)
        else:
            kept.append(r)
    if len(resources) > 1 and (idle := [p for p in skip_pats if p not in used]):
        raise ForgeError(f"\"skip\" in .fivemforge.json matches no resource: {', '.join(idle)}", 'patterns are paths below resources/: "[maps]/*", or a name: "shop_*"')
    return kept, dropped


def _plan(target: str, libs: list[str], framework: str | None = None, spare: bool = False, scripts_only: bool = False, home: Path | None = None,
          also: list = ()) -> tuple[Path, list, dict]:
    """(root, the resources in question, {"resources", "missing", "framework"} and for one in a server "server", "startup", "lacking", "idle").

    `spare` leaves the framework of the server out when the resource has nothing to do with it: its character screen would move the players
    of a spec that knows nothing about it. `home`: the server it belongs to, when it does not lie in it (an older state in a folder of its own).
    `also`: resources to start with it although nothing asks for them; one of the same name that lies nearer is taken instead."""
    root, found = locate(target)
    profile, profile_dir = _profile(root)
    skipped_profile: list[str] = []
    if scripts_only or profile.get("scripts_only") or profile.get("skip"):
        found, skipped_profile = _filter_scripts(found, profile, profile_dir, scripts_only)
    if (
        framework is None
        and profile_dir is not None
        and (profile_dir != root or startup.server_of(root) == root and not any(r.name in CORES for r in found))
        and isinstance(profile.get("framework"), str)
        and profile["framework"] in frameworks.FRAMEWORKS
    ):
        framework = profile["framework"]
    wanted, lacking = framework or (framework_of(found, root) if framework is None else None), []
    if spare and wanted and not framework and (at := home or startup.server_of(root)) and at != root and _alone(found, [at / "resources"]):
        root, found, plan = _plan(target, libs, "", scripts_only=scripts_only, home=home, also=also)
        return root, found, {**plan, "spared": wanted}
    if not framework and wanted and not frameworks.probe(wanted)["ready"]:
        lacking, wanted = frameworks.core(wanted)[:1], None
    server = home or startup.server_of(root)
    search = [Path(x) for x in libs] + ([server / "resources"] if server else [d for d in (root, *root.parents) if d.name == "resources"][:1])
    search += frameworks.library_dirs(wanted)
    search += [r.path for r in also]
    first = frameworks.core(wanted) if wanted and (framework or server != root) else []
    first = [*first, *(r.name for r in also if r.name not in first)]
    extra = {"skipped_resources": skipped_profile} if skipped_profile else {}
    if profile.get("setup") is not None and not isinstance(profile["setup"], str):
        raise ForgeError('"setup" in .fivemforge.json is no path', '"setup": "tests/_setup.lua"')
    if profile.get("setup") and profile_dir:
        extra["profile_setup"] = str((profile_dir / profile["setup"]).resolve())
    if server != root:
        ordered, missing = simrun.with_dependencies(found, search, first)
        if framework is None and not wanted and (core := next((CORES[r.name] for r in ordered if r.name in CORES and r not in found), None)):
            if frameworks.probe(core)["ready"]:  # it came along as a dependency of a dependency: it needs its inventory all the same
                return _plan(target, libs, core, spare, scripts_only, home, also)
        missing += [n for n in lacking if n not in {*missing, *(r.name for r in found)}]
        out = {"resources": ordered, "missing": missing, "framework": wanted, **extra}
        return root, found, {**out, "server": server, "startup": startup.read(server, find_resources(server / "resources"))} if server else out
    whole = startup.read(server, found)
    ordered, missing = simrun.with_dependencies(whole.order, search, first)
    have = {r.name for r in ordered}
    idle = [r for r in found if r.name not in have]
    begins = {x[1] for x in whole.lines if x[0] == "start"}
    borrowed = [["start", r.name] for r in ordered if r.name not in begins]  # the forge's own copies, so that the rest can run
    at = next((i for i, x in enumerate(whole.lines) if x[0] == "start"), len(whole.lines))
    whole.lines[at:at] = borrowed
    return root, found, {"resources": ordered + idle, "missing": missing, "framework": wanted, "server": server, "startup": whole,
                         "idle": sorted(r.name for r in idle), "whole": True, **extra}


def _defs(plan: dict, covered: set[str]) -> list[dict]:
    others = {r.name: r for r in plan["resources"]}
    return [simrun.resource_def(r, others, cover=r.name in covered) for r in plan["resources"]]


def _world(plan: dict, covered: set[str], convars: list[str] = ()) -> dict:
    """What the engine needs to know to build the server of this plan."""
    framework, whole, at = plan["framework"], plan.get("whole"), plan.get("startup")
    given = at.convars() if at and not whole else {"set": {}, "setr": {}}
    return {"resources": _defs(plan, covered), "shims": simrun_shims(), "schema": frameworks.schema(framework),
            "replicated": {**({} if whole else frameworks.convars(framework)), **given["setr"]}, "convars": {**given["set"], **pairs(convars)},
            "sqlFiles": simrun.sql_files(plan["resources"], framework, others=not plan.get("server")),
            **({"startup": at.lines} if whole else {})}


def _borrowed(plan: dict) -> list[str]:
    """Resources that came from the forge's own library sets although the resource stands in a server, which needs them too."""
    if not plan.get("server"):
        return []
    return sorted(r.name for r in plan["resources"] if frameworks.root() in r.path.parents)


def _lacking(plan: dict) -> list[dict]:
    """What keeps resources of a whole server from starting, in the words of the server."""
    if not plan.get("whole"):
        return []
    return [
        {
            "where": f"{name}@server",
            "kind": "dependency",
            "message": f"Could not find dependency {d} for resource {name}.",
            "fix": f"fivemforge server add {quote(plan['server'])} {d}"
            if d in LIBRARIES
            else f"put {d} into resources/, or take it out of the manifest",
        }
        for name, d in plan["startup"].lacking
    ]


def _script_kind(rel: str) -> str:
    low = rel.lower()
    if low.endswith(".lua"):
        return "Lua"
    if low.endswith((".js", ".mjs", ".cjs")):
        return "JavaScript"
    if low.endswith((".dll", ".cs")):
        return "C#"
    return "other"


def _external_checks(targets: list) -> list[str]:
    checks: list[str] = []
    for r in targets:
        pkg = r.path / "package.json"
        if pkg.is_file() and '"test"' in read_text(pkg):
            line = f"{r.name}: npm test" if len(targets) > 1 else "npm test"
            if line not in checks:
                checks.append(line)
        if any(any(r.path.glob(pat)) for pat in ("*.slnx", "*.sln", "*.csproj")):
            line = f"{r.name}: dotnet test" if len(targets) > 1 else "dotnet test"
            if line not in checks:
                checks.append(line)
    return checks


def _fit_scope_files(files: list[dict], *, full: bool) -> tuple[list[dict], int]:
    if full:
        return files, 0
    keep = fitting(files, None, 20, 2200)
    shown = files[:keep]
    return shown, len(files) - len(shown)


def _script_scope(targets: list, all_resources: list, *, full: bool, include_attempts: bool) -> dict | None:
    """Summarize Lua vs non-Lua scripts in the active run plan; None when only Lua scripts exist."""
    others = {r.name: r for r in all_resources}
    lua_files: set[str] = set()
    lua_attempts = 0
    non_lua: dict[str, dict] = {}
    for r in targets:
        if not r.manifest_path:
            continue
        for side in ("server", "client"):
            for f in r.script_files(side, others):
                if f.get("owner") != r.name or f.get("missing"):
                    continue
                rel = f.get("rel") or ""
                chunk = f.get("chunk") or f"@{r.name}/{rel}"
                kind = _script_kind(rel)
                if kind == "Lua":
                    lua_files.add(chunk)
                    lua_attempts += 1
                else:
                    row = non_lua.setdefault(chunk, {"file": chunk, "kind": kind, "sides": set()})
                    row["sides"].add(side)
    if not non_lua:
        return None
    counts: dict[str, int] = {}
    files = []
    for chunk in sorted(non_lua):
        row = non_lua[chunk]
        counts[row["kind"]] = counts.get(row["kind"], 0) + 1
        files.append({"file": row["file"], "kind": row["kind"], "sides": sorted(row["sides"])})
    shown, hidden = _fit_scope_files(files, full=full)
    checks = _external_checks(targets)
    out: dict = {
        "lua_in_plan": len(lua_files),
        **({"lua_load_attempts": lua_attempts} if include_attempts else {}),
        "not_run": counts,
        "files": shown,
    }
    if hidden:
        out["not_shown"] = hidden
    if checks:
        out["checks"] = checks
    return out


def _merge_script_scopes(scopes: list[dict], *, full: bool) -> dict | None:
    present = [s for s in scopes if s]
    if not present:
        return None
    not_run: dict[str, int] = {}
    by_file: dict[str, dict] = {}
    checks: list[str] = []
    lua_in_plan = 0
    for s in present:
        lua_in_plan += int(s.get("lua_in_plan") or 0)
        for kind, n in (s.get("not_run") or {}).items():
            not_run[kind] = not_run.get(kind, 0) + int(n)
        for f in s.get("files") or ():
            key = f["file"]
            if key not in by_file:
                by_file[key] = {"file": key, "kind": f["kind"], "sides": list(f["sides"])}
            else:
                by_file[key]["sides"] = sorted(set(by_file[key]["sides"]) | set(f["sides"]))
        for c in s.get("checks") or ():
            if c not in checks:
                checks.append(c)
    files = [by_file[k] for k in sorted(by_file)]
    shown, hidden = _fit_scope_files(files, full=full)
    out: dict = {"lua_in_plan": lua_in_plan, "not_run": not_run, "files": shown}
    if hidden:
        out["not_shown"] = hidden
    if checks:
        out["checks"] = checks
    return out


@command("test", "Run *_spec.lua files against the resource in an offline FiveM (server + clients)", "code",
         args=[arg("path", nargs="?", default=".", help="resource, resources folder, server folder or one spec file"),
               arg("--filter", metavar="TEXT", help="only tests whose name contains TEXT"),
               arg("--coverage", action="store_true", help="line coverage of the resource's own scripts"),
               arg("--all", action="store_true", help="list passed tests too"),
               arg("--full", action="store_true", help="every failure, also above 8 KB"),
               arg("--against", metavar="REF", help="run the same specs against this git ref too and compare"),
               FRAMEWORK_ARG, LIB_ARG, SET_ARG,
               arg("--scripts-only", action="store_true", help="skip pure asset packs and escrowed (.fxap) resources"),
               arg("--timeout", type=float, default=300, metavar="S")],
         examples=["fivemforge test resources/[local]/shop", "fivemforge test . --filter payout --coverage",
                   "fivemforge test resources/[local]/shop --against HEAD~1"],
         notes="Exit 1 when a test fails or a script raises an error nobody expected. In a folder with several resources each one runs its own specs by "
               "itself; specs in <server>/tests run against the whole server as server.cfg starts it. Writing specs: fivemforge guide testing")
def test(a) -> dict:
    p = Path(a.path)
    specs = [p.resolve()] if p.is_file() else simrun.spec_files([p])
    if not specs:
        for mark, run in (("package.json", "npm ci && npm test"), ("*.slnx", "dotnet test"), ("*.sln", "dotnet test")):
            own = next(p.glob(mark), None)
            if own and (own.name != "package.json" or '"test"' in read_text(own)):
                raise ForgeError(f"the simulator runs Lua only; this resource has its own tests ({own.name})", f"run them with {run.split()[0]}",
                                 next=f'cd "{p.resolve().as_posix()}" && {run}')
        if p.is_dir():
            found = find_resources(p)
            scope = _script_scope(found, found, full=False, include_attempts=False) if found else None
            if scope and scope["lua_in_plan"] == 0 and scope["not_run"]:
                kinds = ", ".join(sorted(scope["not_run"]))
                raise ForgeError(
                    f"the simulator runs Lua only; {p.name} has non-Lua scripts only ({kinds})",
                    "run the resource's own test runner or add Lua specs",
                )
        raise ForgeError(f"no *_spec.lua under {a.path}", "add tests/<name>_spec.lua to the resource", next="fivemforge guide testing")
    if getattr(a, "against", None):
        return _test_against(a, p, specs)
    groups: dict[Path, list[Path]] = {}
    for s in specs:
        groups.setdefault(_subject(s, p), []).append(s)
    if len(groups) == 1:
        target, mine = next(iter(groups.items()))
        if len(mine) > 1:
            ordered = sorted(mine, key=lambda s: (-s.stat().st_size, s.as_posix()))
            began = time.monotonic()
            with ThreadPoolExecutor(min(4, len(ordered), os.cpu_count() or 1)) as pool:
                done = list(pool.map(lambda s: _tested(target, [s], a, target), ordered))
            return _merge_spec_runs(ordered, done, a, target, time.monotonic() - began)
        out, slow = _tested(target, mine, a, target)
        return {**out, **slow}
    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        done = list(pool.map(lambda g: _tested(g[0], g[1], a, p.resolve()), groups.items()))
    return _together(p.resolve(), list(groups), done, a)


def _old_tree(git, repo: Path, ref: str, wanted: list[str], into: Path) -> None:
    """The state of `ref` as files, without the models and textures in stream/: no script reads them, and they are most of a server."""
    import tarfile

    pack = into.parent / "old.tar"
    git("archive", "--format=tar", "-o", str(pack), ref, "--", *(f":(top,literal){w}" if w != "." else ":(top)" for w in wanted), ":(top,exclude,glob)**/stream/**")
    with tarfile.open(pack) as tf:
        files = [m for m in tf if m.isreg() or m.isdir()]  # a link in the archive could point anywhere
        tf.extractall(into, members=files, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))


def _test_against(a, p: Path, specs: list[Path]) -> dict:
    """The same specs on the code of an earlier commit and on the present one."""
    import shutil
    import tempfile
    from argparse import Namespace
    from ..util import run_proc, which

    git_exe = which("git")
    if not git_exe:
        raise ForgeError("git is not installed or not on PATH", "install git to use --against")
    here = p.resolve()
    top = run_proc([git_exe, "-C", str(here.parent if p.is_file() else here), "rev-parse", "--show-toplevel"], timeout=60)
    if top["code"]:
        raise ForgeError(f"{here} is not inside a git repository", "--against needs a git repo")
    repo = Path(top["stdout"].strip()).resolve()

    def git(*args: str) -> str:
        r = run_proc([git_exe, "-C", str(repo), *args], timeout=900)
        if r["code"]:
            raise ForgeError(f"git {args[0]} failed: {r['stderr'].strip()[:300] or 'it took too long'}", "is it a commit, branch or tag?", next=f'git -C "{repo}" log --oneline -5')
        return r["stdout"]

    if a.against.startswith("-"):
        raise ForgeError(f"unknown git ref {a.against!r}", "pass a valid commit, branch or tag")
    commit = git("rev-parse", "--verify", f"{a.against}^{{commit}}").strip()
    groups: dict[Path, list[Path]] = {}
    for sp in specs:
        groups.setdefault(_subject(sp, here), []).append(sp)
    homes = {t: startup.server_of(t) for t in groups}
    held = set(filter(None, git("ls-tree", "-r", "-z", "--name-only", commit).split("\0")))
    fresh = [t for t in groups if not any(m in held or f"{t.relative_to(repo).as_posix()}/{m}" in held for m in MANIFESTS)
             and any((t / m).is_file() for m in MANIFESTS) and t != repo]
    if fresh and len(fresh) == len(groups):
        raise ForgeError(f"{fresh[0].name} did not exist at {a.against} yet", "compare with a later commit; there is no old code to run the specs on")

    def side(where, more: dict) -> dict:
        ns = Namespace(**{**vars(a), "all": True, "against": None, "home_file": True, "used": used if where is None else None, **more})
        parts, names = [], []
        for target, mine in groups.items():
            if where is not None and target in fresh:
                continue
            home = homes[target]
            old = where / target.relative_to(repo) if where else target
            files = [where / x.relative_to(repo) for x in mine] if where else mine
            if where and home and home != target and repo not in (home, *home.parents):
                ns.home = home  # the server around it is no part of the repository: it stays as it is now
            parts.append(_tested(old, files, ns, where / here.relative_to(repo) if where and here.is_dir() else old if where or not here.is_dir() else here))
            names.append(old)
            ns.home = None
        return parts[0][0] if len(parts) == 1 else _together(where / here.relative_to(repo) if where else here, names, parts, ns)

    used: list = []
    after = side(None, {})
    # what the present code runs with, the old one gets too, as it was then when it was there: else a failure of the old side says nothing
    around = list({r.name: r for r in used if r.path not in groups}.values())
    mine = {r.path.relative_to(repo).as_posix(): r for r in around if repo in r.path.parents}
    with tempfile.TemporaryDirectory(prefix="forge-against-") as td:
        old_repo = Path(td) / repo.name
        old_repo.mkdir()
        inside = {h for h in homes.values() if h and repo in (h, *h.parents)}
        wanted = sorted({x.relative_to(repo).as_posix() for x in (*inside, *(t for t in groups if t not in fresh))}
                        | {n for n in mine if any(f"{n}/{m}" in held for m in MANIFESTS)})
        _old_tree(git, repo, commit, ["."] if "." in wanted else wanted, old_repo)
        for sp in specs:  # the specs of today, with the helpers beside them
            dst = old_repo / sp.relative_to(repo)
            dst.parent.mkdir(parents=True, exist_ok=True)
            for f in (sp, *sp.parent.glob("_*.lua")):
                shutil.copy2(f, dst.parent / f.name)
        now = after.get("framework")
        before = side(old_repo, {"also": around, **({"framework": now} if isinstance(now, str) and not a.framework else {})})
    out = _compared(a, before, after)
    if later := [r.name for n, r in mine.items() if n not in wanted and not any(n.startswith(f"{w}/") and f"{n}/{m}" in held for w in wanted for m in MANIFESTS)]:
        out["ran_with_todays"] = sorted(later)
    if young := [n for x in specs if (n := x.relative_to(repo).as_posix()) not in held]:
        out["specs_newer_than_that"] = clip(young, 10)["items"]
    return out


def _compared(a, before: dict, after: dict) -> dict:
    def by_test(d: dict) -> dict[tuple, str]:
        out: dict[tuple, str] = {}
        for row in d.get("tests") or ():
            n = 0
            while (row.get("file"), row["name"], n) in out:
                n += 1
            out[(row.get("file"), row["name"], n)] = row["status"]
        return out

    old, new = by_test(before), by_test(after)
    seen = [name for _, name, _ in {**old, **new}]

    def those(was: str, is_: str) -> list[str]:
        return [name if seen.count(name) == 1 else f"{file}: {name}" for file, name, n in sorted({**old, **new}, key=str)
                if old.get((file, name, n)) == was and new.get((file, name, n)) == is_]

    lacking = sorted(set(before.get("dependencies_not_found") or ()) - set(after.get("dependencies_not_found") or ()))
    fixed, both = those("failed", "passed"), those("passed", "passed")
    out: dict = {
        "ok": bool(after.get("ok")),
        "against": a.against,
        "before": {k: before.get(k, 0) for k in ("ok", "passed", "failed")},
        "after": {k: after.get(k, 0) for k in ("ok", "passed", "failed")},
    }
    if lacking:  # then a failure on the old side says nothing
        out["cannot_compare"] = {"old_code_lacked": lacking, "failed_before_passed_now": len(fixed)}
        out["next"] = "pass --lib <folder that holds them>"
        fixed = []
    full = getattr(a, "full", False)
    for k, rows in (("fixed", fixed), ("regressed", those("passed", "failed")), ("still_failing", those("failed", "failed")), ("unchanged_pass", both)):
        most = len(rows) if full else fitting(rows, None, 5 if k == "unchanged_pass" else 20, 1500)
        out[k] = clip(rows, most)["items"]
        if len(rows) > most:
            out[f"{k}_total"] = len(rows)
    if before.get("load_errors"):
        out["old_code_did_not_load"] = before["load_errors"][:3]
    if after.get("failures"):
        out["failures"] = after["failures"][:None if full else 5]
    if both and not fixed and not lacking:
        out["warning"] = "every passing test also passed on the old code; add a spec that fails before the fix"
    return out


def _subject(spec: Path, asked: Path) -> Path:
    """What a spec runs against: in a server the resource it lies in, or the server when it lies in none; else the folder asked for."""
    asked = asked.resolve()
    home = next((d for d in spec.parents if any((d / m).is_file() for m in MANIFESTS) and not is_category(d)), None)
    server = next((d for d in (asked, *asked.parents) if (d / "server.cfg").is_file()), None)
    whole = server and asked in (server, server / "resources")
    if home and (server or asked.is_file() or home in (asked, *asked.parents)):
        return home
    if server and (whole or asked.is_file() or server / "resources" not in asked.parents):
        return server
    if asked.is_dir():
        return asked
    raise ForgeError(f"{spec.name} is not inside a resource or a server", "put it into <resource>/tests, or into <server>/tests for the whole server",
                     next="fivemforge guide testing")


def _tested(target: Path, specs: list[Path], a, base: Path) -> tuple[dict, dict]:
    """(the answer for one resource or one whole server, its slowest tests when the run was long)."""
    root, found, plan = _plan(str(target), a.lib, a.framework, spare=True, scripts_only=getattr(a, "scripts_only", False), home=getattr(a, "home", None), also=getattr(a, "also", ()))
    if (used := getattr(a, "used", None)) is not None:
        used += plan["resources"]
    began = time.monotonic()
    raw = simrun.run({"mode": "test", **_world(plan, {r.name for r in found} if a.coverage else set(), getattr(a, "set", [])),
                      "targets": {r.name: True for r in found}, "coverage": a.coverage, "filter": a.filter,
                      "specs": [{"path": s.as_posix(), "name": simrun.rel_to(str(s), base), "helpers": _helpers(s, base)} for s in specs]}, a.timeout)
    took = time.monotonic() - began
    rows = raw.get("tests") or []
    out = {"ok": raw["ok"], "passed": raw.get("passed", 0), "failed": raw.get("failed", 0)}
    if plan["framework"]:
        out["framework"] = plan["framework"]
    if plan.get("spared"):
        out["without_framework"] = f"it has nothing to do with {plan['spared']}, so the specs ran without; --framework {plan['spared']} starts it too"
    if raw.get("skipped"):
        out["skipped"] = raw["skipped"]
    if raw.get("load"):
        out["load_errors"] = raw["load"]
    if lacking := _lacking(plan):
        out.update(ok=False, server_errors=lacking)
    bad = [r for r in rows if r["status"] == "failed"]
    if bad:
        out["failures"] = _some(bad, a)
        if len(bad) > len(out["failures"]):
            out["not_shown"] = f"{len(bad) - len(out['failures'])} more failures: --full"
    if a.all:
        out["tests"] = [{k: r[k] for k in (*(("file",) if getattr(a, "home_file", False) else ()), "name", "status", "ms") if k in r} for r in rows]
    if not rows and not raw.get("load"):
        out.update(ok=False, note="no test matched")
    if plan["missing"]:
        out["dependencies_not_found"] = plan["missing"]
        out["next"] = frameworks.missing_hint(plan["missing"]) or "pass --lib <folder that holds them>"
    if borrowed := _borrowed(plan):
        out["not_in_this_server"] = borrowed
    for k in ("output", "warnings", "unhandled", "defaulted"):  # output: what the specs printed
        if raw.get(k):
            out[k] = raw[k]
    if raw.get("defaulted"):
        out["defaulted_note"] = "natives the simulator answers with a neutral value; sim:mock(name, value) if the test depends on one"
    if a.coverage:
        mine = {r.name for r in found}  # not the library files a script loads into itself
        out["coverage"] = [c for c in simrun.coverage_report(raw) if c["file"].split("/")[0] in mine]
    idle_names = set(plan.get("idle") or ())
    active_targets = [r for r in found if r.name not in idle_names]
    if scope := _script_scope(active_targets, plan["resources"], full=getattr(a, "full", False), include_attempts=False):
        out["script_scope"] = scope
    slow = sorted((r for r in rows if r.get("ms")), key=lambda r: -r["ms"])[:3]
    return out, {"slowest": [{"name": r["name"], "ms": r["ms"]} for r in slow]} if took > 10 and slow else {}


def _some(failures: list[dict], a) -> list[dict]:
    return failures if getattr(a, "full", True) else failures[:max(1, fitting(failures, None, 20, 4500))]


def _merge_spec_runs(ordered: list[Path], done: list[tuple[dict, dict]], a, target: Path, elapsed: float) -> dict:
    """Merge parallel single-spec runs for one target; a spec file with 0 tests fails when no --filter is set."""
    parts = [out for out, _ in done]
    out: dict = {
        "ok": all(x["ok"] for x in parts),
        "passed": sum(x.get("passed", 0) for x in parts),
        "failed": sum(x.get("failed", 0) for x in parts),
    }
    if fw := next((x["framework"] for x in parts if x.get("framework")), None):
        out["framework"] = fw
    if wf := next((x["without_framework"] for x in parts if x.get("without_framework")), None):
        out["without_framework"] = wf
    if n := sum(x.get("skipped", 0) for x in parts):
        out["skipped"] = n
    failures = [f for x in parts for f in x.get("failures", [])]
    if not a.filter:
        for s, x in zip(ordered, parts):
            if x.get("note") == "no test matched" and not x.get("load_errors"):
                rel = simrun.rel_to(str(s), target)
                out["ok"] = False
                out["failed"] += 1
                failures.append({"file": rel, "name": rel, "status": "failed", "message": "spec file ran 0 tests"})
    elif all(x.get("note") == "no test matched" and not x.get("load_errors") for x in parts):
        out["ok"] = False
        out["note"] = "no test matched"
    if failures:
        out["failures"] = _some(failures, a)
        if out["failed"] > len(out["failures"]):
            out["not_shown"] = f"{out['failed'] - len(out['failures'])} more failures: --full"
    for k in ("load_errors", "server_errors", "tests", "coverage"):
        if rows := [r for x in parts for r in x.get(k, [])]:
            out[k] = rows
    for k in ("output", "warnings", "unhandled", "defaulted"):
        if rows := [r for x in parts for r in x.get(k, [])]:
            out[k] = list(dict.fromkeys(map(str, rows)))[:20] if k != "defaulted" else list(dict.fromkeys(rows))[:20]
    if out.get("defaulted"):
        out["defaulted_note"] = "natives the simulator answers with a neutral value; sim:mock(name, value) if the test depends on one"
    for k in ("dependencies_not_found", "not_in_this_server"):
        if names := sorted({n for x in parts for n in x.get(k, [])}):
            out[k] = names
    if hint := next((x["next"] for x in parts if x.get("next")), None):
        out["next"] = hint
    if scope := next((x["script_scope"] for x in parts if x.get("script_scope")), None):
        out["script_scope"] = scope
    slow = sorted((r for _, s in done for r in s.get("slowest", [])), key=lambda r: -r["ms"])[:3]
    if elapsed > 10 and slow:
        out["slowest"] = slow
    return out


def _together(root: Path, targets: list[Path], done: list[tuple[dict, dict]], a) -> dict:
    """One answer for the specs of several resources: the sums, the failures of all, and a line for each resource."""
    parts = [out for out, _ in done]
    ran = [x for x in parts if x.get("note") != "no test matched"]
    out = {"ok": bool(ran) and all(x["ok"] for x in ran), "passed": sum(x["passed"] for x in parts), "failed": sum(x["failed"] for x in parts)}
    if fw := sorted({x["framework"] for x in parts if x.get("framework")}):
        out["framework"] = fw[0] if len(fw) == 1 else fw
    if n := sum(x.get("skipped", 0) for x in parts):
        out["skipped"] = n
    out["resources"] = {
        ("the whole server" if (t / "server.cfg").is_file() else simrun.rel_to(str(t), root)): f"{x['passed']} passed"
        + (f", {x['failed']} failed" if x["failed"] else "")
        + (", does not load" if x.get("load_errors") else "")
        for t, x in zip(targets, parts)
        if x in ran
    }
    if not ran:
        out["note"] = "no test matched"
    failures = [f for x in parts for f in x.get("failures", [])]
    for k in ("load_errors", "server_errors", "tests", "output", "warnings", "unhandled", "defaulted", "coverage"):
        if rows := [r for x in parts for r in x.get(k, [])]:
            out[k] = rows if k in ("load_errors", "server_errors", "tests", "coverage") else list(dict.fromkeys(map(str, rows)))[:20]
    if failures:
        out["failures"] = _some(failures, a)
        if out["failed"] > len(out["failures"]):
            out["not_shown"] = f"{out['failed'] - len(out['failures'])} more failures: --full"
    for k in ("dependencies_not_found", "not_in_this_server"):
        if names := sorted({n for x in parts for n in x.get(k, [])}):
            out[k] = names
    if hint := next((x["next"] for x in parts if x.get("next")), None):
        out["next"] = hint
    if scope := _merge_script_scopes([x.get("script_scope") for x in parts], full=getattr(a, "full", False)):
        out["script_scope"] = scope
    return out


def _helpers(spec: Path, base: Path) -> list[dict]:
    """Files named _*.lua beside a spec: loaded before it, into the same names. For what several specs share."""
    return [{"path": p.as_posix(), "name": simrun.rel_to(str(p), base)} for p in sorted(spec.parent.glob("_*.lua")) if not p.stem.endswith("_spec")]


def simrun_shims() -> list[str]:
    return sorted(p.stem for p in (simrun.SIM / "shims").glob("*.lua"))


def _shorten(out: dict, log: bool) -> None:
    """Only an answer above 8 KB changes: the costly resources, the first messages and the last log lines stay, with the count of the rest."""
    if len(dumps(out).encode()) < 8000:
        return
    rest = {}
    if out.get("not_run", {}).pop("names", None):
        rest["names of what did not run"] = "all"
    out["resources"] = sorted(out["resources"], key=lambda r: (r.get("status") == "started", -(r.get("instructions_per_tick") or 0)))
    sizes = {"resources": 2000, "errors": 1800, "warnings": 900, "unhandled": 500, "defaulted": 500, "commands": 700, "log": 1200}
    for k, size in sizes.items():
        rows = out.get(k)
        if not isinstance(rows, list) or k == "log" and not log:
            continue
        n = fitting(rows[::-1] if k == "log" else rows, None, len(rows), size)
        if n < len(rows):
            out[k], rest[k] = rows[-n:] if k == "log" else rows[:n], len(rows) - n
    if rest:
        out["not_shown"] = {**rest, "all": "--full"}


SETUP_GUIDE = "fivemforge guide testing-hard-cases#a-boot-that-gets-past-the-character-screen"


def _reached(path: str, raw: dict, tried: bool, not_run: dict) -> tuple[dict, str]:
    """(who got how far, the next command): `ok` says something about what ran, and about nothing else."""
    out = {"joined": raw["joined"]}
    if raw.get("refused"):
        out["refused"] = raw["refused"]
        if not raw["joined"]:
            return out, f'fivemforge boot {quote(path)} --run "<console command that lets this identifier in>"'
    if raw.get("characters") is not None:
        out["with_a_character"] = raw["characters"]
    if not not_run or not raw["joined"] or raw.get("characters") == raw["joined"]:
        return out, ""
    if tried:
        return out, ""
    return out, f"fivemforge boot {quote(path)} --login" if raw.get("framework") else SETUP_GUIDE


def _no_character(path: str, found: list) -> dict:
    """--login where no framework runs: the run counts all the same, only nobody got a character."""
    knows = spoken([r for r in found if r.manifest_path])
    if knows:
        ways = [f"fivemforge boot {quote(path)} --framework {name} --login" for name in knows]
        return {"note": "nobody got a character: no framework was started. The code works with " + ", ".join(knows) + "; run it once with each",
                "with_a_framework": ways, "next": ways[0]}
    return {"note": "nobody got a character: this code names no framework (known: ESX, QBCore, Qbox, ox_core, ND_Core). --framework starts one of them, "
            "a setup file brings the players into any other", "next": SETUP_GUIDE}


DRIVE_LIMIT = 20_000_000  # instructions without a Wait: about a second of a server; more is a loop that a caller made endless


def _driving(plan: dict, found: list) -> tuple:
    code = Code(found, plan["resources"])
    return code, drive.plan(code, found)


def driven(a, checked, found: list) -> dict:
    """Runs the resources of a check and puts what happened into its report. Returns what was called and what was not."""
    _, mine, plan = _plan(a.path, getattr(a, "lib", []), getattr(a, "framework", None))
    code, way = _driving(plan, mine)
    raw = simrun.run({"mode": "boot", **_world(plan, set()), "targets": {r.name: True for r in mine}, "players": 1, "run": 3000, "login": bool(plan["framework"]),
                      "drive": way, "limit": DRIVE_LIMIT}, 300)
    drive.report(raw.get("drive") or {}, checked, found)
    left = drive.unknown(code, mine, raw.get("drive") or {})
    return {**({"framework": plan["framework"]} if plan["framework"] else {}), **drive.summary(raw.get("drive") or {}, False),
            **({"not_called_at_all": ", ".join(left)} if left else {}), **({"dependencies_not_found": plan["missing"]} if plan["missing"] else {})}


def _driven(a, raw: dict, found: list, plan: dict, code: Code, lacking: list[dict]) -> dict:
    checked = lint.Report(found, plan["resources"])
    lint.load()
    rows, full = drive.report(raw.get("drive") or {}, checked, found), getattr(a, "full", True)
    repair.identify(rows, {r.name: r.path for r in found})
    rows = rank.judge(rows)
    errors = sum(f["level"] == "error" for f in rows)
    out = {"ok": not errors and not lacking, "says": rank.in_words(rows) if rows else "everything was called and nothing went wrong",
           **({"framework": plan["framework"]} if plan["framework"] else {}), "called": drive.summary(raw.get("drive") or {}, full),
           "findings": [verdict.row(f, len(found) > 1) for f in (rows if full else rows[:10])]}
    if len(rows) > len(out["findings"]):
        out["more"] = f"{len(rows) - len(out['findings'])} more: --full"
    if lacking:
        out["errors"] = lacking
    if plan["missing"]:
        out["dependencies_not_found"] = plan["missing"]
    not_seen = drive.unknown(code, found, raw.get("drive") or {})
    out["not_checked"] = [*([", ".join(not_seen)] if not_seen else []), "maps, models, pictures, sounds, collisions, the look of pages: only the game shows them"]
    where = quote(a.path)
    out["next"] = f"fivemforge check {where} --run" if rows else f"fivemforge check {where}"
    return out


@command("boot", "Start resources offline, join players, let time pass, report errors, warnings and cost, and what never ran", "code",
         args=[arg("path", nargs="?", default=".", help="resource, resources folder or server folder"),
               arg("--players", type=int, default=1, metavar="N"),
               arg("--seconds", type=float, default=10, metavar="S", help="virtual seconds after everyone joined (default 10)"),
               arg("--drive", action="store_true", help="use everything once like a player and once like a cheater: events, callbacks, commands, keys, menus, places; then stop and start it"),
               arg("--login", action="store_true", help="give every player a character first (ESX, QBCore, Qbox, ox_core, ND_Core)"),
               arg("--setup", metavar="FILE", help="Lua file that brings the players into the game of any other framework, before --run"),
               arg("--run", action="append", default=[], metavar="CMD", help="console command to run after the join; repeat it"),
               arg("--type", action="append", default=[], metavar="CMD", help="command the first player types after that, without the slash; repeat it"),
               arg("--log", type=int, default=30, metavar="N", help="last console lines to show"),
               FRAMEWORK_ARG, LIB_ARG, SET_ARG,
               arg("--scripts-only", action="store_true", help="skip pure asset packs and escrowed (.fxap) resources"),
               arg("--full", action="store_true", help="every resource, message and log line, also above 8 KB"),
               arg("--timeout", type=float, default=300, metavar="S")],
         examples=["fivemforge boot resources/[local]/shop", "fivemforge boot . --players 3 --seconds 60", "fivemforge boot . --login --type \"shop 2\"",
                   "fivemforge boot resources/[local]/shop --drive"],
         notes="No game, licence key or database is needed. It proves that scripts load and that what ran, ran without an error: `not_run` counts the "
               "events, callbacks and commands nobody triggered. A server folder runs as its server.cfg says: these resources in this order, with "
               "its convars and permissions. Setup files: fivemforge guide testing-hard-cases. What the game draws needs the game.")
def boot(a) -> dict:
    setup, login = getattr(a, "setup", None), getattr(a, "login", False)  # a caller in code may not know them
    if setup and not Path(setup).is_file():
        raise ForgeError(f"no such setup file: {setup}", "a Lua file with the calls that create and choose a character", next=SETUP_GUIDE)
    root, found, plan = _plan(a.path, a.lib, a.framework, scripts_only=getattr(a, "scripts_only", False))
    if not setup and plan.get("profile_setup"):
        setup = plan["profile_setup"]
        if not Path(setup).is_file():
            raise ForgeError(f'"setup" in .fivemforge.json names {setup}, which is not there', "correct the path, it counts from the folder of that file", next=SETUP_GUIDE)
    framework = plan["framework"]
    bodies = simrun.callback_bodies(found, plan["resources"])
    driving = _driving(plan, found) if getattr(a, "drive", False) else None
    login = login or bool(driving and framework)
    world = _world(plan, {b["resource"] for b in bodies}, getattr(a, "set", []))
    defs = world["resources"]
    raw = simrun.run({"mode": "boot", **world, "targets": {r.name: True for r in found}, "players": a.players,
                      "run": int(a.seconds * 1000), "commands": a.run, "typed": getattr(a, "type", []), "login": login, "coverage": bool(bodies), "bodies": bodies,
                      "setup": {"path": Path(setup).resolve().as_posix(), "name": Path(setup).name} if setup else None,
                      "logLines": a.log, **({"drive": driving[1], "limit": DRIVE_LIMIT} if driving else {})}, a.timeout)
    never = simrun.not_run(raw, bodies, getattr(a, "full", True))
    players, onward = _reached(a.path, raw, bool(setup or login), never)
    lacking = _lacking(plan)
    if driving:
        return _driven(a, raw, found, plan, driving[0], lacking)
    out = {"ok": raw["ok"] and not lacking, **({"framework": framework} if framework else {}), "players": players,
           **({"not_run": never} if never else {}), "resources": raw["resources"]}
    ran = {r["resource"] for r in raw["resources"]}
    if idle := [n for n in plan.get("idle", ()) if n not in ran]:
        out["not_started"] = {"resources": idle, "means": "no line in server.cfg starts them"}
    if borrowed := _borrowed(plan):
        out["not_in_this_server"] = {
            "resources": borrowed,
            "means": "needed here and missing in resources/: the forge ran copies of its own so that the rest could go on, a real server has none",
        }
    if locked := [d["name"] for d in defs if d.get("encrypted")]:
        out["encrypted"] = {"resources": locked, "means": "scripts under the asset escrow were left out: they run only on a server with the buyer's "
                            "key, and what needs them fails here"}
    if skipped := plan.get("skipped_resources"):
        out["skipped_resources"] = {"count": len(skipped), "sample": skipped[:12]}
    idle_names = set(plan.get("idle") or ())
    active_targets = [r for r in found if r.name not in idle_names]
    if scope := _script_scope(active_targets, plan["resources"], full=getattr(a, "full", False), include_attempts=True):
        out["script_scope"] = scope
    if onward:
        out["next"] = onward
    raw["errors"] = lacking + sorted(raw.get("errors") or [], key=lambda e: e.get("kind") != "setup")  # the caller's own file first
    for k in ("errors", "warnings", "unhandled", "defaulted", "commands", "log"):
        if raw.get(k):
            out[k] = raw[k]
    if plan["missing"]:
        out["dependencies_not_found"] = plan["missing"]
        out["next"] = frameworks.missing_hint(plan["missing"]) or "pass --lib <folder that holds them>"
    if login and not raw.get("framework"):
        out.update(_no_character(a.path, found))
    if not getattr(a, "full", True):  # a caller in code that does not know --full gets everything, as before
        _shorten(out, log=a.log <= 30)  # more lines than the default: somebody asked for them
    return out
