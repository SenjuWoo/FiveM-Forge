---
title: Working with interiors in scripts
summary: Load, find and change an interior: entity sets, doors and locks, rooms, teleporting in, game interiors, what to look at when it breaks
group: maps
keywords: interior, entity set, entityset, door lock, doorlock, lock door, ipl, bob74, room key, teleport, black room, invisible prop, refresh interior, apartment, ActivateInteriorEntitySet, AddDoorToSystem
runs: yes
---
Works for interiors of the game and for your own. Entity sets and doors are local to each client: the server keeps the state, every client applies it. The code runs in the offline simulator; how it looks needs a game client.

## Interiors of the game

`fivemforge data interiors office` gives position, IPLs and entity sets, `fivemforge data entity-sets bank` the sets. Many need their IPL first. `bob74_ipl` has ready-made exports for most of them: use it when the server has it, two scripts that switch the same interior fight.

## Entity sets

```lua
-- client
local OFFICE <const> = { coords = vec3(-1160.5, -1538.9, -50.0), sets = { cash_set_01 = true, cash_set_02 = false } }

---@return boolean applied false while the interior is not streamed in
local function applySets()
    local interior = GetInteriorAtCoords(OFFICE.coords.x, OFFICE.coords.y, OFFICE.coords.z)
    if not IsValidInterior(interior) then return false end

    for name, on in pairs(OFFICE.sets) do
        if on then
            ActivateInteriorEntitySet(interior, name)
        else
            DeactivateInteriorEntitySet(interior, name)
        end
    end
    RefreshInterior(interior) -- nothing changes before this call
    return true
end

CreateThread(function()
    while not applySets() do Wait(1000) end
end)
```

An interior that was streamed out comes back with its default sets. The script that `map mlo` generates watches for that and takes the state from `GlobalState`, so players who join later see the same.

`SetInteriorEntitySetColor(interior, name, colour)` tints a set, where its models have tint shaders.

## Doors

A door is locked per client. Register it once, then set the state whenever the server says so. Several doors, items, codes and jobs: use the door resource the server already has (`ox_doorlock`, `qb-doorlock`) before writing one.

```lua
-- client
local DOOR <const> = { hash = `abc_bar_door`, model = `v_ilev_ph_gendoor004`, coords = vec3(1748.0, 3277.5, 42.3) }

---@param locked boolean
local function apply(locked)
    if locked then DoorSystemSetOpenRatio(DOOR.hash, 0.0, false, false) end
    DoorSystemSetDoorState(DOOR.hash, locked and 1 or 0, false, true)
end

AddDoorToSystem(DOOR.hash, DOOR.model, DOOR.coords.x, DOOR.coords.y, DOOR.coords.z, false, false, false)
apply(GlobalState['abc_bar:locked'] == true)
AddStateBagChangeHandler('abc_bar:locked', 'global', function(_, _, locked) apply(locked == true) end)

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() then RemoveDoorFromSystem(DOOR.hash) end
end)
```

```lua
-- server
GlobalState['abc_bar:locked'] = true

RegisterCommand('bardoor', function() -- restricted: command.bardoor
    GlobalState['abc_bar:locked'] = not GlobalState['abc_bar:locked']
end, true)
```

- The three `false` in `AddDoorToSystem` keep it local. Networked doors share a small pool.
- The position is the origin of the door model, for a swing door the hinge. `map mlo` and `map info` print it.
- A double door is two doors with two hashes, changed together.
- Whole interiors: `fivemforge map doors <resource> --out shared/door_catalog.lua` extracts every door (`specialAttribute` 5–10 or `_door` names), keeps entity sets apart and pairs double doors whose free edges meet within 0.2 m with opposite headings. Pair it with `fivemforge recipe doorlock-sync --into <resource>` to preview missing/half/doubled/stray locks, apply missing ones with dominant settings, and undo live without restarting.
- States: `fivemforge data door-states`. 1 is locked, 0 unlocked.
- `SetStateOfClosestDoorOfType` is not made for multiplayer.
- A door that hangs still or falls off its hinge: archetype flags for door physics and `specialAttribute` 7 are missing, or the entity is marked static. `fivemforge guide mlo`.

## Rooms, and props that scripts put inside

An object knows the room it is in only when it was made near a player who is inside. Else it is invisible from inside:

```lua
-- client
---@param object integer
---@param interior integer
---@param room string name of the room in the ytyp
local function putInRoom(object, interior, room)
    ForceRoomForEntity(object, interior, joaat(room))
end
exports('putInRoom', putInRoom)
```

`GetInteriorFromEntity(ped)` is 0 outside, `GetRoomKeyFromEntity(ped)` is the hash of the room's name. Compare them on the client for looks only. What counts is decided on the server by distance.

## Taking a player inside

Freeze, move, request collision, wait for the floor and for `IsInteriorReady`, unfreeze: `fivemforge guide collision` has the function. For an interior each group has to itself, put the players into a routing bucket on the server (`fivemforge map open <x> <y> <z> --private` makes a room with that). The same interior then serves everybody, with entity sets still local to the client.

## What is wrong

| You see | Cause | Look at |
|---|---|---|
| nothing there, collision works | the ytyp is not loaded, or the MLO has another name than the ymap says | `fivemforge map check` |
| next room black until you enter | no portal for that opening | `fivemforge map info <resource> --picture plan.png` |
| outside flickers from inside | a portal is reversed or too small, or two maps edit the same `_occl_` ymap | `fivemforge map check`, `fivemforge map merge` |
| everything vanishes in first person | room numbers in the collision | `fivemforge guide collision` |
| vanishes while jumping, or in a high hall | the game looks 4 m down for a floor | `SetInteriorProbeLength` |
| black room | no lights and a dark timecycle | room `lights` and `timecycle` in the spec |
| too bright by day | no timecycle for the room, or models with outdoor vertex colours (red has to be low) | the same |
| players vanish inside | OneSync is off, or a resource ships `INTERIOR_PROXY_ORDER_FILE` | MAP-PROXY in `fivemforge check` |
| sound of the street inside | no occlusion file for this position | `fivemforge guide mlo` |

In the game: `GetInteriorAtCoords`, `GetInteriorRoomCount` and `GetInteriorPortalCount` tell whether the interior is known and complete. Compare them with `fivemforge map info`.
