"""Which resources a run of the engine needs: the framework and libraries a resource works with, its server, and the settings around them."""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import frameworks, simrun
from .resources import find_resources, locate
from .server import changes, quote, startup
from .server.libraries import LIBRARIES
from .util import ForgeError, read_text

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


def _wants_none(r) -> bool:
    own = r.path / ".fivemforge.json"
    try:
        said = json.loads(read_text(own)) if own.is_file() else None
    except ValueError:
        return False
    return isinstance(said, dict) and said.get("framework") == "none"


def _neighbours(root: Path) -> list[Path]:
    """Where the other resources lie: the folder `resources` above, else the one that holds the outermost [category] it stands in."""
    above = [root, *root.parents]
    return [d for d in above if d.name == "resources"][:1] or [d.parent for d in above[1:] if d.name.startswith("[") and d.name.endswith("]")][-1:]


def _alone(found: list, search: list[Path]) -> bool:
    """Neither the resources nor what they depend on has to do with a framework, or they say so themselves: "framework": "none" in .fivemforge.json,
    for a script that asks which one runs and whose specs want none."""
    found = [r for r in found if not _wants_none(r)]
    ordered, _ = simrun.with_dependencies(found, search, [])
    return not any(r.name in CORES or r.name == "ox_inventory" for r in ordered) and not any(
        SPEAKS.search(read_text(p)) for r in found for p in r.path.rglob("*.lua") if "node_modules" not in p.parts)


def profile_of(root: Path) -> tuple[dict, Path | None]:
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


def plan(target: str, libs: list[str], framework: str | None = None, spare: bool = False, scripts_only: bool = False, home: Path | None = None,
          also: list = ()) -> tuple[Path, list, dict]:
    """(root, the resources in question, {"resources", "missing", "framework"} and for one in a server "server", "startup", "lacking", "idle").

    `spare` leaves the framework of the server out when the resource has nothing to do with it: its character screen would move the players
    of a spec that knows nothing about it. `home`: the server it belongs to, when it does not lie in it (an older state in a folder of its own).
    `also`: resources to start with it although nothing asks for them; one of the same name that lies nearer is taken instead."""
    root, found = locate(target)
    framework = "" if framework == "none" else framework
    profile, profile_dir = profile_of(root)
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
        root, found, out = plan(target, libs, "", scripts_only=scripts_only, home=home, also=also)
        return root, found, {**out, "spared": wanted}
    if not framework and wanted and not frameworks.probe(wanted)["ready"]:
        lacking, wanted = frameworks.core(wanted)[:1], None
    server = home or startup.server_of(root)
    search = [Path(x) for x in libs] + ([server / "resources"] if server else _neighbours(root))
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
                return plan(target, libs, core, spare, scripts_only, home, also)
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


def world(plan: dict, covered: set[str], convars: list[str] = ()) -> dict:
    """What the engine needs to know to build the server of this plan."""
    framework, whole, at = plan["framework"], plan.get("whole"), plan.get("startup")
    given = at.convars() if at and not whole else {"set": {}, "setr": {}}
    return {"resources": _defs(plan, covered), "shims": shims(), "schema": frameworks.schema(framework),
            "replicated": {**({} if whole else frameworks.convars(framework)), **given["setr"]}, "convars": {**given["set"], **pairs(convars)},
            "sqlFiles": simrun.sql_files(plan["resources"], framework, others=not plan.get("server")),
            **({"startup": at.lines} if whole else {})}


def borrowed(plan: dict) -> list[str]:
    """Resources that came from the forge's own library sets although the resource stands in a server, which needs them too."""
    if not plan.get("server"):
        return []
    return sorted(r.name for r in plan["resources"] if frameworks.root() in r.path.parents)


def lacking(plan: dict) -> list[dict]:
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


def shims() -> list[str]:
    return sorted(p.stem for p in (simrun.SIM / "shims").glob("*.lua"))
