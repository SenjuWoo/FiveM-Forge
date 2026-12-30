"""Where the data tables come from: upstream repositories at a pinned commit, and how each file becomes a small table.

    shipped     facts of the public FiveM docs and of bob74_ipl (MIT); built into knowledge/data by `python -m fivemforge.data_sources`
    downloaded  game dumps and enums without a licence; condensed into <home>/data/tables on first use or by `fivemforge setup gamedata`

A builder gets read(path) -> text and returns {table: (columns, rows)}. Adding a table means one builder here and one line in
data.CATALOG.
"""
from __future__ import annotations

import gzip
import html
import json
import re
from collections import namedtuple
from pathlib import Path

from .util import KNOWLEDGE, ForgeError, data_dir, dumps, fetch_bytes, github_tar, home, load_json, write_bytes, write_text

SHIPPED = KNOWLEDGE / "data"


# Named tuples, not dataclasses: `plan` and `native` load this file, and the module behind dataclass takes longer than the file.
# date: of the pinned commit; build: the game build the data describes.
Source = namedtuple("Source", "id title repo commit date build licence branch",
                    defaults=("", "", "", "", "none stated: downloaded, never bundled", "master"))


SOURCES = {
    s.id: s
    for s in (
        Source(
            "docs",
            "FiveM documentation",
            "citizenfx/fivem-docs",
            "7b1fd1df63e1ef0eb94ebbe99ee2d54f3473af69",
            "2026-12-23",
            licence="none stated: ids and names restated",
        ),
        Source("bob74", "bob74_ipl", "Bob74/bob74_ipl", "037dd6c71f6894be771e9343008223d7a3305d79", "2026-10-04", "3889", "MIT"),
        Source("dumps", "gta-v-data-dumps", "DurtyFree/gta-v-data-dumps", "b65684e00f689fdec405c5f1055322c802d3c895", "2026-06-09", "3751"),
        Source("enums", "alloc8or enums", date="2026-09-15"),
        Source("pools", "Cfx.re pool size limits"),
    )
}
ENUM_URL = "https://alloc8or.re/gta5/doc/enums/"
POOL_URL = "https://gss.cfx-services.net/v1/public/pool-size-limits/"

# SHA-256 of every downloaded file at the pinned commit.
PINS: dict[str, str] = load_json(SHIPPED / "pins.json") if (SHIPPED / "pins.json").is_file() else {}

Rows = tuple[list[str], list[list]]


# One builder: the files it reads, the tables it makes, and fn(read) that makes them. `large` files are only fetched when a query needs them.
Build = namedtuple("Build", "source files tables fn large", defaults=(False,))
BUILDS: list[Build] = []


def builds(source: str, files, tables, large: bool = False):
    def wrap(fn):
        BUILDS.append(
            Build(source, [files] if isinstance(files, str) else list(files), [tables] if isinstance(tables, str) else list(tables), fn, large)
        )
        return fn
    return wrap


# ---- FiveM documentation --------------------------------------------------------------------------------

REF = "content/docs/game-references/"


def _page(read, name: str) -> str:
    return re.sub(r"<!--.*?-->", "", read(REF + name + ".md").replace("\r\n", "\n"), flags=re.S)


def _table(text: str) -> list[list[str]]:
    """Cells of every markdown table row, without markup."""
    rows = []
    for line in text.split("\n"):
        if line.startswith("|") and not re.match(r"^\|\s*:?-{2,}", line):
            cells = [html.unescape(re.sub(r"<[^>]+>", "", c)).replace("\\", "").strip().strip("`*") for c in re.split(r"(?<!\\)\|", line)[1:-1]]
            rows.append(cells)
    return rows


@builds("docs", REF + "blips.md", ["blips", "blip-colours"])
def _blips(read):
    text = _page(read, "blips")
    cut = text.index("## Blip colors")
    sprites = re.findall(r'class="blip">.*?<strong>(\d+)</strong><br>([^<]+)', text[:cut])
    colours = re.findall(r"background-color:\s*(#\w+)[^>]*></div><span><strong>(\d+)(?: \((\w+)\))?</strong>(?:<br>([^<]*))?", text[cut:])
    return {"blips": (["id", "name"], [[int(i), n.strip()] for i, n in sprites]),
            "blip-colours": (["id", "name", "hex", "when"], [[int(i), (n or "").strip(), h, w or ""] for h, i, w, n in colours])}


@builds("docs", REF + "markers.md", "markers")
def _markers(read):
    found = re.findall(r'class="marker">.*?<strong>(\d+)</strong><br>([^<]+)', _page(read, "markers"))
    return {"markers": (["id", "name"], [[int(i), n.strip().replace("MarkerType", "").replace("?", "")] for i, n in found])}


@builds("docs", REF + "controls.md", "controls")
def _controls(read):
    rows = [c for c in _table(_page(read, "controls")) if len(c) >= 4 and c[0].isdigit()]
    return {"controls": (["id", "name", "key", "pad"], [[int(c[0]), c[1], c[2], c[3]] for c in rows])}


@builds("docs", REF + "hud-colors.md", "hud-colours")
def _hud(read):
    found = re.findall(r'<td>(\d+)</td>\s*<td>(HUD_COLOUR_\w+)</td>\s*<td><abbr title="(#\w+)">rgba\(([^)]*)\)', _page(read, "hud-colors"))
    return {"hud-colours": (["id", "name", "hex", "rgba"], [[int(i), n, h, c] for i, n, h, c in found])}


