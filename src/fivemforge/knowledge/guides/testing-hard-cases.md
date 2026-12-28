---
title: Tests for the hard cases
summary: Players who leave in the middle, restarts, slow databases, web requests, pages and keys, and a boot that gets past the character screen
group: code
keywords: playerDropped, restart, race, slow query, database down, sim:http, PerformHttpRequest, SetHttpHandler, sim:mock, nui test, menu test, key, setup file, boot --setup, character screen, custom framework
---
All examples test the card desk of `fivemforge guide testing#the-script-under-test`, and every spec makes its own world.

## Leaving, stopping, slow answers

The faults that cost money sit between two steps: somebody leaves while the database answers, the script restarts during a job.

```lua
-- tests/interrupted_spec.lua
local sim, ann

before_each(function()
    sim = Sim.new()
    ann = sim:join('Ann'):login({ cash = 100 }):setCoords(25.7, -1347.3, 29.5)
    ann:callback('cards:order', 'Ann Lee')
    sim:advance(60000)
end)

it('survives a player who leaves during the query', function()
    sim:database(true, 300)                             -- every answer takes 300 ms longer
    ann:emit('cards:collect')
    ann:drop('Crashed')
    sim:advance(2000)
    expect(sim:errors()):count(0)
    expect(sim:sql('SELECT text FROM cards')):count(1)
end)

it('does not hand the order to the next player with the same script', function()
    sim:after(100, function() ann:drop('Quit') end)     -- something that happens while time passes
    sim:advance(200)
    local bob = sim:join('Bob'):login():setCoords(25.7, -1347.3, 29.5)
    bob:emit('cards:collect')
    sim:advance(500)
    expect(bob:received('cards:done')):count(0)
end)

it('restarts with players online', function()
    sim:restart('{{resource}}')
    sim:advance(500)
    expect(ann:callback('cards:order', 'Again')):is(true)
end)
```

Put the name of your resource where `{{resource}}` stands.

## Database, web requests, natives

Queries run for real, in SQLite behind a translation of the MySQL dialect. Outgoing requests go nowhere: a pattern and an answer replace the other side. `sim:request` is the other way round: somebody on the network calls the `SetHttpHandler` of a resource.

```lua
-- tests/outside_spec.lua
local sim, ann

before_each(function()
    sim = Sim.new()
    ann = sim:join('Ann'):login({ cash = 100 }):setCoords(25.7, -1347.3, 29.5)
    ann:callback('cards:order', 'Ann Lee')
    sim:advance(60000)
end)

it('stores the card and tells the print log', function()
    sim:http('print%.example', { status = 200, body = {} })
    ann:emit('cards:collect')
    sim:advance(1000)

    expect(sim:sql('SELECT text FROM cards')[1].text):is('Ann Lee')
    expect(sim:queries('insert into cards')):count(1)
    local request = sim:requests('print%.example')[1]
    expect(request.method):is('POST')
    expect(json.decode(request.data)):equals({ text = 'Ann Lee' })
end)

it('says so when the print log is down', function()
    sim:http('print%.example', { status = 503 })
    ann:emit('cards:collect')
    sim:advance(1000)
    expect(sim:log('did not answer')):count(1)
end)

it('answers on its web address', function()
    local answer = sim:request('{{resource}}', { path = '/waiting' }) -- also method, headers, body
    expect(answer.status):is(200)
    expect(answer.json):equals({ waiting = 1 })
    expect(sim:request('{{resource}}', { path = '/../server.cfg' }).status):is(404)
end)

it('refuses while the ped does not exist', function()
    sim:mock('GetPlayerPed', 0)                         -- a value, or a function that gets the arguments
    expect(sim:join('New'):callback('cards:order', 'New')):is(false)
end)
```

## Proving idle work

Mock the expensive native (`GetActivePlayers`, `GetGamePool`, `GetEntityModel`, `RequestCollisionAtCoord`, `NewLoadSceneStartSphere`) and advance 5 to 10 s of simulated time: assert upper bounds for idle work and lower bounds for active work, so a spec fails on the old loop and passes on the new one.

