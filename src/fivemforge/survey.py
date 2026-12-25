"""What an existing server consists of, read from its files alone: start order, framework, who talks to whom, what clashes."""
from __future__ import annotations

import filecmp
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from .lint import Report
from .resources import Resource, is_category, is_resource
from .server.cfg import SYSTEM_RESOURCES, Cfg
from .util import KNOWLEDGE, load_json, read_text

# resource name -> (role, what it is). The first match of a role is what scripts have to integrate with.
KNOWN = {
    "framework": ["qbx_core", "qb-core", "es_extended", "ox_core", "ND_Core", "vrp", "core_framework"],
    "library": ["ox_lib", "esx_lib", "qb-lib"], "database": ["oxmysql", "mysql-async", "ghmattimysql"],
    "inventory": ["ox_inventory", "qb-inventory", "qs-inventory", "ps-inventory", "lj-inventory", "codem-inventory", "origen_inventory", "tgiann-inventory",
                  "core_inventory", "esx_inventory", "esx_inventoryhud"],
    "target": ["ox_target", "qb-target", "qtarget", "bt-target", "sleepless_interact"],
    "appearance": ["illenium-appearance", "fivem-appearance", "bl_appearance", "qb-clothing", "esx_skin", "rcore_clothing"],
    "characters": ["qbx_multicharacter", "qb-multicharacter", "esx_multicharacter", "um-multicharacter"],
    "voice": ["pma-voice", "saltychat", "mumble-voip"], "phone": ["lb-phone", "qb-phone", "npwd", "qs-smartphone", "yseries", "gksphone", "esx_phone"],
    "banking": ["Renewed-Banking", "qb-banking", "okokBanking", "esx_banking", "ox_banking"],
    "vehicle keys": ["qbx_vehiclekeys", "qb-vehiclekeys", "wasabi_carlock", "qs-vehiclekeys", "Renewed-Vehiclekeys", "mk_vehiclekeys"],
    "garage": ["qbx_garages", "qb-garages", "jg-advancedgarages", "esx_garage"], "fuel": ["ox_fuel", "qb-fuel", "LegacyFuel", "cdn-fuel", "ps-fuel", "lc_fuel"],
    "dispatch": ["ps-dispatch", "cd_dispatch", "rcore_dispatch", "qs-dispatch", "origen_police", "tk_dispatch"], "mdt": ["ps-mdt", "ox_mdt", "lb-tablet"],
    "housing": ["qbx_properties", "ps-housing", "qb-houses", "qs-housing", "bcs_housing"], "doors": ["ox_doorlock", "qb-doorlock", "nui_doorlock"],
    "notifications": ["okokNotify", "mythic_notify", "esx_notify", "ps-ui"], "weather": ["Renewed-Weathersync", "qb-weathersync", "cd_easytime", "vSync"],
    "admin": ["txAdmin", "monitor", "qb-adminmenu", "ps-adminmenu", "vMenu", "EasyAdmin"],
    "anticheat": ["fg", "FiveGuard", "ElectronAC", "WaveShield", "ReaperV4"],
}
ROLE = {name.lower(): role for role, names in KNOWN.items() for name in names}
SECRET = re.compile(r"key|token|password|secret|webhook|connection_string|rcon", re.I)
PLATFORM_EVENTS = {
    "onClientResourceStart", "onClientResourceStop", "gameEventTriggered", "populationPedCreating", "onClientMapStart", "onClientMapStop",
    "onResourceStart", "onResourceStop", "onResourceStarting", "onServerResourceStart", "onServerResourceStop", "onResourceListRefresh", "playerConnecting",
    "playerJoining", "playerDropped", "playerEnteredScope", "playerLeftScope", "entityCreating", "entityCreated", "entityRemoved", "rconCommand",
    "weaponDamageEvent", "explosionEvent", "startProjectileEvent", "fireEvent", "ptFxEvent", "giveWeaponEvent", "removeWeaponEvent", "removeAllWeaponsEvent",
    "clearPedTasksEvent", "vehicleComponentControlEvent", "respawnPlayerPedEvent", "mumbleConnected", "mumbleDisconnected", "chatMessage",
    "txAdmin:events"}
