"""Server-side FiveM graphics: lightweight timecycle colour grading, HDR tonemapping and visualsettings.dat.

Generates zero-idle-cost visual resources (NoPixel-style data-only packs), validates timecycle XMLs,
visualsettings.dat keys and fxmanifest data_file entries against GTA V build 3889 tables.
"""
from __future__ import annotations

import difflib
import math
import re
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

from . import data, resources
from .util import ForgeError, clip, read_text, write_text

FAKE_DATA_FILES = {
    "VISUALSETTINGS_FILE": "no such data_file type; list visualsettings.dat in files {} and apply via LoadResourceFile + SetVisualSettingFloat once on startup",
    "WEATHER_FILE": "no such data_file type; use TIMECYCLEMOD_FILE for weather/timecycle XMLs",
    "TIMECYCLE_FILE": "typo; use TIMECYCLEMOD_FILE",
    "FIVEM_LOVES_YOU_34359BR34": "fake hash copied from forum posts; apply visualsettings.dat via LoadResourceFile + SetVisualSettingFloat once on startup",
}

# Values measured against the game (`fivemforge data timecycle-vars <name>`). The first number replaces the value of the
# weather at every hour, so a preset holds only what the picture is graded with: no sun, sky, fog or bloom.
PRESETS: dict[str, dict] = {
    "clean-rp": {
        "modifier": "forge_clean_rp",
        "title": "Clean RP (lightweight default)",
        "summary": "Slightly richer colours and a little more contrast; visualsettings.dat tones down sirens, bloom and tail lights.",
        "vars": {
            "postfx_desaturation": (1.1, 0.0),
            "postfx_tonemap_filmic_override_dark": (1.0, 0.0),
            "postfx_tonemap_filmic_override_bright": (1.0, 0.0),
            "postfx_tonemap_filmic_a": (0.245, 0.0),
            "postfx_tonemap_filmic_b": (0.317, 0.0),
            "postfx_tonemap_filmic_c": (0.1, 0.0),
            "postfx_tonemap_filmic_d": (0.24, 0.0),
            "postfx_tonemap_filmic_e": (0.01, 0.0),
            "postfx_tonemap_filmic_f": (0.3, 0.0),
            "postfx_tonemap_filmic_w": (3.79, 0.0),
            "postfx_tonemap_filmic_a_bright": (0.245, 0.0),
            "postfx_tonemap_filmic_b_bright": (0.317, 0.0),
            "postfx_tonemap_filmic_c_bright": (0.1, 0.0),
            "postfx_tonemap_filmic_d_bright": (0.24, 0.0),
            "postfx_tonemap_filmic_e_bright": (0.01, 0.0),
            "postfx_tonemap_filmic_f_bright": (0.3, 0.0),
            "postfx_tonemap_filmic_w_bright": (3.79, 0.0),
            "postfx_tonemap_filmic_exposure_dark": (1.0, 0.0),
            "postfx_tonemap_filmic_exposure_bright": (-2.0, 0.0),
        },
    },
    "natural": {
        "modifier": "forge_natural",
        "title": "Natural",
        "summary": "Slightly calmer colours with a trace of warm light.",
        "vars": {
            "postfx_desaturation": (0.92, 0.0),
            "postfx_correct_col_r": (1.0, 0.0),
            "postfx_correct_col_g": (0.985, 0.0),
            "postfx_correct_col_b": (0.955, 0.0),
            "postfx_correct_cutoff": (0.0, 0.0),
        },
    },
    "hdr-filmic": {
        "modifier": "forge_hdr_filmic",
        "title": "Filmic highlights",
        "summary": "Hable curve with a higher white point: more detail in sky, headlights and signs, the middle as bright as before. Not HDR output.",
        "vars": {
            "postfx_tonemap_filmic_override_dark": (1.0, 0.0),
            "postfx_tonemap_filmic_override_bright": (1.0, 0.0),
            "postfx_tonemap_filmic_a": (0.296, 0.0),
            "postfx_tonemap_filmic_b": (0.348, 0.0),
            "postfx_tonemap_filmic_c": (0.1, 0.0),
            "postfx_tonemap_filmic_d": (0.2, 0.0),
            "postfx_tonemap_filmic_e": (0.01, 0.0),
            "postfx_tonemap_filmic_f": (0.3, 0.0),
            "postfx_tonemap_filmic_w": (6.9, 0.0),
            "postfx_tonemap_filmic_a_bright": (0.296, 0.0),
            "postfx_tonemap_filmic_b_bright": (0.348, 0.0),
            "postfx_tonemap_filmic_c_bright": (0.1, 0.0),
            "postfx_tonemap_filmic_d_bright": (0.2, 0.0),
            "postfx_tonemap_filmic_e_bright": (0.01, 0.0),
            "postfx_tonemap_filmic_f_bright": (0.3, 0.0),
            "postfx_tonemap_filmic_w_bright": (6.9, 0.0),
            "postfx_tonemap_filmic_exposure_dark": (1.0, 0.0),
            "postfx_tonemap_filmic_exposure_bright": (-2.0, 0.0),
        },
    },
    "aces-filmic": {
        "modifier": "forge_aces_filmic",
        "title": "ACES filmic",
        "summary": "Hable curve fitted to ACES filmic from -6 stops to ~10: smooth highlight roll-off with mid-grey unchanged, 0 extra draw calls.",
        "vars": {
            "postfx_tonemap_filmic_override_dark": (1.0, 0.0),
            "postfx_tonemap_filmic_override_bright": (1.0, 0.0),
            "postfx_tonemap_filmic_a": (0.32, 0.0),
            "postfx_tonemap_filmic_b": (0.175, 0.0),
            "postfx_tonemap_filmic_c": (0.073, 0.0),
            "postfx_tonemap_filmic_d": (0.2, 0.0),
            "postfx_tonemap_filmic_e": (0.012, 0.0),
            "postfx_tonemap_filmic_f": (0.469, 0.0),
            "postfx_tonemap_filmic_w": (9.9, 0.0),
            "postfx_tonemap_filmic_a_bright": (0.32, 0.0),
            "postfx_tonemap_filmic_b_bright": (0.175, 0.0),
            "postfx_tonemap_filmic_c_bright": (0.073, 0.0),
            "postfx_tonemap_filmic_d_bright": (0.2, 0.0),
            "postfx_tonemap_filmic_e_bright": (0.012, 0.0),
            "postfx_tonemap_filmic_f_bright": (0.469, 0.0),
            "postfx_tonemap_filmic_w_bright": (9.9, 0.0),
            "postfx_tonemap_filmic_exposure_dark": (1.0, 0.0),
            "postfx_tonemap_filmic_exposure_bright": (-2.0, 0.0),
        },
    },
    "cinematic": {
        "modifier": "forge_cinematic",
        "title": "Cinematic warm/cool grade",
        "summary": "Calmer colours, warm light, cool shadows, soft highlights and a light vignette.",
        "vars": {
            "postfx_desaturation": (0.82, 0.0),
            "postfx_correct_col_r": (1.0, 0.0),
            "postfx_correct_col_g": (0.96, 0.0),
            "postfx_correct_col_b": (0.88, 0.0),
            "postfx_correct_cutoff": (0.0, 0.0),
            "postfx_shift_col_r": (0.7, 0.0),
            "postfx_shift_col_g": (0.88, 0.0),
            "postfx_shift_col_b": (1.0, 0.0),
            "postfx_shift_cutoff": (0.1, 0.0),
            "postfx_vignetting_intensity": (0.45, 0.0),
            "postfx_tonemap_filmic_override_dark": (1.0, 0.0),
            "postfx_tonemap_filmic_override_bright": (1.0, 0.0),
            "postfx_tonemap_filmic_a": (0.31, 0.0),
            "postfx_tonemap_filmic_b": (0.356, 0.0),
            "postfx_tonemap_filmic_c": (0.1, 0.0),
            "postfx_tonemap_filmic_d": (0.26, 0.0),
            "postfx_tonemap_filmic_e": (0.01, 0.0),
            "postfx_tonemap_filmic_f": (0.3, 0.0),
            "postfx_tonemap_filmic_w": (5.05, 0.0),
            "postfx_tonemap_filmic_a_bright": (0.31, 0.0),
            "postfx_tonemap_filmic_b_bright": (0.356, 0.0),
            "postfx_tonemap_filmic_c_bright": (0.1, 0.0),
            "postfx_tonemap_filmic_d_bright": (0.26, 0.0),
            "postfx_tonemap_filmic_e_bright": (0.01, 0.0),
            "postfx_tonemap_filmic_f_bright": (0.3, 0.0),
            "postfx_tonemap_filmic_w_bright": (5.05, 0.0),
            "postfx_tonemap_filmic_exposure_dark": (1.0, 0.0),
            "postfx_tonemap_filmic_exposure_bright": (-2.0, 0.0),
        },
    },
    "vibrant": {
        "modifier": "forge_vibrant",
        "title": "Vibrant",
        "summary": "Clearly stronger colours, nothing else.",
        "vars": {
            "postfx_desaturation": (1.3, 0.0),
        },
    },
    "noir": {
        "modifier": "forge_noir",
        "title": "Noir",
        "summary": "Black and white with more contrast, a vignette and a little film grain.",
        "vars": {
            "postfx_desaturation": (0.0, 0.0),
            "postfx_vignetting_intensity": (0.8, 0.0),
            "postfx_noise": (0.06, 0.0),
            "postfx_tonemap_filmic_override_dark": (1.0, 0.0),
            "postfx_tonemap_filmic_override_bright": (1.0, 0.0),
            "postfx_tonemap_filmic_a": (0.316, 0.0),
            "postfx_tonemap_filmic_b": (0.36, 0.0),
            "postfx_tonemap_filmic_c": (0.1, 0.0),
            "postfx_tonemap_filmic_d": (0.36, 0.0),
            "postfx_tonemap_filmic_e": (0.01, 0.0),
            "postfx_tonemap_filmic_f": (0.3, 0.0),
            "postfx_tonemap_filmic_w": (3.34, 0.0),
            "postfx_tonemap_filmic_a_bright": (0.316, 0.0),
            "postfx_tonemap_filmic_b_bright": (0.36, 0.0),
            "postfx_tonemap_filmic_c_bright": (0.1, 0.0),
            "postfx_tonemap_filmic_d_bright": (0.36, 0.0),
            "postfx_tonemap_filmic_e_bright": (0.01, 0.0),
            "postfx_tonemap_filmic_f_bright": (0.3, 0.0),
            "postfx_tonemap_filmic_w_bright": (3.34, 0.0),
            "postfx_tonemap_filmic_exposure_dark": (1.0, 0.0),
            "postfx_tonemap_filmic_exposure_bright": (-2.0, 0.0),
        },
    },
}

