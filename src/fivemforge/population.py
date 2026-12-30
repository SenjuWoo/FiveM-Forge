"""Traffic, pedestrians, zones and scenario points: the files of the installed game, changed the way population.json says.

    population.build(Path("abc_traffic"))            # population.json -> popgroups, popcycle, zonebind, scenario points, manifest lines
    population.zone("DAVIS", game)                   # which schedule a zone uses, who shares it, how much is out at which hour
    population.judge_groups(text, own)               # [(rule, line, message, fix, level)] of a popgroups.xml; judge_cycle of a popcycle.dat

The files, and how they hang together:
    popzone.ipl   boxes on the map, each with a name (Z_DAV1) and the zone it belongs to (DAVIS)
    zonebind.ymt  box -> schedule, one for story mode and one for online
    popcycle.dat  schedule -> 12 rows, one per two hours: how many peds and cars, and which groups with how many percent
    popgroups.ymt group -> models
Scenario points (somebody sits on this wall) are separate: region files, listed with their bounds in sp_manifest.ymt.

The game's files come from the installation or from a folder with extracted ones, and the result goes into the person's own resource. The forge
ships names only (knowledge/data/population.json).
"""

from __future__ import annotations

import difflib
import math
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from functools import cached_property, lru_cache
from pathlib import Path

from . import data, rage, vanilla
from .util import KNOWLEDGE, ForgeError, home, joaat, load_json, plain_comments, read_text, replace_retry, write_text

SPEC = "population.json"
PARTS = ("vehicles", "peds", "schedules", "zones", "points")
FILES = {
    "popgroups": "x64/levels/gta5/popgroups.ymt",
    "zonebind": "x64/levels/gta5/zonebind.ymt",
    "sp_manifest": "x64/levels/gta5/sp_manifest.ymt",
    "popcycle": "common/data/levels/gta5/popcycle.dat",
    "popzone": "common/data/levels/gta5/popzone.ipl",
}
SIDES = {"peds": "pedGroups", "vehicles": "vehGroups"}
FLAGS = {f"POPGROUP_{x}" for x in ("AMBIENT", "SCENARIO", "IS_GANG", "AERIAL", "AQUATIC", "WILDLIFE", "IN_VEHICLE", "NETWORK_COMMON")}
# what a schedule may change, and the columns of popcycle.dat behind it
NUMBERS = {"peds": (0,), "scenario": (1,), "cars": (2,), "parked": (3, 4), "police_cars": (5,), "police_peds": (6,)}
COLUMNS, HOURS = 10, 12
MOST_NEW = 10  # schedules beyond the game's own: crashes are reported from 15 to 20 on (citizenfx issue 2921)
FREEWAY = "NET_FREEWAY"  # crosses most zones as boxes of its own
XML = '<?xml version="1.0" encoding="UTF-8"?>\n'
BEGIN, END = "-- written by `fivemforge population build`", "-- end of what it wrote"
LUA = """-- Written by `fivemforge population build`: change population.json instead.
-- Documented for FiveM on GTA V Legacy. On GTA V Enhanced nobody has checked that this call replaces the list.
CreateThread(function()
    OverridePopGroups('data/popgroups.xml')
end)

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then
        OverridePopGroups(nil)
    end
end)
"""


@lru_cache(maxsize=1)
def known() -> dict:
    return load_json(KNOWLEDGE / "data" / "population.json")


def is_model(name: str, side: str) -> bool:
    """side: vehicles or peds. The names the forge ships, then the index and the tables, whatever this PC has."""
    from .vehicles import data as cars

    name = name.lower()
    return (
        name in known()[side]
        or side == "vehicles" and name in cars.base()["variations"]
        or vanilla.has(side[:-1], name)
        or (side in data.available() and any(str(r[0]).lower() == name for r in data.table(side).rows))
    )


def _close(word: str, names, n: int = 3) -> str:
    """A hint with the nearest of the names, spelled as they are."""
    spelled = {x.lower(): x for x in names}
    near = difflib.get_close_matches(str(word).lower(), spelled, n, 0.6)
    return f"did you mean {', '.join(spelled[x] for x in near)}?" if near else ""


def _odd(row: dict, keys) -> str | None:
    return next((k for k in row if k not in keys), None)


# ---- the game's files ----------------------------------------------------------------------------------------------------------------------


def _hash(text: str) -> int:
    return int(text[5:], 16) if re.fullmatch(r"hash_[0-9A-Fa-f]{8}", text) else joaat(text)


