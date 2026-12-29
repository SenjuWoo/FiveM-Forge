---
title: Every call of the test simulator
summary: Reference for tests/*_spec.lua, the world, players, frameworks, ox_lib menus, natives, database, web requests, matchers
group: code
keywords: Sim.new, sim:join, sim:advance, sim:mock, sim:http, sim:sql, p:login, p:callback, p:emit, p:flood, expect, matcher, before_each, test api, simulator reference
---
Examples: `fivemforge guide testing`. `sim` is a world from `Sim.new`, `p` a player from `sim:join`. Calls without a result chain: `sim:join('Ann'):login():setCoords(1.0, 2.0, 3.0)`.

## Tests and matchers

`describe(name, fn)`, `it(name, fn)`, `xit` skips, `before_each(fn)`, `after_each(fn)`. `show(value)` writes a value for a message.

`expect(value, label)` followed by:

| Call | True when |
|---|---|
| `:is(x)`, `:equals(t)` | the same value; the same content, tables included |
| `:near(x, tolerance)`, `:above(x)`, `:below(x)` | number |
| `:has(x)` | a list holds x (part of a text is enough), or a text holds x |
| `:matches(pattern)`, `:type('table')`, `:count(3)` | Lua pattern; type; length |
| `:truthy()`, `:falsy()`, `:exists()` | |
| `:fails(pattern)` | the function raises this error |

`expect(value).never:is(x)` turns it round. A callback with several results: `expect((p:callback('shop:buy')))`, with double brackets, looks at the first only.

## World

`Sim.new{ ... }`, all optional:

| Key | Means |
|---|---|
| `players = 2` | that many are online: `sim.players[1]` |
| `resources = { 'shop' }` | only these start; default all, in order of their dependencies |
| `convars = { sv_maxclients = '48' }` | |
| `files = { ['shop/config/server.lua'] = text or function(old) return new end }` | replaces a file for this test: fixed prices, so that your own config can change |
| `items = { 'bread', { name = 'rod', ox = "server = { export = 'shop.use' }" } }` | items the framework should know in this test; `ox` holds more fields of its line in `ox_inventory/data/items.lua` |
| `jobs = { miner = { 'Recruit', 'Boss' } }` | new jobs with their grades, the last one is boss; a job the framework has already stays as it is |
| `sql = 'sql/install.sql'` | runs before the start |
| `setup = function(sim) end` | runs before the start, for mocks the start needs |
| `stubs = { ['pma-voice'] = { server = 'Lua text', client = 'Lua text' } }` | stand-ins for resources you do not have, started first. Put in only what the source or the documentation of the real one says |
| `start = false`, `latency = 40`, `settle = 100` | do not start; ms one way; ms to wait after the start |

| Call | Does |
|---|---|
| `sim:join('Ann')`, `sim:join{ name, identifiers, endpoint, coords, groups = { 'admin' } }` | joins like a real client, deferrals included; `p.refused` holds the reason when it was turned away |
| `sim:connect{ name, download = 5000 }` | presses Connect and returns at once: for queues, cards and people who give up. `download` is the time between being let in and being in the game |
| `sim:advance(ms)`, `sim:waitFor(fn, ms)`, `sim:after(ms, fn)`, `sim:time()` | time |
| `sim:start(name)`, `sim:stop(name)`, `sim:restart(name)` | `stop` returns ok and what was left behind |
| `sim:console('refresh')`, `sim:trigger(event, ...)`, `sim:broadcast(event, ...)` | server console; server event; to all clients |
| `sim:scheduledRestart(60)` | what txAdmin announces before a planned restart; 0 says the server goes down now |
| `sim:allow('group.admin', 'command.kick')` | grants an ACE |
| `sim:export(resource, name, ...)`, `sim:eval(resource, 'return Config.Price')` | calls an export; runs code inside the resource, also its globals |
| `sim:errors(text)`, `sim:warnings(text)`, `sim:unhandled(text)` | lists them and marks them as expected |
| `sim:log(text, resource)`, `sim:events(name)` | printed lines, of one resource when named; everything that was sent |
| `sim:cost(resource, ms, p)`, `sim:threads(resource, p)` | work while nothing happens; running threads |

## World state

| Call | Does |
|---|---|
| `sim:mock(native, value or function, side)` | what a native returns. A function gets the arguments; side is `server` or `client`, default both. A table returned for a native with an object result (`GetGamePool`) is packed for you |
| `sim:ray(function(from, to) return { pos = to, entity = e } end)` | what a shape test hits. Without it: the peds, vehicles and objects on the way, no map |
| `sim:watch(native)` | a list that fills with the calls |
| `sim:clip(dict, clip, seconds)` | how long an animation lasts for `GetEntityAnimCurrentTime` and `GetAnimDuration`; 2 s otherwise |
| `sim:spawn('vehicle', 'sultan', vec3(...), fields)` | an entity that no script made; `population = 5` makes a pedestrian of the game |
| `sim:entities('vehicle')` | all, with `pos`, `heading`, `health`, `modelName`, `props`, `createdBy`, `net` |
| `sim:global(key, value)`, `sim:convar(name, value)`, `sim:replicated(name, value)` | reads, or sets when a value is given: GlobalState, convar, convar clients see |
| `sim:kvp(resource, side)` | the key-value store as a table you may change: older time stamps are faster than waiting hours |
| `sim:file(resource, path)` | what SaveResourceFile wrote |

On a client `GetGamePool` lists only entities within 424 m of the player ped; an entity farther away has to come from `sim:mock('GetGamePool', { handle })`, not `sim:spawn`.

## Database and web

| Call | Does |
|---|---|
| `sim:sql(query, params)`, `sim:sql('sql/install.sql')` | rows of a SELECT, else `{ affectedRows, insertId }` |
| `sim:queries(text)` | queries so far: `{ resource, method, sql, params, error }` |
| `sim:database(false)`, `sim:database(true, 300)` | every query fails; every answer takes 300 ms longer |
| `sim:mockSql(text, rows or function)` | answers queries with this text without a database |
| `sim:http(pattern, { status, body, headers })` or a function that gets the request | answers PerformHttpRequest; tables become JSON |
| `sim:requests(pattern)` | requests so far: `{ url, method, data, headers, resource }` |
| `sim:request(resource, { path, method, headers, body })` | calls SetHttpHandler of a resource from outside |

## Player

| Call | Does |
|---|---|
| `p:emit(event, ...)` | sends a net event to the server, whatever the client script would do |
| `p:flood(count, name, ...)` | the same event or callback many times in one moment |
| `p:trigger(event, ...)` | an event on this client only |
| `p:received(event)`, `p:last(event)`, `p:sent(event)` | what arrived from the server; the values of the newest; what the client sent |
| `p:command('buy 5')`, `p:key('E')` | chat command; a key of RegisterKeyMapping or a control |
| `p:say('hello')` | types into the chat; with `/` in front it is a command |
| `p:damage(other, 'WEAPON_PISTOL', 30)`, `p:explode(coords, kind)` | hits a player or an entity, reports an explosion; false when the server cancelled it. With `dependency 'baseevents'` a death also fires `baseevents:onPlayerKilled` there |
| `p:doing('swimming')`, `p:doing('swimming', false)` | what the ped does: swimming, falling, climbing, ragdoll, cuffed, reloading and more; a wrong word lists them |
| `p:press(control)`, `p:hold(control)`, `p:release(control)` | controls by number |
| `p:coords()`, `p:setCoords(x, y, z)`, `p:entity()` | place; the ped with `health`, `armour`, `vehicle`, `bucket` |
| `p:enter(vehicle, seat)`, `p:leave()` | seats |
| `p:create('vehicle', 'adder', vec3(...))` | what a cheat menu does: a networked entity made by the client. Nil when the server deleted it (lockdown, a cancelled `entityCreating`) |
| `p:texts('help')`, `p:notifications()`, `p:blips(resource)` | what the game shows |
| `p:nui(callback, data, resource)`, `p:nuiMessages(action, resource)`, `p:nuiFocus()` | the page: posts, reads what it was sent, focus and cursor. The resource matters when several have such a callback or message: a framework often has a page with `open` too |
| `p:state(key, value)`, `p:allow(ace)` | state bag; ACE |
| `p:mock(native, value)`, `p:eval(resource, code)`, `p:export(resource, name, ...)` | on clients; on this client |
| `p:connection()`, `p:submit{ field = 'text' }` | the connecting screen: `{ state, text, card, reason, handover }`; presses the button of its card |
| `p:drop(reason)`, `p:connected()`, `p:unload(resource)` | leaves, also from the connecting screen; is in the game; the resource stops on this client only |

## Framework

Works the same on ESX, QBCore, Qbox, ox_core and ND_Core, with ox_inventory when the resource depends on it. `sim:framework()` names the running one.

| Call | Does |
|---|---|
| `p:login{ first, last, job = 'police', grade = 2, duty = true, cash = 500, bank = 0, items = { bread = 2 } }` | loads a new character |
| `p:logout()`, `p:character()` | back to the selection; id of the character |
| `p:money('cash')`, `p:setMoney('bank', 100)` | `cash`, `bank`, `black` |
| `p:job()`, `p:setJob('police', 2, true)` | `{ name, grade, duty, boss }`; grades start at 0, on ox_core and ND_Core at 1 |
| `p:items('bread')`, `p:give('bread', 2)`, `p:use('bread')` | count, add, use; when nothing handles the item, a warning of the test says why |
| `p:callback(name, ...)` | a server callback of ox_lib, ESX or QBCore with exactly these values; returns the answer |

A framework of your own that asks with two events: `p:emit('core:ask', 1, 'shop:buy', 5)`, `sim:advance(200)`, `p:last('core:answer')`. Put that into a function in `tests/_core.lua`, and every spec has it.

## Voice

`Sim.new{ convars = { gamename = 'gta5enhanced' } }` runs a world with the natives of Enhanced. The six voice natives then follow the FiveM voice page: no sound, only who would hear whom.

| Call | Does |
|---|---|
| `p:hears(other)` | true when the voice of `other` reaches `p` now, over any channel |
| `sim:voiceChannels()` | `{ { id, mode, distance, members = { [src] = { muted, deaf } } } }` |

## ox_lib and ox_target

| Call | Does |
|---|---|
| `p:notices()`, `p:textUI()`, `p:progress()` | `{ title, text, type }` list; text; label of the running bar, which ends after its time |
| `p:menu()`, `p:choose('Buy')`, `p:closeMenu()` | open context menu, by the title of an entry |
| `p:list()`, `p:pick('Buy')`, `p:pick()` | open list menu (`lib.showMenu`), an entry of it by its label; without a label it closes |
| `p:dialog()`, `p:answer({ 5, 'text' })`, `p:answer(nil)`, `p:confirm(true)` | input dialog, cancel, alert dialog |
| `p:skillCheck(true)` | wins or loses it |
| `p:target('Open the shop', entity)` | looks and clicks; without an entity at the place of the player |
