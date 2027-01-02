---
title: Light and sky from a script: sun, shade, shadows, clouds, a look for every hour
summary: A timecycle modifier made at runtime that survives a restart cleanly, depth by day, soft sun shadows, clouds on a sunny day, a whole sky pack without replacing the weather files
group: assets
keywords: sun, shadows, no shadows, soft shadows, shade, ambient, clouds, cloud hat, sky, atmosphere, haze, runtime modifier, CreateTimecycleModifier, SetTimecycleModifierVar, weather look, time of day look, light pack, sky pack, NaturalVision, PCSS, dlss
runs: yes
---
Measured on FiveM Legacy, build 3889, where nothing else is said. Values and names: `fivemforge guide graphics`, `fivemforge data timecycle-vars`.

## A modifier made by a script

It stays in the game of the player until they leave the server, also when the resource restarts. `CreateTimecycleModifier` then gives -1, and the old one still has every variable it ever got. So look for it first and empty it:

```lua
-- client
local LOOK <const> = 'my_zone_look'

---An empty modifier of this name, whether it is new or left from before a restart.
---@param name string
---@return boolean
local function emptied(name)
    if GetTimecycleModifierIndexByName(name) == -1 then return CreateTimecycleModifier(name) ~= -1 end
    for i = GetTimecycleModifierVarCount(name) - 1, 0, -1 do
        RemoveTimecycleModifierVar(name, GetTimecycleModifierVarNameByIndex(name, i))
    end
    return true
end

if emptied(LOOK) then
    SetTimecycleModifierVar(LOOK, 'postfx_exposure', -0.3, 0.0)     -- 0 = normal
    SetTimecycleModifierVar(LOOK, 'postfx_desaturation', 0.7, 0.0)  -- 1 = normal, 0 = black and white
    SetExtraTimecycleModifier(LOOK)
end

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then ClearExtraTimecycleModifier() end
end)
```

- Left-over variables look like an effect of the value you are testing. Empty first, then compare.
- Do not use `RemoveTimecycleModifier` for this: it moves the places of all later ones, and the game remembers the running one by its place.

## Light and shade

- **More depth by day:** `light_natural_amb_up_intensity_mult` and `light_directional_amb_intensity_mult`. 1 is the game, 0.3 makes the sun 5.2 times as bright as the shade instead of 3.7 (one street, 16:30). `light_natural_push` flattens.
- **The tint of the shade** comes from `light_natural_amb_down_intensity` (from above, cyan) and `light_natural_amb_up_intensity` (from the ground, brown) together. Their colours (`..._col_*`) changed nothing from a script. Do not copy the two strengths out of a weather file: `w_rain.xml` says 5.0 and 0.5 for noon, the game looked like 0.12 and 2.0, and the numbers of the file turn walls cyan. The `_mult` factors are the safe way.

## Sun shadows

- Softer: `CascadeShadowsSetShadowSampleType('CSM_ST_SOFT16')`, or `CSM_ST_POISSON16`. With `CSM_ST_DITHER16_RPDB` and `CSM_ST_POISSON16_RPDB_GNORM` people and lamp posts cast no shadow on the street; `CSM_ST_HIGHRES_BOX4x4` drew them in other places.
- None at all on one PC only: soft shadows on "NVIDIA PCSS" beside an upscaler `.asi` in the plugins folder. "Soft" and "Softest" had them.

## Clouds on a sunny day

`SetCloudSettingsOverride('LIGHTclouds')`. The names are those of `cloudkeyframes.xml`: `HEAVYclouds`, `MEDIUMclouds`, `LIGHTclouds`, `RAINclouds`, `STORMclouds`, `SMOGclouds`, `CONTRAILSclouds`, `NOclouds`, `POSTRAINclouds`, `FOGGYclouds`, `SNOWclouds`, `XMASclouds`. The name of a weather, such as `CLOUDS`, does nothing. An empty string gives the weather its own clouds back: call that in `onResourceStop`, too.

Seen: `LIGHTclouds` in CLEAR and EXTRASUNNY, `MEDIUMclouds` in EXTRASUNNY. Which clouds come is chance and differs from player to player. `LoadCloudHat` drew none in CLEAR.

## A sky of your own for every hour

Without replacing a weather file:

1. Take the rows you want out of `w_*.xml` (`fivemforge asset rpf extract`) as JSON: 13 values for each variable, at the hours 0, 5, 6, 7, 10, 12, 16, 17, 18, 19, 20, 21, 22. The first holds until 4.
2. Once a second: blend between two hours, and between the two weathers of `GetWeatherTypeTransition`, and write the result into one modifier in the extra place.
3. Keep the value of the game beside each one: a slider for the strength is then a blend of the two.
4. Leave light and fog out inside buildings, and the sky too under water. Leave out what a running effect in the first place sets.
5. Another script may clear the extra place: set it again in every round, not only when something changed.

Compare every weather, not only noon: values of a pack that was made for its own colour filter look wrong without it. 144 variables in 15 weathers held the 60 pictures a second it was limited to; what it costs beyond that was not measured.
