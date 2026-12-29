"""The native database: parsing the official JSON, Lua/JS names, sides, search, answers about one native, the test engine's table.

The bundled copy (knowledge/natives.json.gz) works offline; `fivemforge sync natives` writes a newer one into the
data folder, and the newer of the two is used. Rules follow ext/natives/codegen_out_lua.lua in citizenfx/fivem:
  * a pointer parameter is not an argument in Lua, it comes back as an extra return value;
  * except a single pointer in last position, which stays as an optional input and is returned as well;
  * no apiset means the GTA V game client;
  * a BOOL result is `false` or the integer 1, a BOOL out-parameter is 0 or 1 (and 0 is truthy in Lua).
"""
from __future__ import annotations

import difflib
import functools
import gzip
import json
import math
import re
from pathlib import Path

from . import nativewishes
from .prepared import prepared
from .util import KNOWLEDGE, ForgeError, data_dir, fetch_bytes, joaat, load_json, save_json, short, write_bytes

# The copies on runtime.fivem.net are stale; the docs site and FiveM's own build read these.
GTA_URL = "https://static.cfx.re/natives/natives.json"
CFX_URL = "https://static.cfx.re/natives/natives_cfx.json"
BUNDLED = KNOWLEDGE / "natives.json.gz"
EXTRA = KNOWLEDGE / "data" / "natives-extra.json"   # what the official list lacks; see its `about`

SIDES = {"c": "client", "s": "server", "cs": "client and server"}
LUA_TYPES = {"int": "integer", "long": "integer", "float": "number", "BOOL": "boolean", "bool": "boolean", "char*": "string",
             "Hash": "string|integer", "Vector3": "vector3", "object": "table", "func": "function", "Any": "any", "void": "nil"}

# Documented wrongly upstream; checked against the runtime source.
FIXES = {
    "TRIGGER_EVENT_INTERNAL": {"ret": "BOOL"},
    # The runtime unpacks these msgpack results for Lua even where the docs say otherwise.
    "PERFORM_HTTP_REQUEST_INTERNAL_EX": {"params": [["requestData", "object", ""]]},
    # The getter's own page is empty; the setter on the same page says its value is the "Radius of tire collider".
    "GET_VEHICLE_WHEEL_TIRE_COLLIDER_SIZE": {
        "d": "The tyre collider radius of this wheel in metres (typically 0.2 to 0.8): the radius the physics uses, often a few percent larger than the real wheel radius (0.335 against 0.317 measured). Answers on stock wheels too, unlike GetVehicleWheelSize.",
        "rd": "Radius of the tyre collider, not the diameter: subtract it once from the wheel bone's z to sit a car on the floor; a few percent extra puts the tyres 1 to 2 cm under it until physics settles.",
    },
}


def lua_name(native: str) -> str:
    """GET_ENTITY_COORDS -> GetEntityCoords, 0xABC -> N_0xabc."""
    s = native.lower().replace("0x", "n_0x", 1) if native.startswith("0x") or native.startswith("_0x") else native.lower()
    s = re.sub(r"_([a-z])", lambda m: m.group(1).upper(), s)
    s = s.lstrip("_") if s.startswith("_") else s
    return s[:1].upper() + s[1:]


def build(gta: dict, cfx: dict) -> list[dict]:
    """Rows: {n native, l lua name, s sides 'c' 's' 'cs', ns, h [hashes], p [[name,type,desc]], r type, d, rd, a [aliases], ex}."""
    rows: list[dict] = []
    for source, table in (("gta", gta), ("cfx", cfx)):
        for ns, items in table.items():
            for key, x in items.items():
                if x.get("game") in ("rdr3", "ny"):
                    continue
                name = x.get("name") or key
                fix = FIXES.get(name, {})
                api = x.get("apiset") or "client"
                hashes = [h for h in (x.get("hash") or key, x.get("jhash")) if isinstance(h, str) and h]
                row = {
                    "n": name,
                    "l": lua_name(name),
                    "s": {"client": "c", "server": "s", "shared": "cs"}[api],
                    "ns": x.get("ns") or ns,
                    "h": list(dict.fromkeys(h.upper().replace("0X", "0x") for h in hashes)),
                    "p": fix.get("params")
                    or [[p.get("name", ""), p.get("type", "Any"), (p.get("description") or "").strip()] for p in x.get("params", [])],
                    "r": fix.get("ret") or x.get("results") or "void",
                }
                if x.get("description"):
                    row["d"] = x["description"].strip()
                if x.get("resultsDescription"):
                    row["rd"] = x["resultsDescription"].strip()
                if fix.get("d"):
                    row["d"] = fix["d"]
                if fix.get("rd"):
                    row["rd"] = fix["rd"]
                alias = [lua_name(a) for a in x.get("aliases", []) if a and a != name]
                if alias:
                    row["a"] = sorted(set(alias) - {row["l"]})
                ex = [{"lang": e.get("lang"), "code": (e.get("code") or "").strip()} for e in x.get("examples") or [] if e.get("code")]
                if ex:
                    row["ex"] = ex
                text = x.get("description") or ""
                # The other collision shape natives say so too, yet the Legacy server has them (asked for on 38435, tests/test_real.py).
                if "only works in FiveM for GTAV Enhanced" in text and ("COLSHAPE" not in name or name.endswith("COLSHAPE_DIMENSION")):
                    row["e"] = 1  # exists on GTAV Enhanced only
                rows.append(row)
    rows.sort(key=lambda r: (r["l"], r["s"]))
    return rows