class Game:
    """The population files of one build. `folder` holds them as they come out of update.rpf, as .ymt or converted to XML."""

    def __init__(self, folder: Path, build: int = 0):
        self.folder, self.build = Path(folder), build

    def file(self, stem: str) -> Path:
        """XML of a .ymt, or the text file itself."""
        found = {p.name.lower(): p for p in sorted(self.folder.rglob(f"{stem}*")) if p.is_file()}
        end = Path(FILES[stem]).suffix
        path = next((found[n] for n in (f"{stem}.ymt.pso.xml", f"{stem}.ymt.xml", f"{stem}.xml", f"{stem}{end}") if n in found), None)
        if not path:
            raise ForgeError(f"no {stem}{end} in {self.folder}", f"it lies in update/update.rpf under {FILES[stem]}")
        if path.suffix.lower() != ".ymt":
            return path
        s = path.stat()
        made = home() / "cache" / "population" / f"{stem}-{s.st_size:x}-{s.st_mtime_ns:x}.xml"
        if not made.is_file():
            rage.to_xml(path, made)
        return made

    def tree(self, stem: str, root: str) -> ET.Element:
        path = self.file(stem)
        try:
            tree = ET.parse(path).getroot()
        except ET.ParseError as e:
            raise ForgeError(f"{path.name}: {e}", "extract the file again") from None
        if tree.tag != root:
            raise ForgeError(f"{path.name} begins with <{tree.tag}>, expected <{root}>", "extract the file again")
        return tree

    @cached_property
    def cycle(self) -> "Cycle":
        return Cycle(read_text(self.file("popcycle")))

    @cached_property
    def names(self) -> dict[int, str]:
        """joaat -> name, for what the converted files hold as hash_XXXXXXXX. Schedules last: their spelling is shown."""
        k, schedules = known(), self.cycle.schedules
        used = (g for rows in schedules.values() for r in rows for g in (*r.peds, *r.cars))
        return {joaat(n): n for n in (*used, *k["ped_groups"], *k["vehicle_groups"], *k["peds"], *k["vehicles"], *schedules)}

    def name(self, text: str | None) -> str:
        """The name behind a hash_, else the text."""
        text = text or ""
        return self.names.get(_hash(text)) or (next((r["name"] for r in vanilla.names(_hash(text))), text) if text.startswith("hash_") else text)

    @cached_property
    def groups(self) -> ET.Element:
        tree = self.tree("popgroups", "CPopGroupList")
        for n in tree.iter("Name"):
            n.text = self.name(n.text)
        return tree

    def side(self, side: str) -> dict[str, ET.Element]:
        """Group name in lower case -> its element, for peds or vehicles."""
        return {i.findtext("Name").lower(): i for i in self.groups.find(SIDES[side])}

    @cached_property
    def zones(self) -> dict[str, list[str]]:
        """Zone (DAVIS) -> its boxes (Z_DAV1 ...)."""
        out: dict[str, list[str]] = {}
        for line in read_text(self.file("popzone")).splitlines():
            row = [c.strip() for c in line.split(",")]
            if len(row) >= 8:
                out.setdefault(row[7].upper(), []).append(row[0])
        return out

    @cached_property
    def binds(self) -> ET.Element:
        return self.tree("zonebind", "CPopZoneData")

    @cached_property
    def boxes(self) -> dict[int, ET.Element]:
        return {_hash(i.findtext("zoneName")): i for i in self.binds.find("zones")}

    def boxes_of(self, zone: str) -> list[ET.Element]:
        return [self.boxes[joaat(b)] for b in self.zones.get(zone.upper(), ()) if joaat(b) in self.boxes]

    def schedules_of(self, zone: str) -> list[str]:
        """The online schedules of a zone, the one of most boxes first."""
        return [s for s, _ in Counter(self.name(b.findtext("mpName")) for b in self.boxes_of(zone)).most_common()]


def source(given: str | None = None) -> Game:
    """The files from a folder, or from the installed game: taken out once per build, into the cache."""
    if given:
        if not Path(given).is_dir():
            raise ForgeError(
                f"no folder {given}", "--from takes the folder with popgroups.ymt, popcycle.dat, zonebind.ymt, popzone.ipl and sp_manifest.ymt"
            )
        return Game(Path(given))
    game = vanilla.folder()
    archive = game / "update" / "update.rpf"
    folder = home() / "cache" / "population" / f"{archive.stat().st_size:x}-{int(archive.stat().st_mtime):x}"
    if not folder.is_dir():
        part = folder.with_name(folder.name + ".part")
        shutil.rmtree(part, ignore_errors=True)
        part.parent.mkdir(parents=True, exist_ok=True)
        rage.extract_archive(archive, part, "|".join(FILES.values()), xml=True)
        replace_retry(part, folder, 20)
    return Game(folder, vanilla.game_build(game))


# ---- popcycle.dat --------------------------------------------------------------------------------------------------------------------------


class Row:
    """One line of a schedule: ten numbers, then `peds <group> <percent> ... cars <group> <percent> ...`."""

    def __init__(self, line: int, text: str):
        self.line, self.problem = line, ""
        self.numbers, self.peds, self.cars = [], {}, {}
        words = text.split()
        low = [w.lower() for w in words]
        try:
            p, c = low.index("peds"), low.index("cars")
            self.numbers = [int(w) for w in words[:p]]
            for part, target in ((words[p + 1 : c], self.peds), (words[c + 1 :], self.cars)):
                for group, percent in zip(part[::2], part[1::2], strict=True):
                    target[group] = target.get(group, 0) + int(percent)
        except ValueError:
            self.problem = "not `<10 numbers> peds <group> <percent> ... cars <group> <percent> ...`"
        if not self.problem and len(self.numbers) != COLUMNS:
            self.problem = f"{len(self.numbers)} numbers before `peds`, the game reads {COLUMNS}"

    def __str__(self) -> str:
        peds, cars = (" ".join(f" {g} {n:02d}" for g, n in part.items()) for part in (self.peds, self.cars))
        return "      " + "  ".join(f"{n:4d}" for n in self.numbers) + f"   peds {peds}  cars {cars}"


