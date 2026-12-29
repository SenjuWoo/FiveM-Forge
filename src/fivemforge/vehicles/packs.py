"""Vehicles as parts that can be put together and taken apart: read from resources, given free ids, written as one resource.

    parts, left = read(Fleet([Resource(folder)]))    # one Part per car, each with everything it needs; `left` = what belongs to no car
    ids = Ids(Fleet(other resources)); settle(parts, ids)
    write(folder, "my_pack", parts)

A Part holds plain data (metas.obj), so what is written is clean, canonical XML with only the items the cars use.
"""

from __future__ import annotations

import difflib
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .. import luaparse as lp
from .. import rage
from ..resources import Resource
from ..util import ForgeError, joaat, read_text, sha256, write_text
from . import data, metas
from .fleet import Fleet

FILE_OF = {
    "handling": "handling.meta",
    "vehiclelayouts": "vehiclelayouts.meta",
    "vehicles": "vehicles.meta",
    "carcols": "carcols.meta",
    "carvariations": "carvariations.meta",
}
DEFAULT_KIT = {"VEHICLE_TYPE_BIKE": "0_bike_modkit", "VEHICLE_TYPE_QUADBIKE": "0_bike_modkit"}
SPARE = 999  # the game's placeholder kit


@dataclass
class Part:
    name: str
    init: dict | None = None  # the vehicles.meta item
    parents: list[tuple[str, str]] = field(default_factory=list)  # (parent, child) texture dictionaries
    handling: dict[str, dict] = field(default_factory=dict)
    variation: dict | None = None
    kits: dict[str, dict] = field(default_factory=dict)
    sirens: dict[int, dict] = field(default_factory=dict)
    lights: dict[int, dict] = field(default_factory=dict)
    layouts: dict[str, dict[str, dict]] = field(default_factory=dict)  # group -> name -> item
    files: dict[str, Path] = field(default_factory=dict)  # "stream/x.yft" -> where it is now
    texts: dict[str, str] = field(default_factory=dict)
    source: str = ""

    def rename(self, new: str) -> None:
        """Another model name: metas and files; handling, label and texture dictionary follow when they carry the old name."""
        old = self.name.lower()
        self.init["audioNameHash"] = self.init.get("audioNameHash") or self.name  # an empty one means the model name
        for key in ("modelName", "txdName", "handlingId", "gameName"):
            if self.init.get(key, "").lower() == old:
                self.init[key] = new.upper() if key in ("handlingId", "gameName") else new
        if self.variation:
            self.variation["modelName"] = new
        self.parents = [(p, new if c.lower() == old else c) for p, c in self.parents]
        for name in [n for n in self.handling if n.lower() == old]:
            row = self.handling.pop(name)
            row["handlingName"] = new.upper()
            self.handling[new.upper()] = row
        for key in [k for k in self.texts if k.lower() == old]:
            self.texts[new.upper()] = self.texts.pop(key)
        # tuning parts are named after the car: two cars made from the same source must not stream the same names
        used = {s.lower() for k in self.kits.values() for s in _strings(k)} | {n.lower() for pair in self.parents for n in pair}
        parts = {
            s: new + s[len(old) :]
            for t in self.files
            for s in [t.rsplit("/", 1)[-1].rsplit(".", 1)[0].removesuffix("_hi").removesuffix("+hi")]
            if s.startswith(old + "_") and s in used
        }
        self.kits = {n: _swap(k, parts) for n, k in self.kits.items()}
        self.parents = [(parts.get(p.lower(), p), parts.get(c.lower(), c)) for p, c in self.parents]

        def moved(target: str) -> str:
            folder, _, file = target.rpartition("/")
            m = re.fullmatch(r"(.+?)(_hi|\+hi|)(\.\w+)", file)
            stem = new if m[1] == old else parts.get(m[1])
            return f"{folder}/{stem}{m[2]}{m[3]}" if stem else target

        self.files = {moved(k): v for k, v in self.files.items()}
        self.name = new


