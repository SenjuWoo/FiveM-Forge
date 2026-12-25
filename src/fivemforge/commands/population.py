"""population: ambient traffic and pedestrians by zone and hour, add-on cars in traffic, scenario points."""

from __future__ import annotations

from pathlib import Path

from .. import lint, population, reload
from ..assets import quoted
from ..registry import arg, command
from ..resources import Resource
from ..util import ForgeError


@command(
    "population",
    "Traffic and pedestrians: which zone uses what, add-on cars in traffic, fewer or other ones per zone and hour, scenario points",
    "assets",
    args=[
        arg("action", nargs="?", default="info", help="info or build"),
        arg("what", nargs="?", help="info: a zone, a schedule, a group or a model; build: the resource with population.json"),
        arg("--from", dest="source", metavar="FOLDER", help="extracted files of the game, when GTA V Legacy is not on this PC"),
    ],
    examples=[
        "fivemforge population info DAVIS",
        "fivemforge population info veh_rich",
        "fivemforge population info sultan",
        "fivemforge population build resources/abc_traffic",
    ],
    notes="A resource to start from: fivemforge new population <name>. The files of the installed game are only read; the changed copies go "
    "into your resource. What needs no file at all: fivemforge guide population",
)
def population_(a) -> dict:
    if a.action == "build":
        if not a.what:
            raise ForgeError("build needs the resource", "the folder with population.json", next="fivemforge new population <name>")
        return _build(Path(a.what), a.source)
    if a.action == "info":
        return _info(a.what, a.source)
    if a.what:
        raise ForgeError(f"no action {a.action!r}", "info or build", next="fivemforge population --help")
    return _info(a.action, a.source)  # `population DAVIS`


def _build(path: Path, given: str | None) -> dict:
    out = population.build(path, given)
    root = Path(out["resource"])
    rows = [f for f in lint.run([Resource(root)]).findings if f["rule"].startswith(("POP-", "SCENARIO-")) and f["level"] != "info"]
    groups = out.get("groups", {})
    if len(groups) > 25:
        out["groups"] = dict(list(groups.items())[:25]) | {"more": len(groups) - 25}
    kinds = ["population"] if set(out["files"]) - {"data/popgroups.xml", "client/popgroups.lua"} else ["script"]
    return {
        "ok": not any(f["level"] == "error" for f in rows),
        **out,
        "read_back": [{k: f[k] for k in ("rule", "file", "line", "message") if f.get(k)} for f in rows[:10]] or "no findings",
        **reload.note(*kinds),
        "not_tested": "in the game: what drives and walks there",
        "next": f"fivemforge check {quoted(out['resource'])}",
    }


def _game(given: str | None):
    """The game's files, or None when there is no game on this PC."""
    try:
        return population.source(given)
    except ForgeError:
        if given:
            raise
        return None


def _info(word: str | None, given: str | None) -> dict:
    known = population.known()
    if not word:
        return {
            "vehicle_groups": ", ".join(g for g in known["vehicle_groups"] if not g.endswith("_mp")),
            "twins": "online schedules use <group>_mp; build changes both",
            "ped_groups": ", ".join(known["ped_groups"][:40]) + ", ...",
            "zones": " ".join(known["zones"]),
            "schedules": " ".join(known["schedules"]),
            "next": "fivemforge population info DAVIS",
        }
    game = _game(given)
    less = (
        {}
        if game
        else {"note": "without GTA V Legacy on this PC only the names; --from <folder> takes extracted files", "from": f"build {known['build']}"}
    )
    zone = population.zone(word, game)
    if zone:
        return {**zone, **less, "next": "put it into population.json of a resource: fivemforge new population abc_traffic"}
    name = next((s for s in known["schedules"] if s.lower() == word.lower()), None)
    if name:
        return {
            "schedule": name,
            "zones": sorted(z for z, s in known["zones"].items() if name in s),
            **(population.schedule(name, game) if game else {}),
            **less,
        }
    for side in population.SIDES:
        if word.lower() in known[f"{side[:-1]}_groups"]:
            item = game and game.side(side)[word.lower()]
            return {
                "group": word.lower(),
                "of": side,
                **(
                    {"models": " ".join(sorted(m.findtext("Name").lower() for m in item.find("models"))), "flags": item.findtext("flags")}
                    if game
                    else {}
                ),
                **less,
                "population_json": {side: {"add": {word.lower().removesuffix("_mp"): ["<your model>"]}}},
            }
    side = next((s for s in population.SIDES if population.is_model(word, s)), None)
    if side:
        groups = population.with_model(word, game) if game else None
        return {
            "model": word.lower(),
            "of": side,
            **({"groups": groups or "none: it never comes by itself"} if game else {}),
            **less,
            "population_json": {side: {"remove": [word.lower()]} if groups else {"add": {"<group>": [word.lower()]}}},
        }
    every = [*known["zones"], *known["schedules"], *known["vehicle_groups"], *known["ped_groups"], *known["vehicles"], *known["peds"]]
    raise ForgeError(
        f"no zone, schedule, group or model of the game called {word!r}",
        population._close(word, every) or "zones are the codes of GetNameOfZone",
        next="fivemforge population info",
    )