class Cycle:
    def __init__(self, text: str):
        self.lines = text.replace("\r\n", "\n").split("\n")
        self.schedules: dict[str, list[Row]] = {}
        self.problems: list[tuple[int, str]] = []
        name = None  # None: outside of a schedule, "": its name comes next
        for n, line in enumerate(self.lines, 1):
            word = line.split("//")[0].strip()
            if not word:
                continue
            if word.upper() == "POP_SCHEDULE:":
                if name is not None:
                    self.problems.append((n, "the schedule before this one has no END_POP_SCHEDULE"))
                name = ""
            elif word.upper() == "END_POP_SCHEDULE":
                name = None
            elif name == "":
                name = word
                if self.find(name):
                    self.problems.append((n, f"a second schedule {name}"))
                self.schedules[name] = []
            elif name is None:
                self.problems.append((n, f"text outside of a schedule: {word[:40]}"))
            else:
                self.schedules[name].append(Row(n, word))
        if name is not None:
            self.problems.append((len(self.lines), "the last schedule has no END_POP_SCHEDULE"))

    def find(self, name) -> str | None:
        return next((s for s in self.schedules if s.lower() == str(name).lower()), None)

    def text(self, changed, new) -> str:
        """Only the rows of changed schedules are written anew; new ones follow at the end."""
        lines = list(self.lines)
        for row in (r for name in changed for r in self.schedules[name]):
            lines[row.line - 1] = str(row)
        while lines and not lines[-1].strip():
            lines.pop()
        for name in new:
            lines += ["", "POP_SCHEDULE:", name, *map(str, self.schedules[name]), "END_POP_SCHEDULE"]
        return "\n".join(lines) + "\n"


# ---- judging files -------------------------------------------------------------------------------------------------------------------------


def judge_cycle(text: str, groups=None) -> list[tuple]:
    """groups: the names in a popgroups file that replaces the game's; None: the game's own."""
    cycle, out = Cycle(text), []
    names = {*known()["ped_groups"], *known()["vehicle_groups"]} if groups is None else {g.lower() for g in groups}
    for line, message in cycle.problems:
        out.append(("POP-CYCLE", line, message, "POP_SCHEDULE:, the name, 12 rows, END_POP_SCHEDULE", "error"))
    if not cycle.schedules:
        return [("POP-CYCLE", 1, "no schedule in it", "change the game's popcycle.dat: fivemforge guide population", "error")]
    unknown: dict[str, int] = {}
    for name, rows in cycle.schedules.items():
        if len(rows) != HOURS:
            out.append(
                (
                    "POP-CYCLE",
                    rows[0].line if rows else 1,
                    f"{name} has {len(rows)} rows; the game reads {HOURS}, one for every two hours from midnight on",
                    "one row per two hours",
                    "error",
                )
            )
        for row in rows:
            if row.problem:
                out.append(("POP-CYCLE", row.line, f"{name}: {row.problem}", "copy a row of the game's file and change its numbers", "error"))
                continue
            for group in (*row.peds, *row.cars):
                if group.lower() not in names:
                    unknown.setdefault(group, row.line)
            for part, shares in (("peds", row.peds), ("cars", row.cars)):
                if sum(shares.values()) != 100 and name not in known()["uneven"]:  # some of the game's own do not either
                    out.append(
                        (
                            "POP-CYCLE",
                            row.line,
                            f"{name}: the {part} add up to {sum(shares.values())} percent, not 100",
                            "the shares of one row belong together",
                            "warning",
                        )
                    )
    for group, line in unknown.items():
        out.append(
            (
                "POP-CYCLE",
                line,
                f"no population group {group} in {'the game' if groups is None else 'popgroups.xml'}",
                _close(group, names) or "use one of the game's: fivemforge population info",
                "error",
            )
        )
    return out


