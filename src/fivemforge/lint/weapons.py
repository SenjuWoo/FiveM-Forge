"""Weapon metadata: unread files, unknown fields, missing links between the files, clashes. The logic is in weapons/check.py."""
from __future__ import annotations

from . import checker, rule, server_checker

rule("WEAPON-FILE", "error", "a weapon metadata file is not loaded, or loaded as the wrong type",
     "every .meta needs a line in files (so clients download it) and one data_file line with the type that fits its root element")
rule("WEAPON-META", "error", "a value in a weapon metadata file is unknown or malformed",
     "the game's parser ignores fields it does not know and reads bad values as zero, without any message")
rule("WEAPON-LINK", "error", "a weapon names something that is not defined", "ammo types, slots and components are looked up by name; a missing one leaves the weapon unusable")
rule("WEAPON-MODEL", "error", "a weapon model is not registered or not streamed", "a model needs an entry in weaponarchetypes.meta and a .ydr below stream/")
rule("WEAPON-ANIM", "error", "a weapon has no animations", "without an entry in weaponanimations.meta the ped cannot aim or fire it properly")
rule("WEAPON-NAME", "warning", "a weapon's name will cause trouble", "frameworks look for the WEAPON_ prefix; the label comes from AddTextEntry")
rule("WEAPON-VANILLA", "warning", "a vanilla weapon is defined again", "use WEAPONINFO_FILE_PATCH with the whole item for changes to the game's own weapons")
rule("WEAPON-DOUBLE", "error", "two files define the same weapon, component or blob name", "one of them silently wins, or the game crashes while loading")
rule("WEAPON-LIMIT", "warning", "a weapon limit of the game is exceeded", "the game's arrays are fixed; going over crashes clients on join")
rule("WEAPON-BONE", "error", "a weapon model lacks a bone it needs", "hand, muzzle and attachments are placed by bones; `fivemforge weapon check` reads the model")
rule("WEAPON-HEAVY", "warning", "a weapon model or its textures are heavier than the game's own",
     "every player nearby loads it; `fivemforge weapon check` reads the model")
RULES = ("WEAPON-FILE", "WEAPON-META", "WEAPON-LINK", "WEAPON-MODEL", "WEAPON-ANIM", "WEAPON-NAME", "WEAPON-VANILLA", "WEAPON-DOUBLE", "WEAPON-LIMIT", "WEAPON-BONE",
         "WEAPON-HEAVY")


def _seen(run, res) -> dict:
    from ..weapons import check
    store = run.__dict__.setdefault("weapon_files", {})
    if res.name not in store:
        store[res.name] = check.look(res)
    return store[res.name]


def _put(ctx, row) -> None:
    id, file, line, message, fix, *level = row
    ctx.report(id, file, line, message, fix, level[0] if level else None)


@checker
def weapons(ctx):
    seen = _seen(ctx.run, ctx.res)
    if seen["trees"] or seen["found"]:
        from ..weapons import check
        for row in seen["found"] + check.judge(ctx.res, seen, [r for r in ctx.others.values() if r.name != ctx.name]):
            _put(ctx, row)


@server_checker
def clashes(run):
    with_weapons = [r for r in run.resources if _seen(run, r)["trees"]]
    if with_weapons:
        from ..weapons import check
        from . import Ctx
        ctx = {r.name: Ctx(run, r) for r in with_weapons}
        for name, *row in check.across(with_weapons, {r.name: _seen(run, r) for r in with_weapons}, run.edition in ("enhanced", "both")):
            _put(ctx[name], row)
