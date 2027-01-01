---
title: Testing a script without the game
summary: What to test, a first spec, hostile clients, time, leaving in the middle, money and items of a framework, database, web requests, pages
group: code
keywords: test, spec, unit test, simulator, Sim, expect, mock, fake player, hostile client, exploit test, coverage, offline test, regression, two players, oxmysql test, framework test
runs: yes
---
`fivemforge test <resource>` runs `tests/*_spec.lua` against the real scripts of the resource in FiveM's own Lua: one server, as many clients as you ask for, a database, and the genuine code of ox_lib, ox_inventory, ox_target, ESX, QBCore and Qbox. Nothing is installed in the game and no key is needed. Every call and option: `fivemforge guide test-api`.

| Question | Command |
|---|---|
| is it written correctly? | `fivemforge check <resource>` |
| does it start, what does it cost? | `fivemforge boot <resource> --players 2` |
| does it do what it promises, also for a cheater? | `fivemforge test <resource>` |
| does the page look right? | `fivemforge ui <resource>` |
| does it feel right? | only the game: `fivemforge guide live-testing` |

A framework starts by itself when the manifest depends on it, or when `.fivemforge.json` in the resource says `{"framework": "qbox"}`. `--framework esx` chooses another one. A resource inside a server runs with the framework of that server; when neither its scripts nor its specs call one, `test` leaves it out and says so in `without_framework`. `{"framework": "none"}` asks for that, for a script that only looks which framework runs.

For large servers with stream packs or escrowed resources, `--scripts-only` skips resources without scripts and `.fxap` packs. A server-root `.fivemforge.json` can set defaults: `{"scripts_only": true, "skip": ["[maps]/*"], "setup": "tests/enter.lua"}`.

To prove a bug-fix spec actually caught the old bug, compare both versions side by side with `--against <git ref>`: `fivemforge test resources/[local]/shop --against HEAD~1`. It exports `<ref>` with `git archive`, puts the current specs over it, runs both and reports `fixed`, `regressed`, `still_failing` and `unchanged_pass`, with a warning when nothing failed on the old code. The old code runs with the same neighbours as the present one, in their version of that commit when they were there, else in today's (`ran_with_todays`). When one is still missing it says `cannot_compare` instead of calling the difference a fix.

## The script under test

The simulated server has its own clock: `sim:eval(resource, 'return os.time()')`, not `os.time()`.

All examples below test this one, a desk that prints business cards:

```lua
-- server
local DESK <const> = vector3(25.7, -1347.3, 29.5)
local printing = {} ---@type table<integer, { text: string, readyAt: integer }>

lib.callback.register('cards:order', function(src, text)
    if type(text) ~= 'string' or #text < 2 or #text > 30 or printing[src] then return false end
    if #(GetEntityCoords(GetPlayerPed(src)) - DESK) > 3.0 then return false end

    printing[src] = { text = text, readyAt = GetGameTimer() + 60000 } -- before anything that waits
    if exports.ox_inventory:RemoveItem(src, 'money', 50) then return true end
    printing[src] = nil
    return false
end)

RegisterNetEvent('cards:collect', function()
    local src = source
    local card = printing[src]
    if not card or GetGameTimer() < card.readyAt then return end

    printing[src] = nil
    local owner = GetPlayerIdentifierByType(src, 'license')
    MySQL.insert.await('INSERT INTO cards (owner, text) VALUES (?, ?)', { owner, card.text })
    PerformHttpRequest('https://print.example/log', function(status)
        if status ~= 200 then print('the print log did not answer') end
    end, 'POST', json.encode({ text = card.text }), { ['Content-Type'] = 'application/json' })
    if DoesPlayerExist(src) then TriggerClientEvent('cards:done', src, card.text) end
end)

-- http://<address>:30120/<resource>/waiting answers whoever asks: give out nothing private, change nothing without a secret
SetHttpHandler(function(request, response)
    if request.path ~= '/waiting' then
        response.writeHead(404)
        return response.send('not found')
    end
    local waiting = 0
    for _ in pairs(printing) do waiting = waiting + 1 end
    response.writeHead(200, { ['Content-Type'] = 'application/json' })
    response.send(json.encode({ waiting = waiting }))
end)

AddEventHandler('playerDropped', function() printing[source] = nil end)
MySQL.ready(function() MySQL.query.await('CREATE TABLE IF NOT EXISTS cards (owner VARCHAR(60) NOT NULL, text VARCHAR(30) NOT NULL)') end)
```