@builds("docs", REF + "zones.md", "zones")
def _zones(read):
    out: dict[str, list] = {}
    for c in _table(_page(read, "zones")):
        if len(c) >= 4 and c[0].isdigit():
            out.setdefault(c[2].upper(), [c[2].upper(), c[3]])
    return {"zones": (["code", "name"], sorted(out.values()))}


@builds("docs", REF + "vehicle-references/vehicle-colors.md", "vehicle-colours")
def _vehicle_colours(read):
    found = re.findall(r"Index: (\d+)</strong><br>([^<]+)", _page(read, "vehicle-references/vehicle-colors"))
    return {"vehicle-colours": (["id", "name"], [[int(i), n.strip()] for i, n in found])}


_GEN9 = "the client knows it for content of the game's own Enhanced edition; no resource that uses it is known"
_BY_ITSELF = "never written in a manifest: FiveM adds it itself, "
# Types the client knows (citizenfx/fivem and the list of the game) and the page of the documentation leaves out.
UNDOCUMENTED = {
    "CARCOLS_GEN9_FILE": f"vehicle: {_GEN9}",
    "CARMODCOLS_GEN9_FILE": f"vehicle: {_GEN9}",
    "CFX_PSEUDO_CACHE": _BY_ITSELF + "for the <resource>_cache_y.dat of a map",
    "CFX_PSEUDO_ENTRY": _BY_ITSELF + "for this_is_a_map",
    "GEN9_EXCLUSIVE_ASSETS_VEHICLES_FILE": f"vehicle: {_GEN9}",
    "IPLCULLBOX_METAFILE": "map: cull boxes of IPLs; no working example found",
    "POPGRP_FILE_PATCH": "traffic: population groups; no working example found. Use DLC_POP_GROUPS",
    "VEHICLE_CAMERA_OFFSETS_FILE": "vehicle: camera offsets; no working example found",
    "VEHICLE_POPULATION_FILE": "traffic; no working example found",
}


@builds("docs", REF + "data-files.md", "data-files")
def _data_files(read):
    rows = [
        [c[0], c[4], ""]
        for c in _table(_page(read, "data-files"))
        if len(c) >= 5 and re.fullmatch(r"[A-Z][A-Z0-9_]+", c[0]) and not c[0].startswith("FIVEM_LOVES_YOU")
    ]
    named = {r[0] for r in rows}
    return {"data-files": (["type", "example", "note"], rows + [[t, "", note] for t, note in UNDOCUMENTED.items() if t not in named])}


@builds("docs", REF + "gamer-tags.md", "gamer-tags")
def _gamer_tags(read):
    return {"gamer-tags": (["id", "name"], [[int(c[0]), c[1]] for c in _table(_page(read, "gamer-tags")) if len(c) > 1 and c[0].isdigit()])}


@builds("docs", [REF + "game-events.md", REF + "net-game-events.md"], ["game-events", "net-game-events"])
def _game_events(read):
    names = [c[0] for c in _table(_page(read, "game-events")) if c[0].startswith("CEvent")]
    net = re.findall(r"^\s{4}(\w+)(?: = (\w+))?,?$", _page(read, "net-game-events"), re.M)
    rows, n = [], -1
    for name, value in net:
        n = int(value, 0) if value else n + 1
        rows.append([n, name])
    return {"game-events": (["name"], [[n] for n in names]), "net-game-events": (["id", "name"], rows)}


@builds("docs", REF + "pickup-hashes.md", "pickups")
def _pickups(read):
    return {"pickups": (["name", "hash"], [[n, int(h)] for n, h in re.findall(r"(PICKUP_\w+) = (\d+)", _page(read, "pickup-hashes"))])}


@builds("docs", REF + "radiostations.md", "radio-stations")
def _radio(read):
    rows = [c for c in _table(_page(read, "radiostations")) if len(c) >= 3 and c[0].isdigit()]
    return {"radio-stations": (["id", "label", "name"], [[int(c[0]), c[1], c[2]] for c in rows])}


MAPPERS = [
    "keyboard",
    "mouse_button",
    "mouse_buttonany",
    "mouse_wheel",
    "mouse_absoluteaxis",
    "mouse_centeredaxis",
    "mouse_relativeaxis",
    "mouse_scaledaxis",
    "pad_digitalbutton",
    "pad_digitalbuttonany",
    "pad_analogbutton",
    "pad_axis",
]


@builds("docs", [f"{REF}input-mapper-parameter-ids/{m}.md" for m in MAPPERS], "key-mapper")
def _mapper(read):
    rows = []
    for m in MAPPERS:
        for c in _table(_page(read, f"input-mapper-parameter-ids/{m}")):
            if len(c) >= 2 and c[0] != "Input Parameter" and re.fullmatch(r"[A-Z0-9_]+", c[0]):
                rows.append([m.upper(), c[0], "" if "unknown" in c[1] else c[1]])
    return {"key-mapper": (["mapper", "parameter", "key"], rows)}


@builds("docs", REF + "vehicle-references/vehicle-flags.md", "vehicle-flags")
def _vehicle_flags(read):
    rows = [c for c in _table(_page(read, "vehicle-references/vehicle-flags")) if len(c) >= 3 and c[0].isdigit()]
    return {"vehicle-flags": (["id", "name", "note"], [[int(c[0]), c[1], c[2]] for c in rows])}


@builds("docs", REF + "speeches.md", "speech-params")
def _speech_params(read):
    return {"speech-params": (["name"], [[n] for n in re.findall(r"^\| `(SPEECH_\w+)`", _page(read, "speeches"), re.M)])}


