"""All vehicle content of some resources in one place: metas by kind, models, handling entries, kits, sirens, streamed files.

    fleet = Fleet(resources)
    for car in fleet.cars: car.name, car.res, car.file, car.item, car.text("handlingId")
    fleet.handling["MYCAR"], fleet.kits, fleet.sirens, fleet.variations["mycar"]      # lists of Item: who defines it, where
    fleet.stream["mycar.yft"]                                                       # [(resource, path)]

With loose=True a folder needs no manifest and no stream/: every meta counts and model files are found anywhere (an extracted single-player car).

A meta that the manifest does not load is listed in `unloaded` and left out of the rest, except when the resource loads none of that kind: then the
missing data_file line is the mistake and the content still counts.
"""

from __future__ import annotations

import re
import zlib
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from .. import luaparse as lp
from ..ownreads import OwnReads
from ..resources import Resource, find_resources, is_resource
from ..util import ForgeError, joaat, read_text
from . import data, metas

GROUPS = {
    "cover": "VehicleCoverBoundOffsetInfos",
    "explosion": "VehicleExplosionInfos",
    "pov": "POVTuningInfos",
    "scenario": "VehicleScenarioLayoutInfos",
    "driveby": "FirstPersonDriveByLookAroundData",
    "layout": "VehicleLayoutInfos",
}


@dataclass
class Item:
    """One definition: a model, a handling entry, a kit, a siren setting ..."""

    name: str
    res: Resource
    file: str
    meta: metas.Meta
    item: metas.Node
    id: int | None = None

    def text(self, tag: str) -> str:
        return self.item.text_of(tag)

    @property
    def at(self) -> str:
        return f"{self.res.name}/{self.file}:{self.item.line}"


def _id(node: metas.Node) -> int | None:
    try:
        return int(node.text_of("id"), 0)
    except ValueError:
        return None


class Fleet:
    def __init__(self, resources: list[Resource], loose: bool = False):
        self.resources, self.loose = resources, loose
        self.broken: list[tuple[Resource, str, ForgeError]] = []
        self.unloaded: list[tuple[Resource, str, str, str]] = []  # (resource, file, kind, the type it is loaded as or "")
        self.metas: list[tuple[Resource, str, metas.Meta]] = []
        self.cars: list[Item] = []
        self.handling: dict[str, list[Item]] = {}
        self.variations: dict[str, list[Item]] = {}
        self.kits: list[Item] = []
        self.sirens: list[Item] = []
        self.lights: list[Item] = []
        self.names: dict[str, dict[str, Item]] = {k: {} for k in GROUPS}
        self.stream: dict[str, list[tuple[Resource, Path]]] = {}
        for res in resources:
            self._read(res)

    def _read(self, res: Resource) -> None:
        for rel in res.files:
            low = rel.lower()
            if low.endswith((".yft", ".ytd")) and (self.loose or low.startswith(("stream/", "stream_enhanced/"))):
                self.stream.setdefault(low.rsplit("/", 1)[-1], []).append((res, res.path / rel))
        found = []
        for rel in [f for f in res.files if f.lower().endswith((".meta", ".xml"))]:
            with (res.path / rel).open("rb") as f:
                head = f.read(3000)
            if not any(root.encode() in head for root in metas.ROOTS):
                continue
            try:
                found.append((rel, metas.load(res.path / rel)))
            except ForgeError as e:
                self.broken.append((res, rel, e))
        if not found:
            return
        loaded: dict[str, set[str]] = {}
        if self.loose:
            for rel, meta in found:
                self.metas.append((res, rel, meta))
                self._index(res, rel, meta)
            return
        try:
            for e in res.manifest.meta.get("data_file", []):
                for path in [e.extra] if isinstance(e.extra, str) else e.extra if isinstance(e.extra, list) else []:
                    for hit in res.expand(path) if isinstance(path, str) else []:
                        loaded.setdefault(hit, set()).add(e.value.upper())
        except ForgeError:
            pass  # the manifest rules report it
        kinds = {m.kind for rel, m in found if metas.FILE_TYPE.get(m.kind) in loaded.get(rel, ())}
        reads = OwnReads(res)
        for rel, meta in found:
            if metas.FILE_TYPE.get(meta.kind) not in loaded.get(rel, ()):
                if rel not in loaded and reads(rel):
                    continue
                self.unloaded.append((res, rel, meta.kind, " ".join(sorted(loaded.get(rel, ())))))
                if meta.kind in kinds:
                    continue
            self.metas.append((res, rel, meta))
            self._index(res, rel, meta)

    def _index(self, res: Resource, rel: str, meta: metas.Meta) -> None:
        def items(tag, name, upper=False):
            for n in meta.items(tag):
                text = n.text_of(name)
                yield Item(text.upper() if upper else text, res, rel, meta, n, _id(n))

        if meta.kind == "vehicles":
            self.cars += [i for i in items("InitDatas", "modelName") if i.name]
        elif meta.kind == "handling":
            for i in items("HandlingData", "handlingName", True):
                self.handling.setdefault(i.name, []).append(i)
        elif meta.kind == "carvariations":
            for i in items("variationData", "modelName"):
                self.variations.setdefault(i.name.lower(), []).append(i)
        elif meta.kind == "carcols":
            self.kits += items("Kits", "kitName")
            self.sirens += items("Sirens", "name")
            self.lights += items("Lights", "name")
        elif meta.kind == "vehiclelayouts":
            for key, group in GROUPS.items():
                self.names[key].update({i.name: i for i in items(group, "Name")})

    # -- things found on demand
    @cached_property
    def labels(self) -> tuple[dict[str, str], set[str]]:
        """({LABEL: text} of every AddTextEntry with constants, resources that add entries from variables)."""
        known: dict[str, str] = {}
        dynamic: set[str] = set()
        for res in self.resources:
            for rel in res.client_files() if res.manifest_path else []:
                if rel.endswith(".lua"):
                    text = read_text(res.path / rel) if (res.path / rel).is_file() else ""
                    if "AddTextEntry" not in text:
                        continue
                    try:
                        tree = lp.parse(text)
                    except (lp.LuaSyntaxError, RecursionError):
                        dynamic.add(res.name)
                        continue
                    for call in lp.walk(tree):
                        if call.k == "Call" and lp.callee(call) == "AddTextEntry" and len(call.args) > 1:
                            if call.args[0].k in ("Str", "Hash"):
                                known[str(call.args[0].value).upper()] = call.args[1].value if call.args[1].k == "Str" else ""
                            else:
                                dynamic.add(res.name)
                elif rel.endswith((".js", ".dll")) and b"AddTextEntry" in _head(res.path / rel, 1 << 20):
                    dynamic.add(res.name)
        return known, dynamic

    def has_audio(self, name: str) -> bool:
        """Whether the game or one of these resources has an engine sound with this name."""
        return is_sound(name, (res.path / rel for res in self.resources for rel in res.files))


