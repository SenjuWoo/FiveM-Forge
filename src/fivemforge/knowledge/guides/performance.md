---
title: Performance
summary: Budgets, loops that sleep, network and database cost, finding the cause of lag, profiler
group: code
keywords: performance, resmon, ms, lag, fps, slow, optimize, optimise, hitch, profiler, Wait(0), tick, loop, idle, thread, memory
runs: yes
---
What costs time is how often code runs, native calls, large tables that cross a border, and what is sent to everybody. A thousand plain Lua operations take about 0.02 ms: `local floor = math.floor` changes nothing you could measure.

## Budgets

| Where | Good | Look into it |
|---|---|---|
| client, nothing to do | 0.00 to 0.02 ms | above 0.05 |
| client, near a point or with a menu | up to 0.10 ms | above 0.50 lasting |
| server, one event without the waiting for the database | under 1 ms | above 5 |
| network, nothing to do | no events at all | a timer that sends |

The platform itself complains later: a client resource above 6 ms on average, a server loop that is late by more than 150 ms.

## Loops

Sleep long when nothing is near, and run every frame only while something is drawn or a key is read.

```lua
-- client
local POINTS = { vec3(25.7, -1347.3, 29.5), vec3(-48.5, -1757.5, 29.4) }
local nearest

CreateThread(function()                                  -- one slow loop for all points
    while true do
        local at, found = GetEntityCoords(PlayerPedId()), nil
        for i = 1, #POINTS do
            if #(at - POINTS[i]) < 15.0 then found = POINTS[i] break end
        end
        if found and not nearest then
            nearest = found
            CreateThread(function()                      -- lives only while a point is near
                while nearest do
                    DrawMarker(2, nearest.x, nearest.y, nearest.z, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.3, 0.3, 0.3, 80, 160, 255, 160,
                        false, true, 2, false, nil, nil, false)
                    Wait(0)
                end
            end)
        end
        nearest = found
        Wait(found and 300 or 1000)
    end
end)
```

| Costly | Better |
|---|---|
| `while true do Wait(0)` that measures distance | the loop above, `lib.points` or `lib.zones` of ox_lib, a target resource, a colshape |
| one thread per shop, door or player | one thread over a list |
| `IsControlJustPressed` in a loop for a menu key | `RegisterKeyMapping` |
| loop that waits for a job, vehicle or money change | the event of the framework, or a state bag handler |
| `exports.x:getData()` or `state.x` in a loop | fetch once, keep in a local, renew by event: each call copies everything |
| server `Wait(0)` | an event, or 500 ms and more: a server tick is 50 ms for all resources together |
| `GetGamePool('CVehicle')` every frame | twice per second, or `lib.getClosestVehicle` when it is needed |
| several threads each sweeping `GetGamePool('CVehicle')` every tick | one scan per tick, a small callback or table all effects read; merge them and reuse each vehicle's distance |
| `GetPlayerData()` or the whole player table walked for every target near the player | small core exports: a current-job getter or a job-filtered roster; cache rank and shop lookups and refresh on job or duty change |
| `CreateObject` for 200 props | only those near the player, removed again when far |

`fivemforge check` reports loops that run without need (`CLIENT-IDLE-LOOP`, `SERVER-FRAME-LOOP`).

## Vehicle pools

A resource that watches vehicles for tow trucks, fuel leaks, engine flames or durability should not read every vehicle's model every tick. Sweep the pool every 600 ms, check the distance **before** `GetEntityModel`, keep the matches in a set, and follow that small set every 300 ms for state, arms, hazards or cargo. Measured: 200 vehicles over 6 s went from 20 sweeps and 4,000 `GetEntityModel` reads to 10 sweeps and one model read per sweep for near vehicles.

