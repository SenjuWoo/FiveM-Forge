---
title: Particle effects
summary: Find an effect of the game, show it to everyone near, on a place or an entity, stop it cleanly, change colour and size, copy an effect into an own .ypt
group: code
keywords: particle, ptfx, effect, fire, smoke, sparks, firework, blood, StartParticleFxLoopedAtCoord, UseParticleFxAsset, ypt, particle not showing, effect stays, own particles, ptFxEvent
runs: yes
---
## Find one

`fivemforge particle play firework` finds the effect, says whether it **ends by itself**, how long it runs and at which distance the game culls it, and prints client and server code that fits. That it ends was read from the effect files of the game: 1357 of 2915 effects never do. A `NonLooped` call gives no handle, so nothing could stop them.

`particle play core ent_amb_torch_fire` takes an exact pair. For effects of the world around you (torches, steam, waterfalls, insects) look at `core ent_amb_...` first. No offline tool shows them: try some on a server.

## Three rules

1. `UseParticleFxAsset(dict)` stands directly before **every** start, also the second one of the same dictionary. Without it nothing shows, and no error either.
2. Keep the handle of every looped effect, stop it with `StopParticleFxLooped(handle, false)`, also in `onResourceStop`.
3. Particles exist on clients only. The server says *that* something burns; each client near it starts and stops its own.

The `StartNetworkedParticleFx...` calls send the effect to others, but it only shows where the dictionary is loaded already, late comers never see it, and it is the call cheaters use to cover a server in effects. An event or state is better. To refuse them all from others:

```lua
-- server
AddEventHandler('ptFxEvent', function() CancelEvent() end)
```

Leave a way through when an old resource you keep relies on them.

## On an entity

The state of the entity says that it smokes; players who come near later see it too, and it ends with the entity.

```lua
-- client
local DICT <const>, EFFECT <const> = 'core', 'ent_amb_generator_smoke'
local running = {} ---@type table<integer, integer> entity to handle

local function stop(entity)
    if running[entity] then StopParticleFxLooped(running[entity], false) end
    running[entity] = nil
end

local function start(entity)
    RequestNamedPtfxAsset(DICT)
    local till = GetGameTimer() + 5000
    while not HasNamedPtfxAssetLoaded(DICT) do
        if GetGameTimer() > till then return end
        Wait(0)
    end
    if running[entity] or not DoesEntityExist(entity) then return end
    UseParticleFxAsset(DICT)
    running[entity] = StartParticleFxLoopedOnEntity(EFFECT, entity, 0.0, 0.0, 0.5, 0.0, 0.0, 0.0, 1.0, false, false, false)
end

CreateThread(function()
    while true do
        for entity in pairs(running) do
            if not DoesEntityExist(entity) or not Entity(entity).state.smokes then stop(entity) end
        end
        local here = GetEntityCoords(PlayerPedId())
        for _, vehicle in ipairs(GetGamePool('CVehicle')) do
            if not running[vehicle] and Entity(vehicle).state.smokes and #(GetEntityCoords(vehicle) - here) < 80.0 then start(vehicle) end
        end
        Wait(1000)
    end
end)

AddEventHandler('onResourceStop', function(name)
    if name ~= GetCurrentResourceName() then return end
    for entity in pairs(running) do stop(entity) end
    RemoveNamedPtfxAsset(DICT)
end)
```

```lua
-- server
RegisterCommand('smoke', function(player)
    local vehicle = GetVehiclePedIsIn(GetPlayerPed(player), false)
    if vehicle ~= 0 then Entity(vehicle).state:set('smokes', not Entity(vehicle).state.smokes, true) end
end, true)
```

On a bone: `StartParticleFxLoopedOnEntityBone` with `GetPedBoneIndex(ped, 28422)` for the right hand or `GetEntityBoneIndexByName(vehicle, 'exhaust')`.

## Change it

| Want | Call after the start |
|---|---|
| colour | `SetParticleFxLoopedColour(handle, 1.0, 0.2, 0.2, false)`; for single effects `SetParticleFxNonLoopedColour(r, g, b)` before the start. Many effects have a colour of their own and hardly change |
| see-through, size | `SetParticleFxLoopedAlpha(handle, 0.5)`, `SetParticleFxLoopedScale(handle, 2.0)` |
| strength of a part of it | `SetParticleFxLoopedEvolution(handle, 'speed', 0.8, false)`; the names an effect has: `evolutions` in the answer of `particle play` |
| seen from farther away | `SetParticleFxLoopedFarClipDist(handle, 200.0)` |

At most 256 effects of scripts run at once for a player, and past about 384 in total nothing more is drawn. Start only what is near.

## Own effects

`fivemforge particle copy scr_paletoscore.ypt --effect cs_paleto_blowtorch --name me_torch --out resources/my_fx --scale 2` takes one effect out of a file of your game (`fivemforge asset rpf`), with everything it starts, gives it an own name and writes `stream/me_torch.ypt`. Dictionary and effect then have that name. `--once`, `--endless` and `--seconds` change its length.

What stays by hand: colours, speed, number and picture of the particles. `fivemforge asset xml me_torch.ypt --out work` writes it as text, `asset bin` makes the file again:

| In the XML | Holds |
|---|---|
| `EffectRuleDictionary` | the name you start, length, distance, and which emitters it uses |
| `EmitterRuleDictionary` | how many particles, how fast, from which shape |
| `ParticleRuleDictionary` | look: colour over time, size, picture (`TextureName`), model |
| `TextureDictionary` | own pictures as .dds; those of `core.ypt` can be used without being there |

- File and effect names must be unique on the server; a file named like one of the game replaces it for everybody.
- A new picture sheet with animated frames needs `PTXCLIPREGIONS_FILE`, which only the Canary client has (December 2026). Use a single picture, or a sheet the game has.
- An editor with a live preview is Catalyst from Cfx.re. A person has to download it and accept its terms.
- Enhanced needs its own file: `fivemforge asset convert resources/my_fx --to enhanced`.

## Nothing shows

| Check | |
|---|---|
| name | `fivemforge particle play <dict> <effect>` says when a pair does not exist |
| loaded | wait for `HasNamedPtfxAssetLoaded`, with an end |
| `UseParticleFxAsset` | before this very start |
| the call | `Looped` for endless effects, `NonLooped` for the others, as `particle play` prints it |
| place | too high or low by a metre: ped coordinates are at the hip |
| the effect | those named `..._spawn`, `muz_...` or `cut_...` are parts of others |

Tuning a particle offset and handle live on a running server: `fivemforge guide live-testing` (Tune animation props and particle effects live).