def pack(rows: list[dict]) -> bytes:
    return gzip.compress(json.dumps(rows, separators=(",", ":"), ensure_ascii=False).encode("utf-8"), 9, mtime=0)


def fetch() -> list[dict]:
    """The current table from the official source. Raises when it is not one, or when natives went missing."""
    try:
        rows = build(json.loads(fetch_bytes(GTA_URL, 120)), json.loads(fetch_bytes(CFX_URL, 120)))
    except (ValueError, AttributeError, KeyError, TypeError) as e:
        raise ForgeError(f"the official native list could not be read: {e}", "keep using the bundled table and try again later") from e
    known = len(_read(BUNDLED)) if BUNDLED.is_file() else 7000
    if len(rows) < known * 0.95:
        raise ForgeError(f"the official list came back with {len(rows)} natives instead of about {known}; nothing was changed",
                         "keep using the bundled table; the format may have changed")
    return rows


def changes(old, new) -> dict:
    """What a refresh brings: natives added, removed and with another signature, as `Name (side)`."""
    def table(rows):
        return {(r["h"][0] if r["h"] else r["n"], r["s"]): (r["l"], signature(r)) for r in rows}
    a, b = table(old), table(new)

    def names(keys, t):
        return sorted(f"{t[k][0]} ({SIDES[k[1]]})" for k in keys)
    return {"added": names(b.keys() - a.keys(), b), "removed": names(a.keys() - b.keys(), a),
            "changed": names([k for k in a.keys() & b.keys() if a[k] != b[k]], b)}


def refresh(dest: Path | None = None) -> dict:
    """Download the current list, write the packed copy (into the data folder unless dest is given), say what changed."""
    rows = fetch()
    diff = changes(official(), rows)
    out = dest or data_dir() / "natives.json.gz"
    write_bytes(out, pack(rows))
    for cached in (official, load, index, _tokens, _idf, _by_flat):
        cached.cache_clear()
    return {"natives": len(rows), "path": str(out), **diff}


def source_file() -> Path:
    have = [p for p in (data_dir() / "natives.json.gz", BUNDLED) if p.is_file()]
    return max(have, key=lambda p: p.stat().st_mtime, default=BUNDLED)


def _read(p: Path) -> tuple[dict, ...]:
    return tuple(json.loads(gzip.decompress(p.read_bytes())))


@functools.lru_cache(maxsize=1)
def official() -> tuple[dict, ...]:
    p = source_file()
    if not p.is_file():
        raise ForgeError("the native table is missing", "fetch it from the official source", next="fivemforge sync natives")
    return _read(p)


@functools.lru_cache(maxsize=1)
def unlisted() -> frozenset[str]:
    """Client natives of the platform's source that the published list lacks, without a signature."""
    return frozenset(load_json(EXTRA)["unlisted"])


@functools.lru_cache(maxsize=1)
def load() -> tuple[dict, ...]:
    """The official list with FIXES applied, then what FiveM documents only elsewhere."""
    return from_natives("natives", _load)


def from_natives(name: str, make):
    """A table made of the native list, kept until that list changes."""
    return prepared(name, [source_file(), EXTRA, __file__], make)


def _load() -> tuple[dict, ...]:
    have = {r["l"] for r in official()}
    return (*map(_fixed, official()), *(r for r in load_json(EXTRA)["rows"] if r["l"] not in have))


def _fixed(row: dict) -> dict:
    """One row of the official list with the corrections of FIXES applied to its signature and text."""
    fix = FIXES.get(row["n"])
    if not fix:
        return row
    out = dict(row)
    if "ret" in fix:
        out["r"] = fix["ret"]
    if "params" in fix:
        out["p"] = fix["params"]
    for key in ("d", "rd"):
        if fix.get(key):
            out[key] = fix[key]
    return out