```lua
-- client
local WANT = { [`towtruck`] = true, [`towtruck2`] = true }
local kept, nextSweep = {}, 0

CreateThread(function()
    while true do
        local now = GetGameTimer()
        if now >= nextSweep then
            nextSweep = now + 600
            local at, seen = GetEntityCoords(PlayerPedId()), {}
            for _, v in ipairs(GetGamePool('CVehicle')) do
                if #(GetEntityCoords(v) - at) < 60.0 and WANT[GetEntityModel(v)] then    -- distance before the model
                    seen[v] = true
                    kept[v] = kept[v] or true
                end
            end
            for v in pairs(kept) do
                if not seen[v] then kept[v] = nil end
            end
        end
        for v in pairs(kept) do
            if not DoesEntityExist(v) then
                kept[v] = nil
            else
                local arm = Entity(v).state.arm                                  -- follow only the few that match
                print(v, arm)
            end
        end
        Wait(300)
    end
end)
```

## Network

- Cost is size times how often times how many players. `TriggerClientEvent(name, -1, bigTable)` with 100 players sends it 100 times.
- Send changes, not the list. Send to those it concerns: `lib.triggerClientEvent(name, { id, id }, ...)`, or loop over players near a point.
- A 50-slot inventory takes about 0.1 ms to pack and unpack, on each side, every time.
- Positions, health and vehicles are synced by the game. Never send them yourself.

Numbers that end the fun, all in `fivemforge data game-limits`: others exist for a player up to 424 m, measured on the ground, and 128 of them at most; about 60 moving cars around one player; 65,534 networked things on the whole server. When new cars stop appearing for others, a script creates and never deletes.

## Database

- Load when a player joins, write when something changes or every few minutes, never in a loop per player: collect and use one statement.
- Every column in a `WHERE` that is used often needs an index. `EXPLAIN SELECT ...` shows `ALL` when it reads the whole table.
- oxmysql prints queries above 200 ms (`set mysql_slow_query_warning 200`).
- `await` blocks only its own thread, not the server. A thousand queries at once still do.

## Admin menus and staff dashboards

- Send a compact roster when the menu opens — citizenid, charname, nickname, dead, job grade and duty — not each online player's whole `PlayerData`. Fetch balances and inventories only when the Players tab opens.
- Load item, vehicle and ped catalogs when a picker needs them.
- Count bans, warnings and records for all listed players with one `WHERE identifier IN (?)` query, not one query per online player or per search result.
- Refresh setup and configuration counts on a lazy timer (about 15 s), not in an always-running thread.
- Let NUI `setInterval` callbacks return early while their panel is hidden so they do not scan the DOM with `querySelector` every tick.

Measured: dashboard roster payload 4.2 KB down to 1.7 KB, one record query per open instead of one per online player, and one query for a 12-character player search instead of eleven.

## Pages

A hidden page still costs layout and paint: unmount it or use `display: none`. No `backdrop-filter`, no animation that never ends, no message per frame: send speed and fuel at most ten times per second. `fivemforge ui <resource>` measures it.

## Measure

1. **Client**: `resmon true` in F8. CPU is the time per frame, averaged over 64 frames. On Legacy it needs developer mode (start option `+set moo 31337`), on Enhanced `sv_devMode true` on the server. Stand still where nothing is, then use the resource.
2. **Offline**: `fivemforge boot <resource> --players 2` shows native calls per tick while idle.
3. **Which function**: in F8 or in the server console

```
profiler record 500
profiler saveJSON run.json
```

then `fivemforge profile run.json`: time per resource, event and thread. `--compare before.json` shows what a change brought. On your own test server `fivemforge live perf --seconds 10` does all three steps. `profiler resource shop 200` looks inside one resource.

**The server hitches** (`server thread hitch warning: timer interval of N milliseconds`): the line does not name a resource. `svMain` is a script or a database callback: record while it happens. `sync thread` means too many networked entities: count what scripts leave behind with `fivemforge live entities --script`. `network thread` means traffic or a busy host.

**Memory grows**: a table per player without cleanup in `playerDropped`, entities, blips and cameras that are never deleted, handlers registered again at each opening of a menu.

Measure before and after with the same scene, and change one thing at a time.

For concrete code, NUI, texture, model polycount/LOD and streaming quality bars, see `fivemforge guide optimization` and run `fivemforge optimize <resource or server> --deep`.