DEFAULT_VISUALSETTINGS: dict[str, tuple[float, str]] = {
    "misc.BloomIntensityClamp.HD": (4.0, "stop blinding headlight/siren bloom (vanilla 10.0)"),
    "misc.BloomIntensityClamp.SD": (4.0, "stop blinding SD bloom (vanilla 10.0)"),
    "bloom.threshold.min": (0.75, "keep bloom to bright highlights only (vanilla 0.4)"),
    "bloom.threshold.power": (1.2, "tighter bloom falloff (vanilla 1.0)"),
    "car.defaultlight.day.emissive.on": (18.0, "crisp daytime running lights (vanilla 15.0)"),
    "car.defaultlight.night.emissive.on": (8.0, "balanced night running lights (vanilla 6.0)"),
    "car.headlight.day.emissive.on": (18.0, "clean daytime headlights (vanilla 25.0)"),
    "car.headlight.night.emissive.on": (14.0, "balanced night headlights (vanilla 15.0)"),
    "car.taillight.day.emissive.on": (18.0, "clean daytime taillights (vanilla 25.0)"),
    "car.taillight.night.emissive.on": (18.0, "balanced night taillights (vanilla 25.0)"),
    "car.sirenlight.day.emissive.on": (45.0, "reduce blinding day sirens (vanilla 150.0)"),
    "car.sirenlight.night.emissive.on": (35.0, "reduce blinding night sirens (vanilla 150.0)"),
    "reflection.tweaks.emissive.boost": (6.0, "richer emissive reflections (vanilla 5.0)"),
    "reflection.tweaks.exterior.artificial.boost": (4.0, "richer street lights in reflections (vanilla 3.0)"),
    "reflection.tweaks.interior.artificial.boost": (3.5, "cleaner interior reflections (vanilla 3.0)"),
    "puddles.strength": (0.6, "slightly clearer wet road reflections (vanilla 0.5)"),
    "lights.cutoff.shadow.distance": (750.0, "modest GPU savings on distant shadow lights (vanilla 1001.0)"),
    "lod.fadedist.hd": (25.0, "smoother HD LOD crossfade (vanilla 20.0)"),
    "lod.fadedist.lod": (25.0, "smoother LOD crossfade (vanilla 20.0)"),
}