# ---- reading ------------------------------------------------------------------------------------------------


def _row(item) -> dict:
    return metas.obj(item.item)[1]


def _swap(value, names: dict[str, str]):
    """The same data with whole strings replaced."""
    if isinstance(value, dict):
        return {k: _swap(v, names) for k, v in value.items()}
    if isinstance(value, list):
        return [_swap(v, names) for v in value]
    return names.get(value.lower(), value) if isinstance(value, str) else value


def _strings(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)
    elif value:
        yield value


def label_keys(part: Part) -> list[str]:
    """Every text key a car may need: its name, its make and whatever its tuning kits mention."""
    keys = [part.init.get("gameName", ""), part.init.get("vehicleMakeName", ""), *(s for k in part.kits.values() for s in _strings(k))]
    return [k for k in dict.fromkeys(keys) if k]


def game_names() -> set[str]:
    base = data.base()
    return {n for names in base["names"].values() for n in names} | set(base["layouts"])


def _layouts(init: dict, fleet: Fleet) -> dict[str, dict[str, dict]]:
    """The layout items a car uses, followed through their references. What the game has under the same name stays with the game."""
    index: dict[str, tuple[str, dict]] = {}
    for _, _, meta in fleet.metas:
        if meta.kind == "vehiclelayouts":
            for group in meta.root:
                for item in meta.items(group.tag):
                    index[item.text_of("Name")] = group.tag, metas.obj(item)[1]
    out: dict[str, dict[str, dict]] = {}
    todo, seen = list(_strings(init)), game_names() | {""}
    while todo and index:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        if name in index:
            group, row = index[name]
            out.setdefault(group, {})[name] = row
            todo += _strings(row)
    return out


def streamed(fleet: Fleet, name: str) -> dict[str, Path]:
    """Every copy of a streamed file, Legacy and Enhanced."""
    out = {}
    for res, path in fleet.stream.get(name.lower(), []):
        first = path.relative_to(res.path).parts[0].lower()
        out[f"{'stream_enhanced' if first == 'stream_enhanced' else 'stream'}/{name.lower()}"] = path
    return out


def read(fleet: Fleet) -> tuple[list[Part], dict]:
    """(one Part per car, leftovers). With two definitions of a car the last one counts, as in the game."""
    parents = {
        i.text_of("child").lower(): i.text_of("parent").lower()
        for _, _, m in fleet.metas
        if m.kind == "vehicles"
        for i in m.items("txdRelationships")
    }
    labels, used = fleet.labels[0], set()
    parts: dict[str, Part] = {}
    for car in fleet.cars:
        part = Part(car.name.lower(), _row(car), source=car.res.name)
        name, txd = part.name, (car.text("txdName") or car.name).lower()
        part.init["modelName"], part.init["txdName"] = name, txd
        for file in (f"{name}.yft", f"{name}_hi.yft", f"{txd}.ytd", f"{txd}+hi.ytd", f"{name}.ycd"):
            part.files.update(streamed(fleet, file))
        child = txd
        while child in parents and len(part.parents) < 8:
            part.parents.append((parents[child], child))
            child = parents[child]
            part.files.update({**streamed(fleet, f"{child}.ytd"), **streamed(fleet, f"{child}+hi.ytd")})
        wanted = car.text("handlingId").upper()
        if wanted in fleet.handling:
            part.handling[wanted] = {**_row(fleet.handling[wanted][-1]), "handlingName": wanted}
        if name in fleet.variations:
            v = part.variation = {**_row(fleet.variations[name][-1]), "modelName": name}
            for kit in v.get("kits") or []:
                hit = next((k for k in reversed(fleet.kits) if k.name.lower() == kit.lower()), None)
                if hit:
                    part.kits[hit.name] = row = _row(hit)
                    for mod in [*(row.get("visibleMods") or []), *(row.get("linkMods") or [])]:
                        for file in (".yft", "_hi.yft", ".ytd"):
                            part.files.update(streamed(fleet, mod.get("modelName", "") + file))
            for key, items, into in (("sirenSettings=", fleet.sirens, part.sirens), ("lightSettings=", fleet.lights, part.lights)):
                hit = next((s for s in reversed(items) if str(s.id) == v.get(key)), None)
                if hit:
                    into[hit.id] = _row(hit)
        part.layouts = _layouts(part.init, fleet)
        part.texts = {k: labels[k.upper()] for k in label_keys(part) if labels.get(k.upper())}
        used |= {p for p in part.files.values()}
        parts[name] = part
    left = {
        "files": sorted({p for rows in fleet.stream.values() for _, p in rows} - used),
        "handling": {n: _row(e[-1]) for n, e in fleet.handling.items() if not any(n in p.handling for p in parts.values())},
        "texts": {k: v for k, v in labels.items() if v and not any(k in map(str.upper, p.texts) for p in parts.values())},
    }
    return list(parts.values()), left