def judge_groups(text: str, own=()) -> list[tuple]:
    """A popgroups.xml for OverridePopGroups. own: models the resource streams itself."""
    make = "write it with `fivemforge population build`"
    try:
        tree = ET.fromstring(plain_comments(text.encode("utf-8")))
    except ET.ParseError as e:
        return [("POP-GROUPS", e.position[0], "no valid XML", make, "error")]
    if tree.tag != "CPopGroupList" or any(tree.find(tag) is None for tag in SIDES.values()):
        return [("POP-GROUPS", 1, "a popgroups file is <CPopGroupList> with <pedGroups> and <vehGroups>", make, "error")]
    lines = text.split("\n")
    own = {m.lower() for m in own}
    out, have, unknown = [], {}, {}

    def at(word) -> int:
        return next((i for i, s in enumerate(lines, 1) if f">{word}<" in s), 1)

    for side, tag in SIDES.items():
        for item in tree.find(tag):
            name = item.findtext("Name") or ""
            models = [(m.findtext("Name") or "").lower() for m in item.find("models") or ()]
            have[name.lower()] = set(models)
            if not models:
                out.append(("POP-GROUPS", at(name), f"the group {name} has no models", "give it one, or take the game's group", "error"))
            for flag in (item.findtext("flags") or "").replace(",", " ").split():
                if flag not in FLAGS:
                    out.append(
                        ("POP-GROUPS", at(name), f"{name}: no flag {flag}", _close(flag, FLAGS) or f"one of {', '.join(sorted(FLAGS))}", "error")
                    )
            for m in models:
                if not m.startswith("hash_") and m not in own and not is_model(m, side):
                    unknown.setdefault((m, side), name)
    hashes = [n.text for n in tree.iter("Name") if (n.text or "").startswith("hash_")]
    if hashes:
        out.append(
            (
                "POP-GROUPS",
                at(hashes[0]),
                f"{len(hashes)} names like {hashes[0]} are unresolved: in XML the game takes that for a name, and no model has it",
                f"{make}: it knows the names",
                "error",
            )
        )
    missing = [g for g in (*known()["ped_groups"], *known()["vehicle_groups"]) if g not in have]
    if missing:
        out.append(
            (
                "POP-GROUPS",
                1,
                f"the file replaces the whole list of the game, and {len(missing)} of its groups are missing: {', '.join(missing[:5])}",
                "start from the complete file: `fivemforge population build` does",
                "error",
            )
        )
    for (model, side), group in unknown.items():
        near = _close(model, known()[side], 1)
        out.append(
            (
                "POP-MODEL",
                at(model),
                f"{group}: {model} is no model of the game" + ("" if near else ", nor in this resource"),
                near or "the resource that has it must start before this one",
                "warning" if near else "info",
            )
        )
    for name in known()["vehicle_groups"]:
        lacks = {m for m in have.get(name, ()) if (m, "vehicles") in unknown or m in own} - have.get(f"{name}_mp", have.get(name, set()))
        if lacks:
            out.append(
                (
                    "POP-GROUPS",
                    at(name),
                    f"{', '.join(sorted(lacks)[:5])}: in {name}, but not in {name}_mp, which the online schedules use",
                    f"add it to {name}_mp too",
                    "warning",
                )
            )
    return out


# ---- population.json -----------------------------------------------------------------------------------------------------------------------


def read_spec(path: Path) -> tuple[Path, dict]:
    file = path / SPEC if path.is_dir() else path
    if not file.is_file():
        raise ForgeError(f"no {SPEC} at {path}", "it says what to change", next="fivemforge new population <name>")
    try:
        spec = load_json(file)
    except ValueError as e:
        raise ForgeError(f"{file.name} is no valid JSON: {e}", "a comma too many, or a missing quote") from None
    if not isinstance(spec, dict):
        raise ForgeError(f"{file.name} is not an object", '{"vehicles": {"add": {"veh_rich": ["my_car"]}}}')
    odd = _odd(spec, (*PARTS, "about"))
    if odd:
        raise ForgeError(f"{file.name}: unknown part {odd!r}", _close(odd, PARTS) or f"it knows {', '.join(PARTS)}")
    for part in PARTS:
        form = list if part == "points" else dict
        if not isinstance(spec.setdefault(part, form()), form):
            raise ForgeError(
                f"{file.name}: {part} has the wrong form",
                f"it is a {'list [...]' if form is list else 'table {...}'}",
                next="fivemforge guide population",
            )
    return file.parent, spec


def _groups(game: Game, spec: dict, notes: list[str]) -> tuple[str, dict] | None:
    """The whole popgroups list with the changes of `vehicles` and `peds`."""
    said: dict[str, list[str]] = {}
    for side in ("vehicles", "peds"):
        part, items = spec[side], game.side(side)
        odd = _odd(part, ("add", "remove"))
        if odd:
            raise ForgeError(f"{side}: unknown key {odd!r}", 'it takes "add": {"<group>": ["<model>"]} and "remove": ["<model>"]')
        if not isinstance(part.get("add", {}), dict) or not isinstance(part.get("remove", []), list):
            raise ForgeError(f"{side}: wrong form", 'write "add": {"<group>": ["<model>"]} and "remove": ["<model>"]')
        given = {g.lower() for g in part.get("add", {})}
        for group, models in part.get("add", {}).items():
            group = group.lower()
            if group not in items:
                raise ForgeError(f"{side}: no group {group!r}", _close(group, items) or "one of the game's groups", next="fivemforge population info")
            if not isinstance(models, list) or not all(isinstance(m, str) and re.fullmatch(r"\w+", m) for m in models):
                raise ForgeError(f"{side}: the models of {group} are no list of names", f'"{group}": ["model_a", "model_b"]')
            for name in (group, *([f"{group}_mp"] if f"{group}_mp" in items and f"{group}_mp" not in given else [])):
                for m in map(str.lower, models):
                    entry = ET.SubElement(items[name].find("models"), "Item")
                    ET.SubElement(entry, "Name").text = m
                    ET.SubElement(entry, "Variations")
                    said.setdefault(name, []).append(f"+{m}")
            foreign = [m for m in models if not is_model(m, side)]
            if foreign:
                near = _close(foreign[0], known()[side], 1)
                notes.append(
                    f"{', '.join(foreign)}: no model of the game; the resource that has it must start before this one"
                    + (f" ({near})" if near else "")
                )
        for m in (str(m).lower() for m in part.get("remove", [])):
            hit = False
            for name, item in items.items():
                models = item.find("models")
                gone = [e for e in models if e.findtext("Name").lower() == m]
                if gone and len(gone) == len(models):
                    raise ForgeError(
                        f"{side}: without {m} the group {name} is empty",
                        f"add another model to {name}, or put {m} into Config.{side} of config.lua, which needs no file",
                        next="fivemforge guide population",
                    )
                for e in gone:
                    models.remove(e)
                if gone:
                    hit = True
                    said.setdefault(name, []).append(f"-{m}")
            if not hit:
                notes.append(f"{m} is in no group, ambient {side} never use it. {_close(m, known()[side])}".strip())
    if not said:
        return None
    for name in (i.find("Name") for tag in SIDES.values() for i in game.groups.find(tag)):
        name.text = name.text.replace("hash_", "unnamed_")  # no schedule uses these few; they stay, so that the order of the list does
    bad = sorted({n.text for n in game.groups.iter("Name") if n.text.startswith("hash_")})
    if bad:
        raise ForgeError(
            f"{len(bad)} models of the game have no known name, the first is {bad[0]}: the game is newer than the tables here",
            "index the installed game once, then build again",
            next="fivemforge vanilla index",
        )
    ET.indent(game.groups, " ")
    return XML + ET.tostring(game.groups, encoding="unicode") + "\n", {g: what for g, what in said.items() if not g.startswith("hash_")}


