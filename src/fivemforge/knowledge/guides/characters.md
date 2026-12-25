---
title: Characters: selection, creation, look, spawn, relog
summary: Own screen or the one of the framework, the order of events on ESX, QBCore, Qbox and ox_core, spawning without a fall, black screens and stuck cameras, relog, death without a framework
group: people
keywords: multicharacter, character selection, character creation, spawn selector, spawn point, spawnmanager, setAutoSpawn, basic-gamemode, black screen, stuck in black, falling through the map, ShutdownLoadingScreenNui, DoScreenFadeIn, relog, logout, OnPlayerLoaded, esx:playerLoaded, first spawn, routing bucket, death, respawn, useExternalCharacters
runs: yes
---
| Server | For a screen of your own | Else |
|---|---|---|
| no framework, only characters with a name, look and place | `fivemforge new characters <name>` | |
| no framework, with money, jobs and vehicles | `fivemforge new framework <name>`: its selection is built in | |
| QBCore | `fivemforge new characters <name> --set framework=qbcore`; takes the place of qb-multicharacter and qb-spawn | keep both when qb-houses or qb-apartments run: they get their data from there |
| Qbox | `fivemforge new characters <name> --set framework=qbox`; `useExternalCharacters = true` in `qbx_core/config/client.lua` | the built-in one also offers the start apartment |
| ESX | no template | `esx_multicharacter/config.lua`: slots, delete button, scene. `/setslots` for one player. New characters begin at `Config.DefaultSpawns` in `es_extended/shared/config/main.lua` |
| ox_core | no template | `setr ox:characterSelect 0`, then answer `ox:startCharacterSelect` with `TriggerServerEvent('ox:setActiveCharacter', charId)`; see `fivemforge guide frameworks#characters` |

On ESX a screen of one's own means a new esx_multicharacter: login, slots, deletion and `esx_identity` hang on it. Change its page, its scene and its config instead.

## The order, per framework

| | ESX | QBCore | Qbox | ox_core |
|---|---|---|---|---|
| list | `esx_multicharacter:SetupUI` | callback of qb-multicharacter | callback `qbx_core:server:getCharacters` | `ox:startCharacterSelect` |
| login on the server | `esx:onPlayerJoined` | `QBCore.Player.Login` | `exports.qbx_core:Login` | `ox:setActiveCharacter` |
| look of a new one | `esx_skin:openSaveableMenu` | `qb-clothes:client:CreateFirstCharacter` | the same | not part of ox_core |
| **ready**, client | `esx:playerLoaded`, after the spawn `esx:onPlayerSpawn` | `QBCore:Client:OnPlayerLoaded` | the same | `ox:playerLoaded` |
| **ready**, server | `esx:playerLoaded` | `QBCore:Server:OnPlayerLoaded` | the same | `ox:playerLoaded` |
| gone, client | `esx:onPlayerLogout` | `QBCore:Client:OnPlayerUnload` | the same | `ox:playerLogout` |

Whoever writes a screen for QBCore or Qbox ends it with these events, or HUD, jobs and inventory never start:

- QBCore: only `TriggerServerEvent('QBCore:Server:OnPlayerLoaded')`. Since qb-core 1.3 the core answers with the client event. Older screens fire both, and everything loads twice.
- Qbox: `TriggerServerEvent('QBCore:Server:OnPlayerLoaded')` **and** `TriggerEvent('QBCore:Client:OnPlayerLoaded')`.

Scripts that only use characters wait for "ready" and look at the state when they start, because after `restart` no event comes: `fivemforge guide frameworks`.

## Spawning a player

```lua
-- client
local function spawnAt(at)
    DoScreenFadeOut(500)
    while not IsScreenFadedOut() do Wait(0) end

    RequestCollisionAtCoord(at.x, at.y, at.z)
    NetworkResurrectLocalPlayer(at.x, at.y, at.z, at.w, 0, false) -- also for the living: clears a death that is still there
    local ped = PlayerPedId() -- a new number after every change of the model
    SetEntityCoordsNoOffset(ped, at.x, at.y, at.z, false, false, false)
    FreezeEntityPosition(ped, true)

    local stop = GetGameTimer() + 5000
    while not HasCollisionLoadedAroundEntity(ped) and GetGameTimer() < stop do Wait(0) end

    FreezeEntityPosition(ped, false)
    ShutdownLoadingScreen()
    ShutdownLoadingScreenNui()
    DoScreenFadeIn(500)
end
```

`spawnmanager` does the same with `exports.spawnmanager:spawnPlayer({ x, y, z, heading, model }, cb)` and then triggers `playerSpawned`. It also spawns by itself, at the start and after every death: a resource with a selection turns that off with `exports.spawnmanager:setAutoSpawn(false)`. `basic-gamemode` turns it on and does not belong on such a server.

The client says **which** place, the server knows where it is and whether this character may go there. While somebody chooses, the server keeps them in a routing bucket of their own, and only the server brings them back to 0.

## Black screen, stuck, falling

| Seen | Cause |
|---|---|
| black for ever after the selection | an error between `DoScreenFadeOut` and `DoScreenFadeIn`. F8 has it. One function for the way out, called from every path |
| the loading screen stays | `loadscreen_manual_shutdown` and nobody calls `ShutdownLoadingScreenNui()` |
| stuck while a model loads | `while not HasModelLoaded(model)` without a limit, for a model that is not on the server. `lib.requestModel(model, 10000)`, and a freemode model as fallback |
| falls through the map | unfrozen before `HasCollisionLoadedAroundEntity` |
| pulled out of the selection to another place | the automatic spawn of `spawnmanager`, or `basic-gamemode` |
| two selections, or two characters loaded | the built-in one is still on |
| sees nobody, nobody sees them | still in the bucket of the selection |
| others stand in the selection | no bucket, or all in the same one |
| naked after the spawn | `SetPlayerModel` after the look; it makes a new ped: model, then look, then weapons and armour |
| no HUD, no inventory | the "ready" events are missing |
| camera or mouse stuck after `restart` | no cleanup in `onResourceStop` |
| wakes up on the stage of the selection | the framework saves the place of the ped, also while it stands there. QBCore and Qbox do; the `characters` template repairs it |

## Relog

`/logout` exists on Qbox and ox_core, `/relog` on ESX, in the `characters` template and in the `framework` template. On QBCore it is `QBCore.Player.Logout(src)`.

- Save first, then unload, then show the selection. A load of the same character waits for the save, or money comes back that was spent.
- Your script drops what it keeps about the **character** at the logout. `playerDropped` alone is too late: the same `source` comes back as somebody else.
- Not in a fight, not in handcuffs, not dead: decide it on the server, or leave the command to staff.

## Death

On a framework it is done: `esx_ambulancejob`, `qb-ambulancejob`, `qbx_medical`, and inside ox_core. Without one, and with the automatic spawn off, nobody gets up again without a script:

```lua
-- client
local HOSPITAL <const> = vec4(340.5, -1396.8, 32.5, 50.0)

CreateThread(function()
    while true do
        Wait(500)
        if IsEntityDead(PlayerPedId()) then
            Wait(5000)
            DoScreenFadeOut(500)
            while not IsScreenFadedOut() do Wait(0) end
            NetworkResurrectLocalPlayer(HOSPITAL.x, HOSPITAL.y, HOSPITAL.z, HOSPITAL.w, 0, false)
            ClearPedBloodDamage(PlayerPedId())
            Wait(1000) -- the ground has to load
            DoScreenFadeIn(500)
        end
    end
end)
```

On a server where death costs something, the server decides who gets up, when and where.