# ---- ids ------------------------------------------------------------------------------------------------------


class Ids:
    """Which kit, siren and light ids are taken by the game and by other resources."""

    def __init__(self, around: Fleet | None = None, edition: str = "legacy"):
        base = data.base()
        self.edition = edition
        self.kits = {int(k): v.lower() for k, v in base["kits"].items()}
        self.sirens = {int(k): v["name"].lower() for k, v in base["sirens"].items()}
        self.lights = {int(k): v.lower() for k, v in base["lights"].items()}
        for f in [around] if around else []:
            self.kits.update({k.id: k.name.lower() for k in f.kits if k.id is not None})
            self.sirens.update({k.id: k.name.lower() for k in f.sirens if k.id is not None})
            self.lights.update({k.id: k.name.lower() for k in f.lights if k.id is not None})

    def kit(self, name: str) -> int:
        """A free kit id. It starts at a place made from the name, so two servers rarely pick the same one."""
        low, high = (2000, 65000) if self.edition == "legacy" else (641, 1023)
        span = high - low + 1
        for i in range(span):
            n = low + (joaat(name) + i) % span
            if n not in self.kits and n != SPARE:
                return n
        raise ForgeError(f"no free kit id between {low} and {high}", "remove kits nobody uses: fivemforge vehicle ids <server>")

    def small(self, what: str) -> int:
        """A free siren or light id: one byte, so above the game's own."""
        table = getattr(self, what)
        for n in [*range(254, max(k for k in table if k < 255 and k < (21 if what == "sirens" else 218)), -1)]:
            if n not in table:
                return n
        raise ForgeError(f"all {what} ids up to 254 are taken", "let cars share one setting: point sirenSettings at an existing id")


def settle(parts: list[Part], ids: Ids) -> list[dict]:
    """Give every kit, siren and light a free id, in place. Returns what changed."""
    out = []
    shared: dict[tuple, tuple[int, str]] = {}  # the same item used by several cars keeps one new id
    for p in parts:
        for name, kit in list(p.kits.items()):
            old = int(kit.get("id=", "-1"))
            key = "kit", p.source, name
            if key not in shared:
                free = 0 <= old <= (65535 if ids.edition == "legacy" else 1023) and old not in ids.kits
                new = old if free else ids.kit(name)
                shared[key] = new, name if free else f"{new}_{p.name}_modkit"
                ids.kits[new] = shared[key][1].lower()
                if not free:
                    out.append({"kit": name, "from": old, "to": new, "name": shared[key][1], "vehicle": p.name})
            new, title = shared[key]
            kit = p.kits.pop(name)
            kit["id="], kit["kitName"] = str(new), title
            p.kits[title] = kit
            p.variation["kits"] = [title if k.lower() == name.lower() else k for k in p.variation["kits"]]
        for what, field_name in (("sirens", "sirenSettings="), ("lights", "lightSettings=")):
            table = getattr(p, what)
            for old, row in list(table.items()):
                key = what, p.source, old
                if key not in shared:
                    new = old if 0 < old < 255 and old not in getattr(ids, what) else ids.small(what)
                    shared[key] = new, row["name"]
                    getattr(ids, what)[new] = row["name"].lower()
                    if new != old:
                        out.append({what[:-1]: row["name"], "from": old, "to": new, "vehicle": p.name})
                new = shared[key][0]
                table.pop(old)
                table[new] = {**row, "id=": str(new)}
                if p.variation.get(field_name) == str(old):
                    p.variation[field_name] = str(new)
    return out