def _twelve(name: str, key: str, value, now: list[int]) -> list[int]:
    """A number for all hours, twelve numbers, or a share such as "50%" of what the game has."""
    if isinstance(value, str) and re.fullmatch(r"\d{1,3}%", value):
        out = [round(n * int(value[:-1]) / 100) for n in now]
    else:
        out = value if isinstance(value, list) and len(value) == HOURS else [value] * HOURS
    top = 100 if key.startswith("police") else 255
    if not all(isinstance(n, int) and not isinstance(n, bool) and 0 <= n for n in out):
        raise ForgeError(
            f"schedules: {name}: {key} is {value!r}",
            f'a whole number, {HOURS} numbers in a list (from midnight on, one per two hours), or a share such as "50%"',
        )
    return [min(n, top) for n in out]


def _shares(name: str, now: dict[str, int], want: dict[str, int]) -> dict[str, int]:
    """The wanted percentages; the others keep their proportions in what is left."""
    left = 100 - sum(want.values())
    rest = {g: n for g, n in now.items() if g.lower() not in {w.lower() for w in want}}
    if left < 0 or left and not sum(rest.values()):
        raise ForgeError(
            f"schedules: {name}: the groups add up to {100 - left} percent",
            "together they make 100; what you leave free goes to the other groups of the schedule",
        )
    exact = {g: n * left / (sum(rest.values()) or 1) for g, n in rest.items()}
    out = {g: int(n) for g, n in exact.items()}
    for g in sorted(exact, key=lambda g: out[g] - exact[g])[: left - sum(out.values())]:
        out[g] += 1
    return out | want


def _cycle(game: Game, spec: dict, notes: list[str]) -> tuple[str, dict] | None:
    cycle, changed, new = game.cycle, [], []
    sides = {g: side for side in SIDES for g in game.side(side)}
    for wanted, how in spec["schedules"].items():
        keys = (*NUMBERS, "groups", "from")
        if not isinstance(how, dict) or _odd(how, keys):
            raise ForgeError(
                f"schedules: {wanted}: " + (f"unknown key {_odd(how, keys)!r}" if isinstance(how, dict) else "wrong form"),
                f'"{wanted}": {{"cars": "50%"}}; it knows {", ".join(keys)}',
            )
        name = cycle.find(wanted)
        if "from" in how:
            old = cycle.find(how["from"])
            if name:
                raise ForgeError(f"schedules: {wanted} exists already", 'leave "from" out to change it, or choose a name of your own')
            if not re.fullmatch(r"[A-Za-z]\w{2,39}", wanted):
                raise ForgeError(f"schedules: {wanted!r} is no good name", "letters, digits and _, for example ABC_DAVIS")
            if not old:
                raise ForgeError(
                    f"schedules: {wanted}: no schedule {how['from']!r} to start from",
                    _close(how["from"], cycle.schedules) or "population info <zone> names it",
                )
            name = wanted
            cycle.schedules[name] = [Row(0, str(r)) for r in cycle.schedules[old]]
            new.append(name)
        elif not name:
            zone = game.schedules_of(wanted)
            raise ForgeError(
                f"schedules: no schedule {wanted!r}",
                f"{wanted.upper()} is a zone, its schedule is {zone[0]}"
                if zone
                else _close(wanted, cycle.schedules) or 'a new one needs "from": the schedule it starts as',
                next=f"fivemforge population info{f' {wanted.upper()}' if zone else ''}",
            )
        rows = cycle.schedules[name]
        for key, columns in NUMBERS.items():
            for c in columns if key in how else ():
                for row, n in zip(rows, _twelve(name, key, how[key], [r.numbers[c] for r in rows])):
                    row.numbers[c] = n
        want: dict[str, dict] = {"peds": {}, "vehicles": {}}
        for group, percent in (how.get("groups") or {}).items():
            if group.lower() not in sides:
                raise ForgeError(
                    f"schedules: {name}: no group {group!r}", _close(group, sides) or "one of the game's groups", next="fivemforge population info"
                )
            if not isinstance(percent, int) or isinstance(percent, bool) or not 0 <= percent <= 100:
                raise ForgeError(f"schedules: {name}: {group} is {percent!r}", "a whole number of percent, 0 to 100")
            if f"{group.lower()}_mp" in sides and any(g.lower().endswith("_mp") for r in rows for g in r.cars):
                group = f"{group}_mp".upper()
                notes.append(f"{name} is an online schedule: it gets {group}")
            want[sides[group.lower()]][group] = percent
        for row in rows:
            row.peds = _shares(name, row.peds, want["peds"]) if want["peds"] else row.peds
            row.cars = _shares(name, row.cars, want["vehicles"]) if want["vehicles"] else row.cars
        if name not in new:
            changed.append(name)
            users = sorted(z for z in game.zones if name in game.schedules_of(z))
            if not users:
                online = game.schedules_of(wanted)
                notes.append(
                    f"{name}: no zone uses it online, it belongs to the story mode"
                    + (f"; the zone {wanted.upper()} uses {online[0]} there" if online else "")
                )
            if len(users) > 1:
                notes.append(f"{name} is used by {len(users)} zones, all of them change: {', '.join(users[:8])}{' ...' if len(users) > 8 else ''}")
    if len(new) > MOST_NEW:
        notes.append(f"{len(new)} new schedules: from about 15 on crashes are reported (citizenfx issue 2921); let zones share some")
    if not changed and not new:
        return None
    return cycle.text(changed, new), {**dict.fromkeys(changed, "changed"), **dict.fromkeys(new, "new")}