@lru_cache(maxsize=1)
def _tc_vars() -> set[str]:
    tbl = data.table("timecycle-vars")
    return {row[0] for row in tbl.rows}


@lru_cache(maxsize=1)
def _tc_ranges() -> dict[str, tuple]:
    """name -> (usual, over_the_day, lowest, highest) in the game's own weathers and modifiers."""
    return {row[0]: tuple(row[2:6]) for row in data.table("timecycle-vars").rows}


# Light and air of the hour. An outdoor grade that fixes them has the same noon at midnight.
_OF_THE_HOUR = ("light_dir_mult", "sky_hdr", "sky_sun_hdr", "fog_density", "fog_haze_density")


def _judge_values(mname: str, vals: dict[str, float], rel: str, findings: list[dict]) -> None:
    far, hourly = [], []
    for var, v in vals.items():
        usual, _, low, high = _tc_ranges().get(var, (None, "", None, None))
        if low is not None and high is not None:
            room = max((high - low) * 0.1, 0.05)
            if v < low - room or v > high + room:
                far.append(f"{var}={v:g} (the game: {low:g} to {high:g}, usually {usual if usual is not None else '?'})")
        if var in _OF_THE_HOUR:
            hourly.append(f"{var}={v:g}")
    if far:
        findings.append({
            "level": "warning",
            "file": rel,
            "message": f"modifier '{mname}': beyond everything the game itself uses: " + "; ".join(far[:6]),
            "fix": "the first number replaces the value of the weather, it does not multiply it; see `fivemforge data timecycle-vars <name>`",
        })
    if vals.get("postfx_desaturation", 1.0) < 0.3:
        findings.append({
            "level": "info",
            "file": rel,
            "message": f"modifier '{mname}': postfx_desaturation={vals['postfx_desaturation']:g} is (nearly) black and white; 1 is normal colour",
            "fix": "1.0 for normal colours, 1.1 to 1.3 for stronger ones",
        })
    if hourly:
        findings.append({
            "level": "info",
            "file": rel,
            "message": f"modifier '{mname}' fixes the light of the hour: {', '.join(hourly)}",
            "fix": "right for a room; for a grade of the whole city leave these out, or day, night and fog look the same",
        })