def share(parts: list[Part]) -> Part | None:
    """Move what several cars use into one part of its own, so nothing exists twice."""
    common = Part("shared")
    for what in ("handling", "kits", "sirens", "lights", "files"):
        count: dict = {}
        for p in parts:
            for key in getattr(p, what):
                count[key] = count.get(key, 0) + 1
        for key in [k for k, n in count.items() if n > 1]:
            for p in parts:
                if key in getattr(p, what):
                    getattr(common, what)[key] = getattr(p, what).pop(key)
    groups: dict[tuple, int] = {}
    for p in parts:
        for group, rows in p.layouts.items():
            for name in rows:
                groups[group, name] = groups.get((group, name), 0) + 1
    for (group, name), n in groups.items():
        if n > 1:
            for p in parts:
                if name in p.layouts.get(group, {}):
                    common.layouts.setdefault(group, {})[name] = p.layouts[group].pop(name)
    for p in parts:
        p.layouts = {g: rows for g, rows in p.layouts.items() if rows}
    seen: set[tuple[str, str]] = set()
    for p in parts:
        p.parents, fresh = [r for r in p.parents if r not in seen], set(p.parents)
        seen |= fresh
    return common if any(getattr(common, w) for w in ("handling", "kits", "sirens", "lights", "files", "layouts")) else None


# ---- writing ------------------------------------------------------------------------------------------------------


def lua_text(text: str) -> str:
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'").replace("\n", " ") + "'"


def documents(p: Part) -> dict[str, str]:
    """{file name: XML} of one part."""
    out = {}
    if p.handling:
        out["handling"] = metas.document(
            "CHandlingDataMgr", {"HandlingData": [{"!": "CHandlingData", **{k: v for k, v in h.items() if k != "!"}} for h in p.handling.values()]}
        )
    if p.layouts:
        order = list(data.table("schema")["structs"]["CVehicleMetadataMgr"])
        out["vehiclelayouts"] = metas.document("CVehicleMetadataMgr", {g: list(p.layouts[g].values()) for g in sorted(p.layouts, key=order.index)})
    if p.init:
        out["vehicles"] = metas.document(
            "CVehicleModelInfo__InitDataList",
            {
                "residentTxd": "vehshare",
                "residentAnims": [],
                "InitDatas": [{k: v for k, v in p.init.items() if k not in data.EXTRA}],
                "txdRelationships": [{"parent": a, "child": b} for a, b in p.parents],
            },
        )
    if p.kits or p.sirens or p.lights:
        rows = {"Kits": list(p.kits.values()), "Lights": list(p.lights.values()), "Sirens": list(p.sirens.values())}
        out["carcols"] = metas.document("CVehicleModelInfoVarGlobal", {k: v for k, v in rows.items() if v})
    if p.variation:
        out["carvariations"] = metas.document("CVehicleModelInfoVariation", {"variationData": [p.variation]})
    return out


def manifest(title: str, kinds: set[str], many: bool, client=(), server=(), files=(), lines=(), depends=()) -> str:
    folder = "data/**/" if many else "data/"
    out = ["fx_version 'cerulean'", "game 'gta5'", "", f"description {lua_text(title)}", "version '1.0.0'", ""]
    if kinds or files:
        out += ["files {", *([f"    '{folder}*.meta',"] if kinds else []), *(f"    '{f}'," for f in files), "}", ""]
    out += [f"data_file '{metas.FILE_TYPE[k]}' '{folder}{FILE_OF[k]}'" for k in FILE_OF if k in kinds]
    out += lines
    for what, names in (("client_scripts", client), ("server_scripts", server), ("dependencies", depends)):
        if names:
            out += ["", f"{what} {{", *(f"    '{n}'," for n in names), "}"]
    return "\n".join(out) + "\n"


