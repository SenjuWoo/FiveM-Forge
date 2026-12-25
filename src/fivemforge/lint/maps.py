"""Rules for maps, interiors and collision. The work is done in maps/check.py and maps/merge.py, which `fivemforge map check` uses too."""
from __future__ import annotations

from ..maps import check, merge
from . import Ctx, checker, rule, server_checker

for _id, (_level, _summary, _why) in check.RULES.items():
    rule(_id, _level, _summary, _why)
rule("MAP-CONFLICT", "warning", "Two resources get in each other's way on the map",
     "The game keeps one file per name, so the changes of the other resource are gone; which one wins can differ between players.")

_KINDS = (".ymap", ".ytyp", ".ybn", ".ymf")


def _load(run, res) -> check.Loaded | None:
    """The map files of a resource, read once per run."""
    store = run.__dict__.setdefault("_maps", {})
    if res.path not in store:
        named = {e.extra for e in res.manifest.meta.get("data_file", []) if isinstance(e.extra, str)}
        paths = [f for f in res.files if f.lower().endswith(_KINDS) and (f.lower().startswith("stream/") or f in named)]
        models = [f for f in res.files if f.startswith("stream/") and f.lower().endswith((".ydr", ".ydd", ".yft"))]  # only their names count
        found = check.load(check.sort(res.path / f for f in [*paths, *models]), res.path) if paths else None
        store[res.path] = found if found and (found.maps or found.types or found.bounds or found.findings) else None
    return store[res.path]


@checker
def maps(ctx):
    entries = ctx.manifest.meta.get("data_file", [])
    proxies = any(e.value == "INTERIOR_PROXY_ORDER_FILE" for e in entries)
    files = _load(ctx.run, ctx.res)
    if files is None:
        if proxies:
            ctx.report("MAP-PROXY", ctx.manifest.path.name, 0, "", "remove the line and the file")
        return
    asked = [str(e.extra) for e in entries if e.value == "DLC_ITYP_REQUEST" and e.extra]
    for f in [*check.check(files), *check.manifest(files, bool(ctx.manifest.values("this_is_a_map")), asked, proxies),
              *(check.enhanced(files) if ctx.enhanced else ())]:
        ctx.report(f.rule, f.file, 0, f.message, f.fix)


@server_checker
def together(run):
    loaded = {r: x for r in run.others.values() if (x := _load(run, r))}
    names = {h for x in loaded.values() for h in x.names}
    mine = {r.path: r for r in run.resources}
    for r, x in loaded.items():
        if r.path in mine:
            for f in check.missing_models(x, names):
                Ctx(run, r).report(f.rule, f.file, 0, f.message, f.fix)
    by_name = {r.name: r for r in loaded}
    for c in merge.conflicts({r.name: x for r, x in loaded.items()}):
        first = next((w for w in c["in"] if by_name[w.split("/", 1)[0]].path in mine), None)
        if first:
            name, file = first.split("/", 1)
            Ctx(run, by_name[name]).report("MAP-CONFLICT", file, 0,
                                           f"{c['kind']}: {c['what']}, also in {', '.join(w for w in c['in'] if w != first)}; {c['effect']}",
                                           c["fix"])
