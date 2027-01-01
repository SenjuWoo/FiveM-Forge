---
title: Events, callbacks, exports and commands
summary: Which call goes where, an event clients may send, callbacks, exports, commands, keys, limits
group: code
keywords: RegisterNetEvent, TriggerServerEvent, TriggerClientEvent, AddEventHandler, TriggerEvent, callback, lib.callback, exports, RegisterCommand, RegisterKeyMapping, latent event, rate limit, onResourceStart, playerDropped, safe for net
runs: yes
---
Names look like `resource:side:action`, for example `shop:server:buy`. `fivemforge check` compares the names of senders and handlers in all resources you give it, `fivemforge surface <resource>` lists what clients can reach.

## Which way

| From | To | Send | Receive |
|---|---|---|---|
| client | server | `TriggerServerEvent(name, ...)` | `RegisterNetEvent(name, function(...) end)`, sender in `source` |
| server | one client | `TriggerClientEvent(name, id, ...)` | `RegisterNetEvent(name, function(...) end)` |
| server | all clients | `TriggerClientEvent(name, -1, ...)` | the same; sent once per player, so keep it small |
| any | same side, every resource | `TriggerEvent(name, ...)` | `AddEventHandler(name, function(...) end)` |

- `RegisterNetEvent` opens the name to the network. An event only the server itself uses gets `AddEventHandler` alone, otherwise every client can send it.
- `TriggerEvent` never leaves its side.
- Tables arrive as copies. A nil in the middle survives, at the end it is dropped.

## An event a client may send

A client may ask; the server decides. The message says what is wanted, never what it costs, pays or whom it concerns.

```lua
-- server
local STOCK = { water = { price = 5, max = 10 }, bread = { price = 8, max = 5 } }
local COUNTER = vec3(25.7, -1347.3, 29.5)
local last = {}

RegisterNetEvent('kiosk:server:buy', function(name, count)
    local src = source
    local entry = type(name) == 'string' and STOCK[name]                       -- from the server's own table
    if not entry then return end
    if math.type(count) ~= 'integer' or count < 1 or count > entry.max then return end
    local now = GetGameTimer()
    if now - (last[src] or -1000) < 1000 then return end                       -- once per second
    last[src] = now
    if #(GetEntityCoords(GetPlayerPed(src)) - COUNTER) > 5.0 then return end   -- where the server sees the player
    print(('%s buys %d %s for %d'):format(GetPlayerName(src), count, name, entry.price * count))
    TriggerClientEvent('kiosk:client:bought', src, name, count)
end)

AddEventHandler('playerDropped', function() last[source] = nil end)
```

```lua
-- client
RegisterNetEvent('kiosk:client:bought', function(name, count)
    print(('you have %d %s'):format(count, name))
end)

RegisterCommand('buywater', function() TriggerServerEvent('kiosk:server:buy', 'water', 2) end, false)
```

Taking the money and giving the item: `fivemforge guide security#money-and-items`.

## Ask and get an answer

With ox_lib. The server function gets the player first and returns the answer:

```lua
lib.callback.register('kiosk:stock', function(source, shop)
    return SHOPS[shop] and SHOPS[shop].stock or false
end)

local stock = lib.callback.await('kiosk:stock', false, 'north')   -- client: false = no delay between calls
local pos = lib.callback.await('kiosk:where', playerId)           -- server asks a client: the answer is only a claim
```

- `await` waits up to 5 minutes and then raises an error (`callback event ... timed out`); the convar `ox:callbackTimeout` changes that.
- ESX has `ESX.RegisterServerCallback(name, function(source, cb, ...) end)`, QBCore `QBCore.Functions.CreateCallback(name, function(source, cb, ...) end)`: there `cb(value)` answers, and it has to be called on every way out.
- A callback is an event with an answer: the same checks as above belong in it.

## Exports

```lua
-- server
local open = true
exports('isOpen', function(shop)
    if type(shop) ~= 'string' then return false, 'no such shop' end
    return open
end)
```

- Call: `exports.kiosk:isOpen('north')`, with a colon. With a dot the first argument is lost. A name with a dash: `exports['qb-core']:GetCoreObject()`.
- In JavaScript it is a dot: `exports.kiosk.isOpen('north')`.
- An export exists only on the side that made it. Clients can call client exports with cheat menus, never server ones.
- Failure is `return false, 'reason'`. `return nil, 'reason'` arrives as nothing.
- Each call copies arguments and results. In a loop keep the value in a local and listen for the event that announces a change.
- The resource may be missing: `if GetResourceState('kiosk') == 'started' then`. To catch a missing export, put the call into a function: `pcall(function() return exports.kiosk:GetPrice() end)`. `pcall(exports.kiosk.GetPrice)` ends with an error, because it is looked up before `pcall` begins. Look up the real names with `fivemforge api <resource>`.

## Commands and keys

```lua
-- server
RegisterCommand('closekiosk', function(source, args, raw)
    print(('closed by %s'):format(source == 0 and 'the console' or GetPlayerName(source)))
end, true)   -- true: only with the permission command.closekiosk
```

`add_ace group.admin command.closekiosk allow` in `server.cfg` gives it to admins. With `false` every player may run it.

```lua
-- client
local shown = false
RegisterCommand('+kioskmenu', function() shown = true end, false)
RegisterCommand('-kioskmenu', function() shown = false end, false)
RegisterKeyMapping('+kioskmenu', 'Show the kiosk menu', 'keyboard', 'F6')
```

- `+name` runs on press, `-name` on release: register both. Without the plus it runs once per press.
- The key is only a proposal. A player who has a binding keeps it, even when you change the code. Key names: `fivemforge data key-mapper`.
- The binding belongs to the name of the command. Rename the command and everybody loses the key they chose. `fivemforge compare <resource> --old <commit>` finds it.

## Limits

Per player and second. Above the first number events vanish without a message; the second one gets the player kicked.

| What | Dropped above | Kicked above |
|---|---|---|
| events to the server | 50 (burst 200) | 75 (burst 300) |
| bytes in events to the server | | 128 KiB (burst 384 KiB) |
| commands sent to the server | 7 (burst 14) | 25 (burst 45) |
| state bag changes by a client | 75 (burst 125) | 150 (burst 175) |

- One `lib.callback.await` is two events.
- Send on change, not per frame. Send ids, not whole inventories. Never send `json.encode(t)`: the table itself is smaller.
- Large data once: `TriggerLatentServerEvent(name, bytesPerSecond, ...)` and `TriggerLatentClientEvent(name, id, bytesPerSecond, ...)`.

## Events of the platform

| Event | Side | Use |
|---|---|---|
| `onResourceStart(name)`, `onResourceStop(name)` | both | compare the name with `GetCurrentResourceName()`; undo in the stop handler everything you made |
| `playerDropped(reason)` | server | remove what you keep under `source` |
| `playerJoining(oldId)` | server | the player gets the final id |
| `playerConnecting(name, setKickReason, deferrals)` | server | checks before joining; `source` is a temporary id here |
| `entityCreating(entity)` | server | `CancelEvent()` refuses what a client creates |

`onResourceStart` of the own resource comes after its files ran; a framework that was started again needs its object fetched again.