```lua
-- client
RegisterCommand('cards', function()
    SetNuiFocus(true, true)
    SendNUIMessage({ action = 'open' })
end, false)

RegisterNUICallback('order', function(data, cb)
    SetNuiFocus(false, false)
    cb({ ok = lib.callback.await('cards:order', false, data.text) })
end)

RegisterNetEvent('cards:done', function(text) lib.notify({ title = 'Cards', description = text }) end)
```

## A first spec

Give every test its own world, so that no test depends on another.

```lua
-- tests/order_spec.lua
local sim, ann

before_each(function()
    sim = Sim.new()                                     -- starts the server with the resource and its dependencies
    ann = sim:join('Ann'):login({ cash = 100 }):setCoords(25.7, -1347.3, 29.5)
end)

it('takes 50 for an order', function()
    expect(ann:callback('cards:order', 'Ann Lee')):is(true)
    expect(ann:money('cash')):is(50)
end)

it('gives the card after a minute, not before', function()
    ann:callback('cards:order', 'Ann Lee')
    ann:emit('cards:collect')
    expect(ann:received('cards:done')):count(0)

    sim:advance(60000)                                  -- virtual time: a minute costs nothing
    ann:emit('cards:collect')
    sim:advance(500)
    expect(ann:last('cards:done')):is('Ann Lee')
    expect(ann:notices()[1].text):is('Ann Lee')         -- what ox_lib shows on the client
end)
```

- Time stands still until something moves it. `emit` and `callback` wait for the way there and back; what the server does after that needs `sim:advance`.
- A script error that no test expected fails the test. `sim:errors('text')` reads and expects one.
- `emit` and `callback` skip the client script. That is right for a cheater and proves nothing about a player: when the way from the key to the server is broken, such a test stays green. One test for each thing goes the whole way: `ann:command('shop')`, `ann:key('E')`, `ann:nui('buy', { item = 'water' })`, then what the player sees.
- Break the rule in the script once and watch the test fail. A test that cannot fail proves nothing.

## A hostile client

`emit` and `callback` send exactly what you write, past your own client script, as a cheater does. Three questions for every way into the server: nonsense, from far away, too often.

```lua
-- tests/hostile_spec.lua
local sim, cheater

before_each(function()
    sim = Sim.new()
    cheater = sim:join('Cheater'):login({ cash = 500 }):setCoords(25.7, -1347.3, 29.5)
end)

it('refuses nonsense', function()
    for _, value in ipairs({ 0, -1, 1.5, 0 / 0, 1 / 0, 2 ^ 53, true, {}, '', 'x', ('x'):rep(5000) }) do
        expect((cheater:callback('cards:order', value)), show(value)):is(false)
    end
    expect(cheater:callback('cards:order')):is(false)
    expect(cheater:money('cash')):is(500)
end)

it('refuses from far away', function()
    cheater:setCoords(500.0, 0.0, 70.0)
    expect(cheater:callback('cards:order', 'Far away')):is(false)
end)

it('takes money once for forty orders at the same moment', function()
    cheater:flood(40, 'cards:order', 'Same moment')
    sim:advance(1000)
    expect(cheater:money('cash')):is(450)
end)
```

`fivemforge surface <resource> --spec` writes a file like this for every way in that it finds.

## Where specs live

| File | Runs |
|---|---|
| `<resource>/tests/*_spec.lua` | that resource with its dependencies, by themselves |
| `<resource>/tests/_*.lua` | before every spec beside it: functions that several specs share, as globals |
| `<server>/tests/*_spec.lua` | the whole server, started as `server.cfg` does it: order, convars, permissions |

`fivemforge test <server>` runs all of them, each resource by itself; `fivemforge test <file>` one file, `--filter <word>` some tests. `--set <convar>=<value>` changes a convar for one run. A run that takes long names its slowest tests.

## Further

- Players who leave, restarts, a slow database, web requests, pages and keys: `fivemforge guide testing-hard-cases`. The same card desk, more specs.
- Every call with its options: `fivemforge guide test-api`.

## What it cannot show

- Pictures, animations, physics, traffic, voice and what a page looks like. Report these as not tested.
- Peds do not walk and cars do not drive: move them with `setCoords` or by writing `pos`.
- A native the simulator does not model answers with 0, false or nothing, and the result lists it under `defaulted`. Mock it when the test depends on it.
- JavaScript and C# are not run here; `fivemforge real <resource>` runs them in the genuine server: `fivemforge guide typescript`, `fivemforge guide csharp`.
- The simulator is compared with the genuine FXServer in more than 1100 cases; what is left: `fivemforge guide proof where-the-simulator-differs`.