MODEL_TAGS = {"modelName": "vehicle model", "handlingName": "handling name"}


# ---- server.cfg ------------------------------------------------------------------------------------------------------

GONE = {"hardcap", "sessionmanager"}  # left cfx-server-data on 2026-08-24


def config(cfg: Cfg, resources: list[Resource]) -> dict:
    """Convars and the start order that the cfg files give."""
    order = []
    by_name = {r.name.lower(): r.name for r in resources}
    for x in cfg.lines:
        if x.name.lower() not in ("ensure", "start") or not x.args:
            continue
        name = x.args[0]
        if name.startswith("["):
            order += [r.name for r in resources if name in r.path.parts[:-1]]
        else:
            order.append(by_name.get(name.lower(), name))
    own_chat = cfg.value("resources_useSystemChat", "true").lower() in ("false", "0")
    return {"convars": dict(x.convar for x in cfg.lines if x.convar), "order": list(dict.fromkeys(order)),
            "missing_files": [f"{x.file}:{x.line} exec {name}" for x, name in cfg.missing],
            "system": SYSTEM_RESOURCES - ({"chat"} if own_chat else set())}


# ---- one resource -----------------------------------------------------------------------------------------------------

SENDERS = {"TriggerEvent": None, "TriggerServerEvent": "server", "TriggerLatentServerEvent": "server", "TriggerClientEvent": "client",
           "TriggerLatentClientEvent": "client", "lib.triggerClientEvent": "client"}  # call -> side that receives it, None = same side
CALLBACKS = {"lib.callback.register", "ESX.RegisterServerCallback", "QBCore.Functions.CreateCallback", "RegisterNUICallback", "RegisterNuiCallback"}
COMMANDS = {"RegisterCommand", "lib.addCommand", "QBCore.Commands.Add", "ESX.RegisterCommand"}
LISTENERS = {"AddEventHandler", "lib.on"}
INTERFACES = {"Proxy.getInterface", "Tunnel.getInterface"}  # how scripts of a vRP server reach vRP

# One pass over the text instead of a syntax tree, which takes ten times as long. Comments and strings are matched first, so nothing in them counts.
_NAMES = sorted({"RegisterNetEvent", "RegisterServerEvent", *LISTENERS, *COMMANDS, *CALLBACKS, *SENDERS, *INTERFACES}, key=len, reverse=True)
_STRING = r"""\[(?P<eq>=*)\[(?P<long>.*?)\](?P=eq)\]|"(?P<double>(?:[^"\\\n]|\\.)*)"|'(?P<single>(?:[^'\\\n]|\\.)*)'"""
_SCAN = re.compile(r"--(?:\[(?P<c>=*)\[.*?(?:\](?P=c)\]|\Z)|[^\n]*)|" + _STRING + r"|(?P<name>exports|" + "|".join(map(re.escape, _NAMES)) + r")(?!\w)", re.S)
_TEXT = re.compile(_STRING, re.S)
_FIRST = re.compile(r"\s*(?P<open>\()?\s*(?:" + _STRING + r"|\{(?P<table>[^{}]*)\})\s*(?P<after>[,)]?)", re.S)
_OTHER = re.compile(r"""\s*(?:\.\s*(\w+)|\[\s*(?:"([^"\n]+)"|'([^'\n]+)')\s*\])\s*[.:]\s*(\w+)\s*(?=[("'{\[])""")
_WORTH = re.compile(r"exports|Trigger|Register|AddEventHandler|getInterface|lib\.(?:on|addCommand|callback)|Commands\.Add|CreateCallback")


def _value(m: re.Match) -> str:
    return m["long"] or m["double"] or m["single"] or ""


def facts(report: Report, res: Resource) -> dict:
    """Events, exports, commands and callbacks of one resource. Its tables come from unknown.Reading."""
    f = {"listens": defaultdict(set), "sends": defaultdict(set), "net": set(), "exports": set(), "uses": defaultdict(set), "commands": set(),
         "callbacks": set(), "tables": set(), "escrowed": 0}
    for lf in report.lua(res):
        if lf.escrowed:
            f["escrowed"] += 1
        elif _WORTH.search(lf.text):
            _scan(lf.text, lf.rel, "/".join(sorted(lf.sides)) or "module", f)
    return f


