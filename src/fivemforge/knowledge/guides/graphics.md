---
title: Server-side graphics, colour grading, post-processing and HDR
summary: Lightweight server-streamed visuals (0.00 ms idle), timecycle modifiers, visualsettings.dat, Hable filmic tonemap, what HDR a server can and cannot do
group: assets
keywords: graphics, shading, visuals, nopixel visuals, timecycle, timecycle_mods, TIMECYCLEMOD_FILE, visualsettings, SetVisualSettingFloat, color grading, colour grading, post processing, postfx, filmic, tonemap, hdr, bloom, reshade, hlsl, shader
runs: yes
---
Start from a working, zero-idle-cost resource: `fivemforge graphics new my_visuals --preset clean-rp`.
Valid names: `fivemforge data timecycle-vars` and `fivemforge data visualsettings`.
Validate any visuals pack: `fivemforge graphics check <resource>`.

## How lightweight server-side visuals work

Heavy client graphic packs replace gigabytes of textures or hook DirectX. A lightweight server-side pack (NoPixel style) ships **only data**:

1. **`timecycle/*.xml`** registered with `files {}` AND `data_file 'TIMECYCLEMOD_FILE'`.
2. **`visualsettings.dat`** listed in `files {}` and parsed **once** on client startup via `LoadResourceFile` + `SetVisualSettingFloat`.
3. **Layering**: apply your preset with `SetExtraTimecycleModifier`, never `SetTimecycleModifier` in a loop. The main slot stays free for interiors, damage and drug effects. A variable that both slots set has one winner, so a preset sets as few as it can.
4. **Player control**: store the chosen preset in `SetResourceKvp` so players can run `/visuals off` or switch presets at zero script cost (`0.00 ms` idle).

```lua
-- client
local function applyVisualSettings()
    local raw = LoadResourceFile(GetCurrentResourceName(), 'visualsettings.dat')
    if not raw then return end
    for line in raw:gmatch('[^\r\n]+') do
        local s = line:match('^%s*(.-)%s*$')
        if s ~= '' and s:sub(1, 1) ~= '#' and s:sub(1, 2) ~= '//' then
            local key, val = s:match('^(%S+)%s+([%+%-]?%d+%.?%d*)')
            local num = val and tonumber(val)
            if key and num then
                SetVisualSettingFloat(key, num)
            end
        end
    end
end

CreateThread(function()
    applyVisualSettings()
    SetExtraTimecycleModifier('forge_clean_rp')
end)

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then
        ClearExtraTimecycleModifier()
    end
end)
```

FiveM automatically removes a resource's `SetVisualSettingFloat` overrides when that resource stops (`VisualSettingsNatives.cpp`).

## Runtime modifiers (no XML restart)

For dynamic zones, events, or live colour tuning without reconnecting, build or clone a modifier at runtime:

```lua
-- client
local modName = 'custom_zone_grade'
if CreateTimecycleModifier(modName) ~= -1 then
    SetTimecycleModifierVar(modName, 'postfx_exposure', -0.3, 0.0)     -- 0 = normal
    SetTimecycleModifierVar(modName, 'postfx_desaturation', 0.7, 0.0)  -- 1 = normal, 0 = black and white
    SetExtraTimecycleModifier(modName)
end

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then
        ClearExtraTimecycleModifier()
    end
end)
```

Runtime modifiers exist only on the client session that created them; re-apply on resource start or zone enter.

## Values: absolute, not factors

The first number of a modifier **replaces** what the weather has, at every hour. `fivemforge data timecycle-vars <name>` says what the game itself uses: `usual`, `lowest`, `highest`, and whether the value follows the hour.

- `postfx_desaturation` is the amount of colour, whatever its name says: 1 is normal, 0 is black and white, 1.1 to 1.3 is richer.
- `ssao_inten` is usually 4, `postfx_vignetting_radius` 10, `postfx_tonemap_filmic_w` 4. A "subtle 1.1" switches them nearly off.
- `light_dir_mult` goes from 0 at night to 64 at noon, `sky_hdr` from 0.2 to 32; fog and bloom follow the hour too. Leave them out of a grade for the whole city: one fixed value gives a dark noon or a bright midnight. To change them, edit a copy of the weather files (`w_*.xml`), which have a value per hour.
- More depth by day: `light_natural_amb_up_intensity_mult` and `light_directional_amb_intensity_mult`. 1 is the game, 0.3 makes the sun 5.2 times as bright as the shade instead of 3.7 (one street, 16:30). `light_natural_push` flattens.
- No sun shadows on one PC only: soft shadows on "NVIDIA PCSS" beside an upscaler `.asi` in the plugins folder (Legacy). "Soft" and "Softest" had them.
- A higher `postfx_tonemap_filmic_w` alone darkens the picture; raise `a` and `b` with it. The presets of `graphics new` keep mid-grey where it was.

## Colour grading and post-processing controls

