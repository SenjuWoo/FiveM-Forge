---
title: HUDs: speed, health, needs, minimap
summary: What to read, how often, where the minimap is on every screen, hiding the game's own bars, hunger and thirst of each framework, voice
group: ui
keywords: hud, money hud, job hud, player id, speedometer, health bar, armor, hunger, thirst, stress, fuel, gear, rpm, compass, street name, minimap, radar, safe zone, ultrawide, DisplayRadar, SETUP_HEALTH_ARMOUR, pma-voice, proximity, seatbelt, hide hud
runs: yes
---
`fivemforge new hud <name>` writes a finished one: health, armour, needs, air, voice, compass, street, job, money, player number, speed, gear, revs, fuel, belt and engine warning, moved and chosen by each player, in seven looks (`--look signs, glass, noir, terminal, paper, street, arcade`; `fivemforge ui wear noir --into <folder>` changes it later, `web/kit/hud.css` is its shape). This guide is for changing it, or for repairing another.

## One loop, only changes

```lua
-- client
local sent = {}
local changed

local function set(key, value)
    if sent[key] == value then return end
    sent[key] = value
    changed = changed or {}
    changed[key] = value
end

CreateThread(function()
    while true do
        local ped = PlayerPedId()
        local vehicle = GetVehiclePedIsIn(ped, false)
        set('visible', not IsPauseMenuActive() and not IsScreenFadedOut())
        set('health', math.max(GetEntityHealth(ped) - 100, 0))
        set('speed', vehicle ~= 0 and math.floor(GetEntitySpeed(vehicle) * 3.6 + 0.5))
        if changed then
            SendNUIMessage({ action = 'hud', data = changed })
            changed = nil
        end
        Wait(100)
    end
end)
```

Round before you compare: a raw speed changes in every round, whole km/h do not. Ten rounds a second are enough for a speedometer when the page smooths the bar with a 100 ms transition. Street, fuel and the place of the minimap can wait for every tenth round. Say `false` for "nothing", because `nil` is not sent.

## What to read

| Value | How |
|---|---|
| Health | `GetEntityHealth(ped) - 100` of `GetEntityMaxHealth(ped) - 100`: a player is dead at 100 |
| Armour | `GetPedArmour(ped)`, 0 to 100 |
| Speed | `GetEntitySpeed(vehicle)` in metres per second: times 3.6 for km/h, 2.236936 for mph; `ShouldUseMetricMeasurements()` is the player's choice |
| Gear, revs | `GetVehicleCurrentGear` (0 is reverse), `GetVehicleCurrentRpm` 0 to 1 |
| Fuel | `GetVehicleFuelLevel`. Most fuel scripts keep it between 0 and 100; some have an export instead |
| Engine | `GetVehicleEngineHealth`: 1000 is new, at 300 it smokes and loses power, below 0 it burns |
| Air | `GetPlayerUnderwaterTimeRemaining(PlayerId())`, about 10 seconds at first |
| Compass | `-GetGameplayCamRot(2).z % 360` |
| Street | `GetStreetNameAtCoord(x, y, z)` gives two hashes, street and crossing; `GetStreetNameFromHashKey` the text |
| Area | `GetLabelText(GetNameOfZone(x, y, z))` |
| Hidden by the game | `IsPauseMenuActive()`, `IsHudHidden()`, `IsScreenFadedOut()`, `IsPlayerSwitchInProgress()` |

## Needs

| Framework | Where hunger and thirst come from, on the client |
|---|---|
| ESX | event `esx_status:onTick` with a list of `{ name, percent }`; 100 is full |
| QBCore | event `hud:client:UpdateNeeds (hunger, thirst)`, and `metadata.hunger`, `.thirst`, `.stress` of the player data. Listen to `QBCore:Player:SetPlayerData` and to `QBCore:Client:OnPlayerUpdated (key, value)`: since May 2026 single changes come only through the second |
| Qbox | `LocalPlayer.state.hunger`, `.thirst`, `.stress`, and the QBCore events |
| ox_core | event `ox:statusTick` with `hunger` and `thirst`, which count **up** from 0: show `100 - value` |

## Job and money

| Framework | Client |
|---|---|
| ESX | events `esx:playerLoaded (player)`, `esx:setAccountMoney (account)` with `name` `money` or `bank`, `esx:setJob (job)` with `label` and `grade_label` |
| QBCore, Qbox | `money.cash`, `money.bank`, `job.label`, `job.grade.name` of the player data, same two events as above; keys `money` and `job` |
| ox_core | cash is the item `money`: event `ox_inventory:itemCount (name, count)`. Bank and job stay on the server: send them yourself |

A script that starts later has missed the first event: ask once with `GetPlayerData()`. The seat belt is known only to the belt script; the template has `exports.<hud>:set('belt', false)` for it.

## Voice

`pma-voice` keeps the range in `LocalPlayer.state.proximity` (`index`, `distance`, `mode`) and reports the radio with the event `pma-voice:radioActive (bool)`. `NetworkIsPlayerTalking(PlayerId())` and `MumbleIsPlayerTalking(PlayerId())` say whether the player speaks. Enhanced has its own voice system without pma-voice; `fivemforge new radio-voice` sets the same states and the same event there, so one HUD serves both: `fivemforge guide voice`.

## Minimap

The game keeps the minimap inside the centred 16:9 area and inside the player's safe zone. Ask the game for the corner instead of writing pixels:

```lua
-- client
local function minimap()
    SetScriptGfxAlign(string.byte('L'), string.byte('B'))
    local x, y = GetScriptGfxPosition(-0.0045, 0.002 - 0.188888)
    ResetScriptGfxAlign()
    return { x = x, y = y, w = 0.150 * math.min(1.0, 16 / 9 / GetAspectRatio(false)), h = 0.188888 }
end

RegisterCommand('minimap_box', function() print(json.encode(minimap())) end, false)
```

The result is in parts of the screen: `left: calc(100vw * x)`. It changes with `GetSafeZoneSize()`, `GetAspectRatio(false)` and the resolution, so look again once a second. While `IsBigmapActive()` the map is larger, and while `IsRadarHidden()` it is not there: put your bars into the corner then. In a scenario, `"$radar.x"`, `"$radar.y"`, `"$radar.w"` and `"$radar.h"` stand for the same numbers.

Reported from published HUDs and not tested in the game here: the exact border of the map at 21:9, and everything that replaces `minimap.gfx` on Enhanced.

## Hiding what the game draws

- Health and armour bar under the map: call the method `SETUP_HEALTH_ARMOUR` with 3 on the scaleform `minimap`, again about once a second, because the game sets it back. Used by published HUDs.
- Area and street name (parts 7 and 9), vehicle name (6 and 8): `SetHudComponentPosition(part, 999999.0, 999999.0)` once, `ResetHudComponentValues(part)` when the resource stops. `HideHudComponentThisFrame` does the same but needs a loop at every frame.
- The map: `DisplayRadar(false)`. Give it back when your resource stops.

## Before you ship

`fivemforge ui <resource>` with `"radar": true` in the scenario draws the minimap and reports what covers it. Look at the pictures over the bright and the dark scene, on foot and in a vehicle, with everything low at once. Let players hide parts, and offer one command that hides all: they take pictures of their characters.