def _zones(game: Game, spec: dict, notes: list[str]) -> tuple[str, dict] | None:
    said = {}
    for zone, schedule in spec["zones"].items():
        boxes = game.boxes_of(zone)
        if not boxes:
            raise ForgeError(f"zones: no zone {zone!r}", _close(zone, game.zones) or "a code of GetNameOfZone", next="fivemforge data zones")
        name = game.cycle.find(schedule)
        if not name:
            other = game.schedules_of(str(schedule))
            raise ForgeError(
                f"zones: {zone}: no schedule {schedule!r}",
                f"{schedule} is a zone, its schedule is {other[0]}"
                if other
                else _close(schedule, game.cycle.schedules) or 'make it under "schedules" with "from"',
            )
        mine = [b for b in boxes if game.name(b.findtext("mpName")) != FREEWAY] or boxes
        for box in mine:
            box.find("spName").text = box.find("mpName").text = name.lower()  # the converter hashes the letters as they are
        said[zone.upper()] = name
        if len(mine) < len(boxes):
            notes.append(f"{zone.upper()}: the freeway through it keeps its own schedule")
    return (XML + ET.tostring(game.binds, encoding="unicode"), said) if said else None


# ---- scenario points -----------------------------------------------------------------------------------------------------------------------


def grid(points: list[tuple]) -> tuple[int, tuple, list[int], list[int]]:
    """(x, y, far) -> cell size, (x0, x1, y0, y1), the order of the points, and for each cell the number of points up to its end.

    The game finds points by cell, so they are sorted by it; a cell with a far point has bit 15 set. Compared with all 62 regions of update.rpf:
    the same cells and the same numbers."""
    size, many = 32, 0
    while not many or many > 1024:
        size *= 2 if many else 1
        cells = [(math.floor(x / size), math.floor(y / size)) for x, y, _ in points]
        x0, x1, y0, y1 = min(c[0] for c in cells), max(c[0] for c in cells), min(c[1] for c in cells), max(c[1] for c in cells)
        many = (x1 - x0 + 1) * (y1 - y0 + 1)
    place = [(cy - y0) * (x1 - x0 + 1) + cx - x0 for cx, cy in cells]
    count, far, ends, n = Counter(place), {p for p, (_, _, f) in zip(place, points) if f}, [], 0
    for cell in range(many):
        n += count[cell]
        ends.append(n | (0x8000 if cell in far else 0))
    return size, (x0, x1, y0, y1), sorted(range(len(points)), key=place.__getitem__), ends


