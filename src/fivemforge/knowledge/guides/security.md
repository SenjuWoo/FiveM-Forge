---
title: Security
summary: What cheaters can do, checks that hold, money without duplicates, secrets, after a backdoor
group: code
keywords: security, exploit, cheat, executor, lua injector, anticheat, dupe, duplication, sql injection, rate limit, distance check, webhook, token, secret, ace, permissions, backdoor, malware, leaked, entity lockdown, state bag strict mode
runs: yes
---
The client is the attacker. A cheat menu can send any registered event with any values, call client exports and NUI callbacks, write state bags of its own player and vehicles, and read every file the client downloads. Escrow hides source text, not events.

1. `fivemforge surface <resource>` lists every way in, what it reaches and which checks are there.
2. `fivemforge check <resource>` reports what is provably open.
3. `fivemforge surface <resource> --spec`, then `fivemforge test <resource>`: sends the hostile values in the simulator.

## Checks that hold

A message from a client says what it wants. Price, reward, place, job and success come from the server.

```lua
-- server
Guard = {}
local buckets, busy = {}, {}

--- A whole number in the range, else nil. Refuses text, fractions, NaN and infinity.
function Guard.int(value, min, max)
    if math.type(value) == 'float' then value = math.tointeger(value) end
    if math.type(value) ~= 'integer' or value < min or value > max then return nil end
    return value
end

--- Where the server sees the player, not where the client says it is.
function Guard.near(src, coords, metres)
    local ped = GetPlayerPed(src)
    return ped ~= 0 and #(GetEntityCoords(ped) - coords) <= metres
end

--- `perSecond` on average, `burst` at once. The key is a constant, never text from a client.
function Guard.allow(src, key, perSecond, burst)
    buckets[src] = buckets[src] or {}
    local now = GetGameTimer()
    local b = buckets[src][key] or { left = burst, at = now }
    buckets[src][key] = b
    b.left = math.min(burst, b.left + (now - b.at) / 1000 * perSecond)
    b.at = now
    if b.left < 1 then return false end
    b.left -= 1
    return true
end

--- Refuses a second call with the same key while the first one still waits.
function Guard.exclusive(key, fn)
    if busy[key] then return false end
    busy[key] = true
    local ok, result = pcall(fn)
    busy[key] = nil
    if not ok then print(('^1%s: %s^7'):format(key, result)) end
    return ok and result
end

AddEventHandler('playerDropped', function() buckets[source] = nil end)
```

Text, lists, carts, places, and what NaN does to a balance: `fivemforge guide hostile-values`. Rows, prices, cooldown keys, trunks and stashes that a client gets to choose, and payouts that come twice: `fivemforge guide client-choices`.

| Seen in code | Why it fails |
|---|---|
| `type(n) == 'number'` | says nothing about the size: -500, 0.5, 1e9 and NaN are numbers |
| `if money < price` with a client number | NaN makes every comparison false |
| `tonumber(n) > 0` | no upper end; `n * price` can wrap below zero |
| check on the client only | the event is sent without it |
| `Player(src).state.job == 'police'` | a client can write its own state unless strict mode is on |
| hidden or random event names | clients read their own scripts |
| start event, then finish event | finish is sent alone: remember the start on the server, delete it before paying, refuse a finish that came too fast |
| `target` from the client | check distance, job or permission towards that player |

## Money and items

Take first, give second, pay back when giving fails. A check, then a wait, then the payment lets two quick requests both pass. What becomes a row in the database (a car, a house) goes the other way round: write the row, take the money, delete the row when that fails.

```lua
-- in the handler, after the checks above; `owner` is the character id
Guard.exclusive('buy:' .. owner, function()
    local total = PRICE[name] * count
    if MySQL.update.await('UPDATE shop_stock SET stock = stock - ? WHERE shop = ? AND item = ? AND stock >= ?',
        { count, shop, name, count }) ~= 1 then return false end
    if not takeMoney(src, total) then return restock(shop, name, count) end
    if not DoesPlayerExist(src) or not giveItem(src, name, count) then
        payBack(owner, total)
        restock(shop, name, count)
    end
end)
```

