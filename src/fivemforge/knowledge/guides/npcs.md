---
title: NPCs, guards and what they do
summary: Shop keepers, hostile guards, drivers - which side creates them, who may command them, tasks, cleanup
group: code
keywords: ped, peds, npc, ai, guard, bodyguard, shopkeeper, scenario, relationship group, combat, task, heist, enemy, driver
runs: yes
---
## Decide this first

| The NPC | Create it | Because |
|---|---|---|
| stands there and talks, sells, points | on each client, not networked, only while the player is near | costs the network nothing, cannot be stolen, killed or deleted by a cheater for others |
| fights, drives, dies, drops something | on the server | everyone must see the same one; clients are not allowed to create it when entity lockdown is on |

A local NPC proves nothing: the server still checks the distance of the player's own ped to the shop's coordinates when a purchase arrives.

## A shop keeper

```lua
-- client
local KEEPER = { model = `mp_m_shopkeep_01`, coords = vec4(24.4, -1346.6, 28.5, 270.0), scenario = 'WORLD_HUMAN_STAND_IMPATIENT' }
local ped

local function load(model)
    if not IsModelInCdimage(model) then return false end
    RequestModel(model)
    local stop = GetGameTimer() + 5000
    while not HasModelLoaded(model) and GetGameTimer() < stop do Wait(10) end
    return HasModelLoaded(model)
end

local function show()
    if not load(KEEPER.model) then return end
    local c = KEEPER.coords
    ped = CreatePed(4, KEEPER.model, c.x, c.y, c.z, c.w, false, false)
    SetModelAsNoLongerNeeded(KEEPER.model)
    FreezeEntityPosition(ped, true)
    SetEntityInvincible(ped, true)
    SetBlockingOfNonTemporaryEvents(ped, true)
    TaskStartScenarioInPlace(ped, KEEPER.scenario, 0, true)
end

local function hide()
    if ped and DoesEntityExist(ped) then DeleteEntity(ped) end
    ped = nil
end

CreateThread(function()
    while true do
        local near = #(GetEntityCoords(PlayerPedId()) - KEEPER.coords.xyz) < 40.0
        if near and not ped then show() elseif not near and ped then hide() end
        Wait(1000)
    end
end)

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then hide() end
end)
```

- Ground height: the coordinates of a player stand about 1 m above the ground, a ped is created at its feet. Coordinates copied from a player need `z - 1.0`.
- `SetBlockingOfNonTemporaryEvents` is what stops the NPC from running when a gun comes out.
- Many of them: `lib.points.new` from ox_lib does the distance work for all in one loop.

## Guards that fight

The server creates them, a client commands them: AI runs on the machine of the player who **owns** the ped at that moment. The state bag tells whichever client that is what to do. Ownership moves when that player leaves, so the new owner must take over.

```lua
-- server
local POSTS = { vec4(10.0, 20.0, 71.0, 90.0), vec4(14.0, 20.0, 71.0, 90.0) }
local guards = {}

local function spawnGuards()
    for _, p in ipairs(POSTS) do
        local ped = CreatePed(4, `s_m_y_blackops_01`, p.x, p.y, p.z, p.w, true, true)
        local stop = GetGameTimer() + 5000
        while not DoesEntityExist(ped) and GetGameTimer() < stop do Wait(0) end
        if DoesEntityExist(ped) then
            Entity(ped).state:set('guard', { radius = 15.0, weapon = `WEAPON_CARBINERIFLE` }, true)
            guards[#guards + 1] = ped
        end
    end
end

local function removeGuards()
    for _, ped in ipairs(guards) do
        if DoesEntityExist(ped) then DeleteEntity(ped) end
    end
    guards = {}
end

RegisterCommand('guards', function() removeGuards() spawnGuards() end, true)
AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then removeGuards() end
end)
```

```lua
-- client
AddRelationshipGroup('FORGE_GUARDS') -- every client: the relation between groups is not synced
SetRelationshipBetweenGroups(5, `FORGE_GUARDS`, `PLAYER`) -- 0 friend, 3 neutral, 5 hate; set both directions
SetRelationshipBetweenGroups(5, `PLAYER`, `FORGE_GUARDS`)

local commanded = {}

local function command(ped, order)
    SetPedRelationshipGroupHash(ped, `FORGE_GUARDS`)
    if not HasPedGotWeapon(ped, order.weapon, false) then
        GiveWeaponToPed(ped, order.weapon, 250, false, true)
        SetPedArmour(ped, 50)
    end
    SetPedAccuracy(ped, 35)
    SetPedCombatAbility(ped, 1)
    SetPedCombatMovement(ped, 1)      -- 0 stand, 1 defend, 2 attack, 3 charge
    SetPedCombatRange(ped, 1)
    SetPedCombatAttributes(ped, 0, true)  -- may use cover
    SetPedCombatAttributes(ped, 5, true)  -- always fights
    SetPedCombatAttributes(ped, 46, true) -- fights armed people even when unarmed itself
    SetPedFleeAttributes(ped, 0, false)
    SetPedDropsWeaponsWhenDead(ped, false)
    TaskGuardCurrentPosition(ped, order.radius, order.radius, true)
end

CreateThread(function()
    while true do
        for _, ped in ipairs(GetGamePool('CPed')) do
            local order = not IsPedAPlayer(ped) and Entity(ped).state.guard
            if order and not IsEntityDead(ped) then
                local mine = NetworkHasControlOfEntity(ped)
                if mine and not commanded[ped] then command(ped, order) end
                commanded[ped] = mine or nil
            end
        end
        for ped in pairs(commanded) do
            if not DoesEntityExist(ped) then commanded[ped] = nil end
        end
        Wait(1000)
    end
end)
```