def reported(name: str) -> bool:
    """On Enhanced servers by report, without a published signature."""
    return name in load_json(EXTRA)["reported"] and not any("s" in r["s"] for r in index()["by_lua"].get(name, []))


@functools.lru_cache(maxsize=1)
def index() -> dict:
    """{by_lua: {Name: [rows]}, alias: {Old: Name}, by_hash: {hex: Name}} - names are exact, case as in Lua."""
    by: dict[str, list[dict]] = {}
    for r in load():
        by.setdefault(r["l"], []).append(r)
    alias, hashes = from_natives("native-hashes", lambda: _hashes(by))
    return {"by_lua": by, "alias": alias, "by_hash": hashes}


def _hashes(by: dict) -> tuple[dict[str, str], dict[str, str]]:
    alias, hashes = {}, {}
    for r in load():
        for h in r["h"]:
            hashes[h.upper()] = r["l"]
        if r["n"].startswith(("0x", "_0x")) is False:
            hashes.setdefault("0X%08X" % joaat(r["n"]), r["l"])
    for r in load():
        for a in r.get("a", []):
            if a not in by:
                alias[a] = r["l"]
    return alias, hashes


def is_pointer(t: str) -> bool:
    return t.endswith("*") and t != "char*"


def split(row: dict) -> tuple[list, list]:
    """(Lua arguments, extra return values) of a native, both as [name, type, description]."""
    ptr = [i for i, p in enumerate(row["p"]) if is_pointer(p[1])]
    keep = len(ptr) == 1 and ptr[0] == len(row["p"]) - 1
    args = [p for i, p in enumerate(row["p"]) if keep or i not in ptr]
    return args, [row["p"][i] for i in ptr]


def signature(row: dict) -> str:
    """How a script calls it: `result, out = GetX(a: number, b: string)`."""
    args, outs = split(row)
    inner = ", ".join(f"{p[0]}: {LUA_TYPES.get(p[1].rstrip('*') if is_pointer(p[1]) else p[1], 'integer')}" for p in args)
    rets = ([] if row["r"] == "void" else [LUA_TYPES.get(row["r"], "integer")]) + [f"{p[0]}: {LUA_TYPES.get(p[1][:-1], 'integer')}" for p in outs]
    return f"{row['l']}({inner})" + (f" -> {', '.join(rets)}" if rets else "")


# ---- the table of the test engine ----------------------------------------------------------------------

_CODE = {"char*": "s", "Hash": "h", "object": "o", "func": "f", "float": "n",
         **dict.fromkeys(("int", "long", "Entity", "Ped", "Vehicle", "Object", "Player"), "i")}
_THING = {"Entity": "E", "Ped": "E", "Vehicle": "E", "Object": "E", "Player": "P"}
_BY_CLIENT = {
    "CreateVehicle": "CreateVehicleServerSetter needs no client",
    "CreateObject": "CreateObjectNoOffset needs no client",
    "CreatePedInsideVehicle": "CreatePed needs no client, then SetPedIntoVehicle",
}


def asks_owner(row: dict) -> str:
    """'' or one letter per argument (E entity, P player, - other) of a server native that runs on the client owning its first argument."""
    kinds = "".join(_THING.get(p[1], "-") for p in row["p"])
    return kinds if "RPC native equivalent" in row.get("d", "") and kinds[:1] in ("E", "P") and not row["l"].startswith(("Create", "AddBlip")) else ""


def sim_table() -> dict:
    """The compact table sim/host.lua reads: name -> sides with parameter codes, hashes, return types; plus aliases."""
    out: dict = {}
    for r in load():
        args, outs = split(r)
        codes = "".join(_CODE.get(p[1], "x") for p in args)
        if r["r"] == "void":
            ret = "-" if outs else "v"
        else:
            ret = {"BOOL": "b", "bool": "b", "object": "o"}.get(r["r"], "x")
        e = out.setdefault(r["l"], {"h": [], "r": [r["r"]] + [p[1][:-1] for p in outs], "e": "sc"})
        if not r.get("e"):
            e["e"] = "".join(side for side in e["e"] if side not in r["s"])  # the sides on which only Enhanced has it
        for side in r["s"]:
            # The game's own client native wins over a shared CFX one of the same name.
            if side not in e or r["ns"] != "CFX":
                e[side] = [codes, ret]
        if asks_owner(r):
            e["q"] = asks_owner(r)
        e["h"] += [h[2:].upper() for h in r["h"]]
    # Also those that are the name of another native on the other side: GetVehicleDashboardColour is the server's own and the client's alias.
    alias = {a: r["l"] for r in load() for a in r.get("a", ())} | index()["alias"]
    return {"natives": out, "alias": alias}


