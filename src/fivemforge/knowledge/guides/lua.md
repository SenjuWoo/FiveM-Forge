---
title: Lua as FiveM runs it
summary: source, threads, waiting, what CfxLua adds and lacks, vectors, tables across borders, files
group: code
keywords: lua, cfxlua, source, Wait, CreateThread, Citizen.Await, promise, vector, vector2, vector3, vector4, vec, norm, swizzle, table.unpack, require, os, io, json, msgpack, compound, safe navigation, joaat, defer, LoadResourceFile, SaveResourceFile
runs: yes
---
Legacy runs CfxLua, a Lua 5.4 with extras; Enhanced runs the same extras on Lua 5.5, seen in its server build 182 of December 2026 (`fivemforge guide enhanced`). `fivemforge check` compiles with the real compiler.

## source first

`source` is a global that is only right until the handler waits. After a wait it is nil or another player.

```lua
-- server
RegisterNetEvent('notes:save', function(text)
    local src = source                      -- first line, always
    if type(text) ~= 'string' or #text > 500 then return end
    Wait(100)                               -- a database call behaves like this
    if not DoesPlayerExist(src) then return end
    print(('%s saved %d letters'):format(GetPlayerName(src), #text))
end)
```

It is a number for events from the network and an empty string for `TriggerEvent` on the same side.

## Threads and waiting

- `CreateThread(fn)` starts on the next tick. `SetTimeout(ms, fn)` runs once later, `ClearTimeout(id)` cancels it. Both hand your function a number of the scheduler: `SetTimeout(500, close)` calls `close(17)`, so wrap a function that takes parameters (`check`: `THREAD-ARGS`).
- Files, events, commands, callbacks and exports already run in a thread: `Wait` and `.await` work in all of them, at the top level of a file too. While a file waits there, the next file of the manifest already starts.
- `Wait(0)` is one frame on the client and one tick, 50 ms, on the server. Server waits are rounded up to the next tick.
- A loop without a wait freezes the game. An error ends its thread for good: a loop that failed once is gone until the restart.
- `Wait` cannot be used inside `table.sort`, `string.gsub` or a metamethod.

Turn something that answers later into a value with a promise, and give it an end:

```lua
-- server
local function ask(ms, start)
    local p = promise.new()
    SetTimeout(ms, function() p:resolve(false) end)     -- the first answer wins
    start(function(value) p:resolve(value) end)
    return Citizen.Await(p)
end

RegisterCommand('ping', function()
    local answer = ask(2000, function(done) SetTimeout(50, function() done('pong') end) end)
    print(answer or 'no answer')
end, true)
```

## What CfxLua adds

| Write | Means | Trap |
|---|---|---|
| `n += 1`, `-= *= /= &= \|= <<= >>=` | compound assignment, statement only | there is no `..=`, `++`, `!=`, `continue` |
| `a ^= b` | bitwise XOR | power is `a = a ^ b` |
| `t?.x`, `t?[k]`, `t?:m()`, `f?()` | nil when the value before `?` is nil or false | a call with `?` gives one result only |
| `` `adder` `` | the hash, worked out when the file loads | signed number; fine for natives and for comparing with `GetEntityModel` |
| `local name, price in item` | `item.name, item.price` | item must not be nil |
| `{ .open, .locked }` | `{ open = true, locked = true }` | |
| `local _ <close> = defer(fn)` | fn runs when the block ends, also after an error | |
| `/* text */` | comment | line numbers of later errors are wrong: use `--` |

`goto continue` with `::continue::` at the end of the loop body skips a round.

## Vectors

`vector2/3/4` and `vec2/3/4` are first-class values, not tables; they cannot be changed, only made again. `vector(...)`/`vec(...)` picks the type by argument count: 1 -> number, 2 -> vector2, 3 -> vector3, 4 -> vector4 (`vector(1) == 1`; no `vector1` type). `vector2` is XY, `vector3` world XYZ, `vector4` XYZ + `w` (often a heading by convention). Use `.x/.y/.z/.w`, swizzles (`.xy`, `.xyz`), componentwise `+ - * /`, unary `-`, `#v`/`norm(v)` for length, `table.unpack(v)`, and `#(a-b)` (or `#(a.xy-b.xy)`) for distance — never `#table`. Convert to plain tables at JSON/NUI/SQL/event borders and validate numbers when rebuilding; `fivemforge guide vectors` has the full guide.

```lua
-- shared
local shop = vec3(25.7, -1347.3, 29.5)
local at = shop + vec3(3.0, 0.0, 0.0)
print(#(shop - at), norm(shop))            -- distance 3.0, length of shop
local row = json.decode('{"x":1.5,"y":2.5,"z":3.5}')
local back = vec3(row.x, row.y, row.z)      -- from the database or json it comes back as a table
print(type(back), back.xy, type(vector(1, 2)))
```

## Tables that cross a border

Events, exports, callbacks and state bags copy everything. The receiver changes its own copy.

| You send | It arrives as |
|---|---|
| a table with methods or a metatable | without them |
| a function | a table that can be called: test for `'function'` and `'table'` |
| `return nil, 'reason'` from an export | nothing at all: `return false, 'reason'` |
| nested deeper than 15 levels | nil below that |
| `{}` to the page or into json | `[]`: use `json.object({})` when JavaScript expects an object |
| `{ [5] = x }` to json | `[null,null,null,null,x]`, from key 11 on `{"11":x}`: send a list of `{ slot = 5, ... }` |
| a division by zero to the page | not valid JSON, the whole message is lost |

`json.decode` does not raise an error on bad text. It returns nil: check it.

## What is missing

| Missing | Instead |
|---|---|
| `require 'file'` | list the file in the manifest, or `@ox_lib/init.lua`, which brings `require` and `lib.load` |
| `os`, `io` on the client | `GetGameTimer()`, `GetCloudTimeAsInt()`, `LoadResourceFile` |
| `os.execute`, `os.exit`, `dofile`, `loadfile` | nothing, they are closed |
| `unpack`, `table.getn`, `loadstring`, `setfenv` | `table.unpack`, `#t`, `load`, the fourth argument of `load` |

`table.type(t)` tells `empty`, `array`, `hash` or `mixed`. `table.clone` copies one level. `math.random(1, 2.5)` and `('%d'):format(3.5)` raise an error: round first.

## Files and permissions

- Client: `LoadResourceFile(resource, path)` reads only what the manifest sends to clients.
- Server: it reads any file of a resource; `SaveResourceFile(GetCurrentResourceName(), path, text, -1)` writes in the own folder.
- Writing elsewhere needs a line in `server.cfg` above the `ensure` lines: `add_filesystem_permission <resource> write <target>`.
- `io.open(path, 'w')` without the permission does not fail: it opens for reading and the text is lost. Read the file back after writing.
- For data of players use the database. A file is written whole each time and is half empty after a crash.
