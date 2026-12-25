"""Particle effects of the game: which one, whether it ends by itself, the code to show it, and copies with other settings.

knowledge/data/ptfx_effects.json.gz holds what the .ypt files of the game say about each effect:
{"dict": {"effect": [endless 0 or 1, seconds, metres at which it is culled, [evolutions]]}}
"""
from __future__ import annotations

import gzip
import json
import re
import tempfile
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

from . import guides, rage
from .util import KNOWLEDGE, ForgeError

ENDLESS = 0xFFFFFFFF
MISS = 99
SPAWNERS = ("EffectSpawnerAtRatio", "EffectSpawnerOnCollision")
# Words people use for effects whose names say it differently.
WORDS = {"firework": "indep_firework", "money": "money_rain", "cash": "money_rain", "weld": "blowtorch", "vomit": "puke", "bonfire": "campfire", "smoking": "cig", "cigar": "cig", "joint": "cig",
         "vap": "exhale", "tase": "stungun", "nitro": "nitrous", "tire": "tyre", "gasoline": "petrol", "teargas": "bzgas", "electric": "elec", "lava": "molten", "helicopter": "heli"}


@lru_cache(None)
def _bundled() -> dict:
    return json.loads(gzip.decompress((KNOWLEDGE / "data" / "ptfx_effects.json.gz").read_bytes()))


def effects() -> dict[str, dict]:
    return _bundled()["effects"]


def describe(dict_name: str, effect: str, row: list) -> dict:
    endless, seconds, metres, evolutions = row
    return {"dict": dict_name, "effect": effect, "ends": "never, until it is stopped" if endless else f"by itself, about {seconds:g} s",
            "culled_at_m": metres, **({"evolutions": evolutions} if evolutions else {})}


def find(words: list[str]) -> list[tuple[str, str, list]]:
    """Effects whose dictionary and name have all words, the likely ones first: made for scripts, short names."""
    table = effects()
    names = {d.lower(): d for d in table}
    if words[0].lower() in names:
        d = names[words[0].lower()]
        rows = table[d]
        if len(words) > 1:
            hit = next((e for e in rows if e.lower() == words[1].lower()), None)
            if not hit:
                raise ForgeError(f"{d} has no effect {words[1]}", f"effects: {', '.join(list(rows)[:20])}", next=f"fivemforge particle play {d} {next(iter(rows))}")
            return [(d, hit, rows[hit])]
        return [(d, e, r) for e, r in rows.items()]
    asked = [next((name for key, name in WORDS.items() if w.startswith(key)), w) for w in guides.words(" ".join(words))]
    found = []
    for d, rows in table.items():
        for e, r in rows.items():
            fits = [min(_fit(w, e), 3 + _fit(w, d)) for w in asked]
            if fits and max(fits) < MISS:
                # The ent_amb_ effects of core stand in the world for everybody; the cut_ files belong to one cutscene each.
                kind = 0 if e.startswith("ent_amb_") else 1 if d.startswith(("scr_", "core")) else 3 if d.startswith("cut_") else 2
                found.append(((sum(fits), kind, len(e)), d, e, r))
    found.sort(key=lambda f: f[0])
    return [f[1:] for f in found]


def _fit(word: str, name: str) -> int:
    """0: the name has the word, 1: it has a word that begins so, 2: it has it somewhere (only for words long enough to mean something)."""
    text = f"_{name.lower()}_"
    return 0 if f"_{word}_" in text else 1 if f"_{word}" in text else 2 if len(word) > 3 and word in text else MISS


# ---- code ------------------------------------------------------------------------------------------------------------------

LOAD = '''---@return boolean
local function load()
    RequestNamedPtfxAsset(DICT)
    local till = GetGameTimer() + 5000
    while not HasNamedPtfxAssetLoaded(DICT) do
        if GetGameTimer() > till then return false end
        Wait(0)
    end
    return true
end
'''


def _head(d: str, e: str) -> str:
    return f"local DICT <const>, EFFECT <const> = '{d}', '{e}'"