# ---- bob74_ipl ------------------------------------------------------------------------------------------

NUM = r"(-?\d+(?:\.\d+)?)"
XYZ = re.compile(NUM + r"\s*,?\s*" + NUM + r"\s*,?\s*" + NUM)
# Literals that are neither an IPL nor an entity set: what these calls and comparisons take.
_NOT_NAMES = re.compile(
    r"(exports\s*\(\s*|[=~]=\s*|GetInterior\w*\(|error\(|print\(|\.\.\s*|LoadStream\w*\(|joaat\(|Request\w*Dict\w*\(|TextureDict\w*\(|Scaleform\w*\(|"
    r"RenderTarget\w*\(|GetHashKey\(|AddEventHandler\(|exports\[|exports\.)$"
)


_PLACES = {
    "ammunations": "Ammu-Nation gun store",
    "bunkers": "Gunrunning bunker",
    "stripclub": "Vanilla Unicorn strip club",
    "franklin": "Franklin's house",
    "lester_factory": "Lester's factory",
    "facility": "Doomsday facility",
    "hangar": "Smuggler hangar",
    "methlab": "Tuner meth lab",
    "graffitis": "Graffiti",
}


def _place_name(text: str, file: str) -> str:
    folder, _, stem = file.removesuffix(".lua").rpartition("/")
    if stem in _PLACES:
        return _PLACES[stem]
    folder = folder.replace("dlc_", "").replace("gta_", "").replace("gtav", "story")
    text = re.sub(r"[^\w' &-]", "", text).strip()
    if text:
        return text
    return (stem if stem == folder else f"{folder} {'map parts' if stem == 'base' else stem}").replace("_", " ")


def _blocks(code: str, start: str):
    """The text between the braces after every match of `start`, which must end with the opening one."""
    for m in re.finditer(start, code):
        depth, end = 1, m.end()
        while depth and end < len(code):
            depth += {"{": 1, "}": -1}.get(code[end], 0)
            end += 1
        yield code[m.end():end - 1]


@builds("bob74", ["*.lua"], ["interiors", "entity-sets"])
def _interiors(read):
    main = read("client.lua")
    where: dict[str, tuple] = {}    # Lua object -> coordinates and name, from the comments of client.lua
    previous = ""
    for line in main.split("\n"):
        m = re.match(r"\s*(\w+)[\w.]*\.\w+\(.*?\)\s*(?:--(.*))?$", line)
        if m:
            comment = m[2] if m[2] and XYZ.search(m[2]) else previous
            hit = XYZ.search(comment or "")
            if hit:
                extra = re.search(r"\(([^)]*)\)", comment[hit.end():])
                where.setdefault(m[1], (comment[:hit.start()].strip(" -:"), tuple(float(v) for v in hit.groups()), extra[1] if extra else ""))
            elif m[2] or previous and "=" not in previous and previous.strip() != "Other":
                where.setdefault(m[1], ((m[2] or previous).split("/!")[0].strip(), None, ""))
        previous = line.split("--", 1)[1] if line.strip().startswith("--") else ""
    places, sets = [], []
    for file in sorted(read.files):
        if file.startswith("lib/") or file in ("client.lua", "fxmanifest.lua") or not file.endswith(".lua"):
            continue
        text = read(file)
        code = re.sub(r"--[^\n]*", "", re.sub(r"--\[\[.*?\]\]", "", text, flags=re.S))
        owner = re.search(r"^(\w+) = \{", code, re.M)
        getter = re.search(r"exports\(['\"](\w+)", code)
        name, pos, address = where.get(owner[1] if owner else "", ("", None, ""))
        own = [
            (m[1].strip(), tuple(float(v) for v in x.groups()))
            for m in re.finditer(r"^\s*-- *([^\n:]*?):? *(?=-?\d+\.\d+)([^\n]*)", text, re.M)
            if (x := XYZ.search(m[2]))
        ]
        if file.endswith("/base.lua"):
            name, pos = "", None
        elif own and not (len(own) > 1 and pos):
            name, pos = own[0][0] or name, own[0][1]
        ids = {int(i) for i in re.findall(r"(?i)\binteriorId\w*\s*=\s*(\d+)", code)}
        ids = sorted(ids | {int(i) for block in _blocks(code, r"\b\w+Id\s*=\s*\{") for i in re.findall(r"\b\d{4,}\b", block)})
        listed = {
            v for block in _blocks(code, r"(?i)\b\w*ipl\w*\s*=\s*\{") if "function" not in block for v in re.findall(r"[\"']([\w-]{4,})[\"']", block)
        }
        ipls, props = set(), {n for block in _blocks(code, r"\bEntities\s*=\s*\{") for n in re.findall(r"(\w+)\s*=\s*(?:true|false)\b", block)}
        for m in re.finditer(r"\"([^\"\n]*)\"|'([^'\n]*)'", code):
            value, before = m[1] or m[2] or "", code[max(0, m.start() - 60):m.start()]
            if (
                not re.fullmatch(r"[A-Za-z][\w -]{3,}|0x\w+", value)
                or _NOT_NAMES.search(before)
                or re.match(r"(ex_prop_safedoor|prop_|scr_|case)(?!X_)|string$", value)
            ):
                continue
            is_ipl = (
                re.search(r"(?i)(ipl\w*\s*=\s*\{?\s*|EnableIpl\(|RequestIpl\(|RemoveIpl\()$", before)
                or value in listed
                or "_milo" in value
                or not ids
                and "SetIplPropState" not in code
            )
            (ipls if is_ipl else props).add(value)
        if "caseX" in code:    # nightclub names are put together at run time
            ipls |= {v.replace("caseX", f"case{n}") for v in ipls | props if "caseX" in v for n in range(10)}
            ipls, props = {v for v in ipls if "caseX" not in v}, {v for v in props if "caseX" not in v}
        if not (ids or ipls):
            continue
        if "/gang.lua" in file or "/organization.lua" in file:
            continue
        place = _place_name(name, file) + (f" ({address})" if address else "")
        x, y, z = pos or (None, None, None)
        places.append([place, x, y, z, ids, sorted(ipls), sorted(props), getter[1] if getter else "", file.split("/")[0]])
        sets += [[p, place, ids] for p in sorted(props)]
        # `140289, -- 249.8, -47.1, 70.0` and `"gr_case0_bunkerclosed", -- Desert: 848.6, 2996.5, 45.8`: one place per line
        for m in re.finditer(rf"^\s*(?:(\d{{4,}})|\"([\w-]+)\")\s*,?\s*--\s*(?:([^:\n]*?):)?\s*{XYZ.pattern}", text, re.M):
            spot = (m[3] or "").strip(" -") or m[1] or m[2]
            places.append(
                [
                    f"{place}: {spot}",
                    *(float(v) for v in m.groups()[3:6]),
                    [int(m[1])] if m[1] else [],
                    [m[2]] if m[2] else [],
                    [],
                    getter[1] if getter else "",
                    file.split("/")[0],
                ]
            )
    return {"interiors": (["place", "x", "y", "z", "interior_ids", "ipls", "entity_sets", "bob74_export", "dlc"], places),
            "entity-sets": (["name", "place", "interior_ids"], sets)}


