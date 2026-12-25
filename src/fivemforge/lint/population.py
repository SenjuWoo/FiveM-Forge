"""Population files: popgroups, popcycle, scenario manifests. What is right in them is known in ../population.py."""

from __future__ import annotations

import re
from pathlib import Path

from .. import luaparse as lp
from .. import population
from ..util import read_text
from . import Ctx, checker, rule, server_checker

rule(
    "POP-GROUPS",
    "error",
    "a popgroups.xml is not what the game expects",
    "OverridePopGroups replaces the whole list: with a gap or an unresolved name streets stay empty",
)
rule("POP-MODEL", "warning", "a model for ambient traffic or pedestrians does not exist", "the group then has a car or ped nobody can load")
rule("POP-CYCLE", "error", "a popcycle.dat has a wrong row, group or sum", "clients crash while loading a bad one, in CPopulationDataFileMounter")
rule(
    "POP-OVERRIDE",
    "warning",
    "OverridePopGroups names a file clients do not get, or is never taken back",
    "the file needs a `file` line; without OverridePopGroups(nil) the list stays after the resource stopped",
)
rule(
    "SCENARIO-MANIFEST",
    "error",
    "scenario points that crash clients or never show up",
    "sp_manifest.ymt replaces the list of all scenario regions of the map, so there is one for the whole server",
)

MANIFESTS = ("SCENARIO_POINTS_OVERRIDE_PSO_FILE", "SCENARIO_POINTS_OVERRIDE_FILE")


def _data_files(res, *types: str) -> list:
    return [e for e in res.manifest.meta.get("data_file", []) if e.value.upper() in types and isinstance(e.extra, str)]


@checker
def groups_and_cycle(ctx):
    res, groups = ctx.res, None
    for f in ctx.lua:
        calls = list(f.calls("OverridePopGroups"))
        for call in calls:
            path = lp.constant(call.args[0]) if call.args else None
            if not isinstance(path, str) or path.startswith("@"):
                continue
            path = path.replace("\\", "/").removeprefix("./")
            if path not in res.client_files():
                there = path in res.files
                ctx.report(
                    "POP-OVERRIDE",
                    f.rel,
                    call.line,
                    f"{path} is not in {'`files`' if there else 'this resource'}",
                    f"file '{path}'" if there else "fivemforge population build <resource> writes it",
                    "error",
                )
            if path in res.files and path.endswith(".xml"):
                text = read_text(res.path / path)
                groups = re.findall(r"<Item>\s*<Name>([^<]+)</Name>\s*<models", text)
                own = {Path(s).stem.lower() for s in res.files if s.startswith("stream/") and s.endswith((".yft", ".ydd"))}
                for id, line, message, fix, level in population.judge_groups(text, own):
                    ctx.report(id, path, line, message, fix, level)
        if calls and not any(c.args and c.args[0].k == "Nil" for c in calls):
            ctx.report("POP-OVERRIDE", f.rel, calls[0].line, "the game's list is never given back", "OverridePopGroups(nil) in onResourceStop")
    for path in (p for e in _data_files(res, "POPSCHED_FILE") for p in res.expand(e.extra)):
        for id, line, message, fix, level in population.judge_cycle(read_text(res.path / path), groups):
            ctx.report(id, path, line, message, fix, level)


@checker
def scenario_points(ctx):
    res = ctx.res
    entries = _data_files(res, *MANIFESTS)
    for e in entries:
        if ctx.edition != "legacy":
            ctx.report(
                "SCENARIO-MANIFEST",
                "fxmanifest.lua",
                e.line,
                "on Enhanced a resource with this data_file crashes everybody who joins (reported, open)",
                "keep it off Enhanced servers, or make the people with a script: fivemforge guide npcs",
            )
        for path in res.expand(e.extra):
            _manifest(ctx, path)
    if entries:
        for path in sorted(f for f in res.client_files() if f.startswith("stream/") and f.endswith(".ymt")):
            ctx.report("SCENARIO-MANIFEST", path, 0, "a region that is also in `files` loses its points", "leave it in stream/ only")


def _manifest(ctx, path: str) -> None:
    res, raw = ctx.res, (ctx.res.path / path).read_bytes()
    if raw[:4] == b"RSC7":
        ctx.report(
            "SCENARIO-MANIFEST",
            path,
            0,
            "this is a region, not the manifest: all scenario points of the map vanish",
            "the region goes into stream/, sp_manifest.ymt into this line",
        )
    for folder, name in {(a.decode(), b.decode()) for a, b in re.findall(rb"compcache:/([\w\-\[\]]+)/(\w+)", raw)}:
        if folder != res.name:
            ctx.report(
                "SCENARIO-MANIFEST",
                path,
                0,
                f"it looks for the region {name} in a resource {folder}, this one is {res.name}",
                "after renaming build it again: fivemforge population build <resource>",
            )
        elif not any(f.startswith("stream/") and f.rsplit("/", 1)[-1] == f"{name}.ymt" for f in res.files):
            ctx.report(
                "SCENARIO-MANIFEST",
                path,
                0,
                f"the region {name} is not in stream/: clients crash while joining",
                f"add stream/{name}.ymt, or take the region out",
            )


@server_checker
def one_manifest(run):
    have = [(r, e) for r in run.resources for e in _data_files(r, *MANIFESTS)]
    for res, e in have[1:]:
        Ctx(run, res).report(
            "SCENARIO-MANIFEST",
            "fxmanifest.lua",
            e.line,
            f"{have[0][0].name} sets the scenario manifest as well, and only one counts",
            "one manifest with the regions of both",
        )