def is_sound(name: str, files) -> bool:
    """An engine sound of the game, a bare hash, or an audio object in one of the .dat151.rel files."""
    if name.lower() in data.audio_names() or re.match(r"(0x|hash_)", name, re.I):
        return True
    want = joaat(name).to_bytes(4, "little")
    return any(want in f.read_bytes() for f in files if f.name.lower().endswith(".dat151.rel"))


def _head(path: Path, size: int) -> bytes:
    try:
        with open(path, "rb") as f:
            return f.read(size)
    except OSError:
        return b""


def texture_names(ytd: Path, pattern: str) -> list[str] | None:
    """Names in a texture dictionary that match; None when the file cannot be read here (escrowed or not a resource)."""
    raw = ytd.read_bytes()
    if raw[:4] != b"RSC7":
        return None
    try:
        raw = zlib.decompressobj(-15).decompress(raw[16:], 64 << 20)
    except zlib.error:
        return None
    return sorted({m.decode("ascii").lower() for m in re.findall(rb"(?i)(?<![\w])" + pattern.encode() + rb"(?=\0)", raw)})


def surroundings(resources: list[Resource]) -> list[Resource]:
    """The other resources of the server these belong to: everything below the nearest folder called resources, else what lies next to them."""
    mine = {r.path for r in resources}
    for r in resources:
        above = r.path.parents
        root = next((d for d in above if d.name.lower() == "resources"), None)
        near = find_resources(root) if root else [Resource(d) for d in sorted(above[0].iterdir()) if is_resource(d)] if above[0].is_dir() else []
        if near:
            return [x for x in near if x.path not in mine]
    return []


def part_of_game(name: str) -> bool:
    """A tuning part that belongs to a car of the game, judged by its prefix."""
    return name.lower().split("_")[0] in _prefixes()


def _prefixes() -> set[str]:
    return set(data.base()["parts"])