- Weapon and armour are given by the owner too. The server natives of the same name only ask the owning client to do it; with nobody near they wait for the first owner. They run once, so the next owner knows the weapon but not the task.
- What the guards guard is paid out by the server when *it* sees them dead (`GetEntityHealth(ped) <= 0`), never by a client event "all guards dead".
- Nobody near: nobody owns them and nobody simulates them. Peds of a server script are not cleaned up; delete them yourself.
- `setr sv_protectServerEntities true` in server.cfg stops clients from deleting them.
- Hostile to one player only: leave the group neutral (3), put that player's id into the ped's state, and let the owner call `TaskCombatPed`.
- One player can carry 256 peds in total, traffic included. Ten guards are fine, eighty are not.

## Tasks

| Want | Native |
|---|---|
| walk somewhere, around obstacles | `TaskFollowNavMeshToCoord(ped, x, y, z, 1.0, -1, 0.5, 0, heading)`; speed 1.0 walk, 2.0 run |
| follow someone | `TaskGoToEntity(ped, target, -1, 2.0, 2.0, 0.0, 0)` |
| stand and smoke, lean, clean | `TaskStartScenarioInPlace`, `TaskStartScenarioAtPosition`; names in `fivemforge data scenarios` |
| wander | `TaskWanderInArea(ped, x, y, z, 20.0, 2, 5.0)` |
| play an animation | `fivemforge guide animations` |
| drive there | `TaskVehicleDriveToCoordLongrange(ped, vehicle, x, y, z, speed, style, stopRange)`; speed in m/s |
| hands up, flee | `TaskHandsUp(ped, ms, 0, -1, false)`, `TaskSmartFleePed(ped, from, 100.0, -1, false, false)` |

One after the other:

```lua
-- client
local function leaveAndSmoke(ped, x, y, z)
    local sequence = OpenSequenceTask(0)
    TaskFollowNavMeshToCoord(0, x, y, z, 1.0, -1, 0.5, 0, 0.0) -- ped 0 inside a sequence
    TaskStartScenarioInPlace(0, 'WORLD_HUMAN_SMOKING', 0, true)
    CloseSequenceTask(sequence)
    TaskPerformSequence(ped, sequence)
    ClearSequenceTask(sequence)
end

exports('leaveAndSmoke', leaveAndSmoke)
```

`GetScriptTaskStatus(ped, hash)` returns 7 when the task is over or never started: check it a moment after giving the task, not in the same frame. A task given to a ped that this client does not own is lost without a message.

## Several people in one animation

Handcuffing, carrying, a heist scene: a synchronised scene keeps everybody aligned.

```lua
-- client
local function scene(pos, heading, dict, parts, seconds)
    RequestAnimDict(dict)
    local stop = GetGameTimer() + 5000
    while not HasAnimDictLoaded(dict) and GetGameTimer() < stop do Wait(10) end
    if not HasAnimDictLoaded(dict) then return false end
    local id = NetworkCreateSynchronisedScene(pos.x, pos.y, pos.z, 0.0, 0.0, heading, 2, false, false, 1.0, 0.0, 1.0)
    for _, part in ipairs(parts) do -- { entity, clip }
        if IsEntityAPed(part[1]) then
            NetworkAddPedToSynchronisedScene(part[1], id, dict, part[2], 8.0, -8.0, 4 + 8, 0, 1000.0, 0)
        else
            NetworkAddEntityToSynchronisedScene(part[1], id, dict, part[2], 8.0, -8.0, 1)
        end
    end
    NetworkStartSynchronisedScene(id)
    Wait(seconds * 1000)
    NetworkStopSynchronisedScene(id)
    RemoveAnimDict(dict)
    return true
end

exports('scene', scene)
```

The server throws the whole scene away when it holds a ped or prop that another client owns. For another player, let the server allow it only for that moment: `SetEntityRemoteSyncedScenesAllowed(entity, true)`, and `false` afterwards.

## When it does not work

| You see | Usual reason |
|---|---|
| NPC falls through the floor or floats | wrong z; or created before the interior was loaded: wait until the player is near |
| exists for one player only | created with `isNetwork = false` |
| vanishes right after creation | entity lockdown: create it on the server |
| falls through the ground far from everybody | no collision loaded there: its owner calls `SetEntityLoadCollisionFlag(ped, true)` |
| sequences stop working after a while | one was opened and never closed or cleared |
| walks off, attacks, panics | no `SetBlockingOfNonTemporaryEvents`, or relationship set in one direction |
| guards ignore players | the client that owns them never ran the tasks; or players were moved out of the `PLAYER` group |
| naked or invisible ped | a freemode model needs `SetPedDefaultComponentVariation(ped)` or clothes |