# ---- game dumps -----------------------------------------------------------------------------------------

# DLC folder -> the lowest sv_enforceGameBuild that has it. Older DLC is in every build a server can choose.
DLC_BUILD = {
    "mpvinewood": 2060,
    "mpheist3": 2060,
    "mpsum": 2060,
    "mpheist4": 2189,
    "mptuner": 2372,
    "mpsecurity": 2545,
    "mpg9ec": 2612,
    "mpsum2": 2699,
    "mpchristmas3": 2802,
    "mp2026_01": 3889,
    "mp2023_01": 2944,
    "mp2023_02": 3095,
    "mp2024_01": 3258,
    "mp2024_02": 3407,
    "mp2024_02_g9ec": 3407,
    "mp2025_01": 3570,
    "mp2025_02": 3751,
}


def _json(read, name: str):
    return json.loads(read(name))


def _english(x) -> str:
    text = (x or {}).get("English") or ""
    return "" if text == "NULL" else text


def _nice(text: str | None) -> str:
    return (text or "").replace("_", " ").lower()


def _xyz(p) -> list:
    return [round(p[k], 2) for k in "XYZ"] if p else [None, None, None]


def _names(file: str, table: str, column: str = "name"):
    """A file that is one list of strings."""
    @builds("dumps", file, table)
    def fn(read):
        return {table: ([column], [[n] for n in _json(read, file) if n])}
    return fn


@builds("dumps", "vehicles.json", "vehicles")
def _vehicles(read):
    rows = [
        [
            v["Name"].lower(),
            _english(v["DisplayName"]),
            _english(v["ManufacturerDisplayName"]),
            _nice(v["Class"]),
            _nice(v["Type"]),
            v["Seats"],
            v["WheelsCount"],
            round(v["MaxSpeed"] * 3.6),
            v["MonetaryValue"],
            v["DlcName"],
            DLC_BUILD.get(v["DlcName"], ""),
            v["HandlingId"],
            v["LayoutId"],
            " ".join(v["ModKits"]),
            _nice(v["PlateType"]),
            ", ".join(str(e) for e in v["Extras"]),
            " ".join(v["Trailers"]),
            " ".join(f.removeprefix("FLAG_") for f in v["Flags"]),
            " ".join(b["BoneName"] for b in v["Bones"] or []),
        ]
        for v in _json(read, "vehicles.json")
    ]
    return {
        "vehicles": (
            [
                "name",
                "label",
                "make",
                "class",
                "type",
                "seats",
                "wheels",
                "est_top_speed_kmh",
                "value",
                "dlc",
                "build",
                "handling",
                "layout",
                "mod_kits",
                "plates",
                "extras",
                "trailers",
                "flags",
                "bones",
            ],
            rows,
        )
    }


@builds("dumps", "peds.json", "peds")
def _peds(read):
    kinds = {
        "a_f_": "ambient female",
        "a_m_": "ambient male",
        "a_c_": "animal",
        "cs_": "cutscene",
        "csb_": "cutscene",
        "g_f_": "gang female",
        "g_m_": "gang male",
        "ig_": "story character",
        "mp_": "online",
        "s_f_": "service female",
        "s_m_": "service male",
        "u_f_": "unique female",
        "u_m_": "unique male",
        "player_": "story player",
    }
    rows = []
    for p in _json(read, "peds.json"):
        name = p["Name"].lower()
        rows.append(
            [
                name,
                _english(p["TranslatedDirectorName"]),
                next((v for k, v in kinds.items() if name.startswith(k)), ""),
                _nice(p["Pedtype"]),
                bool(p["IsHeadBlendPed"]),
                "" if p["PropsName"] in (None, "null") else p["PropsName"],
                p["MovementClipSet"],
                p["PedVoiceGroup"],
                p["RelationshipGroup"],
                p["DlcName"],
                DLC_BUILD.get(p["DlcName"], ""),
            ]
        )
    return {"peds": (["name", "label", "group", "ped_type", "head_blend", "props", "walk", "voice", "relationship", "dlc", "build"], rows)}