@lru_cache(maxsize=1)
def _vs_keys() -> dict[str, float]:
    tbl = data.table("visualsettings")
    return {row[0]: float(row[1]) for row in tbl.rows}


def list_presets() -> dict:
    return {
        "ok": True,
        "cost": "0.00 ms idle (data files + one-shot startup SetVisualSettingFloat, zero loops)",
        "presets": [
            {
                "id": pid,
                "modifier": p["modifier"],
                "title": p["title"],
                "summary": p["summary"],
                "vars": len(p["vars"]),
            }
            for pid, p in PRESETS.items()
        ],
        "hdr": {
            "legacy": "FP16 internal buffer tonemapped to 8-bit SDR. Server can tune filmic curve/exposure/bloom; it cannot send HDR10 output, HLSL or ReShade shaders. Those are up to each player.",
            "enhanced": "Ray tracing and DLSS/FSR, but no HDR output in the PC version (the consoles have it); Windows Auto HDR or RTX HDR is a setting of the player. Graphics mods cannot be used during early access. How these presets look there is not tested.",
        },
        "next": "fivemforge graphics new my_visuals --preset clean-rp",
    }


def _build_timecycle_xml() -> str:
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<timecycle_modifier_data version="1.000000">']
    for p in PRESETS.values():
        items = list(p["vars"].items())
        lines.append(f'  <modifier name="{p["modifier"]}" numMods="{len(items)}" userFlags="0">')
        for var, (v1, v2) in items:
            lines.append(f"    <{var}>{v1:.4f} {v2:.4f}</{var}>")
        lines.append("  </modifier>")
    lines.append("</timecycle_modifier_data>\n")
    return "\n".join(lines)


def _build_visualsettings() -> str:
    lines = [
        "# Lightweight server-side visualsettings.dat overrides",
        "# Loaded once on client startup via LoadResourceFile + SetVisualSettingFloat (never in a loop).",
        "# Do NOT register this file with a fake data_file type; list it in files {} only.",
        "",
    ]
    for key, (val, comment) in DEFAULT_VISUALSETTINGS.items():
        lines.append(f"# {comment}")
        lines.append(f"{key} {val:.4f}")
    return "\n".join(lines) + "\n"