def _scan(text: str, rel: str, side: str, f: dict) -> None:
    for m in _SCAN.finditer(text):
        name = m["name"]
        if not name:
            continue
        if re.match(r"[\w.:]", text[max(0, m.start() - 1)]) and m.start():  # the end of a longer name
            continue
        other = _OTHER.match(text, m.end()) if name == "exports" else None
        if other:
            f["uses"][other[1] or other[2] or other[3]].add(other[4])
            continue
        a = _FIRST.match(text, m.end())
        if not a or a["open"] and not a["after"]:  # not a plain string: a variable, or a name put together
            continue
        if a["table"] is not None:
            if name in COMMANDS:
                f["commands"].update(filter(None, map(_value, _TEXT.finditer(a["table"]))))
            continue
        first, at = _value(a), f"{rel}:{text.count(chr(10), 0, m.start()) + 1}"
        if not first:
            continue
        if name in COMMANDS:
            f["commands"].add(first)
        elif name in ("RegisterNetEvent", "RegisterServerEvent"):
            f["net"].add(first)
            if a["after"] == ",":
                f["listens"][first].add((side, at))
        elif name in LISTENERS:
            f["listens"][first].add((side, at))
        elif name in SENDERS:
            f["sends"][first].add((SENDERS[name] or side, at))
        elif name in INTERFACES:
            f["uses"][first.lower()].add(name.split(".")[0])
        elif name == "exports":
            f["exports"].add(first)
        else:
            f["callbacks"].add(("nui:" if "UI" in name or "Nui" in name else "") + first)


DATA_KINDS = {"VEHICLE_METADATA_FILE": "vehicles", "HANDLING_FILE": "vehicles", "VEHICLE_VARIATION_FILE": "vehicles", "CARCOLS_FILE": "vehicles",
              "SHOP_PED_APPAREL_META_FILE": "clothing", "PED_OVERLAY_FILE": "clothing", "PED_METADATA_FILE": "peds",
              "DLC_ITYP_REQUEST": "map", "INTERIOR_PROXY_ORDER_FILE": "map"}


def _kind(data_file: str) -> str:
    return DATA_KINDS.get(data_file) or ("weapons" if data_file.startswith("WEAPON") else "audio" if data_file.startswith("AUDIO") else "other data")


def content(res: Resource) -> dict:
    """What a resource adds to the game and what it streams."""
    m, out = res.manifest, {}
    kinds = {_kind(e.value.upper()) for e in m.meta.get("data_file", [])}
    if kinds:
        out["adds"] = sorted(kinds)
    if m.first("this_is_a_map") and "map" not in out.get("adds", []):
        out["adds"] = [*out.get("adds", []), "map"]
    stream = [f for f in res.files if f.startswith(("stream/", "stream_enhanced/"))]
    if stream:
        out["streamed"] = {"files": len(stream), "mb": round(sum((res.path / f).stat().st_size for f in stream) / 1e6, 1)}
    if m.first("ui_page"):
        out["ui"] = m.first("ui_page")
    if m.first("loadscreen"):
        out["loadscreen"] = m.first("loadscreen")
    langs = {Path(v).suffix for k in ("client_script", "server_script", "shared_script") for v in m.values(k)} - {".lua", ""}
    if langs:
        out["other_languages"] = sorted(langs)
    return out


# ---- clashes ----------------------------------------------------------------------------------------------------------