def names_lua(texts: dict[str, str]) -> str:
    return "-- the names players see: the keys are gameName and vehicleMakeName of vehicles.meta and the labels of tuning parts\n" + "".join(
        f"AddTextEntry({lua_text(k)}, {lua_text(v)})\n" for k, v in sorted(texts.items())
    )


def prepare(dest: Path, force: bool) -> None:
    if dest.exists() and any(dest.iterdir()) and not force:
        raise ForgeError(f"{dest} already exists", "choose another name, or add --force to write into it")


def write(
    dest: Path,
    title: str,
    parts: list[Part],
    *,
    texts: dict | None = None,
    extra_files: dict[str, Path] | None = None,
    audio: Audio | None = None,
    scripts: dict[str, list[str]] | None = None,
    depends=(),
    server_files: dict[str, str] | None = None,
) -> dict:
    """Write one resource. `extra_files` = {target: source}; `scripts` = {"client": [...], "server": [...]} already among the files."""
    many = len(parts) > 1
    kinds: set[str] = set()
    texts, extra = dict(texts or {}), dict(extra_files or {})
    stale = {f for f in (dest / "data").rglob("*.meta") if f.name in FILE_OF.values()}
    for p in parts:
        for kind, xml in documents(p).items():
            kinds.add(kind)
            meta = dest / "data" / (p.name if many else "") / FILE_OF[kind]
            write_text(meta, xml)
            stale.discard(meta)
        texts.update(p.texts)
        for target, src in p.files.items():
            folder, _, file = target.partition("/")
            extra[f"{folder}/{p.name}/{file}" if many else target] = src
    for f in stale:  # --force over an earlier version: the new manifest does not load them, and their ids would count as taken
        f.unlink()
    if audio:
        extra.update(audio.files)
    for target, src in extra.items():
        (dest / target).parent.mkdir(parents=True, exist_ok=True)
        if (dest / target).resolve() != Path(src).resolve():
            shutil.copyfile(src, dest / target)
    client, server = list((scripts or {}).get("client", [])), list((scripts or {}).get("server", []))
    if texts:
        write_text(dest / "client" / "names.lua", names_lua(texts))
        client.insert(0, "client/names.lua")
    for name, text in (server_files or {}).items():
        write_text(dest / name, text)
        server.append(name)
    write_text(
        dest / "fxmanifest.lua",
        manifest(title, kinds, many, client, server, sorted(f for f in (audio.files if audio else ())), audio.lines if audio else (), depends),
    )
    return {
        "vehicles": [p.name for p in parts if p.init],
        "metas": sorted(FILE_OF[k] for k in kinds),
        "removed": sorted(f.relative_to(dest).as_posix() for f in stale),
        "model_files": sum(t.startswith("stream") for t in extra),
    }


# ---- sounds and scripts of a resource ---------------------------------------------------------------------------------


@dataclass
class Audio:
    lines: list[str] = field(default_factory=list)
    files: dict[str, Path] = field(default_factory=dict)

    def add(self, other: Audio) -> list[str]:
        """Take the sounds of another resource. Returns files with the same name and other content; those stay out."""
        clash = [t for t, p in other.files.items() if t in self.files and sha256(self.files[t]) != sha256(p)]
        self.files.update({t: p for t, p in other.files.items() if t not in clash})
        self.lines += [x for x in other.lines if x not in self.lines]
        return clash


