---
title: The world around the player
summary: Traffic, peds, police, clock, weather, blackout, blips, markers, text in the world
group: code
keywords: npc traffic, disable cops, wanted level, dispatch, density, weather sync, time sync, blackout, snow, blip, marker, 3d text, idle camera
runs: yes
---
Everything here is client code unless it says server. Behaviour comes from the native documentation and the server source; none of it was watched in a running game for this guide.

## Less or no traffic and peds

| You want | Do | Cost |
|---|---|---|
| None, whole server | `set onesync_population false` in server.cfg, before the resources start | nothing at run time |
| None in one instance | server: `SetRoutingBucketPopulationEnabled(bucket, false)` | also tells the clients in it that lockdown is strict and refuses their control requests. It does not delete what a client script creates: for that add `SetRoutingBucketEntityLockdownMode(bucket, 'strict')` |
| Fewer | the density natives below | one loop that runs every frame |
| None in one place | once: `AddPopMultiplierSphere(x, y, z, radius, peds, vehicles, false, true)`; standing and sitting peds: `AddScenarioBlockingArea` | none; remove both when the resource stops |
| One kind | once: `SetScenarioTypeEnabled('WORLD_VEHICLE_POLICE_CAR', false)`, `SetRandomBoats(false)`, `SetGarbageTrucks(false)` | none |

With `onesync_population false` the client already does all of this by itself: no script on top.

The density natives last one frame. Keep them in a single loop of a single resource; two resources that set different values fight, and the last one wins. ESX (`Config.Multipliers`) and Qbox (`exports.qbx_density:SetDensity`) have that loop already: use theirs.

```lua
-- client
local PEDS, TRAFFIC, PARKED = 0.3, 0.4, 0.5

CreateThread(function()
    while true do
        SetPedDensityMultiplierThisFrame(PEDS)
        SetScenarioPedDensityMultiplierThisFrame(PEDS, PEDS)
        SetVehicleDensityMultiplierThisFrame(TRAFFIC)
        SetRandomVehicleDensityMultiplierThisFrame(TRAFFIC)
        SetParkedVehicleDensityMultiplierThisFrame(PARKED)
        SetAmbientVehicleRangeMultiplierThisFrame(TRAFFIC)
        Wait(0)
    end
end)
```

## No police, no wanted level

Dispatch and the wanted level are separate: turn off both, or stars still show with nobody coming.

```lua
-- client
local function quietPolice()
    SetMaxWantedLevel(0)
    ClearPlayerWantedLevel(PlayerId())
    for service = 1, 15 do
        EnableDispatchService(service, false)
    end
    SetCreateRandomCops(false)
    SetCreateRandomCopsNotOnScenarios(false)
    SetCreateRandomCopsOnScenarios(false)
    DistantCopCarSirens(false)
    SetAudioFlag('PoliceScannerDisabled', true)
end

AddEventHandler('playerSpawned', quietPolice)
AddEventHandler('onClientResourceStart', function(name)
    if name == GetCurrentResourceName() then quietPolice() end
end)
```

Services: 1 police car, 2 police helicopter, 3 fire, 4 SWAT car, 5 ambulance, 6 police riders, 8 road block, 11 gangs, 13 SWAT helicopter, 14 police boat, 15 army and bikers. Leave 3 and 5 on when the server wants AI fire engines and ambulances.

Weapons from police cars: `DisablePlayerVehicleRewards(PlayerId())`, every frame while the player is in a vehicle.

## Clock and weather for everyone

Every client runs its own clock and weather, so the server holds one value and the clients follow it. A global state bag also reaches players who join later. Use one such resource: two of them make the sky flicker. Frameworks often bring one already (`fivemforge survey <server>` lists it).

```lua
-- server
local minutes, weather = 12 * 60, 'EXTRASUNNY'
local MS_PER_MINUTE = 2000 -- a game day takes 48 real minutes
local KNOWN = {}
for name in ('CLEAR EXTRASUNNY CLOUDS OVERCAST RAIN CLEARING THUNDER SMOG FOGGY XMAS SNOW SNOWLIGHT BLIZZARD HALLOWEEN NEUTRAL'):gmatch('%S+') do
    KNOWN[name] = true
end

local function publish()
    GlobalState.sky = { minutes = minutes, weather = weather, pace = MS_PER_MINUTE }
end

CreateThread(function()
    while true do
        publish()
        Wait(30 * MS_PER_MINUTE)
        minutes = (minutes + 30) % 1440
    end
end)

RegisterCommand('weather', function(source, args)
    local wanted = (args[1] or ''):upper()
    if not KNOWN[wanted] then return print('unknown weather') end
    weather = wanted
    publish()
end, true) -- true: needs the ace command.weather
```