def _build_client_lua(default_preset: str) -> str:
    preset_lines = "\n".join(
        f"    ['{pid}'] = '{p['modifier']}'," for pid, p in PRESETS.items()
    )
    return f"""-- Lightweight server-side visuals: zero idle threads, KVP-persisted player choice.
local RES <const> = GetCurrentResourceName()
local KVP_PRESET <const> = 'visuals_preset'
local DEFAULT_PRESET <const> = '{default_preset}'

local PRESETS <const> = {{
{preset_lines}
}}

local currentPreset = DEFAULT_PRESET

local function applyVisualSettings()
    local raw = LoadResourceFile(RES, 'visualsettings.dat')
    if not raw then return 0 end
    local count = 0
    for line in raw:gmatch('[^\\r\\n]+') do
        local s = line:match('^%s*(.-)%s*$')
        if s ~= '' and s:sub(1, 1) ~= '#' and s:sub(1, 2) ~= '//' then
            local key, val = s:match('^(%S+)%s+([%+%-]?%d+%.?%d*)')
            local num = val and tonumber(val)
            if key and num and num == num then
                SetVisualSettingFloat(key, num)
                count += 1
            end
        end
    end
    return count
end

-- The extra slot has no strength: edit the values in timecycle/custom_grade.xml instead.
local function applyPreset(id, persist)
    local key = type(id) == 'string' and id:lower() or ''
    if key == 'off' or key == 'none' then
        currentPreset = 'off'
        ClearExtraTimecycleModifier()
        if persist then SetResourceKvp(KVP_PRESET, 'off') end
        return true
    end
    local mod = PRESETS[key]
    if not mod then return false end
    currentPreset = key
    SetExtraTimecycleModifier(mod)
    if persist then SetResourceKvp(KVP_PRESET, key) end
    return true
end

local function loadSaved()
    local saved = GetResourceKvpString(KVP_PRESET)
    if not saved or not applyPreset(saved, false) then applyPreset(DEFAULT_PRESET, false) end
end

CreateThread(function()
    applyVisualSettings()
    loadSaved()
end)

RegisterCommand('visuals', function(_, args)
    local choice = args[1] and args[1]:lower() or nil
    if not choice then
        print(('visuals: preset=%s (options: off, clean-rp, natural, hdr-filmic, aces-filmic, cinematic, vibrant, noir)'):format(currentPreset))
        return
    end
    if choice == 'reset' then
        applyPreset(DEFAULT_PRESET, true)
        return
    end
    if not applyPreset(choice, true) then
        print(('visuals: unknown preset %q'):format(choice))
    end
end, false)

exports('GetPreset', function() return currentPreset end)
exports('SetPreset', function(id) return applyPreset(id, true) end)
exports('Reset', function() return applyPreset(DEFAULT_PRESET, true) end)

AddEventHandler('onResourceStop', function(name)
    if name ~= RES then return end
    ClearExtraTimecycleModifier()
    -- SetVisualSettingFloat overrides are reverted automatically by FiveM on resource stop.
end)
"""


def _build_spec_lua(name: str, default_preset: str) -> str:
    return f"""describe('server-side visuals', function()
    local sim, p, vsCalls, tcCalls, moonCalls, clrCalls

    before_each(function()
        sim = Sim.new({{
            setup = function(s)
                vsCalls = s:watch('SetVisualSettingFloat')
                tcCalls = s:watch('SetExtraTimecycleModifier')
                moonCalls = s:watch('EnableMoonCycleOverride')
                clrCalls = s:watch('ClearExtraTimecycleModifier')
            end,
        }})
        p = sim:join('Ann')
        sim:advance(200)
    end)

    it('loads visualsettings.dat once on startup and applies default preset', function()
        expect(#vsCalls >= 10):is(true)
        expect(#tcCalls >= 1):is(true)
        expect(tcCalls[#tcCalls].args[1]):is('{PRESETS[default_preset]["modifier"]}')
    end)

    it('switches preset and persists via /visuals command', function()
        p:command('visuals hdr-filmic')
        sim:advance(100)
        expect(tcCalls[#tcCalls].args[1]):is('forge_hdr_filmic')
        sim:restart('{name}')
        sim:advance(200)
        expect(tcCalls[#tcCalls].args[1]):is('forge_hdr_filmic')
        expect(#moonCalls):is(0)
    end)

    it('clears the extra timecycle modifier on /visuals off', function()
        p:command('visuals off')
        sim:advance(100)
        expect(#clrCalls >= 1):is(true)
    end)

    it('rejects unknown preset without clearing current one', function()
        local before = #tcCalls
        p:command('visuals not_a_preset')
        sim:advance(100)
        expect(#tcCalls):is(before)
    end)
end)
"""


