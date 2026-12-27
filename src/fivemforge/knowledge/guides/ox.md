---
title: The ox stack
summary: ox_lib for menus, callbacks, zones and commands, ox_target, writing for ox_core, and what is current since Overextended came back in 2026
group: frameworks
keywords: ox, ox_lib, ox_target, ox_core, overextended, communityox, lib.callback, lib.notify, lib.registercontext, lib.inputdialog, lib.progressbar, lib.zones, lib.points, third eye, target, context menu, radial menu
---
ox_lib works on every framework and without one. ox_core is a framework. ox_inventory: `fivemforge guide inventory`. oxmysql: `fivemforge guide database`. Exact signatures: `fivemforge api lib.progressBar`, `fivemforge api ox_target`.

```lua
-- fxmanifest.lua
shared_script '@ox_lib/init.lua' -- first of all scripts: gives lib, cache, locale and require
dependency 'ox_lib'
```

Install the release zip, never a checkout of the repository: it lacks the manifest and the page. The zip holds two folders, `ox_lib` and `cfxlua-require`; both go into `resources`.

## ox_lib

| Need | Call |
|---|---|
| Ask the server | server `lib.callback.register(name, function(src, ...) return result end)`, client `lib.callback.await(name, false, ...)` |
| Notify | client `lib.notify({ title, description, type })`, server `TriggerClientEvent('ox_lib:notify', src, data)`; types `info, success, warning, error` |
| Menu | `lib.registerContext({ id, title, options = { { title, description, icon, disabled, onSelect } } })`, `lib.showContext(id)` |
| Form | `lib.inputDialog(title, { { type = 'number', label, min, max, required = true } })` returns the values in order, or nil |
| Yes or no | `lib.alertDialog({ header, content, centered = true, cancel = true }) == 'confirm'` |
| Progress | `lib.progressBar({ duration, label, canCancel = true, disable = { move = true, combat = true }, anim = { dict, clip } })` returns false when it was cancelled |
| Skill check | `lib.skillCheck({ 'easy', 'medium' }, { 'w', 'a', 's', 'd' })` |
| Text on screen | `lib.showTextUI('[E] Shop')`, `lib.hideTextUI()` |
| Place | `lib.zones.sphere({ coords, radius, onEnter, onExit, inside })`, `box`, `poly`; `lib.points.new({ coords, distance, onEnter, onExit, nearby })` |
| Command | server `lib.addCommand(name, { help, params = { { name = 'target', type = 'playerId' } }, restricted = 'group.admin' }, function(source, args) end)` |
| Key | `lib.addKeybind({ name, description, defaultKey = 'F6', onPressed = function() end })` |
| Models, animations | `lib.requestModel(model)`, `lib.requestAnimDict(dict)`; raise an error when loading takes too long. Release them afterwards |
| Time table | server `lib.cron.new('0 * * * *', function() end)`; weekdays count from 1 = Sunday to 7 = Saturday, so write `mon-fri` or `sun`. `L` runs one day before the last of the month |
| Current ped, vehicle, seat, weapon | `cache.ped`, `cache.vehicle`; react with `lib.onCache('vehicle', function(value, old) end)` |

A progress bar, a skill check or `onSelect` runs on the client. It proves nothing: a cheater calls your server event without it. Check place, time and price on the server.

`lib.callback.await` waits five minutes for a handler that never returns, so return on every path. If the handler raises an error, the caller gets false.

## ox_target

```lua
exports.ox_target:addSphereZone({
    coords = vec3(25.7, -1347.3, 29.5),
    radius = 1.2,
    options = {
        {
            name = 'myshop:open', -- unique: the same name again replaces the option
            icon = 'fa-solid fa-basket-shopping',
            label = 'Open shop',
            distance = 2.0,
            groups = { police = 0 },
            canInteract = function(entity) return not cache.vehicle end,
            onSelect = function(data) TriggerServerEvent('myshop:open') end,
        },
    },
})
```