def clashes(resources: list[Resource], all_facts: dict[str, dict], root: Path) -> list[dict]:
    """[{kind, name, in, effect}]; `also` holds the other names that meet in the same resources in the same way."""
    rows: dict[tuple, dict] = {}

    def add(kind, name, where, effect):
        row = rows.setdefault((kind, *sorted(where)), {"kind": kind, "name": name, "in": sorted(where), "effect": effect})
        if row["name"] != name:
            row.setdefault("also", []).append(name)
    seen: dict[str, list] = defaultdict(list)
    for r in resources:
        seen[r.name.lower()].append(r)
    for name, rs in seen.items():
        if len(rs) > 1:
            add("resource name", name, rows_in(rs, root),
                "the server starts one of the copies and warns; keep backups outside of resources/")
            rows[("resource name", *sorted(rows_in(rs, root)))].setdefault("copies", {})[name] = compared(rs)
    files, metas = defaultdict(set), defaultdict(set)
    for r in resources:
        for f in r.files:
            if f.startswith(("stream/", "stream_enhanced/")):
                files[(f.split("/")[0], f.rpartition("/")[2].lower())].add(r.name)
            elif f.endswith(".meta") and (r.path / f).stat().st_size < 8_000_000:
                text = read_text(r.path / f)
                for tag, kind in MODEL_TAGS.items():
                    for v in re.findall(rf"<{tag}>\s*([^<\s]+)\s*</{tag}>", text):
                        metas[(kind, v.lower())].add(r.name)
    for (folder, name), where in files.items():
        if len(where) > 1 and name != "_manifest.ymf":
            add("streamed file", name, where, "one copy wins; the other resource shows the wrong asset")
    for (kind, name), where in metas.items():
        if len(where) > 1:
            add(kind, name, where, "the later definition replaces the earlier one")
    commands = defaultdict(set)
    for name, f in all_facts.items():
        for c in f["commands"]:
            commands[c.lower()].add(name)
    for c, where in commands.items():
        if len(where) > 1:
            add("command", "/" + c, where, "both handlers run")
    return list(rows.values())


def rows_in(rs: list[Resource], root: Path) -> list[str]:
    """The folders these copies of one resource lie in."""
    return [r.path.parent.relative_to(root).as_posix() if r.path.is_relative_to(root) else str(r.path.parent) for r in rs]


def compared(rs: list[Resource]) -> str:
    """Whether the folders of one name hold the same files, or which files differ."""
    same = {f for f in rs[0].files if all((r.path / f).is_file() for r in rs)}
    differ = sorted(f for f in same if len({(r.path / f).stat().st_size for r in rs}) > 1
                    or any(not filecmp.cmp(rs[0].path / f, r.path / f, shallow=False) for r in rs[1:]))
    alone = sorted({f for r in rs for f in r.files} - same)
    said = [f"{word}: {', '.join(names[:5])}{f' and {len(names) - 5} more' if len(names) > 5 else ''}"
            for word, names in (("different", differ), ("not in every copy", alone)) if names]
    return "; ".join(said) or "identical"


def by_resources(rows: list[dict]) -> list[dict]:
    """The clashes as one row for each group of resources that meet: {in, meet_in: {kind: names}}, the most serious first."""
    out: dict[tuple, dict] = {}
    for x in rows:
        names = [x["name"], *x.get("also", [])]
        at = out.setdefault(tuple(x["in"]), {"in": x["in"], "meet_in": {}})
        more = f" and {len(names) - 3} more" if len(names) > 3 else ""
        at["meet_in"][x["kind"]] = "; ".join(f"{n} ({x['copies'][n]})" for n in names[:3]) + more if "copies" in x else ", ".join(names[:3]) + more
    return sorted(out.values(), key=lambda x: ("resource name" not in x["meet_in"], set(x["meet_in"]) == {"command"}))


def ignored_manifests(resources: list[Resource], root: Path) -> list[str]:
    """Folders in [brackets] with a manifest of their own: both servers read them as categories and leave the manifest alone."""
    folders = {d for r in resources for d in r.path.parents if d.is_relative_to(root) and is_category(d)}
    return sorted(d.name for d in folders if is_resource(d))


# ---- what kind of server ----------------------------------------------------------------------------------------------

REDM = "RedM (rdr3): the forge covers FiveM only. Its Lua, NUI and server checks still hold; natives, models and frameworks do not."
REDM_WORDS = re.compile(r"\b(redm|rdr ?[23]|red dead|vorp\w*|rsg[-_ ]?core)\b", re.I)  # in a question; VORP and RSG are its frameworks