@builds("dumps", "weapons.json", ["weapons", "weapon-components", "weapon-tints", "ammo"])
def _weapons(read):
    data = _json(read, "weapons.json")
    weapons, parts, tints, ammo = [], {}, [], {}
    for w in data:
        components = w.get("Components") or []
        label = _english(w["TranslatedLabel"])
        kind = "" if w["AmmoType"] in (None, "NULL") else w["AmmoType"]
        weapons.append(
            [
                w["Name"],
                label,
                _nice((w["Category"] or "").removeprefix("GROUP_")),
                kind,
                w["DefaultMaxAmmoMp"],
                _nice(w["DamageType"]),
                w["ModelName"] or "",
                bool(w.get("IsVehicleWeapon")),
                [c["Name"] for c in components],
                len(w.get("Tints") or []),
                w["DlcName"],
                DLC_BUILD.get(w["DlcName"], ""),
                " ".join(w.get("Flags") or []),
            ]
        )
        for c in components:
            row = parts.setdefault(
                c["Name"], [c["Name"], _english(c.get("TranslatedLabel")), c.get("ModelName") or "", c.get("AttachBone") or "", []]
            )
            row[4].append(w["Name"])
        for t in w.get("Tints") or []:
            tints.append([w["Name"], t["Index"], _english(t["TranslatedLabel"])])
        if kind:
            row = ammo.setdefault(kind, [kind, 0, []])
            row[1] = max(row[1], w["DefaultMaxAmmoMp"] or 0)
            row[2].append(w["Name"])
    return {
        "weapons": (
            ["name", "label", "group", "ammo", "max_ammo", "damage_type", "model", "vehicle_weapon", "components", "tints", "dlc", "build", "flags"],
            weapons,
        ),
        "weapon-components": (["name", "label", "model", "bone", "weapons"], sorted(parts.values())),
        "weapon-tints": (["weapon", "id", "name"], tints),
        "ammo": (["name", "max_ammo", "weapons"], sorted(ammo.values())),
    }


@builds("dumps", "ObjectList.ini", "props")
def _props(read):
    return {"props": (["name"], [[n] for n in dict.fromkeys(x.strip().lower() for x in read("ObjectList.ini").splitlines()) if n])}


@builds("dumps", "ipls.json", "ipls")
def _ipls(read):
    rows = []
    for i in _json(read, "ipls.json"):
        extra = i.get("ExtraData") or {}
        rows.append(
            [
                i["Name"],
                *_xyz(i["Position"]),
                " ".join(x for x in (extra.get("GroupName"), extra.get("Category"), extra.get("Name")) if x),
                i["DlcName"],
            ]
        )
    return {"ipls": (["name", "x", "y", "z", "group", "dlc"], rows)}


@builds("dumps", "mloInteriors.json", "mlos")
def _mlos(read):
    rows = []
    for m in _json(read, "mloInteriors.json"):
        for place in m["Locations"] or [{}]:
            rows.append([m["Name"], place.get("InteriorId"), *_xyz(place.get("Position")), m["TotalEntitiesCount"], m["DlcName"],
                         Path((place.get("FilePath") or "").replace("\\", "/")).stem])
    return {"mlos": (["name", "interior_id", "x", "y", "z", "entities", "dlc", "ymap"], rows)}


@builds("dumps", "zones.json", "zones")
def _zone_areas(read):
    rows = []
    for z in _json(read, "zones.json"):
        boxes = [[*(round(b["Minimum"][k]) for k in "XY"), *(round(b["Maximum"][k]) for k in "XY")] for b in z["Bounds"]]
        rows.append(
            [
                z["Name"].upper(),
                z["DisplayName"],
                round(sum((b[0] + b[2]) / 2 for b in boxes) / len(boxes)),
                round(sum((b[1] + b[3]) / 2 for b in boxes) / len(boxes)),
                boxes,
            ]
        )
    return {"zones": (["code", "name", "x", "y", "boxes_x1y1x2y2"], rows)}


@builds("dumps", "timecycleModifiers.json", "timecycles")
def _timecycles(read):
    return {
        "timecycles": (
            ["name", "changes", "dlc"],
            [[t["Name"], t["ModificationsCount"], t["DlcName"]] for t in _json(read, "timecycleModifiers.json")],
        )
    }


@builds("dumps", "particleEffectsCompact.json", "particles")
def _particles(read):
    return {
        "particles": (
            ["dict", "effect"],
            [[d["DictionaryName"], e] for d in _json(read, "particleEffectsCompact.json") for e in sorted(d["EffectNames"])],
        )
    }


@builds("dumps", "soundNames.json", "sounds")
def _sounds(read):
    return {"sounds": (["name", "set"], [[s["AudioName"], s["AudioRef"]] for s in _json(read, "soundNames.json")])}


@builds("dumps", "movementClipsetsWalkingCompact.json", "walk-styles")
def _walks(read):
    return {"walk-styles": (["name"], [[c["Name"]] for c in _json(read, "movementClipsetsWalkingCompact.json")])}