`addBoxZone`, `addLocalEntity(entity, options)`, `addEntity(netId, options)`, `addModel(models, options)`, `addGlobalVehicle`, `addGlobalPlayer` take the same options. Remove what you added when your resource stops or the entity is gone: `removeZone(id)`, `removeLocalEntity(entity, names)`. `groups` and `items` only hide the option; the server checks again.

ox_target answers for `qtarget`, not for `qb-target`. Scripts for qb-target need their calls changed: `fivemforge port` does it.

## ox_core

```lua
-- fxmanifest.lua
shared_script '@ox_lib/init.lua'
dependencies { 'ox_lib', 'ox_core', 'ox_inventory' }
```

```lua
local Ox = require '@ox_core.lib.init'

RegisterNetEvent('myshop:buy', function()
    local src = source
    local player = Ox.GetPlayer(src)
    if not player or not player.charId or not exports.ox_inventory:CanCarryItem(src, 'bread', 1) then return end
    if not player.getAccount().removeBalance({ amount = 5, message = 'bread' }).success then return end

    exports.ox_inventory:AddItem(src, 'bread', 1)
end)
```

| Need | Call |
|---|---|
| Player | `Ox.GetPlayer(src)`, `Ox.GetPlayerFromCharId(charId)`; before a character is chosen `charId` is nil |
| Name | `player.get('name')`, `firstName`, `lastName` |
| Id for your tables | `player.charId`, an integer; players may see `stateId` |
| Cash | the item `money` in ox_inventory |
| Bank | `player.getAccount()`: `get('balance')`, `addBalance({ amount, message })`, `removeBalance({ amount, message })`, `transferBalance({ toId, amount, message })`; each answers `{ success, message }` |
| Jobs and gangs | groups with a type; grades start at 1: `player.getGroup('police')`, `player.getGroup({ police = 2 })`, `player.setGroup(name, grade)`, grade 0 removes |
| On duty | `player.setActiveGroup(name)`; count: `GlobalState['police:activeCount']` |
| Society money | `Ox.GetGroupAccount('police')` |
| Vehicles | `Ox.CreateVehicle({ model, owner = charId }, coords, heading)`, `Ox.SpawnVehicle(id, coords, heading)` |
| Licence | `player.getLicense('weapon')`, `player.addLicense('weapon')` |

Events: `ox:playerLoaded (src, userId, charId)`, `ox:playerLogout (src, userId, charId)`, `ox:setGroup (src, name, grade)`, client `ox:playerLoaded (player, isNew)`.

- Methods take a dot. `player:setGroup(...)` fails with `invalid group`.
- A group must exist before you set it: `exports.ox_core:CreateGroup({ name, label, type = 'job', grades = { { label = 'Driver' } } })`. It stays in the database, and a second call with the same name raises an error: look in `GlobalState.groups` first.
- Usable items are entries in `ox_inventory/data/items.lua`, see `fivemforge guide inventory#usable-items`.
- An add-on car needs an entry in `ox_core/common/data/vehicles.json`, or it cannot be created.

The simulator runs scripts against the genuine Lua library of ox_core. The server half of ox_core is TypeScript, and a stand-in with the same functions takes its place there.

## What changed in 2026

- Overextended is active again since April 2026, and ox_lib lives in the repository `overextended/ox`. The CommunityOx forks are archived: replace them.
- New in ox_lib: hooks for your own resources (`lib.hook`, `lib.registerHook`), classes under `Ox.Game`, warnings in the console about unsafe settings.
- From `ox_lib` 3.43, its own user and ban system turns on whenever `GetResourceState('qb-core')` (or another known framework, including a custom core with `provide 'qb-core'`) is not `missing`. It holds joining players for its check, writes `ox.db` and alters `players` (adding `uuid`). `ox_enableUserSystem false` does not stop it (`ox_enableBanSystem false` disables only bans). On a custom core stay on `3.42.2` or test joins on a copy first.
- oxmysql below 2.14.0 has a known SQL injection problem in a dependency. Update it.
- `lua54 'yes'` in a manifest does nothing any more.