def sim_file() -> Path:
    """The table as a JSON file for the engine, rebuilt when the native data changes."""
    src = source_file()
    out = data_dir() / "sim-natives.json"
    stamp = f"{src.stat().st_size}-{int(src.stat().st_mtime)}-{int(EXTRA.stat().st_mtime)}-8"
    mark = data_dir() / "sim-natives.stamp"
    if not out.is_file() or not mark.is_file() or mark.read_text(encoding="utf-8") != stamp:
        save_json(out, sim_table())
        mark.write_text(stamp, encoding="utf-8")
    return out


# ---- finding one ---------------------------------------------------------------------------------------

# What people call a thing -> the word native names use.
SAME = {w: one for one, words in {
    "vehicle": "car auto veh", "ped": "npc character", "weapon": "gun", "object": "prop", "coords": "position location coord", "create": "spawn",
    "delete": "remove destroy", "remove": "delete", "colour": "color", "anim": "animation", "component": "clothes clothing", "particle": "ptfx",
    "lock": "locked", "closest": "nearest nearby", "mapping": "keybind", "cash": "money", "visible": "invisible", "lights": "headlight",
    "identifier": "steamid license", "endpoint": "ip", "notification": "message", "radar": "minimap", "invincible": "godmode",
}.items() for w in words.split()}
# What people want to do -> the natives for it, when the words are not in their names.
USES = [
    (re.compile(rf"\b(?:{a})\b", re.I), b.split())
    for a, b in (
        (
            r"ray ?casts?|ray ?trace|line ?trace|line of sight|what (?:am i|the player is) looking at",
            "StartShapeTestLosProbe GetShapeTestResult StartExpensiveSynchronousShapeTestLosProbe",
        ),
        (r"teleport\w*|tp", "SetEntityCoords SetEntityCoordsNoOffset RequestCollisionAtCoord DoScreenFadeOut"),
        (r"way ?point", "GetFirstBlipInfoId GetBlipInfoIdCoord SetNewWaypoint IsWaypointActive"),
        (
            r"(?:draw|3d|2d|world|floating|screen) text|text (?:on|above|over)",
            "BeginTextCommandDisplayText AddTextComponentSubstringPlayerName EndTextCommandDisplayText SetDrawOrigin GetScreenCoordFromWorldCoord",
        ),
        (r"help (?:text|message|prompt|notification)", "BeginTextCommandDisplayHelp EndTextCommandDisplayHelp AddTextComponentSubstringPlayerName"),
        (r"notif\w*|toast", "BeginTextCommandThefeedPost EndTextCommandThefeedPostTicker"),
        (r"heal\w*|kill|health", "SetEntityHealth GetEntityHealth GetEntityMaxHealth"),
        (r"armou?r|kevlar", "SetPedArmour GetPedArmour"),
        (r"revive|respawn|resurrect", "NetworkResurrectLocalPlayer ClearPedBloodDamage"),
        (r"god ?mode|invincib\w*|immortal", "SetEntityInvincible SetPlayerInvincible"),
        (r"time of day|(?:set|change|sync|freeze)\w* (?:the )?time|clock", "NetworkOverrideClockTime GetClockHours GetClockMinutes PauseClock"),
        (r"in front of|ahead of", "GetOffsetFromEntityInWorldCoords GetEntityForwardVector StartShapeTestCapsule GetShapeTestResult"),
        (r"freez\w*(?! (?:the )?time)|stop (?:the |a )?(?:player|ped) (?:from )?moving", "FreezeEntityPosition"),
        (r"no ?clip|fly", "SetEntityCollision FreezeEntityPosition SetEntityCoordsNoOffset GetGameplayCamRot"),
        (r"key ?binds?|key ?mapping|bind|hot ?key", "RegisterKeyMapping RegisterCommand"),
        (
            r"(?:key|button|control)s? (?:is |was )?(?:press|down|held)\w*|press\w*",
            "IsControlJustPressed IsControlPressed IsDisabledControlJustPressed",
        ),
        (r"plates?", "SetVehicleNumberPlateText GetVehicleNumberPlateText"),
        (r"hand ?cuff\w*", "SetEnableHandcuffs TaskPlayAnim DisableControlAction"),
        (r"mug ?shot|head ?shot", "RegisterPedheadshot IsPedheadshotReady GetPedheadshotTxdString"),
        (r"kick|ban", "DropPlayer"),
        (
            r"(?:save|store) (?:\w+ )?(?:data|values?|settings)|kvp|local storage|persist\w*",
            "SetResourceKvp GetResourceKvpString DeleteResourceKvp SaveResourceFile",
        ),
        (r"repair\w*|fix", "SetVehicleFixed SetVehicleDeformationFixed SetVehicleEngineHealth SetVehicleUndriveable"),
        (
            r"traffic|population|empty streets",
            "SetVehicleDensityMultiplierThisFrame SetPedDensityMultiplierThisFrame SetRoutingBucketPopulationEnabled",
        ),
        (r"trunk|boot|hood|bonnet", "SetVehicleDoorOpen SetVehicleDoorShut GetVehicleDoorAngleRatio"),
        (r"(?:all|every|nearby|closest|nearest) \w+", "GetGamePool"),
        (r"(?:steam|discord|licen[cs]e|fivem)(?: ?id| identifier)?|identifiers?", "GetPlayerIdentifierByType GetNumPlayerIdentifiers"),
        (r"load(?:ing)? (?:a )?model|request model", "RequestModel HasModelLoaded SetModelAsNoLongerNeeded IsModelInCdimage"),
        (r"(?:set|change)\w* (?:clothe?s|clothing|outfit)|outfit", "SetPedComponentVariation SetPedPropIndex ClearPedProp GetPedDrawableVariation"),
        (r"(?:play|start)\w* (?:an? )?anim\w*|emotes?", "RequestAnimDict HasAnimDictLoaded TaskPlayAnim RemoveAnimDict"),
        (r"(?:play|start)\w* (?:an? )?sound", "PlaySoundFrontend PlaySoundFromEntity PlaySoundFromCoord ReleaseSoundId"),
        (
            r"particles?|ptfx|smoke effect",
            "RequestNamedPtfxAsset UseParticleFxAsset StartNetworkedParticleFxNonLoopedAtCoord StartParticleFxLoopedOnEntity",
        ),
        (r"speedometer|(?:car|vehicle) speed|kmh|mph", "GetEntitySpeed GetVehicleDashboardSpeed"),
        (r"(?:create|make|scripted?|custom) (?:an? )?cam(?:era)?s?", "CreateCamWithParams SetCamActive RenderScriptCams DestroyCam"),
        (r"(?:create|make|add|show|new|map) (?:an? )?blips?", "AddBlipForCoord SetBlipSprite BeginTextCommandSetBlipName EndTextCommandSetBlipName"),
        (r"instance|dimension|routing bucket|private world", "SetPlayerRoutingBucket SetEntityRoutingBucket"),
        (r"open (?:the )?(?:nui|ui|menu)|mouse cursor|nui", "SetNuiFocus SendNuiMessage RegisterNuiCallback"),
        (r"hide (?:the )?(?:hud|minimap|radar)", "DisplayRadar HideHudComponentThisFrame"),
    )
]
FILLER = set("a an the of to for in on at is are how do does i my me native function get check if whether which what with and or".split())