def new_resource(name: str, preset: str = "clean-rp", out: str | None = None, force: bool = False) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ForgeError(f"invalid resource name {name!r}", "use letters, digits, underscores or hyphens")
    if preset not in PRESETS:
        raise ForgeError(f"unknown preset {preset!r}", "choose: " + ", ".join(PRESETS))
    dest = Path(out).resolve() if out else (Path.cwd() / name).resolve()
    if dest.exists() and any(dest.iterdir()):
        if not force:
            raise ForgeError(f"{dest} already exists and is not empty", "--force writes the generated files over it, --out <folder> writes elsewhere")
    dest.mkdir(parents=True, exist_ok=True)
    manifest = f"""fx_version 'cerulean'
game 'gta5'

name '{name}'
description 'Lightweight server-side visuals and colour grading ({preset})'
version '1.0.0'

client_script 'client.lua'

files {{
    'timecycle/custom_grade.xml',
    'visualsettings.dat',
}}

data_file 'TIMECYCLEMOD_FILE' 'timecycle/custom_grade.xml'
"""
    write_text(dest / "fxmanifest.lua", manifest)
    write_text(dest / "timecycle" / "custom_grade.xml", _build_timecycle_xml())
    write_text(dest / "visualsettings.dat", _build_visualsettings())
    write_text(dest / "client.lua", _build_client_lua(preset))
    write_text(dest / "tests" / "graphics_spec.lua", _build_spec_lua(name, preset))
    q = f'"{dest}"' if " " in str(dest) else str(dest)
    return {
        "ok": True,
        "resource": name,
        "path": str(dest),
        "preset": preset,
        "modifier": PRESETS[preset]["modifier"],
        "files": [
            "fxmanifest.lua",
            "timecycle/custom_grade.xml",
            "visualsettings.dat",
            "client.lua",
            "tests/graphics_spec.lua",
        ],
        "cost": "0.00 ms idle",
        "not_tested": "visual appearance inside a live FiveM client",
        "next": f"fivemforge check {q} --edition both",
    }


def _check_timecycle_xml(path: Path, rel: str, findings: list[dict], known: set[str]) -> dict:
    info = {"file": rel, "kind": "timecycle_xml", "modifiers": [], "vars": 0}
    try:
        tree = ET.parse(path)
    except ET.ParseError as e:
        findings.append({"level": "error", "file": rel, "message": f"malformed XML: {e}", "fix": "fix XML syntax"})
        return info
    root = tree.getroot()
    if root.tag not in ("timecycle_modifier_data", "timecycle_keyframe_data"):
        findings.append({
            "level": "error",
            "file": rel,
            "message": f"unexpected root tag <{root.tag}>",
            "fix": "use <timecycle_modifier_data version=\"1.000000\"> for TIMECYCLEMOD_FILE",
        })
        return info
    unknown: dict[str, list[str]] = {}
    for mod in root.findall("modifier"):
        mname = mod.attrib.get("name", "?")
        children = list(mod)
        info["modifiers"].append(mname)
        info["vars"] += len(children)
        declared = mod.attrib.get("numMods")
        if declared is not None:
            try:
                if int(declared) != len(children):
                    findings.append({
                        "level": "warning",
                        "file": rel,
                        "message": f"modifier '{mname}' declares numMods={declared} but has {len(children)} tags",
                        "fix": f'set numMods="{len(children)}"',
                    })
            except ValueError:
                findings.append({
                    "level": "warning",
                    "file": rel,
                    "message": f"modifier '{mname}' has non-numeric numMods={declared!r}",
                    "fix": f'set numMods="{len(children)}"',
                })
        vals: dict[str, float] = {}
        for ch in children:
            tag = ch.tag
            if tag not in known:
                unknown.setdefault(tag, []).append(mname)
            txt = (ch.text or "").strip().split()
            if not txt:
                continue
            try:
                v1 = float(txt[0])
                if not math.isfinite(v1):
                    raise ValueError("non-finite")
                vals[tag] = v1
            except ValueError:
                findings.append({
                    "level": "error",
                    "file": rel,
                    "message": f"modifier '{mname}' tag <{tag}> has invalid value {ch.text!r}",
                    "fix": "write two finite numbers like 1.0000 0.0000",
                })
        if "postfx_exposure_min" in vals and "postfx_exposure_max" in vals and vals["postfx_exposure_min"] > vals["postfx_exposure_max"]:
            findings.append({
                "level": "warning",
                "file": rel,
                "message": f"modifier '{mname}': postfx_exposure_min ({vals['postfx_exposure_min']}) > postfx_exposure_max ({vals['postfx_exposure_max']})",
                "fix": "keep postfx_exposure_min <= postfx_exposure_max",
            })
        _judge_values(mname, vals, rel, findings)
    if root.tag == "timecycle_keyframe_data":
        # Weather cycle XML (e.g. w_extrasunny.xml)
        tags_seen = {el.tag for el in root.iter() if el is not root and el.tag not in ("cycle", "region") and len(list(el)) == 0}
        info["vars"] = len(tags_seen)
        for tag in sorted(tags_seen):
            if tag not in known:
                unknown.setdefault(tag, []).append("cycle")
    for tag, mods in sorted(unknown.items()):
        near = difflib.get_close_matches(tag, known, n=1, cutoff=0.6)
        hint = f"did you mean <{near[0]}>?" if near else "check `fivemforge data timecycle-vars`"
        findings.append({
            "level": "warning",
            "file": rel,
            "message": f"timecycle variable <{tag}> is in none of the game files the table was read from (in {', '.join(mods[:3])})",
            "fix": hint,
        })
    return info


