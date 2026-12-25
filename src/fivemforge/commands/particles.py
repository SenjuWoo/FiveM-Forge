"""particle: finds effects of the game, writes the code that shows them to everyone near, and copies effects under a new name."""
from __future__ import annotations

from pathlib import Path

from .. import particles, reload
from ..registry import arg, command
from ..util import ForgeError, clip, write_text

ACTIONS = {
    "play": "an effect for some words, and the code that shows it to everyone near: play firework",
    "info": "which effects a .ypt has, whether they end by themselves and what can be changed while they run",
    "copy": "one effect as an own file with another size, length or loop: copy scr_paletoscore.ypt --effect cs_paleto_blowtorch --name me_torch --out resources/my_fx",
}


@command("particle", "Particle effects: " + ", ".join(ACTIONS), "assets",
         args=[arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
               arg("what", nargs="*", metavar="WORDS|FILE", help="play: words, or a dictionary and an effect; info, copy: a .ypt"),
               arg("--effect", metavar="NAME", help="copy: which effect of the file"),
               arg("--name", metavar="NAME", help="copy: the new name, for the file and for the effect; unique on the server, so begin with your name: me_torch"),
               arg("--out", metavar="DIR", help="copy: the resource; the file goes to its stream folder"),
               arg("--scale", type=float, default=1.0, metavar="X", help="copy: size (1)"),
               arg("--endless", action="store_true", help="copy: it runs until it is stopped"),
               arg("--once", action="store_true", help="copy: it ends by itself"),
               arg("--seconds", type=float, metavar="S", help="copy: how long one run lasts"),
               arg("--force", action="store_true", help="copy: replace the file the resource already has"),
               arg("--limit", type=int, default=15, metavar="N", help="rows to print (15)")],
         examples=["fivemforge particle play firework", "fivemforge particle play smoke fire", "fivemforge particle play core ent_amb_torch_fire", "fivemforge particle info scr_paletoscore.ypt"],
         notes="Whether an effect ends by itself was read from all effect files of the game: an endless one needs a looped call, whose handle stops it. "
               "Vanilla .ypt files come from your own game: fivemforge asset rpf")
def particle(a) -> dict:
    if not a.what:
        raise ForgeError(f"particle {a.action} needs {'words' if a.action == 'play' else 'a .ypt file'}", ACTIONS[a.action], next="fivemforge particle --help")
    return {"play": _play, "info": _info, "copy": _copy}[a.action](a)


def _play(a) -> dict:
    found = particles.find(a.what)
    if not found:
        raise ForgeError(f"no effect for {' '.join(a.what)!r}", "names are English and short: smoke, fire, spark, water, blood, dust, exp, flare; one word finds more than two")
    d, e, row = found[0]
    out = {"ok": True, **particles.describe(d, e, row), "code": particles.lua(d, e, row)}
    if row[0] and row[3]:
        out["change_while_it_runs"] = f"SetParticleFxLoopedEvolution(handle, '{row[3][0]}', 0.5, false) -- 0.0 to 1.0"
    if len(found) > 1:
        more = clip([f"{x} {y}" + (" (endless)" if r[0] else "") for x, y, r in found[1:]], a.limit, "add a word, or --limit 100")
        out["others"] = more.pop("items")
        out.update(more)
    out["not_tested"] = "how it looks: no offline tool shows particles; try it on a server"
    out["next"] = "fivemforge guide particles"
    return out


def _info(a) -> dict:
    path = Path(a.what[0])
    rows = clip([particles.describe(path.stem, e, r) for e, r in particles.read(path).items()], a.limit, "--limit 100")
    for r in rows["items"]:
        r.pop("dict")
    return {"ok": True, "dict": path.stem, "effects": rows.pop("items"), **rows}


def _copy(a) -> dict:
    for option, value in (("--effect", a.effect), ("--name", a.name), ("--out", a.out)):
        if not value:
            raise ForgeError(f"copy needs {option}", "for example: --effect cs_paleto_blowtorch --name me_torch --out resources/my_fx", next=f"fivemforge particle info {a.what[0]}")
    if not particles.good_name(a.name):
        raise ForgeError(f"{a.name!r} is no good name", "4 to 40 lower-case letters, digits and _, for example me_torch")
    if a.name in particles.effects():
        raise ForgeError(f"the game has a file {a.name}.ypt itself; yours would replace it", "begin the name with your own, for example me_torch")
    if a.endless and a.once:
        raise ForgeError("--endless and --once exclude each other", "leave one away")
    if not 0.01 <= a.scale <= 100 or a.seconds is not None and not 0 < a.seconds <= 600:
        raise ForgeError("--scale goes from 0.01 to 100, --seconds from above 0 to 600", "leave them away to keep what the effect has")
    target = Path(a.out) / "stream" / f"{a.name}.ypt"
    if target.exists() and not a.force:
        raise ForgeError(f"{target.name} is there already", "--force replaces it")
    made = particles.copy(Path(a.what[0]), a.effect, a.name, target, a.scale, True if a.endless else False if a.once else None, a.seconds)
    manifest = Path(a.out) / "fxmanifest.lua"
    if not manifest.exists():
        write_text(manifest, "fx_version 'cerulean'\ngame 'gta5'\n\ndescription 'Particle effects'\nversion '1.0.0'\n")
    others = [e for e in made["effects"] if e != a.name]
    return {"ok": True, "file": str(target), **particles.describe(a.name, a.name, made["row"]), "code": particles.lua(a.name, a.name, made["row"]),
            **({"started_by_it": others} if others else {}), "pictures_from_the_game": made["from_core"],
            "not_tested": "only that the file reads back; look at it on a server before you ship it", **reload.note("model"),
            "next": f"fivemforge check {a.out}"}