def once_lua(d: str, e: str, metres: int) -> dict[str, str]:
    client = f'''-- client
{_head(d, e)}

{LOAD}
RegisterNetEvent('fx:once', function(at)
    if not load() then return end
    UseParticleFxAsset(DICT) -- before every single start
    StartParticleFxNonLoopedAtCoord(EFFECT, at.x, at.y, at.z, 0.0, 0.0, 0.0, 1.0, false, false, false)
end)

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() then RemoveNamedPtfxAsset(DICT) end
end)
'''
    server = f'''-- server
-- Particles exist only on clients, so the server tells the players near enough to see them.
---@param at vector3
local function showOnce(at)
    for _, player in ipairs(GetPlayers()) do
        local ped = GetPlayerPed(player)
        if ped ~= 0 and #(GetEntityCoords(ped) - at) < {metres}.0 then TriggerClientEvent('fx:once', player, at) end
    end
end

exports('showOnce', showOnce)
'''
    return {"client": client, "server": server}


def loop_lua(d: str, e: str, metres: int) -> dict[str, str]:
    client = f'''-- client
{_head(d, e)}
local REACH <const> = {metres}.0

{LOAD}
local running = {{}} ---@type table<string, {{ handle: integer, at: vector3 }}>

local function update(places)
    local here = GetEntityCoords(PlayerPedId())
    for id, fx in pairs(running) do
        if places[id] ~= fx.at or #(here - fx.at) > REACH + 10.0 then
            StopParticleFxLooped(fx.handle, false)
            running[id] = nil
        end
    end
    for id, at in pairs(places) do
        if not running[id] and #(here - at) < REACH and load() then
            UseParticleFxAsset(DICT) -- before every single start
            running[id] = {{ handle = StartParticleFxLoopedAtCoord(EFFECT, at.x, at.y, at.z, 0.0, 0.0, 0.0, 1.0, false, false, false, false), at = at }}
        end
    end
end

CreateThread(function()
    while true do
        update(GlobalState.fx_places or {{}})
        Wait(1000)
    end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for _, fx in pairs(running) do StopParticleFxLooped(fx.handle, false) end
    RemoveNamedPtfxAsset(DICT)
end)
'''
    server = '''-- server
-- Where it burns is state, not an event: players who join or come near later see it too.
local places = {} ---@type table<string, vector3>

---@param id string
---@param at vector3? nil ends it
local function show(id, at)
    places[id] = at
    GlobalState:set('fx_places', places, true)
end

exports('show', show)

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() then GlobalState:set('fx_places', nil, true) end
end)
'''
    return {"client": client, "server": server}


def lua(d: str, e: str, row: list) -> dict[str, str]:
    metres = max(20, min(int(row[2]) or 100, 300))
    return (loop_lua if row[0] else once_lua)(d, e, metres)


# ---- files -----------------------------------------------------------------------------------------------------------------

def _value(node, tag: str, default: float = 0.0) -> float:
    e = node.find(tag)
    text = e.get("value") if e is not None else None
    return default if text is None else float(int(text, 16)) if text.startswith("0x") else float(text)


def _name(node, tag: str = "Name") -> str:
    return (node.findtext(tag) or "").strip()


def _row(rule) -> list:
    evolutions = rule.find("EvolutionList")
    names = [_name(i) for i in evolutions.find("Evolutions")] if evolutions is not None and evolutions.find("Evolutions") is not None else []
    metres = _value(rule, "DistanceCullingCullDist")
    return [int(_value(rule, "NumLoops") == ENDLESS), round((_value(rule, "DurationMin") + _value(rule, "DurationMax")) / 2, 2), round(metres), [n for n in names if n]]


def _tree(path: Path, folder: Path) -> tuple[ET.ElementTree, Path]:
    if not path.is_file():
        raise ForgeError(f"no such file: {path}", "give a .ypt")
    if path.suffix.lower() != ".ypt":
        raise ForgeError(f"{path.name} is no particle file", "particles are in .ypt files; those of the game in x64d.rpf and update.rpf, data/effects/ptfx.rpf", next=f"fivemforge asset info {path}")
    out = folder / f"{path.stem}.ypt.xml"
    rage.to_xml(path, out, tex=folder / "tex")
    return ET.parse(out), folder / "tex"


def read(path: Path) -> dict[str, list]:
    with tempfile.TemporaryDirectory(prefix="forge-") as tmp:
        tree, _ = _tree(path, Path(tmp))
        return {_name(rule): _row(rule) for rule in tree.getroot().find("EffectRuleDictionary")}


def _set(rule, tag: str, value: float) -> None:
    rule.find(tag).set("value", f"{value:g}")


