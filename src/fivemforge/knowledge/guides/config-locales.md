---
title: Config and texts
summary: What goes into which config file, checking a config at start, convars, texts in several languages with and without ox_lib, live changes
group: code
keywords: config, config.lua, settings, convar, setr, GetConvar, locale, locales, translation, language, translate, lib.locale, ox:locale, json, secrets, webhook
runs: yes
---
Two questions decide where a value lives: may every player see it, and who changes it.

| Value | Place |
|---|---|
| places, labels, distances, keys | `config/shared.lua`, a shared script |
| prices, rewards, chances, cooldowns, police count | `config/server.lua`, a server script |
| tokens, webhooks, passwords | convar with `set` in `server.cfg` or a file only the server's owner has, never in the resource |
| one value for many scripts, a switch per server | convar |
| texts | `locales/<language>.json` |

Every file named in `client_scripts`, `shared_scripts` or `files` can be read by every player.

## A config people can edit

- One table per file, comments with the unit: `Config.Cooldown = 30 -- minutes`.
- Use names as keys, not positions in a list. Saved data keeps pointing at the right entry when somebody sorts the list.
- No functions and no logic in it. A server owner edits this file without knowing Lua.
- A safe value for everything: the script runs before anybody changed a line.

```lua
-- shared
Config = {}
Config.Distance = 2.0 -- metres
---@type table<string, { label: string, coords: vector3 }>
Config.Points = {
    airport = { label = 'Airport depot', coords = vector3(-1037.7, -2737.9, 20.2) },
}
```

## Say what is wrong at start

A typing mistake in a config otherwise shows up hours later as `attempt to index a nil value`. Check the values once and name all mistakes with their place:

```lua
-- server
local problems = {}

local function want(ok, path, wanted)
    if not ok then problems[#problems + 1] = ('%s must be %s'):format(path, wanted) end
    return ok
end

want(type(Config.Distance) == 'number' and Config.Distance > 0 and Config.Distance < 20, 'Config.Distance', 'a number from 0 to 20')
if want(type(Config.Points) == 'table' and next(Config.Points), 'Config.Points', 'a table with at least one entry') then
    for key, point in pairs(Config.Points) do
        local path = ('Config.Points.%s'):format(key)
        want(type(point.label) == 'string', path .. '.label', 'a text')
        want(type(point.coords) == 'vector3', path .. '.coords', 'vector3(x, y, z)')
    end
end

if #problems > 0 then
    table.sort(problems)
    error(('%s: %d mistake(s) in the config\n  %s'):format(GetCurrentResourceName(), #problems, table.concat(problems, '\n  ')), 0)
end
```

Load it right after the config files. `Config.Points.airport.coords must be vector3(x, y, z)` needs no support answer.

## Convars

```cfg
set shop:webhook "https://discord.com/api/webhooks/..."   # only the server
setr shop:openHour 8                                      # clients can read it too
sets shop:version "1.4"                                   # everybody can read it from outside, without joining
```

```lua
-- server
local openHour = GetConvarInt('shop:openHour', 6)          -- the default when the line is missing
local webhook = GetConvar('shop:webhook', '')              -- a secret: set, never setr or sets

AddConvarChangeListener('shop:openHour', function(name)    -- a change in the console works at once
    openHour = GetConvarInt(name, 6)
end)
print(('opens at %d, webhook %s'):format(openHour, webhook ~= '' and 'set' or 'missing'))
```

Put the lines above `ensure shop`. The name of the resource in front keeps them apart.

## Texts with ox_lib

`ox_lib 'locale'` in the manifest and `'locales/*.json'` under `files` are enough. After that `locale('bought', 3, 'bread')` works on both sides. The language comes from `setr ox:locale de`; what is missing there is taken from `en.json`.

```json
{ "bought": "You bought %d x %s." }
```

## Texts without ox_lib

`fivemforge new script <name>` with `ui=none` or `ui=nui` brings `shared/locale.lua`, a loader with the same function `locale` and the same fallback to English.

- Whole sentences, no parts put together in code: word order differs between languages.
- Keep `%d` and `%s` in the same order in every file.
- The server sends the key and the values, the client makes the text: `TriggerClientEvent('shop:notice', src, 'bought', 3)`.
- A page gets its texts in its first message, not in a second set of files.

## Changes without a restart

`ensure shop` after an edit is enough when the script survives a restart with players online: test it with `sim:restart('shop')`. Prices that staff change in the game belong into the database, with the config as the start value.