```lua
-- tests/idle_spec.lua
it('reads no player state while nobody carries anything', function()
    local sim = Sim.new({ players = 2 })
    local active, gamePool = sim:watch('GetActivePlayers'), sim:watch('GetGamePool')
    sim:mock('GetGamePool', function() return {} end)
    sim:advance(10000)
    expect(#active):below(5)                    -- two sweeps, not forty
    expect(#gamePool):below(5)
end)
```

- `sim:watch(native)` returns the list of calls; `sim:mock(native, fn)` replaces the return and receives the arguments.
- When only one file's calls matter, wrap shared functions and count calls by the caller's file: unrelated prelude code also calls `table.sort`. `debug.getinfo(2, 'S').source` holds the file name.

```lua
-- tests/cost_spec.lua
it('counts the sorts of one file only', function()
    local realSort, sortsInFile = table.sort, 0
    table.sort = function(t, cmp)
        if (debug.getinfo(2, 'S').source or ''):find('cost_spec', 1, true) then sortsInFile = sortsInFile + 1 end
        return realSort(t, cmp)
    end
    table.sort({ 3, 1, 2 })
    table.sort = realSort
    expect(sortsInFile):is(1)
end)
```

- To prove order (for example a scene load before the screen fade), push labels from the mocks and compare the recorded sequence.
- Check `sim:errors()` is empty after the loop: a `pcall` inside the loop can swallow the error the spec was meant to catch.

## Pages, menus, keys

```lua
-- tests/page_spec.lua
it('orders through the page', function()
    local sim = Sim.new()
    local ann = sim:join('Ann'):login({ cash = 100 }):setCoords(25.7, -1347.3, 29.5)
    ann:command('cards')
    expect(ann:nuiMessages('open')):count(1)            -- messages with this action or type
    expect((ann:nuiFocus())):is(true)

    local answer = ann:nui('order', { text = 'Ann Lee' }) -- what the page would post
    expect(answer.ok):is(true)
    expect((ann:nuiFocus())):is(false)
end)
```

For ox_lib and ox_target: `ann:choose('Buy')` in a menu, `ann:answer({ 5 })` in a dialog, `ann:confirm(true)`, `ann:skillCheck(true)`, `ann:target('Open the shop')`. Keys: `ann:key('E')`.

## A boot that gets past the character screen

`boot` joins players and lets time pass. On most servers they then sit in front of the character screen, and nothing behind it runs. The answer says so:

```json
{ "ok": true, "players": { "joined": 2, "with_a_character": 0 },
  "not_run": { "server events": "10 of 12", "server callbacks": "7 of 8", "server commands": "4 of 4" } }
```

`ok` speaks about what ran. `not_run` counts what was registered and never triggered; the names follow when there are few, or with `--full`.

- **ESX, QBCore, Qbox, ox_core, ND_Core:** `fivemforge boot <path> --login` gives every player a character first.
- **Any other framework:** a setup file does what its character screen does. Look in the client script for what it sends when somebody creates and chooses a character, and send the same.

```lua
-- enter.lua: `players`, `player` (the first one) and `sim` are there, with every call a spec has
for _, p in ipairs(players) do
    local ok, id = p:callback('core:create', { firstName = 'Test', lastName = 'Player', birthDate = '1990-05-17', gender = 'male' })
    if not ok then error('the core refused the character: ' .. tostring(id)) end
    p:callback('core:select', id)
    p:emit('core:spawned')
end
sim:advance(1000)

return function(p) return sim:export('core', 'getCharacter', p.id) ~= nil end -- how boot counts who got in
```

```
fivemforge boot <server or resource> --setup enter.lua --type "duty" --type "shop 2" --run "save"
```

- `--type` is a command the first player types, without the slash. `--run` is a line in the server console. Both come after the setup.
- When the server has no callbacks: `p:emit('core:create', data)`, or `p:nui('create', data, 'core')`, which goes through the client script as the page would.
- No export that tells about characters: `sim:eval('core', 'return Players[...] ~= nil', p.id)` looks into a script of the server.
- A mistake in the file, or a refusal you pass on with `error`, stands under `errors` with its line.

Keep the file beside the specs, and start them with the same calls in `before_each`.
