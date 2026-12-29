"""What is wrong with the vehicles of some resources. Used by `check` (lint/vehicles.py) and `vehicle check`.

    for f in run(resources, surroundings(resources), "legacy"): f.rule, f.res, f.file, f.line, f.message, f.fix, f.level

`around` are the other resources of the server: ids and names have to be unique across all of them, but their own mistakes are not reported.
The game's own metas pass without errors; that is how the limits were chosen.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

from .. import budgets, rage
from ..resources import Resource
from ..util import ForgeError
from . import data, handling, metas, schema
from .fleet import Fleet, Item, part_of_game, texture_names

DOC = {  # rule -> (level, summary, why)
    "VEHICLE-XML": (
        "error",
        "A vehicle meta is not well-formed XML",
        "The game drops the whole file: `failed loading ... in data file mounter`. Every car in it is missing.",
    ),
    "VEHICLE-NOT-LOADED": ("error", "A vehicle meta that no data_file line loads", "The file is there but the game never reads it."),
    "VEHICLE-FIELD": ("warning", "A field, number, flag or enum name the game does not understand", "The game uses its default and says nothing."),
    "VEHICLE-FILES": (
        "error",
        "A model file of a vehicle is missing or named differently",
        "modelName names the .yft and _hi.yft, txdName the .ytd. A missing one makes the car invisible, untextured or impossible to load.",
    ),
    "VEHICLE-HEAVY": (
        "warning",
        "A car takes more memory than nearly all of the game's own",
        "Thirty different heavy cars at one meeting are what makes textures blurry or vanish, not the length of the list.",
    ),
    "VEHICLE-HANDLING": (
        "error",
        "The handlingId has no handling entry",
        "The client uses the values of the Adder instead and writes `Couldn't find handling` to its log.",
    ),
    "VEHICLE-HANDLING-VALUE": ("warning", "Handling values that break the car", "Calibrated so that the game's own entries pass."),
    "VEHICLE-REFERENCE": (
        "warning",
        "A name in vehicles.meta points to nothing",
        "An unknown layout means nobody can get in; other unknown names fall back to a default.",
    ),
    "VEHICLE-VARIATION": (
        "warning",
        "carvariations and the car do not fit together",
        "Colours, tuning kit, plates, sirens and liveries all hang on the carvariations entry.",
    ),
    "VEHICLE-KIT-ID": (
        "error",
        "Two tuning kits share an id, or the id does not fit",
        "All resources and the game share one list: one of the cars shows the other's parts or none.",
    ),
    "VEHICLE-SIREN-ID": (
        "error",
        "Two siren or light settings share an id, or the id does not fit",
        "The id is one byte and shared by all resources and the game: the last file wins and changes the lights of the other cars.",
    ),
    "VEHICLE-DUPLICATE": (
        "error",
        "The same vehicle or handling name is defined twice",
        "Whichever file is mounted last wins, and that can differ after a restart.",
    ),
    "VEHICLE-NAME": ("warning", "A vehicle without a readable name", "Shops and the HUD show NULL or the raw key."),
    "VEHICLE-AUDIO": ("warning", "No engine sound with this name exists", "The car is silent."),
}
WHEELS = ("VEHICLE_TYPE_CAR", "VEHICLE_TYPE_BIKE", "VEHICLE_TYPE_QUADBIKE")
REFERENCES = {"coverBoundOffsets": "cover", "explosionInfo": "explosion", "scenarioLayout": "scenario"}
CAMERAS = ("cameraName", "aimCameraName", "bonnetCameraName", "povCameraName")


@dataclass
class Finding:
    rule: str
    res: Resource
    file: str
    line: int
    message: str
    fix: str = ""
    level: str = ""


def run(resources: list[Resource], around: list[Resource] = (), edition: str = "legacy", fleet: Fleet | None = None) -> list[Finding]:
    fleet = fleet or Fleet(resources)
    if not (fleet.metas or fleet.broken or fleet.unloaded):
        return []
    return Check(fleet, Fleet(list(around)), edition).run()


def _known(value: str) -> bool:
    return bool(value) and value.lower() != "null"


class Check:
    def __init__(self, fleet: Fleet, around: Fleet, edition: str):
        self.f, self.around, self.edition, self.out = fleet, around, edition, []

    def say(self, rule: str, item: Item | tuple, message: str, fix: str = "", level: str = "", line: int | None = None) -> None:
        res, file, at = (item.res, item.file, item.item.line) if isinstance(item, Item) else item
        self.out.append(Finding(rule, res, file, at if line is None else line, message, fix, level or DOC[rule][0]))

    def run(self) -> list[Finding]:
        self.files()
        for car in self.f.cars:
            self.car(car)
        self.nameless()
        self.weight()
        for name, entries in self.f.handling.items():
            for e in entries:
                self.handling(name, e)
        for name, rows in self.f.variations.items():
            for v in rows:
                self.variation(name, v)
        self.kits()
        self.lights("siren settings", self.f.sirens, self.around.sirens, {int(k): v["name"] for k, v in data.base()["sirens"].items()})
        self.lights("light settings", self.f.lights, self.around.lights, {int(k): v for k, v in data.base()["lights"].items()})
        self.duplicates()
        return self.out

    # -- files
    def files(self) -> None:
        for res, rel, e in self.f.broken:
            self.say("VEHICLE-XML", (res, rel, e.extra.get("line", 0)), str(e), e.fix or "")
        for res, rel, kind, loaded in self.f.unloaded:
            want = metas.FILE_TYPE[kind]
            if not loaded:
                self.say(
                    "VEHICLE-NOT-LOADED",
                    (res, rel, 1),
                    f"this {kind} file is in no data_file line",
                    f"files {{ '{rel}' }} data_file '{want}' '{rel}'",
                    "error" if kind != "vehiclelayouts" else "warning",
                )
            elif set(loaded.split()) & set(metas.FILE_TYPE.values()):
                self.say("VEHICLE-NOT-LOADED", (res, rel, 1), f"this is a {kind} file, loaded as {loaded}", f"data_file '{want}' '{rel}'")
        for res, rel, meta in self.f.metas:
            rows = schema.check(meta)
            for level, line, problem, fix in rows[:12]:
                self.say("VEHICLE-FIELD", (res, rel, line), problem, fix, level)
            if len(rows) > 12:
                self.say(
                    "VEHICLE-FIELD",
                    (res, rel, rows[12][1]),
                    f"{len(rows) - 12} more slips of this kind in the file",
                    "fivemforge vehicle check --full",
                    "info",
                )
            if meta.kind == "vehiclelayouts" and len(meta.items("VehicleLayoutInfos")) > 60:
                self.say(
                    "VEHICLE-REFERENCE",
                    (res, rel, 1),
                    f"a whole copy of the game's layout file ({len(meta.items('VehicleLayoutInfos'))} layouts)",
                    "keep only the items your car adds: the copy replaces every layout with an old version and breaks newer cars",
                )

    def nameless(self) -> None:
        """Model files nothing in the metas names: players download them and never see them."""
        cars = {c.name.lower() for c in self.f.cars + self.around.cars}
        parts = {m.text_of("modelName").lower() for k in self.f.kits + self.around.kits for m in [*k.item.items("visibleMods"), *k.item.items("linkMods")]}
        with_props = {r.name for r in self.f.resources if any(f.lower().endswith(".ytyp") for f in r.files)}
        left: dict[str, list] = {}
        for file, rows in self.f.stream.items():
            name = file[:-4].removesuffix("_hi")
            if file.endswith(".yft") and name not in cars | parts and name not in data.models() and not part_of_game(name):
                for res, path in rows:
                    if res.name not in with_props and any(c.res is res for c in self.f.cars):
                        left.setdefault(res.name, [res, path, set()])[2].add(name)
        for res, path, names in left.values():
            some = sorted(names)
            self.say(
                "VEHICLE-FILES",
                (res, path.relative_to(res.path).as_posix(), 0),
                f"{len(some)} vehicle models that no vehicles.meta and no tuning kit names: {', '.join(some[:4])}{' ...' if len(some) > 4 else ''}",
                "players download them for nothing: delete them, or name them in vehicles.meta (a car) or carcols.meta (a tuning part)",
                "warning",
            )

    def streamed(self, name: str) -> bool:
        return name in self.f.stream or name in self.around.stream

    # -- one car
    def car(self, car: Item) -> None:
        name, vanilla = car.name, car.name.lower() in data.models()
        if not re.fullmatch(r"[a-z0-9_]+", name):
            self.say(
                "VEHICLE-FILES",
                car,
                f"modelName {name!r}: use lower case letters, digits and _",
                "the files in stream/ have to carry the same name",
                "info" if re.fullmatch(r"\w+", name, re.A) else "warning",
            )
        if not vanilla:
            self.model_files(car)
        self.references(car)
        self.numbers(car)
        want = car.text("handlingId").upper()
        if not want:
            self.say("VEHICLE-HANDLING", car, f"{name} has no handlingId", f"<handlingId>{name.upper()}</handlingId>")
        elif want not in self.f.handling and want not in self.around.handling and want not in data.handlings():
            near = difflib.get_close_matches(want, [*self.f.handling], 1, 0.7) or difflib.get_close_matches(want, data.handlings(), 1, 0.9)
            self.say(
                "VEHICLE-HANDLING",
                car,
                f"{name}: no handling entry is called {want}",
                f"did you mean {near[0]}?" if near else "add the entry to handling.meta",
            )
        if not vanilla and name.lower() not in self.f.variations and name.lower() not in self.around.variations:
            self.say(
                "VEHICLE-VARIATION",
                car,
                f"{name} has no carvariations entry: one colour, no tuning",
                "copy the entry of a similar car and change modelName",
            )
        self.label(car)
        self.sound(car)
        if "FLAG_HAS_LIVERY" in car.text("flags").split():
            for res, ytd in self.f.stream.get(car.text("txdName").lower() + ".ytd", []):
                if texture_names(ytd, r"\w+_sign_\d+") == []:
                    self.say(
                        "VEHICLE-VARIATION",
                        car,
                        f"{name} has FLAG_HAS_LIVERY but {ytd.name} holds no <name>_sign_1 texture",
                        "add them: fivemforge vehicle livery <resource> <image>",
                        "info",
                    )

    def model_files(self, car: Item) -> None:
        name, txd = car.name.lower(), (car.text("txdName") or car.name).lower()
        have = [s for s in (f"{name}.yft", f"{name}_hi.yft", f"{txd}.ytd") if not self.streamed(s)]
        if f"{name}.yft" in have:
            near = difflib.get_close_matches(f"{name}.yft", [s for s in self.f.stream if s.endswith(".yft") and not s.endswith("_hi.yft")], 1, 0.6)
            self.say(
                "VEHICLE-FILES", car, f"{name}.yft is not in stream/", f"rename {near[0]}, or change modelName" if near else "add the model files"
            )
            return
        if f"{name}_hi.yft" in have:
            self.say(
                "VEHICLE-FILES",
                car,
                f"{name}_hi.yft is missing: the car looks broken up close",
                "export it together with the .yft, or copy the .yft as _hi.yft",
                "warning",
            )
        if f"{txd}.ytd" in have and txd not in data.models() and txd != "vehshare":
            self.say("VEHICLE-FILES", car, f"{txd}.ytd is missing: grey or missing textures", "txdName names the texture file", "warning")

    def weight(self) -> None:
        """All files of a car together, one finding per resource and level."""
        heavy: dict[tuple, list] = {}
        for car in {c.name.lower(): c for c in self.f.cars}.values():
            name, txd = car.name.lower(), (car.text("txdName") or car.name).lower()
            files = {n: self.f.stream[n][0][1] for n in (f"{name}.yft", f"{name}_hi.yft", f"{txd}.ytd", f"{txd}+hi.ytd") if n in self.f.stream}
            size = 0.0
            for f in files.values():
                try:
                    head = rage.header(f)
                except (OSError, ForgeError):
                    continue
                size += (head.get("virtual", 0) + head.get("physical", 0)) / 1048576
            over = budgets.judge("vehicle", "mib", size)
            if over:
                heavy.setdefault((car.res.name, over[0]), []).append((size, car, over[1]))
        for (_, level), rows in heavy.items():
            rows.sort(key=lambda r: -r[0])
            others = [f"{c.name} {budgets.number(n)}" for n, c, _ in rows[1:]]
            more = f". Above it too: {', '.join(others[:5])}" + (f" and {len(others) - 5} more" if len(others) > 5 else "") if others else ""
            self.say("VEHICLE-HEAVY", rows[0][1], f"{rows[0][1].name}: {rows[0][2]}{more}", "fivemforge asset optimize <resource> --max 1024", level)

    def references(self, car: Item) -> None:
        layout, vtype = car.text("layout"), car.text("type")
        own = self.f.names["layout"].keys() | self.around.names["layout"].keys()
        base = data.base()
        if not layout or layout not in own and layout not in base["layouts"]:
            near = difflib.get_close_matches(layout, [*own, *base["layouts"]], 1, 0.7) if layout else []
            self.say(
                "VEHICLE-REFERENCE",
                car,
                f"{car.name}: layout {layout or '(empty)'} does not exist, nobody can get in",
                f"did you mean {near[0]}?" if near else "LAYOUT_STANDARD for four seats, LAYOUT_LOW for a sports car",
                "error",
            )
        elif layout not in own:
            used = data.layout_types().get(layout, set())
            if used and vtype not in used and vtype in data.table("schema")["enums"]["VehicleType"]:
                self.say(
                    "VEHICLE-REFERENCE",
                    car,
                    f"{car.name}: {layout} belongs to {', '.join(sorted(t[13:].lower() for t in used))}, this is a {vtype[13:].lower()}",
                    "copy layout and type from the same game vehicle",
                )
        for field, kind in REFERENCES.items():
            value = car.text(field)
            if (
                _known(value)
                and value.upper() not in data.values(field)
                and not any(value in names for names in (base["names"][kind], self.f.names[kind], self.around.names[kind]))
            ):
                self.say(
                    "VEHICLE-REFERENCE",
                    car,
                    f"{car.name}: <{field}> {value} does not exist",
                    "copy the value from a similar game vehicle",
                    line=getattr(car.item.get(field), "line", None),
                )
        for field in CAMERAS:
            value = car.text(field)
            if _known(value) and value.upper() not in data.values(field):
                near = difflib.get_close_matches(value.upper(), data.values(field), 1, 0.7)
                self.say(
                    "VEHICLE-REFERENCE",
                    car,
                    f"{car.name}: no game vehicle uses the camera {value}",
                    f"did you mean {near[0]}?" if near else "copy the value from a similar game vehicle",
                    line=getattr(car.item.get(field), "line", None),
                )
        for n in car.item.items("firstPersonDrivebyData"):
            if (
                _known(n.value)
                and n.value not in base["names"]["driveby"]
                and n.value not in self.f.names["driveby"]
                and n.value not in self.around.names["driveby"]
            ):
                self.say(
                    "VEHICLE-REFERENCE",
                    car,
                    f"{car.name}: driveby data {n.value} does not exist",
                    "copy the list from a game vehicle with the same layout",
                    line=n.line,
                )

    def numbers(self, car: Item) -> None:
        lods = car.item.get("lodDistances")
        if lods is not None:
            values = [float(w) for w in lods.value.split() if metas.is_number(w)]
            if len(values) != 6 or values != sorted(values) or 0 in values:
                self.say(
                    "VEHICLE-FIELD",
                    car,
                    f"{car.name}: lodDistances {' '.join(lods.value.split())}: six growing numbers are expected, the car vanishes at a distance",
                    "15.0 30.0 60.0 120.0 500.0 500.0",
                    line=lods.line,
                )
        if car.text("type") in WHEELS:
            for field in ("wheelScale", "wheelScaleRear"):
                value = car.text(field)
                if metas.is_number(value) and not 0.01 <= float(value) <= 1.5:
                    self.say(
                        "VEHICLE-FIELD",
                        car,
                        f"{car.name}: {field} {value}; the game uses 0.15 to 0.96",
                        "the wheel radius decides: about 0.24 on a normal car",
                    )

    def label(self, car: Item) -> None:
        for field, extra in (("gameName", ""), ("vehicleMakeName", "make ")):
            key = car.text(field)
            if not key:
                if field == "gameName":
                    self.say("VEHICLE-NAME", car, f"{car.name} has no gameName", f"<gameName>{car.name.upper()[:11]}</gameName> and AddTextEntry")
                continue
            if key.upper() in data.label_keys():
                continue
            texts = [f.labels for f in (self.f, self.around)]
            if any(key.upper() in known for known, _ in texts) or car.res.name in texts[0][1]:
                continue
            self.say(
                "VEHICLE-NAME",
                car,
                f"{car.name}: {extra}name {key} has no text",
                f"AddTextEntry('{key}', 'Name players see') in a client script",
                "warning" if field == "gameName" else "info",
            )

    def sound(self, car: Item) -> None:
        name = car.text("audioNameHash") or car.name
        if self.f.has_audio(name) or self.around.has_audio(name):
            return
        self.say(
            "VEHICLE-AUDIO",
            car,
            f"{car.name}: no engine sound is called {name}",
            "audioNameHash: the model name of a game car, for example sultan, or a sound resource",
        )

    # -- the other files
    def handling(self, name: str, e: Item) -> None:
        kinds = {c.text("type") for c in self.f.cars if c.text("handlingId").upper() == name}
        for level, field, problem, fix in handling.review(handling.Entry(metas.obj(e.item)[1]), kinds.pop() if len(kinds) == 1 else None):
            node = e.item.get(field)
            self.say("VEHICLE-HANDLING-VALUE", e, f"{name}: {field}: {problem}", fix, level, line=node.line if node else None)

    def variation(self, name: str, v: Item) -> None:
        base = data.base()
        kits = {i.name.lower() for i in self.f.kits + self.around.kits} | {k.lower() for k in base["names"]["kit"]}
        for n in v.item.items("kits"):
            if n.value.lower() not in kits:
                near = difflib.get_close_matches(n.value.lower(), kits, 1, 0.8)
                self.say(
                    "VEHICLE-VARIATION",
                    v,
                    f"{name}: tuning kit {n.value} does not exist",
                    f"did you mean {near[0]}?" if near else "0_default_modkit works for every car",
                    line=n.line,
                )
        own = any(m.root.get("Colors") for _, _, m in self.f.metas + self.around.metas if m.kind == "carcols")
        for c in v.item.items("colors"):
            idx = [int(w) for w in c.text_of("indices").split() if w.isdigit()]
            wrong = [i for i in idx if i > 160]
            if wrong and not own:
                self.say(
                    "VEHICLE-VARIATION", v, f"{name}: colour {wrong[0]} does not exist", "0 to 160: fivemforge data vehicle-colours", line=c.line
                )
        for field, mine, theirs, known in (
            ("sirenSettings", self.f.sirens, self.around.sirens, base["sirens"]),
            ("lightSettings", self.f.lights, self.around.lights, base["lights"]),
        ):
            text = v.text(field)
            if text.isdigit() and 0 < int(text) < 255 and text not in known and int(text) not in {i.id for i in mine + theirs}:
                self.say(
                    "VEHICLE-VARIATION",
                    v,
                    f"{name}: {field} {text} does not exist",
                    "add the entry to carcols.meta, or 0",
                    line=v.item.get(field).line,
                )
        if not any(c.name.lower() == name for c in self.f.cars + self.around.cars) and name not in data.models():
            self.say("VEHICLE-VARIATION", v, f"{name} is in no vehicles.meta", "modelName has to match, or the entry is left over", "info")

    def kits(self) -> None:
        vanilla = {int(k): v for k, v in data.base()["kits"].items()}
        cars = {c.name.lower() for c in self.f.cars}
        for i, k in enumerate(self.f.kits):
            if k.id is None:
                self.say("VEHICLE-KIT-ID", k, f"{k.name} has no id", '<id value="2000" />')
                continue
            if not 0 <= k.id <= 65535:
                self.say("VEHICLE-KIT-ID", k, f"{k.name}: id {k.id} is above 65535 and wraps around", "fivemforge vehicle ids <server> --apply")
            elif k.id > 1023 and self.edition != "legacy":
                self.say(
                    "VEHICLE-KIT-ID",
                    k,
                    f"{k.name}: id {k.id} is unproven above 1023 on FiveM for GTAV Enhanced",
                    "641 to 1023 (not 999) works on both editions: fivemforge vehicle ids <server> --edition both --apply",
                )
            for other in [*self.f.kits[:i], *self.around.kits]:
                if other.id == k.id and (other.name.lower() != k.name.lower() or other.res is not k.res):
                    self.say(
                        "VEHICLE-KIT-ID",
                        k,
                        f"{k.name} and {other.name} ({other.res.name}) both have id {k.id}",
                        "fivemforge vehicle ids <server> --apply",
                    )
                    break
            if vanilla.get(k.id, k.name).lower() != k.name.lower() and k.name not in data.base()["names"]["kit"]:
                self.say("VEHICLE-KIT-ID", k, f"{k.name}: id {k.id} belongs to the game's {vanilla[k.id]}", "fivemforge vehicle ids <server> --apply")
            for field in ("visibleMods", "linkMods"):
                gone = [
                    m.text_of("modelName")
                    for m in k.item.items(field)
                    if _known(m.text_of("modelName"))
                    and not self.streamed(m.text_of("modelName").lower() + ".yft")
                    and not part_of_game(m.text_of("modelName"))
                ]
                if gone and k.name.lower().split("_")[1:2] != ["default"] and cars:
                    self.say(
                        "VEHICLE-FILES",
                        k,
                        f"{k.name}: {len(gone)} tuning parts have no .yft, first {gone[0]}",
                        "a missing part crashes the client in the tuning menu; remove the entry or add the file",
                    )

    def lights(self, what: str, mine: list[Item], theirs: list[Item], vanilla: dict[int, str]) -> None:
        for i, s in enumerate(mine):
            if s.id is None or not 0 < s.id < 255:
                self.say("VEHICLE-SIREN-ID", s, f"{what} {s.name or '(no name)'}: id {s.id} cannot be used", "1 to 254, the field is one byte; fivemforge vehicle ids <server> --apply takes a free one")
                continue
            for other in [*mine[:i], *theirs]:
                if other.id == s.id and (other.res is not s.res or other.name.lower() != s.name.lower()):
                    self.say(
                        "VEHICLE-SIREN-ID",
                        s,
                        f"{what} {s.name} and {other.name} ({other.res.name}) both have id {s.id}",
                        "fivemforge vehicle ids <server> --apply",
                    )
                    break
            if s.id in vanilla and vanilla[s.id].lower() != s.name.lower():
                self.say(
                    "VEHICLE-SIREN-ID",
                    s,
                    f"{what} {s.name}: id {s.id} is the game's {vanilla[s.id]}; its vehicles change too",
                    f"use {max(vanilla) + 1} to 254, unless that is the point",
                    "warning",
                )
            if len(s.item.items("sirens")) > 20:
                self.say("VEHICLE-SIREN-ID", s, f"{s.name} has {len(s.item.items('sirens'))} sirens, the game has room for 20", "remove the rest")

    def duplicates(self) -> None:
        seen: dict[str, Item] = {c.name.lower(): c for c in self.around.cars}
        for c in self.f.cars:
            other = seen.setdefault(c.name.lower(), c)
            if other is not c:
                self.say("VEHICLE-DUPLICATE", c, f"{c.name} is also defined in {other.at}", "keep one; rename or remove the other")
        for name, entries in self.f.handling.items():
            for i, e in enumerate(entries):
                other = next((x for x in [*entries[:i], *self.around.handling.get(name, [])]), None)
                if other:
                    self.say(
                        "VEHICLE-DUPLICATE",
                        e,
                        f"handling {name} is also defined in {other.at}: the one mounted last counts",
                        "keep one, or give it its own name and handlingId",
                    )
