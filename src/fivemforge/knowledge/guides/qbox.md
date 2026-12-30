---
title: Qbox
summary: The calls a script needs on Qbox 1.24, its groups, vehicles and keys, running QBCore scripts on the bridge, and changing them to native Qbox
group: frameworks
keywords: qbox, qbx, qbx_core, playerdata, qbx.playerdata, hasgroup, qbx_vehicles, qbx_vehiclekeys, qbx_garages, renewed-banking, qb bridge, convert qbcore to qbox, enablebridge, multijob
runs: qbox
---
```lua
-- fxmanifest.lua
shared_script '@ox_lib/init.lua'
client_script '@qbx_core/modules/playerdata.lua' -- QBX.PlayerData, always current
dependencies { 'qbx_core', 'ox_lib', 'ox_inventory' }
```

There is no core object. Everything is an export that takes the server id or a citizenid; with a citizenid it works for players who are offline too. Exact signatures: `fivemforge api qbx_core`, `fivemforge api "qbx_core AddMoney"`.

## What a script needs

```lua
-- server
exports.qbx_core:CreateUseableItem('bandage', function(src, item) -- item is the row: name, count, metadata, slot
    if not exports.ox_inventory:RemoveItem(src, item.name, 1, nil, item.slot) then return end

    exports.qbx_core:Notify(src, 'You used a bandage', 'success')
end)

RegisterNetEvent('myshop:buy', function()
    local src = source
    if not exports.qbx_core:GetPlayer(src) or not exports.ox_inventory:CanCarryItem(src, 'bread', 1) then return end
    if not exports.qbx_core:RemoveMoney(src, 'cash', 5, 'bread') then return end

    exports.ox_inventory:AddItem(src, 'bread', 1)
end)
```

| Need | Call on `exports.qbx_core` |
|---|---|
| Money | `GetMoney(src, 'bank')`, `AddMoney(src, type, n, reason)`, `RemoveMoney(src, type, n, reason)`; types `cash`, `bank`, `crypto` |
| Player | `GetPlayer(src).PlayerData`: `citizenid, charinfo, job, gang, jobs, gangs, metadata` |
| Job, gang | `HasGroup(src, 'police')`, `HasGroup(src, { police = 2 })` for grade 2 and higher, `SetJob(src, name, grade)`, `SetJobDuty(src, bool)`, `GetDutyCountJob('police')` |
| Several jobs | `AddPlayerToJob(citizenid, name, grade)`, `SetPlayerPrimaryJob(citizenid, name)`; the limit is `qbx:max_jobs_per_player`, 1 by default |
| Saved values | `GetMetadata(src, key)`, `SetMetadata(src, key, value)` |
| Notify | `Notify(src, text, 'success', ms)`; on the client without `src` |

| Need | Call |
|---|---|
| Items | `exports.ox_inventory`, see `fivemforge guide inventory` |
| Callback | `lib.callback.register(name, function(src, ...) return result end)`, client `lib.callback.await(name, false, ...)` |
| Admin command | `lib.addCommand(name, { help = '...', restricted = 'group.admin' }, function(source, args) end)` |
| Society money | `exports['Renewed-Banking']:addAccountMoney('police', n)`, `removeAccountMoney`, `getAccountMoney` |
| Client data | `QBX.PlayerData` |
| Spawn a car | server `qbx.spawnVehicle({ model = 'sultan', spawnSource = coords, warp = ped })`, with `shared_script '@qbx_core/modules/lib.lua'` |

## Vehicles and keys

- `exports.qbx_vehicles:CreatePlayerVehicle({ model = 'sultan', citizenid = id, garage = 'motelgarage' })` returns the id, or nil. The reason it returns behind the nil does not arrive through an export.
- `GetPlayerVehicles({ citizenid = id })`, `DoesPlayerVehiclePlateExist(plate)`, `SetPlayerVehicleOwner(id, citizenid)`.
- `exports.qbx_vehiclekeys:GiveKeys(src, vehicle)` takes the entity. A plate, as on QBCore, gives no key.
- `exports.qbx_garages:RegisterGarage(name, config)` adds a garage from a script.

## Traps

- `cash` and `crypto` cannot go below zero, `bank` can, without any limit. Compare `GetMoney` first when that must not happen.
- `HasGroup` and `GetGroups` raise an error for a player without a character. Ask `GetPlayer(src)` first.
- `exports.qbx_core:GetCoreObject()` does not exist.
- Grades are numbers: `grades[0]`, not `grades['0']`.
- Permanent jobs belong into `shared/jobs.lua` by hand or with `fivemforge add job`. `CreateJob(name, job, true)` rewrites that file without `type`, and police is no `leo` any more. With `set qbx:cleanPlayerGroups "true"`, as in the official recipe, jobs that are not in the file lose their members at every start.
- `qbx_core:server:onJobUpdate` means that the definition of a job changed. A player's job: `QBCore:Server:OnJobUpdate (src, job)` or `qbx_core:server:onGroupUpdate (src, group, grade)`.
- Rows of your own tables stay when a character is deleted, unless you add the table to `characterDataTables` in `qbx_core/config/server.lua`.
- Item definitions belong to ox_inventory, not to a shared items file.

## Events

The QBCore names fire with the same arguments: `QBCore:Server:PlayerLoaded (player)`, `QBCore:Client:OnPlayerLoaded`, `QBCore:Server:OnPlayerUnload (src)`, `QBCore:Server:OnJobUpdate (src, job)`, `QBCore:Server:OnMoneyChange (src, type, amount, action, reason)`. Two differences:

- `QBCore:Server:PlayerDropped` passes the player object, not the id.
- `QBCore:Player:SetPlayerData` still comes with every change.

New ones: `qbx_core:server:playerLoggedOut (src)`, `qbx_core:server:onSetMetaData (key, old, new, src)`, `qbx_core:client:onGroupUpdate (group, grade)`.

## QBCore scripts on Qbox

They run through a bridge: `setr qbx:enableBridge "true"` lets `exports['qb-core']:GetCoreObject()` answer. It does not cover:

- `qb-inventory`, `qb-target`, `qb-menu`, `qb-input`. Such calls need ox_inventory, ox_target and ox_lib. ox_target does not answer for the name qb-target.
- files read out of the `qb-core` folder.
- item fields: `item.info` and `item.amount` are `item.metadata` and `item.count` in ox_inventory.

`fivemforge port <resource> --to qbox` rewrites a script to native calls, tests it and lists what is left. A script that already works on the bridge can stay as it is; port it when you change it anyway.

## What changed in 2026

- The player functions of the bridge (`player.Functions.AddMoney` and so on) are deprecated in favour of the exports. They still work.
- Vehicle ownership is its own resource, `qbx_vehicles`; do not write into `player_vehicles` yourself.
- Overextended is active again since April and is the source for ox_lib and ox_inventory. The CommunityOx forks are archived.