def words(name: str) -> list[str]:
    """GetGroundZFor_3dCoord -> get ground z for 3d coord."""
    return [w.lower() for w in re.findall(r"[0-9]+[a-z]*|[A-Z]+(?![a-z])|[A-Z]?[a-z]+", name.replace("_", " "))]


def _flat(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


@functools.lru_cache(maxsize=1)
def _tokens() -> list[tuple]:
    """Per native: (row, words of the name, words of old names, words of the text)."""
    return [(r, *w) for r, w in zip(load(), from_natives("native-words", _words), strict=True)]


def _words() -> list[tuple]:
    return [(words(r["l"]), {w for a in r.get("a", []) if not a.startswith("N_0x") for w in words(a)},
             set(re.findall(r"[a-z0-9]{3,}", " ".join([r.get("d", ""), r["ns"], *(p[0] + " " + p[2] for p in r["p"])]).lower()))) for r in load()]


@functools.lru_cache(maxsize=1)
def _idf() -> dict[str, float]:
    count: dict[str, int] = {}
    for _, name, _, _ in _tokens():
        for w in set(name):
            count[w] = count.get(w, 0) + 1
    return {w: math.log(len(load()) / c) for w, c in count.items()}


@functools.lru_cache(maxsize=1)
def _by_flat() -> dict[str, str]:
    out = {_flat(a): new for a, new in index()["alias"].items()}
    out.update({_flat(n): n for n in index()["by_lua"]})
    return out


def find(text: str) -> tuple[list[dict], str | None]:
    """Rows of the one native this text names, and a note when the spelling was corrected. ([], None) when it names none."""
    ix = index()
    call = re.search(r"InvokeNative\w*\s*\(\s*(0x[0-9a-fA-F]+)", text)
    name = call[1] if call else re.sub(r"\(.*", "", text.strip().rstrip(";"), flags=re.S).strip().split(" = ")[-1].removeprefix("Citizen.")
    m = re.fullmatch(r"(?:N_)?(0x[0-9a-fA-F]{1,16})", name)
    if m:
        value = int(m[1], 16)
        hit = next((v for k, v in ix["by_hash"].items() if int(k, 16) == value), None)
        return (ix["by_lua"][hit], None) if hit else ([], None)
    if name in ix["by_lua"]:
        return ix["by_lua"][name], None
    if name in ix["alias"]:
        new = ix["alias"][name]
        return ix["by_lua"][new], f"{name} is an old name that still works; the current one is {new}"
    hit = _by_flat().get(_flat(name)) if name and " " not in name else None
    if not hit:
        return [], None
    return ix["by_lua"][hit], None if name.isupper() or name.islower() else f"the callable name is {hit}, not {name}"


def search(text: str, side: str | None = None) -> list[dict]:
    """Natives by words, best first: those that knowledge/native-wishes.txt or USES name for this wish, then a word counts most in the
    name, less in an old name, least in the text."""
    by = index()["by_lua"]
    wished = [*nativewishes.find(text), *(n for rx, names in USES if rx.search(text) for n in names)]
    first = [r for n in dict.fromkeys(wished) for r in by.get(n, []) if not side or side in r["s"]]
    asked = [w for w in dict.fromkeys(words(text)) if w not in FILLER]
    if not asked:
        return first
    idf = _idf()
    options = []
    for w in asked:
        same = {w, SAME.get(w, w), w[:-1] if len(w) > 3 and w.endswith("s") else w}
        if not any(v == x or len(x) > 2 and v.startswith(x) for x in same for v in idf):
            same |= set(difflib.get_close_matches(w, idf, 1, 0.78 if len(w) > 4 else 0.9))
        options.append(same)
    out = []
    for r, name, old, doc in _tokens():
        if side and side not in r["s"]:
            continue
        total, found = 0.0, 0
        for same in options:
            best = 0.0
            for w in same:
                for n in name:
                    if n == w or n == w + "s" or n + "s" == w:
                        best = max(best, 10 + idf[n])
                    elif len(w) > 2 and n.startswith(w):
                        best = max(best, 6 + 0.5 * idf[n])
                best = max(best, 5 if w in old else 0, 2 if w in doc else 0)
            total += best
            found += best > 0
        missing = len(options) - found
        if not missing or missing == 1 and found >= 2:
            total -= 1.2 * max(0, len(name) - len(options)) + 15 * missing + (4 if r["l"].startswith("N_0x") else 0) + (0 if r.get("d") else 4)
            if total > 0:
                out.append((total, r))
    out.sort(key=lambda x: (-x[0], len(x[1]["l"]), x[1]["l"], x[1]["s"]))
    return list({id(r): r for r in [*first, *(r for _, r in out)]}.values())


def nearest(name: str, n: int = 5) -> list[str]:
    """Real names close to one that does not exist."""
    flat = _by_flat()
    close = [flat[k] for k in difflib.get_close_matches(_flat(name), flat, n, 0.72)]
    return list(dict.fromkeys(close + [r["l"] for r in search(name)[:n]]))[:n]


# ---- the answer about one ------------------------------------------------------------------------------

def plain(text: str) -> str:
    """Upstream markdown as plain text: links to natives become their Lua names; NativeDB notes go, `traps` reports them."""
    by = index()["by_hash"]
    text = re.sub(r"```\s*NativeDB.*?```", "", text.replace("\r", ""), flags=re.S)
    text = re.sub(r"\[[^\]]*\]\(#\\?_?(0x\w+)\)", lambda m: by.get("0X" + m[1][2:].upper(), m[1]), text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"```\w*", "", text).replace("`", "").replace("\\_", "_").replace("\\*", "*").replace("**", "")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def wording(row: dict) -> str:
    """The description, without `Enhanced only` where that is wrong (see build)."""
    d = row.get("d", "")
    return d if row.get("e") else re.sub(r"^>?\s*This native only works in FiveM for GTAV Enhanced\.\s*", "", d)


def summary(row: dict, n: int = 110) -> str:
    """What the native does in one line; code blocks hold enums, not sentences."""
    return short(plain(re.sub(r"```\w+.*?```", " ", wording(row), flags=re.S)), n)


def links(row: dict) -> list[str]:
    """Natives the description points at."""
    by = index()["by_hash"]
    names = [by.get("0X" + h.upper()) for h in re.findall(r"#\\?_?0x(\w+)", row.get("d", "") + row.get("rd", ""))]
    return [n for n in dict.fromkeys(names) if n and n != row["l"]]


def introduced(row: dict) -> int | None:
    m = re.search(r"NativeDB Introduced: v?(\d+)", row.get("d", ""))
    return int(m[1]) if m else None


def traps(row: dict) -> list[str]:
    """What goes wrong with this native in practice, derived from its signature and its text."""
    args, outs = split(row)
    d, out = row.get("d", ""), []
    if row.get("e"):
        out.append("exists only on FiveM for GTAV Enhanced; on Legacy the name is nil")
    elif row["s"] == "c" and reported(row["l"]):
        out.append("reported on Enhanced servers too, without a published signature: test it there before you rely on it")
    if row["l"] == "GetColshapePolygonData":
        out.append("this is the Enhanced form; on Legacy it returns a boolean, minZ and maxZ instead of the points")
    if row["l"] == "ModifyVehicleTopSpeed":
        out.append("the number is per cent on top, 1.0 adds about 1 % with every call: "
                   "after a handling change call it once with 0.0 behind the last field (not seen in the game)")
    if row["l"] in _BY_CLIENT and "RPC native equivalent" in d:
        out.append(f"asks a client to create it: 0 with nobody online, and it exists a moment later; {_BY_CLIENT[row['l']]}")
    if asks_owner(row):
        out.append("a request to the client that owns the entity: the change is not there on the next line, and without an owner it waits for the first one")
    if "native is also available on the server" in d and "GTAV Enhanced" in d:
        out.append("on GTAV Enhanced it can be called on the server too")
    if row["r"] in ("BOOL", "bool"):
        out.append(f"returns false or the integer 1: write `if {row['l']}(...) then`, never `== true`")
    flags = [p[0] for p in outs if p[1] in ("BOOL*", "bool*")]
    if flags:
        out.append(f"{', '.join(flags)} comes back as 0 or 1, and 0 is truthy in Lua: test `{flags[0]} == 1 or {flags[0]} == true` "
                   "(a real boolean only with use_experimental_fxv2_oal)")
    gone = [p[0] for p in outs if p not in args]
    if gone:
        out.append(f"{', '.join(gone)}: leave out of the arguments, returned as extra values")
    elif outs:
        out.append(f"{outs[0][0]}: optional as an argument, and returned as an extra value")
    if row["s"] == "s" and any(p[1] == "char*" and p[0].lower().startswith("player") for p in args):
        out.append("takes the player's server id (source); PlayerId() is client only")
    if re.search(r"(?i)(n't|\bnot\W+|\bno )\s*(need|required|have)\b[^.]{0,30}\b(every|each) (frame|tick)", d):
        out.append("one call is enough, no loop")
    elif re.search(r"(?i)\b(every|each) (frame|tick)|per[- ]frame", d) or "ThisFrame" in row["l"]:
        out.append("lasts one frame: call it in a loop with Wait(0) while it is needed, and only then")
    if re.search(r"(?i)native is (marked as )?(a )?deprecated|have known, \[?unfixable", d):
        out.append("deprecated; the description names the replacement")
    if re.search(r"VehicleHandling(Field|Float|Int|Vector)|^SetHandling", row["l"]):
        out.append(
            "class_ is CHandlingData or a part of it the vehicle has: CCarHandlingData, CBikeHandlingData, CBoatHandlingData, CFlyingHandlingData; "
            "the text above may still say otherwise"
        )
        out.append(
            "the value is the one handling.meta would hold (degrees, km/h, bias 0 to 1): the native converts it, so do not convert it yourself"
        )
    new = introduced(row)
    if new and new > 1604:
        out.append(f"needs game build {new} or newer (sv_enforceGameBuild)")
    later = re.findall(r"NativeDB Added Parameter (\d+): (\S+) (\w+)", d)
    if later:
        out.append("newer game versions take more arguments than listed: " + ", ".join(f"{t} {n} as number {i}" for i, t, n in later))
    return out


_AXES = re.compile(r"^(?:pos|coord|start|p|offset|dest|at)?_?([xyz])(?:pos|coord|start|_?[123])?$", re.I)
_RESERVED = {"end", "repeat", "function", "local", "in", "then", "do", "if", "not", "and", "or", "for", "while", "until", "return", "break", "nil"}
_RESULT = {"Vector3": "coords", "BOOL": "ok", "bool": "ok", "char*": "text", "object": "data", "Hash": "hash", "float": "value", "int": "value",
           "long": "value", "Any": "value"}


def _name(text: str) -> str:
    return text + "_" if text in _RESERVED else text


def _value(p: list, js: bool) -> str:
    """A plausible argument for a parameter, so that the example shows the type."""
    name, kind = p[0], p[1]
    low = name.lower()
    if kind == "float":
        axis = _AXES.match(name)
        if axis:
            return axis[1].lower() if js else f"coords.{axis[1].lower()}"
        return "1.0" if any(w in low for w in ("scale", "speed", "rate", "alpha")) else "0.0"
    if kind in ("BOOL", "bool"):
        return "true" if low in ("alive", "toggle", "isnetwork", "enable", "enabled") else "false"
    if kind == "Hash":
        text = "WEAPON_PISTOL" if "weapon" in low else "a_m_y_beach_01" if "ped" in low else "adder" if re.search("vehicle|model", low) else name
        return f"GetHashKey('{text}')" if js else f"`{text}`"
    if kind == "char*":
        return ("source" if js else "src") if low.startswith("player") else f"'{name}'"
    if kind == "Player":
        return "PlayerId()"
    return _name(name) if len(name) > 2 else "0"


def example(row: dict, js: bool = False) -> str:
    """One call with every argument and every return value in its place."""
    args, outs = split(row)
    call = f"{row['l']}({', '.join(_value(p, js) for p in args if p not in outs)})"
    names = ([] if row["r"] == "void" else [_RESULT.get(row["r"], row["r"].lower().rstrip("*"))]) + [_name(p[0]) for p in outs]
    if len(names) > 1 and names[0] in names[1:]:
        names[0] = "result"
    if js:
        if names == ["coords"]:
            return f"const [x, y, z] = {call};"
        return f"const [{', '.join(names)}] = {call};" if len(names) > 1 else f"const {names[0]} = {call};" if names else f"{call};"
    if names == ["ok"]:
        return f"if {call} then\n    -- yes\nend"
    return f"local {', '.join(names)} = {call}" if names else call


_TWINS = {"get", "set", "is", "has", "add", "remove", "create", "delete", "enable", "disable", "start", "stop", "request"}


def related(row: dict, n: int = 6) -> list[str]:
    """Natives to look at next: those the text links, the get/set twin, then names that share the rare words."""
    mine, idf = set(words(row["l"])), _idf()
    picked = links(row)[:3]
    weight = sum(idf[w] for w in mine) or 1
    rows = {}
    for r, name, _, _ in _tokens():
        if r["l"] == row["l"] or r["l"].startswith("N_0x") or r["l"] in picked:
            continue
        theirs = set(name)
        shared = sum(idf[w] for w in mine & theirs)
        if shared > 0.35 * weight:
            value = shared / (weight + 0.5 * sum(idf[w] for w in theirs - mine)) + (mine ^ theirs <= _TWINS) + 0.1 * (r["ns"] == row["ns"])
            rows[r["l"]] = max(value, rows.get(r["l"], 0))
    return (picked + sorted(rows, key=lambda k: (-rows[k], k)))[:n]


def card(rows: list[dict], full: bool = False) -> dict:
    """Everything a caller needs about one native, per side."""
    out: dict = {"name": rows[0]["l"]}
    for r in rows:
        side: dict = {"lua": signature(r)}
        if r["l"].startswith("N_0x"):
            side["note"] = "no official name; call it exactly like this"
        about = {p[0]: p[1] + (f": {plain(p[2]) if full else short(plain(p[2]), 140)}" if p[2] else "") for p in r["p"]}
        if about:
            side["parameters"] = about
        if r.get("rd"):
            side["returns"] = plain(r["rd"]) if full else short(plain(r["rd"]), 200)
        text = plain(wording(r)) if full else summary(r, 320)
        if text:
            side["does"] = text
        watch = traps(r)
        if watch:
            side["watch"] = watch
        side["example"] = example(r)
        if full:
            side["js"] = example(r, js=True)
            samples = [{"lang": e["lang"], "code": e["code"].replace("\r", "")[:1800]} for e in r.get("ex", []) if e["lang"] in ("lua", "js")]
            if samples:
                side["documented_examples"] = samples[:3]
            side["namespace"] = r["ns"]
            old = [a for a in r.get("a", []) if not a.startswith("N_0x")]
            if old:
                side["old_names"] = old[:8]
        side["hash"] = r["h"][0] if r["h"] else "0x%08X" % joaat(r["n"])
        out[SIDES[r["s"]].replace(" ", "_")] = side
    if len(rows) > 1 and len({tuple(p[0] for p in split(r)[0]) for r in rows}) > 1:
        out["sides_differ"] = "client and server take different arguments: use the signature of the side the script runs on"
    more = related(rows[0])
    if more:
        out["related"] = more
    return out