def region(rows: list[dict]) -> tuple[str, list[float]]:
    """A CScenarioPointRegion with these points, and its bounds. rows: {type, at: [x, y, z, heading], from, to, far}"""
    size, (x0, x1, y0, y1), order, ends = grid([(*r["at"][:2], r["far"]) for r in rows])
    types = list(dict.fromkeys(r["type"].lower() for r in rows))  # the converter hashes the letters as they are
    items = []
    for r in (rows[i] for i in order):
        x, y, z, heading = r["at"]
        turn = math.radians((heading + 180) % 360 - 180)
        fields = (
            ("iType", types.index(r["type"].lower())),
            ("ModelSetId", 0),
            ("iInterior", 0),
            ("iRequiredIMapId", 0),
            ("iProbability", 0),
            ("uAvailableInMpSp", 0),
            ("iTimeStartOverride", r["from"]),
            ("iTimeEndOverride", r["to"]),
            ("iRadius", 0),
            ("iTimeTillPedLeaves", 0),
            ("iScenarioGroup", 0),
        )
        items.append(
            "<Item>" + "".join(f'<{k} value="{v}" />' for k, v in fields) + f"<Flags>{'ExtendedRange' if r['far'] else ''}</Flags>"
            f'<vPositionAndDirection x="{x:.6g}" y="{y:.6g}" z="{z:.6g}" w="{turn:.6f}" /></Item>'
        )
    cells = zip(("MinCellX", "MaxCellX", "MinCellY", "MaxCellY", "CellDimX", "CellDimY"), (x0, x1, y0, y1, size, size))
    looks = {"TypeNames": types} | dict.fromkeys(
        ("PedModelSetNames", "VehicleModelSetNames", "GroupNames", "InteriorNames", "RequiredIMapNames"), ["none"]
    )
    xml = f"""{XML}<CScenarioPointRegion>
 <VersionNumber value="63" />
 <Points>
  <LoadSavePoints itemType="CExtensionDefSpawnPoint" />
  <MyPoints itemType="CScenarioPoint">
   {(chr(10) + "   ").join(items)}
  </MyPoints>
 </Points>
 <EntityOverrides itemType="CScenarioEntityOverride" />
 <ChainingGraph>
  <Nodes itemType="CScenarioChainingNode" />
  <Edges itemType="CScenarioChainingEdge" />
  <Chains itemType="CScenarioChain" />
 </ChainingGraph>
 <AccelGrid>{"".join(f'<{k} value="{v}" />' for k, v in cells)}</AccelGrid>
 <hash_E529D603>{" ".join(map(str, ends))}</hash_E529D603>
 <Clusters itemType="CScenarioPointCluster" />
 <LookUps>
  {(chr(10) + "  ").join(f"<{k}>{''.join(f'<Item>{v}</Item>' for v in vs)}</{k}>" for k, vs in looks.items())}
 </LookUps>
</CScenarioPointRegion>
"""
    at = [r["at"] for r in rows]
    return xml, [min(p[i] for p in at) - 1 for i in range(3)] + [max(p[i] for p in at) + 1 for i in range(3)]


def _points(rows: list) -> list[dict]:
    names = {str(r[0]).upper() for r in data.table("scenarios").rows} if rows else ()
    out = []
    for n, row in enumerate(rows, 1):
        if not isinstance(row, dict) or _odd(row, ("type", "at", "from", "to", "far")):
            raise ForgeError(
                f"points: number {n} has the wrong form", '{"type": "WORLD_HUMAN_SMOKING", "at": [x, y, z, heading], "from": 8, "to": 22}'
            )
        kind, at, first, last = str(row.get("type")).upper(), row.get("at"), row.get("from", 0), row.get("to", 24)
        if kind not in names:
            raise ForgeError(
                f"points: number {n}: no scenario {kind!r}", _close(kind, names) or "a name of the table scenarios", next="fivemforge data scenarios"
            )
        if (
            not isinstance(at, list)
            or len(at) != 4
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in at)
            or max(map(abs, at[:3])) > 16000
        ):
            raise ForgeError(f"points: number {n}: `at` is {at!r}", "four numbers, a place in the world and the way it looks: [x, y, z, heading]")
        if not all(isinstance(h, int) and 0 <= h <= 24 for h in (first, last)):
            raise ForgeError(f"points: number {n}: from {first!r} to {last!r}", "full hours of the game's clock, 0 to 24")
        out.append({"type": kind, "at": [float(v) for v in at], "from": first, "to": last, "far": bool(row.get("far"))})
    return out


def _region_files(game: Game, rows: list[dict], root: Path, into: Path) -> list[str]:
    """The region below stream/, and the game's manifest with one more entry."""
    folder = root.resolve().name
    name = re.sub(r"\W", "_", folder.lower()) + "_points"
    xml, box = region(rows)
    write_text(into / f"{name}.ymt.xml", xml)
    rage.to_bin(into / f"{name}.ymt.xml", into / "stream" / f"{name}.ymt")
    tree = game.tree("sp_manifest", "CScenarioPointManifest")
    entry = ET.SubElement(tree.find("RegionDefs"), "Item", {"type": "CScenarioPointRegionDef"})
    ET.SubElement(entry, "Name").text = f"compcache:/{folder}/{name}"
    bounds = ET.SubElement(entry, "AABB")
    for tag, corner in (("min", box[:3]), ("max", box[3:])):
        ET.SubElement(bounds, tag, dict(zip("xyz", (f"{v:.6g}" for v in corner))))
    write_text(into / "sp_manifest.ymt.pso.xml", XML + ET.tostring(tree, encoding="unicode"))
    rage.to_bin(into / "sp_manifest.ymt.pso.xml", into / "sp_manifest.ymt")
    return [f"stream/{name}.ymt", "sp_manifest.ymt"]


# ---- the resource --------------------------------------------------------------------------------------------------------------------------