```lua
-- client
local current

local function apply(sky)
    if not sky then return end
    NetworkOverrideClockMillisecondsPerGameMinute(sky.pace)
    NetworkOverrideClockTime(sky.minutes // 60 % 24, sky.minutes % 60, 0)
    if sky.weather ~= current then
        current = sky.weather
        SetWeatherTypeOvertimePersist(current, 15.0)
        local snow = current == 'XMAS' or current == 'BLIZZARD'
        SetForceVehicleTrails(snow)
        SetForcePedFootstepsTracks(snow)
    end
end

AddStateBagChangeHandler('sky', 'global', function(_, _, value) apply(value) end)
CreateThread(function() apply(GlobalState.sky) end)
```

- Hours stay within 0 to 23 and minutes within 0 to 59: other values are ignored at best, and the native's documentation warns of a crash.
- `SetWeatherTypeNow` does not work in a network session; the `Persist` natives do.
- Freeze the clock: a pace of `99999999`. Rain on its own: `SetRainLevel(0.0)`, back to the weather's own with `-1.0`.
- Interiors and character creators need a way out of the sync, for example a player state the client loop respects.
- Power cut: `SetArtificialLightsState(true)`; add `SetArtificialLightsStateAffectsVehicles(false)` to keep the car lights on. The old name `SetBlackout` still works.

## Blips

```lua
-- client
local blips = {}

local function shopBlip(coords, label)
    local blip = AddBlipForCoord(coords.x, coords.y, coords.z)
    SetBlipSprite(blip, 59)
    SetBlipColour(blip, 2)
    SetBlipScale(blip, 0.8)
    SetBlipDisplay(blip, 2)
    SetBlipAsShortRange(blip, true)
    BeginTextCommandSetBlipName('STRING')
    AddTextComponentSubstringPlayerName(label)
    EndTextCommandSetBlipName(blip)
    blips[#blips + 1] = blip
    return blip
end

shopBlip(vec3(25.7, -1347.3, 29.5), 'Corner shop')

AddEventHandler('onResourceStop', function(name)
    if name ~= GetCurrentResourceName() then return end
    for _, blip in ipairs(blips) do RemoveBlip(blip) end
end)
```

- Display 2 map and minimap, 3 or 4 main map only, 5 minimap only, 8 both but not selectable. Short range hides it from the minimap's edge until the player is near.
- Blips with the same sprite and name share one line in the legend.
- A blip on a moving player: `AddBlipForEntity` works only while the entity is streamed in. Beyond that the server sends coordinates, only to those allowed to see them.
- Sprites and colours: `fivemforge data blips`.

## Markers and text in the world

Both are drawn anew each frame. Draw only near the player and sleep otherwise. At most 32 draw origins count per frame, so 40 floating texts at once lose some.

```lua
-- client
local SPOT = vec3(25.7, -1347.3, 28.5)

local function text3d(coords, text)
    SetDrawOrigin(coords.x, coords.y, coords.z, 0)
    SetTextScale(0.35, 0.35)
    SetTextCentre(true)
    BeginTextCommandDisplayText('STRING')
    AddTextComponentSubstringPlayerName(text)
    EndTextCommandDisplayText(0.0, 0.0)
    ClearDrawOrigin()
end

CreateThread(function()
    while true do
        local wait = 1000
        local distance = #(GetEntityCoords(PlayerPedId()) - SPOT)
        if distance < 20.0 then
            wait = 0
            DrawMarker(1, SPOT.x, SPOT.y, SPOT.z, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 0.5, 80, 160, 255, 120,
                false, false, 2, false, nil, nil, false)
            if distance < 2.0 then text3d(SPOT + vec3(0.0, 0.0, 1.0), '~b~E~s~ open') end
        end
        Wait(wait)
    end
end)
```

With ox_lib, `lib.points.new` and `lib.zones` do the distance work; with a target resource no marker is needed at all (`fivemforge new` has an interaction part for both).

## On GTA V Enhanced

- More life by default, wildlife included: `setr game_enableAdvancedPopulation false` in server.cfg gives the old amount.
- `onesync_population`, buckets, global state and the natives above are not documented as different. Not run there.

## Small annoyances

- Camera that starts to pan when idle: `DisableIdleCamera(true)` once.
- Ammo and weapon wheel of the game: `HideHudComponentThisFrame(id)` each frame; the ids are in `fivemforge native HideHudComponentThisFrame --full`.
- Health that comes back by itself: `SetPlayerHealthRechargeMultiplier(PlayerId(), 0.0)`, again after each respawn.
- Cars at fixed places: `SetAllVehicleGeneratorsActiveInArea` off for the area, or a ymap without those generators (`fivemforge guide maps`).
- Other cars or peds per zone and hour, add-on cars in traffic: `fivemforge guide population`. Cayo Perico: `fivemforge guide island`.