def audio_of(res: Resource) -> Audio:
    out = Audio()
    if not res.manifest_path:
        return out
    for e in res.manifest.meta.get("data_file", []):
        if e.value.upper().startswith("AUDIO_") and isinstance(e.extra, str):
            out.lines.append(f"data_file '{e.value.upper()}' '{e.extra}'")
            stem = e.extra.replace("\\", "/")
            for rel in res.files:
                # a sound file is named without its last extensions, a wave pack is a folder of .awc files
                if (
                    rel.startswith(stem + "/")
                    or rel == stem
                    or rel.startswith(re.sub(r"\.dat$", ".dat", stem))
                    and rel.endswith((".rel", ".nametable"))
                ):
                    out.files[rel] = res.path / rel
    return out


def scripts_of(res: Resource) -> tuple[dict[str, list[str]], list[str]]:
    """({side: scripts that do more than name vehicles}, manifest entries a merge cannot carry over)."""
    out: dict[str, list[str]] = {"client": [], "server": []}
    if not res.manifest_path:
        return out, []
    for side in out:
        for e in res.manifest.meta.get(f"{side}_script", []) + (res.manifest.meta.get("shared_script", []) if side == "client" else []):
            out[side] += [
                f for f in ([e.value] if e.value.startswith("@") else res.expand(e.value)) if f.startswith("@") or not only_names(res.path / f)
            ]
    rest = [k for k in ("ui_page", "export", "server_export", "loadscreen", "this_is_a_map", "provide") if res.manifest.meta.get(k)]
    return out, rest


def only_names(path: Path) -> bool:
    """A Lua file whose every call is AddTextEntry, maybe inside a thread."""
    if path.suffix != ".lua" or not path.is_file():
        return False
    try:
        tree = lp.parse(read_text(path))
    except (lp.LuaSyntaxError, RecursionError):
        return False
    calls = [lp.callee(n) for n in lp.walk(tree) if n.k == "Call"]
    return (
        bool(calls)
        and "AddTextEntry" in calls
        and set(calls) <= {"AddTextEntry", "CreateThread", "Citizen.CreateThread", "AddTextEntryByHash", "GetHashKey", "joaat"}
    )


# ---- merge and split -----------------------------------------------------------------------------------------------------


def merge(resources: list[Resource], dest: Path, title: str, ids: Ids, extras: list[Resource] = ()) -> dict:
    """`extras` have no car of their own but files, kits or sounds the cars use."""
    parts: list[Part] = []
    dropped, by_hand, extra, texts, audio = [], [], {}, {}, Audio()
    hand: dict[str, dict] = {}

    def loose(res: Resource, files) -> None:
        for path in files:
            top = "stream_enhanced" if path.relative_to(res.path).parts[0].lower() == "stream_enhanced" else "stream"
            target = f"{top}/other/{path.name.lower()}"
            if target in extra and sha256(extra[target]) != sha256(path):
                dropped.append(f"{path.name} of {res.name}: another resource has a different file with this name")
            extra.setdefault(target, path)

    for res in resources:
        fleet = Fleet([res, *extras])
        if fleet.broken:
            r, rel, e = fleet.broken[0]
            raise ForgeError(f"{r.name}/{rel}: {e}", e.fix, next=f"fivemforge vehicle check {quoted(res.path)}")
        mine, left = read(fleet)
        for p in mine:
            twin = next((x for x in parts if x.name == p.name), None)
            if twin:
                dropped.append(f"{p.name}: kept from {twin.source}, left out from {res.name}")
                continue
            for hid in list(p.handling):
                other = next((x for x in parts if hid in x.handling), None)
                if other and other.handling[hid] != p.handling[hid]:
                    new = p.name.upper()
                    p.handling[new] = {**p.handling.pop(hid), "handlingName": new}
                    p.init["handlingId"] = new
                    dropped.append(f"{p.name}: its handling {hid} is now {new}, {other.name} uses {hid} with other values")
            for target, path in p.files.items():
                other = next((x for x in parts if target in x.files), None)
                if other and sha256(other.files[target]) != sha256(path):
                    p.files[target] = other.files[target]
                    dropped.append(
                        f"{path.name}: {other.source} and {res.name} have different files with this name, the one of {other.source} stays. "
                        f"Rename the file and its name in the metas of {res.name} first to keep both"
                    )
            parts.append(p)
        texts.update(left["texts"])
        hand.update({k: v for k, v in left["handling"].items() if k not in hand})
        loose(res, [f for f in left["files"] if res.path in f.parents])
    used = {f for p in parts for f in p.files.values()}
    for res in extras:
        loose(res, sorted({f for rows in Fleet([res]).stream.values() for _, f in rows} - used))
    for res in [*resources, *extras]:
        dropped += [f"{c} of {res.name}: another resource has a different sound file with this name" for c in audio.add(audio_of(res))]
        scripts, rest = scripts_of(res)
        if any(scripts.values()) or rest:
            by_hand.append(
                {"resource": res.name, "scripts": sorted({x for s in scripts.values() for x in s}), **({"manifest": rest} if rest else {})}
            )
    if not parts:
        raise ForgeError("no vehicle in these resources", "a vehicle resource has a vehicles.meta with an <InitDatas> item")
    streamed = {(t.split("/")[0], t.rsplit("/", 1)[-1]): f for p in parts for t, f in p.files.items()}
    for target, path in list(extra.items()):  # a file may lie in the folder of another car
        twin = streamed.get((target.split("/")[0], path.name.lower()))
        if twin:
            del extra[target]
            if sha256(twin) != sha256(path):
                dropped.append(f"{path.name}: there are two different files with this name, the one next to its car stays")
    hand = {k: v for k, v in hand.items() if not any(k in p.handling for p in parts)}
    changed = settle(parts, ids)
    twins, pictures = same_files(parts), same_textures(parts)
    common = share(parts)
    if common:
        common.handling.update(hand)
        parts.append(common)
    elif hand:
        parts.append(Part("shared", handling=hand))
    out = write(dest, title, parts, texts=texts, extra_files=extra, audio=audio)
    return {**out, "new_ids": changed, "changed": dropped, "same_content": twins, "same_textures": pictures, "scripts_not_merged": by_hand}