def build(target: Path, given: str | None = None) -> dict:
    root, spec = read_spec(Path(target))
    if not any(spec[p] for p in PARTS):
        raise ForgeError(
            f"{SPEC} changes nothing yet", 'for example "vehicles": {"add": {"veh_rich": ["my_car"]}}', next="fivemforge guide population"
        )
    if not (root / "fxmanifest.lua").is_file():
        raise ForgeError(f"no fxmanifest.lua beside {SPEC}", "the files are written into a resource", next="fivemforge new population <name>")
    points = _points(spec["points"])
    game, notes, lines, made, out = source(given), [], [], [], {}
    with tempfile.TemporaryDirectory(prefix="forge-pop-") as td:
        into = Path(td)
        if spec["schedules"] and (r := _cycle(game, spec, notes)):
            text, out["schedules"] = r
            write_text(into / "data/popcycle.dat", text)
            made.append("data/popcycle.dat")
            lines += ["file 'data/popcycle.dat'", "data_file 'POPSCHED_FILE' 'data/popcycle.dat'"]
        if spec["zones"] and (r := _zones(game, spec, notes)):
            text, out["zones"] = r
            write_text(into / "zonebind.ymt.pso.xml", text)
            rage.to_bin(into / "zonebind.ymt.pso.xml", into / "data/zonebind.ymt")
            made.append("data/zonebind.ymt")
            lines += ["file 'data/zonebind.ymt'", "data_file 'ZONEBIND_FILE' 'data/zonebind.ymt'"]
        if (spec["vehicles"] or spec["peds"]) and (r := _groups(game, spec, notes)):
            text, out["groups"] = r
            write_text(into / "data/popgroups.xml", text)
            write_text(into / "client/popgroups.lua", LUA)
            made += ["data/popgroups.xml", "client/popgroups.lua"]
            lines += ["file 'data/popgroups.xml'", "client_script 'client/popgroups.lua'"]
            notes.append("OverridePopGroups was never checked on Enhanced: drive around there before you rely on the new list")
        if points:
            made += _region_files(game, points, root, into)
            out["points"] = len(points)
            lines += ["file 'sp_manifest.ymt'", "data_file 'SCENARIO_POINTS_OVERRIDE_PSO_FILE' 'sp_manifest.ymt'"]
            notes += [
                "one sp_manifest.ymt wins on a server: put the points of all resources into one population.json",
                "Legacy only: on Enhanced a resource with an sp_manifest.ymt crashes everybody who joins (reported, open)",
            ]
        if not made:
            raise ForgeError(
                "nothing to write: " + "; ".join(notes), f"{SPEC} names nothing that the game's files hold", next="fivemforge population info"
            )
        for f in set(_written(root)) - set(made):
            (root / f).unlink(missing_ok=True)
        for f in made:
            (root / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(into / f, root / f)
    _manifest(root, lines, made)
    return {
        "resource": root.as_posix(),
        "files": made,
        **out,
        **({"notes": notes} if notes else {}),
        **({"game_build": game.build} if game.build else {}),
    }


def _block(text: str) -> tuple[int, int] | None:
    a, b = text.find(BEGIN), text.find(END)
    return (a, b + len(END)) if 0 <= a < b else None


def _written(root: Path) -> list[str]:
    """The files an earlier build made, as its block in the manifest names them."""
    text = read_text(root / "fxmanifest.lua")
    at = _block(text)
    m = re.search(r"^-- files: (.+)$", text[at[0] : at[1]], re.M) if at else None
    return [f for f in m[1].strip().split(", ") if ".." not in f and not Path(f).is_absolute()] if m else []


def _manifest(root: Path, lines: list[str], made: list[str]) -> None:
    path = root / "fxmanifest.lua"
    text = read_text(path).replace("\r\n", "\n")
    block = "\n".join([BEGIN, f"-- files: {', '.join(made)}", *lines, END])
    at = _block(text)
    write_text(path, text[: at[0]] + block + text[at[1] :] if at else text.rstrip() + "\n\n" + block + "\n")


# ---- questions -----------------------------------------------------------------------------------------------------------------------------


def zone(code: str, game: Game | None) -> dict | None:
    """The schedules of a zone and who shares them; with the game's files also the numbers per hour."""
    code = code.upper()
    every = {z: game.schedules_of(z) for z in game.zones} if game else known()["zones"]
    uses = every.get(code)
    if not uses:
        return None
    main = next((s for s in uses if s != FREEWAY), uses[0])
    also = sorted(z for z, s in every.items() if main in s and z != code)
    change = (
        {"schedules": {f"ABC_{code}": {"from": main, "cars": "50%"}}, "zones": {code: f"ABC_{code}"}}
        if also
        else {"schedules": {main: {"cars": "50%"}}}
    )
    return {
        "zone": code,
        "schedule": main,
        **({"also_in_it": [s for s in uses if s != main]} if len(uses) > 1 else {}),
        **({"shared_with": also} if also else {}),
        **(schedule(main, game) if game else {}),
        "population_json_for_this_zone_alone": change,
    }


def schedule(name: str, game: Game) -> dict:
    rows = game.cycle.schedules[name]
    shares = {}
    for side in ("peds", "cars"):
        total: Counter = Counter()
        for r in rows:
            total.update(getattr(r, side))
        shares[side] = {g: round(n / len(rows)) for g, n in total.most_common(10) if round(n / len(rows))}
    return {
        "every_two_hours_from_midnight": {k: " ".join(str(r.numbers[c[0]]) for r in rows) for k, c in NUMBERS.items()},
        "percent_on_average": shares,
    }


def with_model(model: str, game: Game) -> list[str]:
    return [
        name
        for side in SIDES
        for name, item in game.side(side).items()
        if any(m.findtext("Name").lower() == model.lower() for m in item.find("models"))
    ]
