---
title: Calling natives correctly
summary: Finding a native, results and out-parameters, true and 0, hashes, sides, entities that are gone, cost
group: code
keywords: native, natives, out parameter, pointer, return values, bool, hash, nil value, wrong side, DoesEntityExist, oal, GetShapeTestResult
runs: yes
---
A native is a function of the game or of FiveM. `fivemforge native "<what it should do>"` finds one, `fivemforge native <Name>` shows how it is called on each side. A name it does not know does not exist: do not write it.

## Results and out-parameters

The documentation shows C signatures. In Lua the pointers (`float*`, `Vector3*`) come back as extra results.

| C signature | Lua |
|---|---|
| several pointers, or a pointer that is not last | leave all of them out; they follow the main result in order |
| exactly one pointer, and it is the last parameter | also returned; as an argument it is optional |
| `void` | no main result: the first result is the first pointer |

```lua
-- client
CreateThread(function()
    local ped = PlayerPedId()
    local from = GetEntityCoords(ped)
    local to = from + GetEntityForwardVector(ped) * 5.0
    local ray = StartShapeTestLosProbe(from.x, from.y, from.z, to.x, to.y, to.z, -1, ped, 4)
    local state, hit, at, normal, entity
    repeat
        Wait(0)
        state, hit, at, normal, entity = GetShapeTestResult(ray)
    until state ~= 1
    if state == 2 and (hit == 1 or hit == true) then
        print(('hit %s at %s'):format(entity, at))
    end
end)
```

JavaScript gets one array: `const [state, hit, at, normal, entity] = GetShapeTestResult(ray)`. A vector is `vector3` in Lua and `[x, y, z]` in JavaScript.

## True, 1 and 0

- A native that answers yes or no gives `false` or the number `1`. Write `if IsPedInAnyVehicle(ped, false) then`, never `== true`.
- An out-parameter that answers yes or no gives `1` or `0`, and **0 is true in Lua**. Write `hit == 1 or hit == true`.
- With `use_experimental_fxv2_oal 'yes'` in the manifest both are real booleans, and vectors are no longer spread over three arguments: pass `v.x, v.y, v.z`.

## Whole numbers and fractions

Lua passes a number to a native as it is stored. `100` in a place that wants a fraction arrives as almost 0, `-1` as "not a number"; `400 / 2` is a fraction and arrives as a huge number in a place that wants a whole one.

- Write `100.0` where the signature says number, and `400 // 2` or `math.floor(x)` where it says integer. A plain `0` is right in both.
- With `use_experimental_fxv2_oal 'yes'` numbers are converted. JavaScript and C# convert them always.
- `fivemforge check` reports the mix-up.

## Hashes

- A parameter of type Hash takes the name: `GiveWeaponToPed(ped, 'WEAPON_PISTOL', 60, false, true)`.
- To store or compare, use the backtick form: `` `adder` `` is worked out when the file loads. It is a signed number, the same kind `GetEntityModel` gives.
- In JavaScript, compare after `GetHashKey('adder')`. `GetHashKey(123)` gives 0: it takes text only.

## A native is nil

`attempt to call a nil value (global 'X')` has five causes. `fivemforge explain "<the line>"` tells which one.

1. The name is misspelled or was made up.
2. The wrong side: `PlayerPedId`, `PlayerId` and everything drawn or heard exist only on the client.
3. It exists only on FiveM for GTAV Enhanced.
4. A digit in the name: the underscore before a digit stays and the letter after it is small. `GetGroundZFor_3dCoord`, not `GetGroundZFor3dCoord`.
5. It has no name yet: `N_0x` and the hash in small letters.

## Server and client versions of one name

Natives such as `SetEntityCoords`, `TaskWarpPedIntoVehicle` or `SetPedArmour` exist on both sides. The server version is a request to the client that owns the entity:

- The change is not there on the next line. Do not read it back at once.
- Nobody near, no owner: the call waits and runs when the first client takes the entity over. It runs once; the next owner does not get it.
- Rules (money, items, who may) stay on the server; the native only shows the result.

The server version often has another parameter list. `fivemforge native <Name>` prints both.

## Natives that surprise

| Native | Surprise | Do |
|---|---|---|
| `SetEntityCoords` | lifts the entity by its own radius | `SetEntityCoordsNoOffset` for an exact place |
| `GetEntityHealth` of a ped | 100 is dead, 200 is full | percent = (health - 100) / (max - 100) * 100; kill with `SetEntityHealth(ped, 0)` |
| female freemode model | full health is 175 | `SetPedMaxHealth(ped, 200)` after every change of the model |
| `SetPlayerModel` | it is a new ped: old handles are dead | `PlayerPedId()` again, then health, clothes, flags |
| `GetClosestVehicle` with flags 70 | never finds police cars and helicopters | go through `GetGamePool('CVehicle')` and compare distances |
| `IsPedArmed(ped, 0)` | always false | 7 for any weapon; 1 melee, 2 explosive, 4 the rest |
| `SetPedToRagdoll` with type 1 | nothing happens in multiplayer | type 0 |
| `GetGroundZFor_3dCoord` | false and 0.0 where the map is not loaded | `RequestCollisionAtCoord`, wait, ask again |
| `CreateModelHide`, `CreateModelSwap` | only on this client | run them on every client |
| `Task...` on a ped of another client | lost without a message | send it to the owner |
| `CreateMobilePhone(3)` | crashes | 0, 1, 2 and 4 exist |

## Things that are gone

Every wait can outlive a ped, a vehicle or a player. Check again after each one, and give each loading loop an end.

```lua
-- client
local function loadModel(model, ms)
    model = type(model) == 'string' and joaat(model) or model
    if not IsModelInCdimage(model) then return false, 'no such model' end
    RequestModel(model)
    local stop = GetGameTimer() + (ms or 10000)
    while not HasModelLoaded(model) do
        if GetGameTimer() > stop then return false, 'did not stream in' end
        Wait(0)
    end
    return model
end

RegisterCommand('blista', function()
    local model, why = loadModel('blista')
    if not model then return print(why) end
    local at = GetEntityCoords(PlayerPedId())
    local car = CreateVehicle(model, at.x + 3.0, at.y, at.z, 0.0, false, false)
    SetModelAsNoLongerNeeded(model)
    SetTimeout(5000, function()
        if DoesEntityExist(car) then DeleteEntity(car) end
    end)
end, false)
```

On the server `GetEntityCoords` of an entity that is gone raises `Tried to access invalid entity`: ask `DoesEntityExist` first.

## Cost

- Names that end in `ThisFrame`, all `Draw...` natives and `DisableControlAction` last one frame: they need a loop with `Wait(0)`. Run it only while it is needed.
- Everything else belongs in a slower loop or an event. Look for a change every 250 to 1000 ms.
- Call `PlayerPedId()` again after a wait: the ped changes with the model and after some respawns.