def same_files(parts: list[Part]) -> list[dict]:
    """Different names, same bytes: textures that could be one shared dictionary."""
    seen: dict[str, list[tuple[str, Path]]] = {}
    paths = {(t.rsplit("/", 1)[-1], p) for part in parts for t, p in part.files.items()}
    sizes: dict[int, list] = {}
    for name, p in paths:
        sizes.setdefault(p.stat().st_size, []).append((name, p))
    for rows in sizes.values():
        if len({n for n, _ in rows}) > 1:
            for name, p in rows:
                seen.setdefault(sha256(p), []).append((name, p))
    return [
        {"files": sorted({n for n, _ in rows}), "mb_each": round(rows[0][1].stat().st_size / 1e6, 2)}
        for rows in seen.values()
        if len({n for n, _ in rows}) > 1
    ]


def same_textures(parts: list[Part], most: int = 200 << 20) -> list[dict]:
    """The same picture in several dictionaries: loaded once per car. Stops at `most` bytes of dictionaries."""
    if not rage.probe()["ready"]:
        return []
    seen: dict[str, dict[str, tuple[str, int]]] = {}
    done, budget = set(), most
    with tempfile.TemporaryDirectory(prefix="forge-merge-") as t:
        for target, path in sorted((t, p) for part in parts for t, p in part.files.items() if t.startswith("stream/") and t.endswith(".ytd")):
            name, digest = target.rsplit("/", 1)[-1], sha256(path)
            if digest in done or "edition" not in rage.header(path):  # the same dictionary twice is reported as a file; escrowed ones cannot be read
                continue
            done.add(digest)
            budget -= path.stat().st_size
            if budget < 0:
                break
            folder = Path(t) / str(len(done))
            for row in rage.get_textures(path, folder)["textures"]:
                file = folder / Path(row["file"]).name
                if file.stat().st_size > 1 << 16:
                    seen.setdefault(sha256(file), {})[name] = row["texture"]["name"], file.stat().st_size
            shutil.rmtree(folder)
    rows = [
        {"texture": next(iter(d.values()))[0], "in": sorted(d), "mb_each": round(next(iter(d.values()))[1] / 1e6, 2)}
        for d in seen.values()
        if len(d) > 1
    ]
    return sorted(rows, key=lambda r: -r["mb_each"] * (len(r["in"]) - 1))


