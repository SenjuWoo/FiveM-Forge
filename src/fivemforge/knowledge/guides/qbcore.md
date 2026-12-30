---
title: QBCore
summary: The calls a script needs on QBCore 1.3, its events, the player data change of May 2026 that leaves old scripts with stale money, qb-inventory and its traps
group: frameworks
keywords: qbcore, qb-core, qb, player.functions, citizenid, setplayerdata, onplayerupdated, stale money, old money hud, qb-inventory, qb-target, qb-menu, qb-banking, usable item, duty, gang
runs: qbcore
---
```lua
local QBCore = exports['qb-core']:GetCoreObject()
```

At the top of each file, with `dependency 'qb-core'` in the manifest. Exact signatures: `fivemforge api "QBCore.Functions.<name>"`, `fivemforge api "Player.Functions"`, `fivemforge api qb-inventory`.

## What a script needs

```lua
-- server
local QBCore = exports['qb-core']:GetCoreObject()

QBCore.Functions.CreateUseableItem('bandage', function(src, item) -- item is the row: name, amount, info, slot
    if not exports['qb-inventory']:RemoveItem(src, item.name, 1, item.slot, 'bandage used') then return end

    QBCore.Functions.Notify(src, 'You used a bandage', 'success')
end)

RegisterNetEvent('myshop:buy', function()
    local src = source
    local Player = QBCore.Functions.GetPlayer(src)
    if not Player or not exports['qb-inventory']:CanAddItem(src, 'bread', 1) then return end
    if not Player.Functions.RemoveMoney('cash', 5, 'bread') then return end

    exports['qb-inventory']:AddItem(src, 'bread', 1, false, nil, 'bread bought')
end)
```

| Need | Call |
|---|---|
| Money | `Player.Functions.GetMoney('bank')`, `AddMoney(type, n, reason)`, `RemoveMoney(type, n, reason)`; types `cash`, `bank`, `crypto` |
| Items | `exports['qb-inventory']:AddItem(src, name, n, slot, info, reason)`, `RemoveItem(src, name, n, slot, reason)`, `GetItemCount(src, name)`, `CanAddItem(src, name, n)` |
| Job | `Player.PlayerData.job`: `name, onduty, isboss, grade.level, grade.name`; `Player.Functions.SetJob(name, grade)`, `SetJobDuty(bool)` |
| On duty | `QBCore.Functions.GetDutyCount('police')` |
| Gang | `Player.PlayerData.gang`, `none` when there is none |
| Id for your tables | `Player.PlayerData.citizenid`, `VARCHAR(50)` |
| Saved values | `SetMetaData(key, value)`, `GetMetaData(key)` |
| Callback | server `QBCore.Functions.CreateCallback(name, function(src, cb, ...) end)`, client `QBCore.Functions.TriggerCallback(name, ...)` |
| Admin command | `QBCore.Commands.Add(name, help, arguments, required, function(source, args) end, 'admin')` |
| Society money | `exports['qb-banking']:AddMoney('police', n, reason)`, `RemoveMoney`, `GetAccountBalance` |
| Client data | `QBCore.Functions.GetPlayerData()` |

## Player data on the client

Since the commit of 2026-05-19 `QBCore:Player:SetPlayerData` fires only when all data is sent, at login. Single changes arrive with `QBCore:Client:OnPlayerUpdated`. The version stayed 1.3.0, so it does not tell which one a server has. A script that knows only the old event shows old money, items and metadata. Listen to both; the old one serves Qbox and older cores.

```lua
-- client
local QBCore = exports['qb-core']:GetCoreObject()
local PlayerData = QBCore.Functions.GetPlayerData()

RegisterNetEvent('QBCore:Client:OnPlayerUpdated', function(key, value)
    if key == 'all' then PlayerData = value else PlayerData[key] = value end
end)

RegisterNetEvent('QBCore:Player:SetPlayerData', function(data) PlayerData = data end)
RegisterNetEvent('QBCore:Client:OnPlayerUnload', function() PlayerData = {} end)

RegisterCommand('wallet', function()
    if PlayerData.money then print(PlayerData.money.cash) end
end, false)
```

`check` reports the old pattern as FW-STALE-DATA.

## Events

| Event | Side | Arguments |
|---|---|---|
| `QBCore:Server:PlayerLoaded` | server | `Player` |
| `QBCore:Client:OnPlayerLoaded` | client | |
| `QBCore:Server:OnPlayerUnload` | server | `src` |
| `QBCore:Client:OnPlayerUnload` | client | |
| `QBCore:Server:OnPlayerUpdated` | server | `src, key, value` |
| `QBCore:Server:OnJobUpdate` | server | `src, job` |
| `QBCore:Client:OnJobUpdate` | client | `job` |
| `QBCore:Server:OnGangUpdate` | server | `src, gang` |
| `QBCore:Server:OnMoneyChange` | server | `src, type, amount, 'add', 'remove' or 'set', reason` |
| `QBCore:Client:UpdateObject`, `QBCore:Server:UpdateObject` | both | shared data changed: call `GetCoreObject()` again |

## Traps

- `Player.Functions.AddItem` and `RemoveItem` are no part of the core any more. qb-inventory still adds them at login; new code calls its exports.
- `RemoveItem` without a slot looks at the first stack only. When the player has two stacks, remove per slot from `GetItemsByName`.
- `HasItem(src, name, n)` compares single stacks. Count with `GetItemCount`.
- `RemoveItem` accepts a negative amount and then adds items. Never pass a number from a client on.
- `bank` may go down to -5000. Compare the balance when that must not happen.
- Money functions do not refuse NaN. Check a number from a client first (`fivemforge guide security#checks-that-hold`).
- Two calls of the same callback at the same time can swap their answers, because only the name connects them. `lib.callback` does not have that problem.
- `SetJob` answers true for a grade that does not exist and leaves the player with "No Grades". Look into `QBCore.Shared.Jobs[name].grades[tostring(grade)]` first.
- `OnJobUpdate` comes twice for one change, so its handler must be safe to repeat.
- `job.grade` is a table. `job.grade >= 2` raises an error, `job.grade.level >= 2` is meant.
- Grade keys are strings in `shared/jobs.lua`: `['0']`. Qbox uses numbers.
- qb-inventory below 2.2.3 lets a client move items out of any inventory. Update it first.
- ox_inventory has no bridge for qb-core. A QBCore server that wants it moves to Qbox.

## Jobs and items at run time

`exports['qb-core']:AddJob(name, job)` and `AddItem(name, item)` add definitions to the shared list until the next restart, so call them at every start: a player whose job is missing at login is put back to the default job. `fivemforge add job` and `add item` write them into `shared/jobs.lua` and `shared/items.lua`.