GTA V uses a **Hable filmic tonemapper** inside its native post-FX pipeline. All of these cost **0 extra draw calls** and **0.00 ms Lua**:

| Effect | Timecycle variables |
|---|---|
| Exposure / eye adapt | `postfx_exposure`, `postfx_exposure_min`, `postfx_exposure_max` |
| Filmic HDR curve | `postfx_tonemap_filmic_override_dark/bright`, `postfx_tonemap_filmic_a..f`, `postfx_tonemap_filmic_w`, `postfx_tonemap_filmic_exposure_dark/bright` |
| Bloom | `postfx_bright_pass_thresh`, `postfx_intensity_bloom` (plus `misc.BloomIntensityClamp.HD` in `visualsettings.dat`) |
| Saturation & tint | `postfx_desaturation`, `postfx_correct_col_r/g/b`, `postfx_correct_cutoff`, `postfx_shift_col_r/g/b`, `postfx_shift_cutoff` |
| Vertical gradient | `postfx_grad_top_col_r/g/b`, `postfx_grad_middle_col_r/g/b`, `postfx_grad_bottom_col_r/g/b` |
| Lens & cleanliness | `postfx_vignetting_intensity`, `postfx_noise` (`0.0` = clean), `chrom_aberration_coeff` (`0.0` = sharp) |
| Skyline & atmosphere | `fog_density`, `fog_haze_density`, `sky_hdr`, `sky_sun_hdr` (all by hour, see above), `reflection_hdr_mult`, `ssao_inten` |

For timed screen effects (flash, drug, EMP, hit), use `AnimpostfxPlay(name, durationMs, looped)` from `fivemforge data screen-effects` and stop looped effects with `AnimpostfxStop`.

For an **ACES filmic** curve using the game's own Hable tone mapper at zero extra draw calls, use `fivemforge graphics new my_visuals --preset aces-filmic` (`forge_aces_filmic`): `a=0.32, b=0.175, c=0.073, d=0.2, e=0.012, f=0.469, w=9.9` fitted to Narkowicz ACES filmic from `-6` stops to `9.9` (within both dark and bright game bounds) with mid-grey unchanged, running in the extra timecycle slot. In-game pixels and FPS are not measured by the forge.

## HDR: what a server can do

No PC version of the game sends HDR to the screen (Enhanced has it on consoles only; press and player reports, December 2026). "HDR" in a server pack means the tonemapping of the picture, not HDR10.

| Platform | What the engine outputs | What a server resource can do |
|---|---|---|
| FiveM Legacy (DX11 / Gen8) | FP16 internal lighting buffer tonemapped to an **8-bit SDR** swapchain | Tune HDR **tonemapping, exposure, bloom clamp, emissives, colour grading and fog**. Cannot send HDR10 output, HLSL or ReShade shaders. ReShade is each player's own; `sv_pureLevel 1` lets known graphics mods through, `2` blocks all modified files. |
| FiveM for GTAV Enhanced (DX12 / Gen9) | SDR, with ray tracing and DLSS/FSR | The same data files and natives are the way; how a preset looks there is not tested. Graphics mods cannot be used during early access. |

For HDR on an HDR screen the player turns on Windows Auto HDR or RTX HDR.

NUI CSS (`filter`, `backdrop-filter`) only affects HTML elements — it **cannot** read or colour-grade the 3D game framebuffer.

## Common traps (checked by `graphics check` and `check`)

- **`SetExtraTimecycleModifierStrength` changes the moon**: it is an old name of `EnableMoonCycleOverride` (`TIMECYCLE-MOON`). The extra slot has no strength: write gentler values into the XML, or use the main slot with `SetTimecycleModifierStrength`.
- **Fake `data_file` types**: `VISUALSETTINGS_FILE`, `WEATHER_FILE`, and `FIVEM_LOVES_YOU_34359BR34` do not exist. `visualsettings.dat` goes in `files {}` and is loaded by Lua via `LoadResourceFile` + `SetVisualSettingFloat`.
- **Timecycle XMLs in `stream/` without a line in `files {}`**: clients do not load them. Put them in `timecycle/` (or root), list in `files {}`, and register `data_file 'TIMECYCLEMOD_FILE' 'timecycle/custom_grade.xml'`.
- **`SetVisualSettingFloat` in a `while`/`repeat` loop**: every call reloads and re-sorts all of `visualsettings.dat`. Call it once at startup (`VISUAL-SETTING-LOOP`).
- **Two resources fighting**: don't stream a second `w_*.xml` or run two loops calling `SetTimecycleModifier` every tick.
- **Over-bright sirens & bloom**: vanilla `car.sirenlight.day.emissive.on` is `150.0` and `misc.BloomIntensityClamp.HD` is `10.0`. Lowering bloom clamp to `3.5–5.0` and siren emissive to `25–50` stops blinding night glare.
- **Wrong `numMods`**: keep `<modifier name="..." numMods="N">` equal to the number of child tags inside the modifier.
