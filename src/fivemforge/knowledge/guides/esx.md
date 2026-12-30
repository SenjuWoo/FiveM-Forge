---
title: ESX Legacy
summary: The calls a script needs on ESX 1.16, its events, accounts and jobs, society money, identifiers with characters, and what changed in 2026
group: frameworks
keywords: esx, es_extended, esx legacy, xplayer, getsharedobject, addaccountmoney, society, esx_addonaccount, setjob, usable item, esx_multicharacter, esx 1.16, black money
runs: esx
---
```lua
-- fxmanifest.lua
shared_script '@es_extended/imports.lua' -- sets ESX, and keeps ESX.PlayerData current on the client
dependency 'es_extended'
```

Without that line: `local ESX = exports.es_extended:getSharedObject()` at the top of each file. Exact signatures: `fivemforge api "xPlayer"`, `fivemforge api "ESX.<name>"`.

## What a script needs

```lua
-- server
local ESX = exports.es_extended:getSharedObject()

ESX.RegisterUsableItem('bandage', function(src, item) -- item is the name
    local xPlayer = ESX.GetPlayerFromId(src)
    if not xPlayer then return end

    xPlayer.removeInventoryItem(item, 1)
    xPlayer.showNotification('You used a bandage', 'success')
end)

RegisterNetEvent('myshop:buy', function()
    local xPlayer = ESX.GetPlayerFromId(source)
    if not xPlayer or not xPlayer.canCarryItem('bread', 1) then return end
    if xPlayer.getAccount('money').money < 5 or xPlayer.removeAccountMoney('money', 5, 'bread') == false then return end

    xPlayer.addInventoryItem('bread', 1)
end)
```

| Need | Call |
|---|---|
| Money | `getAccount('bank').money`, `addAccountMoney('bank', n, reason)`, `removeAccountMoney('bank', n, reason)`; accounts `money` (cash), `bank`, `black_money` |
| Items | `getInventoryItem(name).count`, `addInventoryItem(name, n)`, `removeInventoryItem(name, n)`, `canCarryItem(name, n)` |
| Job | `xPlayer.job`: `name, label, grade` (number)`, grade_name, onDuty`; `setJob(name, grade, onDuty)` |
| Players with a job | `ESX.GetExtendedPlayers('job', 'police')` |
| Boss | `xPlayer.job.grade_name == 'boss'` |
| Id for your tables | `xPlayer.identifier`, `VARCHAR(60)` |
| Saved values | `getMeta(key)`, `setMeta(key, value)`; `set` and `get` last only for the session |
| Callback | server `ESX.RegisterServerCallback(name, function(src, cb, ...) end)`, client `ESX.AwaitServerCallback(name, ...)` |
| Admin command | `ESX.RegisterCommand(name, 'admin', function(xPlayer, args, showError) end, allowConsole, { help = '...' })`; from the console `xPlayer` is false |
| Society money | `TriggerEvent('esx_addonaccount:getSharedAccount', 'society_police', function(account) account.addMoney(n) end)`; `account` is nil when the society is not registered |
| Licence | `TriggerEvent('esx_license:checkLicense', src, 'weapon', function(has) end)` |

## Rules

- Methods take a dot. `xPlayer:addMoney(5)` passes the table as the amount.
- Only 1.16 refuses to go below zero and returns `false`; 1.15 always returns `true`, older cores nothing, and all of them allow a negative balance. With ox_inventory `bank` can go below zero on every version. So compare the balance first, then test `== false`.
- An unknown account or an amount that is not above zero raises an error (with ox_inventory an unknown account answers `false`), so validate a number from a client before the call.
- `xPlayer.job.grade` is a number, while the keys of `ESX.Jobs[name].grades` are strings.
- With `esx_multicharacter` the identifier is `char1:<licence>`. Never search `users.identifier` by the bare licence there.
- The core saves `accounts, job, job_grade, group, position, inventory, loadout, metadata`. A column you add to `users` is yours to save.
- A spawn of your own must send `esx:onPlayerSpawn` on the client and to the server. Until the server gets it, the player is not saved.
- There is no key system for cars and no gangs in the core.

## Events

| Event | Side | Arguments |
|---|---|---|
| `esx:playerLoaded` | server | `src, xPlayer, isNew` |
| `esx:playerLoaded` | client | `playerData, isNew, skin` |
| `esx:playerLogout` | server | `src`; trigger it to log a player out |
| `esx:playerDropped` | server | `src, reason` |
| `esx:onPlayerLogout` | client | |
| `esx:setJob` | server | `src, job, lastJob` |
| `esx:setJob` | client | `job, lastJob` |
| `esx:addAccountMoney`, `esx:removeAccountMoney` | server | `src, account, amount, reason` |
| `esx:setAccountMoney` | client | `account` |
| `esx:onAddInventoryItem`, `esx:onRemoveInventoryItem` | server | `src, item, count` |
| `esx:onPlayerDeath` | client, then server | data about killer and cause |

## What changed in 2026

- 1.14 (July): the core loads `esx_lib`, also next to ox_lib.
- 1.15 (September): the core was rewritten; money methods return a value, but always `true`.
- 1.16 (October): they answer false and take nothing when the balance is too low; own inventory resource `esx_inventory`; `esx_lib` is a required dependency. Server build 10188 or newer.
- The version in the manifest can be one behind the release (1.16.4 says 1.16.3). Look for the feature, not for the number.
- `TriggerEvent('esx:getSharedObject', ...)` still answers, for old scripts only.
- `esx_society` and `esx_addonaccount` are still where society money lives.

## With ox_inventory

ESX notices it and sets `inventory:framework` itself. `money` and `black_money` become items, items stand in `ox_inventory/data/items.lua` in place of the table `items`, and `addInventoryItem` also takes `metadata, slot`. A usable item reaches `ESX.RegisterUsableItem` only when it has no `consume` value in that file.