@builds("dumps", "pedOverlayCollections.json", "tattoos")
def _tattoos(read):
    rows = [
        [
            o["OverlayName"],
            c["CollectionName"],
            _nice(o["Gender"].removeprefix("GENDER_")),
            _nice(o["ZoneName"].removeprefix("ZONE_")),
            _nice(o["Type"].removeprefix("TYPE_")),
        ]
        for c in _json(read, "pedOverlayCollections.json")
        for o in c["Overlays"]
    ]
    return {"tattoos": (["name", "collection", "gender", "zone", "type"], rows)}


@builds("dumps", "pickupTypes.json", "pickups")
def _pickup_models(read):
    return {"pickups": (["name", "hash", "model"], [[p["Name"], p["Hash"], p["Model"] or ""] for p in _json(read, "pickupTypes.json")])}


@builds("dumps", "vehicleColors.json", "vehicle-colours")
def _paints(read):
    return {
        "vehicle-colours": (
            ["id", "name", "hex"],
            [[c["Index"], c["ColorName"], "#" + c["ColorHex"][2:]] for c in _json(read, "vehicleColors.json")["PrimarySecondaryColors"]],
        )
    }


@builds("dumps", "pedHairColors.json", "hair-colours")
def _hair(read):
    return {"hair-colours": (["id", "hex"], [[c["Index"], c["Hex"]] for c in _json(read, "pedHairColors.json")])}


@builds("dumps", "garages.json", "garages")
def _garages(read):
    return {
        "garages": (["name", *"xyz", "online"], [[g["Name"], *_xyz(g["Position"]), g["IsMultiplayerGarage"]] for g in _json(read, "garages.json")])
    }


@builds("dumps", "shaders.json", "shaders")
def _shaders(read):
    return {"shaders": (["name", "file"], [[s["Name"], s["FileName"]] for s in _json(read, "shaders.json")])}


# The dump drops the prefixes that handling.meta needs.
_HANDLING = {
    "InitialDriveGears": "nInitialDriveGears",
    "MonetaryValue": "nMonetaryValue",
    "CentreOfMassOffset": "vecCentreOfMassOffset",
    "InertiaMultiplier": "vecInertiaMultiplier",
    "CamberStiffnesss": "fCamberStiffnesss",
    "AiHandling": "AIHandling",
}


@builds("dumps", "vehicleHandlings.json", "handling")
def _handling(read):
    data = _json(read, "vehicleHandlings.json")
    keys = [k for k in data[0] if k not in ("Id", "VehicleModels")]
    names = [_HANDLING.get(k) or "f" + k for k in keys]
    rows = [
        [h["Id"], " ".join(h["VehicleModels"] or []), *([v["X"], v["Y"], v["Z"]] if isinstance(v := h[k], dict) else v for k in keys)] for h in data
    ]
    return {"handling": (["name", "vehicles", *names], rows)}


for _file, _tab in (
    ("scenariosCompact.json", "scenarios"),
    ("animPostFxNamesCompact.json", "screen-effects"),
    ("camShakeTypesCompact.json", "camera-shakes"),
    ("cutsceneNames.json", "cutscenes"),
    ("audioSceneNames.json", "audio-scenes"),
    ("musicEventNames.json", "music-events"),
    ("alarmSounds.json", "alarms"),
    ("scriptAudioBankNames.json", "audio-banks"),
    ("pedDamagePacks.json", "damage-packs"),
    ("scenarioGroupNames.json", "scenario-groups"),
):
    _names(_file, _tab)


@builds("dumps", "animDictsCompact.json", "anims", large=True)
def _anims(read):
    return {"anims": (["dict", "clips"], [[d["DictionaryName"], d["Animations"]] for d in _json(read, "animDictsCompact.json")])}


@builds("dumps", "vehicleModKits.json", "mod-kits", large=True)
def _mod_kits(read):
    rows = []
    for k in _json(read, "vehicleModKits.json"):
        slots: dict[int, int] = {}
        for m in [*k["Mods"], *k["StatMods"]]:
            slots[m["Type"]] = slots.get(m["Type"], 0) + 1
        rows.append([k["Id"], k["Name"], _nice(k["Type"].removeprefix("MKT_")), " ".join(f"{t}:{n}" for t, n in sorted(slots.items()))])
    return {"mod-kits": (["id", "name", "kind", "parts_per_mod_type"], rows)}


@builds("dumps", "pedComponentVariations_free.json", "clothing", large=True)
def _clothing(read):
    seen: dict[tuple, int] = {}
    for c in _json(read, "pedComponentVariations_free.json"):
        for v in c["ComponentVariations"]:
            key = (c["PedName"], v["ComponentId"], v["DrawableId"], c["DlcCollectionName"], v["RelativeCollectionDrawableId"])
            seen[key] = seen.get(key, 0) + 1
    return {
        "clothing": (["ped", "component", "drawable", "collection", "drawable_in_collection", "textures"], [[*k, n] for k, n in sorted(seen.items())])
    }


@builds("dumps", "speeches.json", "speeches", large=True)
def _speeches(read):
    return {"speeches": (["voice", "lines"], [[v["Name"], sorted({s["Name"] for s in v["Speeches"]})] for v in _json(read, "speeches.json")])}


@builds("dumps", "strings.txt", "strings", large=True)
def _strings(read):
    return {"strings": (["name"], [[x] for x in read("strings.txt").splitlines() if 2 < len(x) < 80])}


