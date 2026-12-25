"""Clothing, tattoos and peds: names, counts, metadata and clashes. Models and textures are opened by `clothing check`, `tattoo check`
and `ped check`."""

from __future__ import annotations

from ..clothing.rules import RULES
from . import Ctx, checker, rule, server_checker

for _id, _texts in RULES.items():
    rule(_id, *_texts)


def _packs(run, res):
    """Found of a resource that streams clothing, read once per run."""
    store = run.__dict__.setdefault("clothing_packs", {})
    if res.name not in store:
        store[res.name] = None
        if any(f.lower().endswith((".ydd", ".ymt")) and f.startswith(("stream/", "stream_enhanced/")) for f in res.files):
            from ..clothing import pack

            store[res.name] = pack.read(res.path, edition=run.edition)
    return store[res.name]


def _others(run, res) -> list:
    """The other packs of the server, also those that only lie next to the checked ones."""
    from ..vehicles.fleet import surroundings

    if "clothing_around" not in run.__dict__:
        run.clothing_around = [*run.resources, *surroundings(run.resources)]
    return [(r, found) for r in run.clothing_around if r.path != res.path and (found := _packs(run, r))]


@checker
def clothing(ctx):
    found = _packs(ctx.run, ctx.res)
    if found and (found.collections or found.replacements or found.unused):
        from ..clothing import check

        rows = check.structure(found, ctx.res, ctx.enhanced)
        if any(f["rule"] in ("CLOTH-MISSING", "CLOTH-REGISTER", "CLOTH-ALTERNATE") for f in rows):  # the rest may lie in another resource
            rows = check.structure(found, ctx.res, ctx.enhanced, check.around(_others(ctx.run, ctx.res), found))
        for f in check.grouped(rows + check.editions(ctx.res.path, deep=False)):
            ctx.report(
                f["rule"], f["file"], 0, f["message"] + (f" ({f['files']} files like this)" if "files" in f else ""), f.get("fix", ""), f["level"]
            )


def _people(run, res, kind: str) -> tuple[list, list]:
    """Findings of a tattoo or ped resource and the overlay collections or models it adds, read once per run."""
    store = run.__dict__.setdefault("people", {})
    if (res.name, kind) not in store:
        enhanced = run.edition in ("enhanced", "both")
        store[res.name, kind] = [], []
        if kind == "ped" and any(f.lower().endswith((".yft", "peds.meta")) for f in res.files):
            from ..clothing import peds

            store[res.name, kind] = peds.check(res, enhanced)
        if kind == "tattoo" and any(f.lower().endswith(".xml") for f in res.files):
            from ..clothing import tattoo

            store[res.name, kind] = tattoo.check(res, enhanced)
    return store[res.name, kind]


@checker
def people(ctx):
    rows = [f for kind in ("tattoo", "ped") for f in _people(ctx.run, ctx.res, kind)[0]]
    if rows:
        from ..clothing import check

        for f in check.grouped(rows):
            ctx.report(f["rule"], f["file"], 0, f["message"] + (f" ({f['files']} like this)" if "files" in f else ""), f.get("fix", ""), f["level"])


@server_checker
def twice(run):
    for kind, code, what in (("tattoo", "TATTOO-TWICE", "tattoo collection"), ("ped", "PED-TWICE", "ped")):
        owner = {}
        for r in run.resources:
            for name in _people(run, r, kind)[1]:
                first = owner.setdefault(name.lower(), r.name)
                if first != r.name:
                    Ctx(run, r).report(code, "", 0, f"{first} has the {what} {name} too", "keep one of them, or give one another name")


@server_checker
def clashes(run):
    packs = [(r.name, c) for r in run.resources if (found := _packs(run, r)) for c in found.collections]
    if len(packs) > 1:
        from ..clothing import check

        ctx = {r.name: Ctx(run, r) for r in run.resources}
        for name, f in check.collisions(packs):
            ctx[name].report(f["rule"], f["file"], 0, f["message"], f.get("fix", ""), f["level"])