GTA_ONLY = re.compile(r"(UNKNOWN-GLOBAL|MANIFEST-VERSION|(NATIVE|FW|STREAM|VEHICLE|WEAPON|PED|CLOTH|TATTOO|MAP|MLO|COL|AUDIO|ENH)-)")  # rules of `check`


@lru_cache(maxsize=1)
def fingerprints() -> dict:
    return load_json(KNOWLEDGE / "frameworks" / "fingerprints.json")


def redm(resources: list[Resource]) -> list[str]:
    """Resources that say `game 'rdr3'` and not gta5 as well."""
    out = []
    for r in resources:
        games = {g.lower() for g in (r.manifest.values("game") if r.manifest_path else [])}
        if "rdr3" in games and not games & {"gta5", "common"}:
            out.append(r.name)
    return out


def vrp(resources: list[Resource], all_facts: dict[str, dict]) -> dict | None:
    """Which of the two vRP families runs here and how its proxy answers; None without a resource called vrp."""
    core = next((r for r in resources if r.name.lower() == "vrp"), None)
    if not core:
        return None
    texts = {f: read_text(core.path / f) for f in core.files if f.endswith(".lua")}
    code = "\n".join(texts.values())
    creative = re.search(r"vRP\.Passport\s*(?:=|\()", code) is not None
    classic = re.search(r"vRP\.getUserId\s*(?:=|\()", code) is not None
    proxy = next((x for f, x in texts.items() if f.lower().endswith("lib/proxy.lua")), "")
    out = {"family": "creative (Passport, PaymentBank, TakeItem)" if creative else "classic (getUserId, tryPayment, tryGetInventoryItem)" if classic
           else "unknown: neither vRP.Passport nor vRP.getUserId is defined in readable code",
           "proxy": "answers with the event vRP:<resource>:proxy_res" if ":proxy_res" in proxy else "answers through a callback" if proxy else "lib/Proxy.lua not found",
           "used_by": sum("vrp" in f["uses"] for f in all_facts.values()), "guide": "fivemforge guide vrp"}
    if creative and classic:
        out["note"] = "it defines getUserId as well: scripts of both families run"
    return out


def likely_framework(tables: set[str]) -> str | None:
    """The framework whose tables the code uses, for a folder that does not hold the framework itself."""
    low = {t.lower() for t in tables}
    hits = {name: [t for t in f["tables"] if t in low] for name, f in fingerprints()["frameworks"].items()}
    best = max(hits, key=lambda n: len(hits[n]))
    return f"{best}, by its tables {', '.join(hits[best])}" if len(hits[best]) >= 2 else None


_TABLE = re.compile(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?`?([\w-]+)`?\s*\((.*?)\)([^()]*?)(?:;|\Z)", re.I | re.S)


def collations(files: list[Path]) -> dict[str, list[str]]:
    """{collation: tables} as the CREATE TABLE statements of these .sql files give them."""
    out = defaultdict(set)
    for p in files:
        for name, _, options in _TABLE.findall(re.sub(r"--[^\n]*|/\*.*?\*/", "", read_text(p), flags=re.S)):
            own = re.search(r"COLLATE\s*=?\s*(\w+)", options, re.I)
            charset = re.search(r"(?:CHARSET|CHARACTER\s+SET)\s*=?\s*(\w+)", options, re.I)
            out[own[1].lower() if own else f"{charset[1].lower()}, collation left to the server" if charset else "left to the database"].add(name)
    return {k: sorted(v) for k, v in sorted(out.items(), key=lambda x: -len(x[1]))}


def roles(resources: list[Resource]) -> dict:
    out = defaultdict(list)
    for r in resources:
        role = ROLE.get(r.name.lower())
        if role:
            v = r.manifest.first("version")
            out[role].append(r.name + (f" {v}" if v else ""))
        elif r.name not in out["framework"] and any(ROLE.get(p.lower()) == "framework" for p in r.manifest.values("provide")):
            out["framework"].append(r.name)
    return {k: v if len(v) > 1 else v[0] for k, v in out.items() if v}