PLACES = {
    "Antennas": "antenna",
    "Atms": "atm",
    "BinsDumpsters": "bin dumpster trash",
    "BusStops": "bus stop",
    "Cctvs": "cctv camera",
    "ContainerCabins": "portable cabin",
    "DartDiscs": "dart board",
    "ElectricityBoxes": "electricity box",
    "ExtraPhones": "phone",
    "FireHydrantDriser": "fire hydrant",
    "FoodStands": "food stand burger hotdog",
    "FruitStands": "fruit stand",
    "GasPumps": "gas fuel pump station",
    "HarvestFields": "field harvest vineyard",
    "Jukeboxes": "jukebox",
    "LetterBoxes": "letter box",
    "MobileMasts": "phone mast",
    "NewsPaperDispensers": "newspaper",
    "OilJacks": "oil pump jack",
    "Parknmeters": "parking meter",
    "PostBoxes": "post box",
    "PublicPhones": "public phone payphone",
    "RadioTowers": "radio tower",
    "RecycleBins": "recycle bin",
    "SatDishes": "satellite dish",
    "Seats": "seat chair bench",
    "StreetLights": "street light",
    "Telescopes": "telescope",
    "TrafficLights": "traffic light",
    "VendingMachines": "vending machine",
    "WreckedBikes": "wrecked bike",
    "WreckedCars": "wrecked car",
}


@builds("dumps", [f"objectslocations/world{k}.json" for k in PLACES], "places", large=True)
def _places(read):
    rows = [[kind, o["Name"], *_xyz(o["Position"])] for k, kind in PLACES.items() for o in _json(read, f"objectslocations/world{k}.json")]
    return {"places": (["kind", "model", "x", "y", "z"], rows)}


# ---- enums and pool limits --------------------------------------------------------------------------------

def c_enum(text: str) -> list[tuple[str, int, str]]:
    """(name, value, comment) of a C enum body; a missing value counts on from the one before."""
    out, n = [], -1
    for line in text.replace("\r", "").split("\n"):
        for m in re.finditer(
            r"\b([A-Za-z_]\w*)\s*(?:=\s*(-?(?:0x[0-9A-Fa-f]+|\d+))\w*(?:\s*<<\s*(\d+))?)?\s*(?=,|$|//|--|/\*)",
            re.split(r"//|/\*|--", line)[0].rstrip(),
        ):
            n = int(m[2], 0) << int(m[3] or 0) if m[2] else n + 1
            comment = re.search(r"(?://|/\*|--)\s*(.*?)\s*(?:\*/)?$", line)
            out.append((m[1], n, comment[1] if comment else ""))
    return out


@builds("enums", ["eTaskType.txt", "ScriptTaskTypes.txt"], ["task-types", "script-tasks"])
def _tasks(read):
    def body(name):
        return re.sub(r"^.*?\{", "", read(name), count=1, flags=re.S).split("}")[0]
    return {"task-types": (["id", "name", "class"], [[v, n, c] for n, v, c in c_enum(body("eTaskType.txt"))]),
            "script-tasks": (["name", "hash"], [[n, v & 0xFFFFFFFF] for n, v, _ in c_enum(body("ScriptTaskTypes.txt"))])}


@builds("pools", ["fivem", "fivem_enhanced"], "pools")
def _pools(read):
    old, new = json.loads(read("fivem")), json.loads(read("fivem_enhanced"))
    return {
        "pools": (
            ["name", "legacy_max_increase", "enhanced_max_increase"],
            [[n, old.get(n), new.get(n)] for n in sorted(old.keys() | new.keys(), key=str.lower)],
        )
    }


# ---- fetching -------------------------------------------------------------------------------------------

MINIMUM = {"task-types": 300, "script-tasks": 150, "pools": 20}


class Reader:
    """read(path) for a builder: a file of the source at one commit, checked against its pin."""

    def __init__(self, source: Source, commit: str = "", folder: Path | None = None):
        self.source, self.commit, self.folder = source, commit or source.commit, folder
        self.raw: dict[str, bytes] = {}
        if source.id == "bob74" and folder is None:
            self.folder = github_tar(source.repo, self.commit, home() / "cache" / "bob74_ipl")
        self.files = [p.relative_to(self.folder).as_posix() for p in self.folder.rglob("*.lua")] if self.folder else []

    def url(self, path: str) -> str:
        if self.source.id == "enums":
            return ENUM_URL + path
        if self.source.id == "pools":
            return POOL_URL + path
        return f"https://raw.githubusercontent.com/{self.source.repo}/{self.commit}/{path}"

    def bytes(self, path: str) -> bytes:
        if self.folder:
            return (self.folder / path).read_bytes()
        if path not in self.raw:
            self.raw[path] = fetch_bytes(self.url(path), 180)
        return self.raw[path]

    def __call__(self, path: str) -> str:
        data = self.bytes(path)
        pin = PINS.get(f"{self.source.id}/{path}") if self.commit == self.source.commit else None
        if pin and _digest(data) != pin:
            raise ForgeError(f"{path} of {self.source.title} does not match its pinned SHA-256", "do not use this file; try again, then report it")
        return data.decode("utf-8-sig", "replace")


def _digest(data: bytes) -> str:
    import hashlib
    return hashlib.sha256(data).hexdigest()


def tables_dir() -> Path:
    return data_dir() / "tables"


def save(name: str, columns: list, rows: list, source: Source, commit: str, date: str) -> dict:
    table = {"table": name, "source": source.title, "commit": commit[:12], "date": date, "build": source.build, "columns": columns, "rows": rows}
    write_bytes(tables_dir() / f"{name}.json.gz", gzip.compress(dumps(table).encode("utf-8"), 6, mtime=0))
    return table