def _check_visualsettings(path: Path, rel: str, findings: list[dict], known: dict[str, float]) -> dict:
    info = {"file": rel, "kind": "visualsettings", "keys": 0, "overrides": []}
    text = read_text(path)
    unknown = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        s = raw.strip()
        if not s or s.startswith("#") or s.startswith("//"):
            continue
        parts = s.split()
        if len(parts) < 2:
            findings.append({
                "level": "warning",
                "file": f"{rel}:{lineno}",
                "message": f"expected '<key> <float>', got {s!r}",
                "fix": "write key and float separated by a space, or comment with #",
            })
            continue
        key, val_s = parts[0], parts[1].rstrip("fF")
        try:
            val = float(val_s)
            if not math.isfinite(val):
                raise ValueError("non-finite")
        except ValueError:
            findings.append({
                "level": "error",
                "file": f"{rel}:{lineno}",
                "message": f"invalid float {parts[1]!r} for key {key}",
                "fix": "SetVisualSettingFloat requires a finite number",
            })
            continue
        info["keys"] += 1
        if key not in known:
            near = difflib.get_close_matches(key, known.keys(), n=1, cutoff=0.6)
            unknown.append((lineno, key, near[0] if near else ""))
        else:
            if len(info["overrides"]) < 15:
                info["overrides"].append({"key": key, "value": val, "vanilla": known[key]})
            if key in ("misc.BloomIntensityClamp.HD", "misc.BloomIntensityClamp.SD") and val > 25.0:
                findings.append({
                    "level": "warning",
                    "file": f"{rel}:{lineno}",
                    "message": f"{key}={val} creates extreme glare (vanilla {known[key]})",
                    "fix": "use 2.0 to 10.0",
                })
            if key.startswith("car.") and key.endswith(".emissive.on") and val > 200.0:
                findings.append({
                    "level": "warning",
                    "file": f"{rel}:{lineno}",
                    "message": f"{key}={val} blows out vehicle lights (vanilla {known[key]})",
                    "fix": "keep <= 150.0 (35-50 for toned-down sirens)",
                })
    for lineno, key, near in unknown:
        hint = f"did you mean {near}?" if near else "check `fivemforge data visualsettings`"
        findings.append({
            "level": "warning",
            "file": f"{rel}:{lineno}",
            "message": f"key '{key}' is not in the game's own visualsettings.dat",
            "fix": hint,
        })
    return info


def _check_manifest(res: resources.Resource, findings: list[dict]) -> None:
    if not res.manifest_path:
        return
    m = res.manifest
    rel_m = f"{res.name}/{res.manifest_path.name}" if res.path.parent != res.path else res.manifest_path.name
    files_set = res.client_files()
    for df in m.meta.get("data_file", ()):
        dtype = str(df.value).upper()
        if dtype in FAKE_DATA_FILES:
            findings.append({
                "level": "error",
                "file": f"{rel_m}:{df.line}",
                "message": f"fake/invalid data_file type '{df.value}'",
                "fix": FAKE_DATA_FILES[dtype],
            })
        elif dtype == "TIMECYCLEMOD_FILE":
            targets = [x for x in (df.extra if isinstance(df.extra, list) else [df.extra]) if isinstance(x, str)]
            for target in sorted({h for x in targets for h in res.expand(x)} - files_set):
                findings.append({
                    "level": "error",
                    "file": f"{rel_m}:{df.line}",
                    "message": f"timecycle XML '{target}' is not listed in files {{}}",
                    "fix": f"add '{target}' to files {{}}",
                })
    for f in res.files:
        low = f.lower()
        if f not in files_set and low.startswith("stream/") and _is_timecycle(res.path / f):
            findings.append({
                "level": "error",
                "file": f"{res.name}/{f}",
                "message": "timecycle XML in stream/ without a line in files {}: clients do not load it",
                "fix": "move out of stream/, add to files {} and data_file 'TIMECYCLEMOD_FILE'",
            })
        if Path(low).name == "visualsettings.dat" and f not in files_set:
            findings.append({
                "level": "warning",
                "file": f"{res.name}/{f}",
                "message": "visualsettings.dat is not in files {}, so clients cannot LoadResourceFile it",
                "fix": f"add '{f}' to files {{}}",
            })