- The condition inside the `UPDATE` protects what players share; the lock only stops one player from overtaking himself.
- With a framework, take money through its server functions and look at the result: QBCore, Qbox and ox_inventory return false when it fails. ESX before 1.16 lets an account go below zero, with ox_inventory the bank on every version: compare the balance first.
- Lock on the character id, not on `source`.
- Rewards need a state the server knows (started, reached, not yet paid), a distance and a limit per time.

## Text from players

- SQL: always `?`, never `..` or `format`. Names of columns and tables cannot be a `?`: choose them from a fixed list.
- Pages: `textContent`, never `innerHTML`, for names, messages and picture addresses of other players.
- `ExecuteCommand`, `load`, `SetConvar`, file paths and URLs never contain client text.

## Secrets

- `set name value` in `server.cfg` stays on the server; `setr` sends it to every client, `sets` shows it in the server list.
- Webhooks, API keys and tokens belong in a server script or a `set` convar that only the server reads. A webhook in `config.lua` that is shared can be used by anyone.
- A value that `TriggerClientEvent`, a callback or a state sends is readable too. Let the server make the request, or ask the provider for an upload link that works once and send that.
- A leaked value is replaced, not only removed.

## Server settings

| Line in server.cfg | Effect |
|---|---|
| `setr sv_stateBagStrictMode true` | clients cannot write states. With `set` instead of `setr` clients do not know it and get out of step |
| `set sv_entityLockdown relaxed` | clients cannot create networked entities; `strict` also ends ambient traffic. Spawns must then happen on the server. Qbox sets this itself: `set qbx:bucketlockdownmode "relaxed"` |
| `set sv_filterRequestControl 2` | limits taking control of other players' entities |
| `set sv_scriptHookAllowed false` | no local trainers |
| `add_ace group.admin command.kick allow` | one right for one command. `add_ace resource.x command allow` lets that resource run everything |

What each line can break, and what no setting stops: `fivemforge guide protection`.

`GetEntityPopulationType` is 0 for objects, so a filter in `entityCreating` that waits for 7 never sees props: match them by model.

## Reading surface

Give it the whole folder: a core's own functions that register callbacks, commands or items are then followed into every script. `via` says how a way is reached, `not_followed` what could not be read.

`who` is who gets as far as money, items, files or other players. `guards` names the checks of the sender that stand before it, with line: `distance`, `cooldown`, `funds` (balance compared), `paid` (a payment that succeeded), `job`, `perm`, `state` (something the server remembers), `lock`, `check` (code out of view that decides). For an argument it shows what is proven, such as `whole`, `finite`, `max`, `known`; `unchecked` is the place to look at. A listed check was found, not judged: one that asks for the wrong right still counts.

## Before you run foreign code

`fivemforge audit <folder>` searches Lua, JavaScript and C# for known backdoors, hidden loaders, scripts that write into other resources, and commands or rights for one fixed player, without running anything. Leaked paid resources are the usual carrier. No finding is no proof: read code that is new, small and unreadable, and anything that calls `PerformHttpRequest`, `load` or `ExecuteCommand`.

## After a backdoor

Deleting the file is not enough: such code writes itself into other resources and into txAdmin, and it has seen your secrets.

1. Take the server offline. Copy the folder and the logs before you change anything.
2. `fivemforge audit <server folder>`. Every hit is a place to clean, not only the first.
3. Install a new server artifact into an empty folder: the files of txAdmin (`monitor`) are part of it.
4. Bring back resources from their authors or from a backup older than the infection, not from the infected folder.
5. Replace everything the server could read: licence key, database password, Steam key, bot tokens, webhooks, rcon password, txAdmin accounts.
6. Look for admins you do not know: `add_ace` and `add_principal` lines, txAdmin admins, admin columns in the database, scheduled tasks and new users on the machine.
7. Then `fivemforge audit resources --baseline audit.json`. Run the same line after every update: it lists each file that changed.