def split(res: Resource, dest: Path, only: list[str] = ()) -> dict:
    fleet = Fleet([res])
    if fleet.broken:
        _, rel, e = fleet.broken[0]
        raise ForgeError(f"{rel}: {e}", e.fix)
    parts, left = read(fleet)
    unknown = [n for n in only if n.lower() not in {p.name for p in parts}]
    if unknown:
        near = difflib.get_close_matches(unknown[0].lower(), [p.name for p in parts], 3, 0.5)
        raise ForgeError(
            f"{res.name} has no vehicle {unknown[0]!r}", f"closest: {', '.join(near)}" if near else f"it has {', '.join(p.name for p in parts[:10])}"
        )
    if not parts:
        raise ForgeError(f"{res.name} has no vehicle", "a vehicle resource has a vehicles.meta with an <InitDatas> item")
    common = share(parts)
    chosen = [p for p in parts if not only or p.name in {n.lower() for n in only}]
    sound, owners = audio_of(res), {}
    for p in chosen:
        owners[p.name] = _sound_for(p, sound)
    made = {}
    shared_name = f"{res.name}_shared"
    if common:
        write(dest / shared_name, f"Files several vehicles of {res.name} use", [common])
        made[shared_name] = "files, kits and handling used by more than one vehicle; start it with the others"
    for p in chosen:
        write(dest / p.name, p.texts.get(p.init.get("gameName", ""), p.name), [p], audio=owners[p.name], depends=[shared_name] if common else ())
        made[p.name] = len(p.files)
    scripts, rest = scripts_of(res)
    taken = {f for a in owners.values() if a for f in a.files}
    out = {"resources": made}
    for key, value in (
        ("files_not_moved", [p.name for p in left["files"]]),
        ("sounds_not_moved", sorted(set(sound.files) - taken) if not only else []),
        ("scripts_not_moved", sorted({x for s in scripts.values() for x in s})),
        ("manifest_not_moved", rest),
    ):
        if value:
            out[key] = value[:20]
    return out


def _sound_for(p: Part, sound: Audio) -> Audio | None:
    """The sound files that define this car's engine: the dat151 that knows its name, everything with the same stem, and the wave files its
    sound data names. A dat54 names a wave file by the hash of pack/file."""
    name = p.init.get("audioNameHash") or p.name
    want = joaat(name).to_bytes(4, "little")
    game = [f for f, path in sound.files.items() if f.endswith(".dat151.rel") and want in path.read_bytes()]
    if not game:
        return None
    stems = {re.sub(r"(_game|_sounds|_amp|_mix)?\.dat.*$", "", f.rsplit("/", 1)[-1]).lower() for f in game}
    mine = {f: path for f, path in sound.files.items() if any(s in f.lower() for s in stems)}
    data = b"".join(path.read_bytes() for f, path in mine.items() if ".dat54" in f)
    for f, path in sound.files.items():
        if f.endswith(".awc") and joaat("/".join(f[:-4].split("/")[-2:])).to_bytes(4, "little") in data:
            mine[f] = path
    lines = [x for x in sound.lines if any(s in x.lower() for s in stems) or any(f.startswith(x.split("'")[-2] + "/") for f in mine)]
    return Audio(lines, mine)


def sounds_for(parts: list[Part], sound: Audio) -> Audio:
    """The sounds these cars use, out of everything a pack brings."""
    out = Audio()
    for p in parts:
        found = _sound_for(p, sound)
        if found:
            out.add(found)
    return out


def quoted(path) -> str:
    """A path for a command line: forward slashes work in every shell."""
    text = str(path).replace("\\", "/")
    return f'"{text}"' if re.search(r"[\s\[\]()&]", text) else text
