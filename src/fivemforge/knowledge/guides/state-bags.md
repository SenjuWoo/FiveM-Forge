---
title: State bags
summary: Shared values on players and entities: who may write, handlers, late joiners, strict mode
group: code
keywords: state bag, statebag, state, GlobalState, LocalPlayer.state, Entity().state, Player().state, AddStateBagChangeHandler, replicated, sync, sv_stateBagStrictMode
runs: yes
---
A state bag is a small table that belongs to a player, an entity or the whole server and reaches everyone who can see its owner, also those who come later. Use it for what something **is** (locked, fuel 40, on duty). Use an event for what **happens** (a sound, a payment).

| Bag | Read and write | Reaches |
|---|---|---|
| `GlobalState.name` | server writes, all read | every client |
| `Player(id).state` on the server, `LocalPlayer.state` on the own client | server and that player | clients that see the player |
| `Entity(handle).state` | server and the client that owns the entity | clients that see the entity |

## Set and follow a value

```lua
-- server
RegisterCommand('alarm', function(source, args)
    GlobalState.alarm = { on = args[1] ~= 'off', zone = args[2] or 'bank' }    -- whole value, replicated
end, true)

RegisterCommand('lockcar', function(source, args)
    local vehicle = NetworkGetEntityFromNetworkId(tonumber(args[1]) or 0)
    if vehicle == 0 or not DoesEntityExist(vehicle) then return end
    Entity(vehicle).state:set('locked', args[2] ~= 'open', true)               -- third argument: replicate
end, true)
```

```lua
-- client
local function showAlarm(value)
    if value then print(('alarm in %s: %s'):format(value.zone, value.on)) end
end

AddStateBagChangeHandler('alarm', 'global', function(bagName, key, value) showAlarm(value) end)
CreateThread(function() showAlarm(GlobalState.alarm) end)      -- the value from before this script started

AddStateBagChangeHandler('locked', '', function(bagName, key, value)
    local entity = GetEntityFromStateBagName(bagName)
    local stop = GetGameTimer() + 5000
    while entity == 0 and GetGameTimer() < stop do              -- the value can come before the entity
        Wait(50)
        entity = GetEntityFromStateBagName(bagName)
    end
    if entity == 0 or not DoesEntityExist(entity) then return end
    SetVehicleDoorsLocked(entity, value and 2 or 1)
end)
```

## Who may write

- On the server `state.x = v` replicates. On a client it stays local: `state:set('x', v, true)` sends it.
- By default a client can write to its own player bag and to entities it owns, **any key and any value**. A server that reads `state.isAdmin` or `state.money` has given it away.
- `setr sv_stateBagStrictMode true` in `server.cfg` refuses all writes by clients. Use `setr`: with `set` the clients do not know it, show their own value and get out of step without a message.
- Write code that works in both: the client sends an event, the server checks it and writes the state.
- For decisions keep the truth in a server table. The state is only the picture of it.

## Handlers

`AddStateBagChangeHandler(key, bag, function(bagName, key, value, source, replicated) end)`

- Key and bag are compared as text: `''` means all, `*` or `%` do not work. Names of bags: `global`, `player:<server id>`, `entity:<network id>`, `localEntity:<handle>`.
- It runs **before** the value is stored: reading `state.x` inside gives the old one. Use `value`.
- It does not run for values that were there before. Read them once at the start, as above.
- It runs with `nil` when a key is deleted.
- Setting the same value again sends nothing and calls nobody. For "ring again" add a counter or use an event.
- `GetPlayerFromStateBagName(bagName)` gives the player index on the client (only for players who are near) and the server id on the server; 0 when it is nobody.
- `RemoveStateBagChangeHandler(cookie)` ends it; handlers also end with their resource.

## Tables

`state.data.x = 1` changes a copy and is lost. Read, change, write back:

```lua
-- server
local function setZone(zone)
    local alarm = GlobalState.alarm or { on = false }
    alarm.zone = zone
    GlobalState.alarm = alarm
end
setZone('harbour')
```

One key per value is better than one big table: only the key that changed is sent.

## Per-player visuals: a handler and a slow sweep

For a value every nearby client draws (a prop in the hands, a fuel nozzle, carried loot) never read `Player(id).state` for every active player several times a second.

- Register `AddStateBagChangeHandler('key', '', function(bagName, _, value) ... end)`; the bag name of a player is `player:<server id>`, so `tonumber(bagName:match('%d+'))` is an id that stays the same for everybody; `GetPlayerFromStateBagName(bagName)` gives the player index on this client. Keep a set of the ids that have the value now; `value == nil` means the key was removed.
- Reconcile only that set on a 250 ms timer: attach or remove the prop, drop ids whose ped is gone.
- Run one full `GetActivePlayers()` sweep every 2 to 5 s to find values that were already set or whose change was missed.
- Measured in the simulator: 64 idle players over 10 s went from 40 sweeps and 2,560 `Player(id).state` reads to 2 sweeps and 128 reads; props still attached and removed on set and nil.

## Cost and limits

- Every read unpacks the value again. In a loop keep it in a local or, better, store it from a handler.
- `GlobalState` goes to every client at each change. Nothing that moves belongs in it.
- A client that writes more than 75 times per second loses updates, above 150 it is kicked. Value 256 KiB, key 1,024 bytes at most.
- Never write per frame. Fuel: when the full percent changes, or every few seconds.
- Entity states end with the entity. What has to survive a restart is in the database.

## On Enhanced

Handlers fire only while the entity exists, and nothing replicates unless you ask for it with `state:set(key, value, true)`. Written that way the same code runs on both. Player ids are reused quickly: do not keep `player:<id>` names after a player left.

## When it does not work

| Symptom | Cause |
|---|---|
| the server never sees the value | plain assignment on the client, or strict mode |
| others see it, a late joiner does not react | only a handler, no first read |
| handler never runs | a pattern as filter, or the same value again |
| handler sees the old value | it reads the state instead of `value` |
| entity is 0 in the handler | it is not streamed in yet: wait with a limit |
| `StateBags can't be modified from the client` | strict mode is on: go through the server |