def _is_timecycle(path: Path) -> bool:
    """A file of modifiers, whatever it is called."""
    if path.suffix.lower() != ".xml":
        return False
    name = path.name.lower()
    if "timecycle" in name or name.startswith("w_"):
        return True
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return False
    return b"<timecycle_" in head or b"<modifier" in head and b"numMods" in head


def check_path(target: str, limit: int = 25) -> dict:
    p = Path(target).resolve()
    if not p.exists():
        raise ForgeError(f"no such file or folder: {p}", "check the path")
    known_tc, known_vs = _tc_vars(), _vs_keys()
    findings: list[dict] = []
    scanned = 0
    if p.is_file():
        scanned = 1
        if p.suffix.lower() == ".xml":
            _check_timecycle_xml(p, p.name, findings, known_tc)
        elif p.suffix.lower() == ".dat":
            _check_visualsettings(p, p.name, findings, known_vs)
        else:
            raise ForgeError(f"{p.name}: expected .xml timecycle, .dat visualsettings, or resource/server folder", "pass a graphics file or folder")
    else:
        found = [resources.Resource(p)] if resources.is_resource(p) else resources.find_resources(p)
        if found:
            for r in found:
                _check_manifest(r, findings)
                named = {h for e in (r.manifest.meta.get("data_file", []) if r.manifest_path else []) if e.value.upper() == "TIMECYCLEMOD_FILE"
                         for x in (e.extra if isinstance(e.extra, list) else [e.extra]) if isinstance(x, str) for h in r.expand(x)}
                for rel in r.files:
                    low = rel.lower()
                    fp = r.path / rel
                    name = Path(low).name
                    if name == "visualsettings.dat":
                        scanned += 1
                        _check_visualsettings(fp, f"{r.name}/{rel}", findings, known_vs)
                    elif rel in named or _is_timecycle(fp):
                        scanned += 1
                        _check_timecycle_xml(fp, f"{r.name}/{rel}", findings, known_tc)
        else:
            for fp in sorted(p.rglob("*")):
                if not fp.is_file():
                    continue
                low = fp.name.lower()
                rel = fp.relative_to(p).as_posix()
                if low == "visualsettings.dat":
                    scanned += 1
                    _check_visualsettings(fp, rel, findings, known_vs)
                elif _is_timecycle(fp):
                    scanned += 1
                    _check_timecycle_xml(fp, rel, findings, known_tc)
    errors = sum(1 for f in findings if f["level"] == "error")
    warnings = sum(1 for f in findings if f["level"] == "warning")
    return {
        "ok": errors == 0,
        "path": str(p),
        "files_checked": scanned,
        "errors": errors,
        "warnings": warnings,
        "findings": clip(findings, limit, f"--limit {len(findings)} shows all"),
        **({} if scanned else {"note": "nothing was checked: no visualsettings.dat and no timecycle .xml here"}),
        "next": "fivemforge graphics new my_visuals --preset clean-rp" if scanned == 0 else "fivemforge guide graphics",
    }


def inspect_file(target: str, limit: int = 25) -> dict:
    p = Path(target).resolve()
    if not p.is_file():
        raise ForgeError(f"no such file: {p}", "pass a timecycle XML or visualsettings.dat file")
    findings: list[dict] = []
    if p.suffix.lower() == ".xml":
        info = _check_timecycle_xml(p, p.name, findings, _tc_vars())
        return {
            "ok": not any(f["level"] == "error" for f in findings),
            **info,
            "modifiers": clip(info["modifiers"], limit),
            "findings": clip(findings, limit),
        }
    if p.suffix.lower() == ".dat":
        info = _check_visualsettings(p, p.name, findings, _vs_keys())
        return {
            "ok": not any(f["level"] == "error" for f in findings),
            **info,
            "overrides": clip(info["overrides"], limit),
            "findings": clip(findings, limit),
        }
    raise ForgeError(f"unsupported file type {p.suffix}", "pass a .xml timecycle or .dat visualsettings file")