def copy(path: Path, effect: str, name: str, out: Path, scale: float = 1.0, endless: bool | None = None, seconds: float | None = None) -> dict:
    """One effect with everything it needs in a file of its own, under a new name. Returns its row and the pictures it takes from core.ypt."""
    with tempfile.TemporaryDirectory(prefix="forge-") as tmp:
        tree, tex = _tree(path, Path(tmp))
        root = tree.getroot()
        rules = {_name(r).lower(): r for r in root.find("EffectRuleDictionary")}
        particles = {_name(p).lower(): p for p in root.find("ParticleRuleDictionary")}
        if effect.lower() not in rules:
            raise ForgeError(f"{path.name} has no effect {effect}", f"effects: {', '.join(_name(r) for r in list(rules.values())[:20])}", next=f"fivemforge particle info {path}")

        # An effect may start others, for example a splash where a drop lands.
        keep, uses, queue = set(), {}, [effect.lower()]
        while queue:
            key = queue.pop()
            if key in keep or key not in rules:
                continue
            keep.add(key)
            for event in rules[key].find("EventEmitters"):
                for kind in ("EmitterRule", "ParticleRule"):
                    used = _name(event, kind).lower()
                    if used:
                        uses[(kind, used)] = uses.get((kind, used), 0) + 1
                particle = particles.get(_name(event, "ParticleRule").lower())
                queue += [_name(particle.find(s), "EffectRule").lower() for s in SPAWNERS if particle is not None and particle.find(s) is not None]
        for tag, wanted in (("EffectRuleDictionary", lambda n: n in keep), ("EmitterRuleDictionary", lambda n: ("EmitterRule", n) in uses),
                            ("ParticleRuleDictionary", lambda n: ("ParticleRule", n) in uses)):
            box = root.find(tag)
            for rule in list(box):
                n = _name(rule).lower()
                if not wanted(n):
                    box.remove(rule)
                elif tag != "EffectRuleDictionary":
                    _set(rule, "RefCount", uses[(tag[:-len("Dictionary")], n)] + 1)
        # Models are named by particles, pictures by both.
        named: set[str] = set()
        for tag in ("ParticleRuleDictionary", "DrawableDictionary", "TextureDictionary"):
            box = root.find(tag)
            for item in list(box) if box is not None else ():
                if tag != "ParticleRuleDictionary" and _name(item).lower() not in named:
                    box.remove(item)
            named |= {(e.text or "").strip().lower() for e in box.iter()} if box is not None else set()

        own = {_name(t).lower() for t in root.find("TextureDictionary")} if root.find("TextureDictionary") is not None else set()
        pictures = {_name(v, "TextureName").lower() for p in root.find("ParticleRuleDictionary") for v in p.iter("Item") if v.find("TextureName") is not None} - {""} - own
        lost = sorted(pictures - set(_bundled()["core_pictures"])) if path.stem.lower() != "core" else []
        if lost:
            raise ForgeError(f"{effect} uses pictures that are neither in {path.name} nor in core.ypt: {', '.join(lost[:5])}", "copy an effect that brings its own")

        rule = rules[effect.lower()]
        for spawner in (s for p in root.find("ParticleRuleDictionary") for s in (p.find(k) for k in SPAWNERS) if s is not None):
            if _name(spawner, "EffectRule").lower() == effect.lower():
                spawner.find("EffectRule").text = name
        rule.find("Name").text = name
        if endless is not None:
            rule.find("NumLoops").set("value", "0xFFFFFFFF" if endless else "0x0")
        if seconds is not None:
            _set(rule, "DurationMin", seconds)
            _set(rule, "DurationMax", seconds)
        for event in rule.find("EventEmitters"):
            for tag in ("ZoomScalarMin", "ZoomScalarMax"):
                if event.find(tag) is not None:
                    _set(event, tag, _value(event, tag, 1.0) * scale)
        root.find("Name").text = out.stem
        xml = Path(tmp) / f"{path.stem}.ypt.xml"  # its pictures are in a folder of that name
        tree.write(xml, encoding="utf-8", xml_declaration=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        rage.to_bin(xml, out, tex=tex)
    back = read(out)
    if name not in back:
        raise ForgeError(f"{out.name} was written, but does not hold {name}", "report it: a forge bug", code=3)
    return {"row": back[name], "effects": list(back), "from_core": sorted(pictures)}


def good_name(name: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9_]{4,40}", name))