def build_for(table: str) -> Build | None:
    """The builder that downloads a table. Shipped tables have one only when the download knows more."""
    return next((b for b in reversed(BUILDS) if table in b.tables and b.source not in ("bob74",)), None)


def _own_notes(name: str, columns: list, rows: list) -> list:
    """Rows with an empty `note` filled from the shipped table: those notes are ours, the sources have none."""
    file = SHIPPED / f"{name}.json"
    old = load_json(file) if "note" in columns and file.is_file() else {"columns": []}
    if "note" not in old["columns"]:
        return rows
    at, notes = columns.index("note"), {r[0]: r[old["columns"].index("note")] for r in old["rows"]}
    return [r if r[at] else [*r[:at], notes.get(r[0], ""), *r[at + 1:]] for r in rows]


def fetch(jobs: list[Build], commits: dict[str, tuple[str, str]] | None = None, keep: dict[str, int] | None = None) -> dict[str, dict]:
    """Download and condense; returns {table: saved table}. commits: source -> (commit, date) other than the pinned one.
    keep: table -> rows it has now; one that would lose more than a tenth is left alone and missing from the result."""
    from concurrent.futures import ThreadPoolExecutor
    commits, out, readers = commits or {}, {}, {}
    for job in jobs:
        source = SOURCES[job.source]
        if job.source not in readers:
            readers[job.source] = Reader(source, commits.get(job.source, ("", ""))[0])
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda x: readers[x[0]].bytes(x[1]), {(j.source, f) for j in jobs if j.source != "bob74" for f in j.files}))
    for job in jobs:
        source, read = SOURCES[job.source], readers[job.source]
        date = commits.get(job.source, ("", source.date))[1]
        try:
            built = job.fn(read)
        except (ValueError, KeyError, TypeError, AttributeError, IndexError) as e:
            raise ForgeError(f"{source.title}: {', '.join(job.files[:2])} has a new shape ({type(e).__name__}: {e}); nothing was changed for it",
                             "the pinned version still works: fivemforge setup gamedata --force") from e
        for name, (columns, rows) in built.items():
            if build_for(name) is not job:
                continue    # another source knows more about it
            if len(rows) < MINIMUM.get(name, 1):
                raise ForgeError(f"{source.title}: {name} came back with {len(rows)} rows; nothing was changed for it", "try again later")
            if len(rows) < (keep or {}).get(name, 0) * 0.9:
                continue
            out[name] = save(name, columns, _own_notes(name, columns, rows), source, read.commit, date)
    return out


def latest(source: Source) -> tuple[str, str]:
    """Newest commit of a source and its date, from the public feed: the API allows only 60 calls an hour."""
    text = fetch_bytes(f"https://github.com/{source.repo}/commits/{source.branch}.atom").decode("utf-8", "replace")
    m = re.search(r"<entry>.*?Commit/([0-9a-f]{40})</id>.*?<updated>(\d{4}-\d\d-\d\d)", text, re.S)
    if not m:
        raise ForgeError(f"the newest commit of {source.repo} could not be read", "the pinned data still works: fivemforge setup gamedata")
    return m[1], m[2]


DEFAULT, EXTRA = ("dumps", "enums"), ("enums",)     # EXTRA: one small private site that turns some networks away: nothing else waits for it


def default_jobs() -> list[Build]:
    """What `setup gamedata` brings: every small table, not the large files."""
    return [b for b in BUILDS if b.source in DEFAULT and not b.large] + [b for b in BUILDS if b.tables == ["vehicle-flags"]]


def ship(dest: Path = SHIPPED, folders: dict[str, Path] | None = None) -> dict:
    """Rebuild the shipped tables of the docs and bob74_ipl. A `note` column is ours: it is kept from the file that is there."""
    done = {}
    for job in [b for b in BUILDS if b.source in ("docs", "bob74") and b.tables != ["vehicle-flags"]]:
        source = SOURCES[job.source]
        for name, (columns, rows) in job.fn(Reader(source, folder=(folders or {}).get(job.source))).items():
            rows = _own_notes(name, columns, rows)
            file = dest / f"{name}.json"
            note = load_json(file).get("note") if file.is_file() else None
            head = {
                "table": name,
                "source": source.title,
                "commit": source.commit[:12],
                "date": source.date,
                **({"build": source.build} if source.build else {}),
                **({"note": note} if note else {}),
                **({"licence": "MIT, Copyright (c) 2024 Bob74"} if job.source == "bob74" else {}),
                "columns": columns,
            }
            body = ",\n".join(json.dumps(r, ensure_ascii=False) for r in rows)
            write_text(file, f'{json.dumps(head, ensure_ascii=False)[:-1]}, "rows": [\n{body}\n]}}\n')
            done[name] = len(rows)
    return done


def pin() -> int:
    """Write the SHA-256 of every file the downloads use at the pinned commits."""
    pins = {}
    for job in [b for b in BUILDS if b.source == "dumps"] + [b for b in BUILDS if b.tables == ["vehicle-flags"]]:
        read = Reader(SOURCES[job.source])
        for f in job.files:
            pins[f"{job.source}/{f}"] = _digest(read.bytes(f))
    write_text(SHIPPED / "pins.json", json.dumps(dict(sorted(pins.items())), indent=0) + "\n")
    return len(pins)


if __name__ == "__main__":
    print(json.dumps({"shipped": ship(), "pinned_files": pin()}))
