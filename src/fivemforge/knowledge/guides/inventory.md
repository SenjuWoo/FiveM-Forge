---
title: Items and inventories
summary: Giving and taking items safely, usable items, stashes, shops, item data, hooks, drops, and moving from qb-inventory to ox_inventory
group: frameworks
keywords: inventory, ox_inventory, qb-inventory, esx_inventory, item, usable, stash, shop, metadata, durability, hook, swapitems, trunk, glovebox, crafting, drop, weight, slots, additem, removeitem
runs: qbox
---
| Server | Inventory |
|---|---|
| Qbox, ox_core, ND_Core | ox_inventory |
| ESX | its own, or ox_inventory |
| QBCore | qb-inventory 2.2.3 or newer; ox_inventory does not support qb-core |
| own core | ox_inventory through a bridge folder: `new framework` writes one, `fivemforge server add <server> ox_inventory` puts it in its place |

`setr inventory:framework "qbx"` (`esx`, `ox`, `nd`) stands above `ensure ox_inventory`. The default is `esx`: without the line players on ox_core and ND_Core have no inventory, and qbx_core stops the server. Add an item with `fivemforge add item`; for a script that others install, `fivemforge add item <name> --for <resource>` writes the entries for ox_inventory, QBCore and ESX into its `install/`. Exact signatures: `fivemforge api "ox_inventory AddItem"`, `fivemforge api qb-inventory`.

## Give and take

```lua
-- server
local PRICES = { water = 5, bread = 8 }

RegisterNetEvent('myshop:buy', function(name, count)
    local src = source
    local price = PRICES[name]
    if not price or math.type(count) ~= 'integer' or count < 1 or count > 10 then return end
    if not exports.ox_inventory:CanCarryItem(src, name, count) then return end
    if not exports.ox_inventory:RemoveItem(src, 'money', price * count) then return end

    exports.ox_inventory:AddItem(src, name, count)
end)
```

1. The name comes from your own table, the count is a whole number in a range.
2. Ask for room first, take the payment second, give the goods last. Each call says whether it worked: use the answer, do not count items yourself before.
3. No `Wait` and no database call between taking and giving. If there must be one, remember that this player is busy and refuse a second request.

| | ox_inventory | qb-inventory | ESX |
|---|---|---|---|
| Give | `AddItem(src, name, n, metadata, slot)` | `AddItem(src, name, n, slot, info, reason)` | `xPlayer.addInventoryItem(name, n)` |
| Take | `RemoveItem(src, name, n, metadata, slot)` | `RemoveItem(src, name, n, slot, reason)` | `xPlayer.removeInventoryItem(name, n)` |
| Count | `GetItemCount(src, name)` | `GetItemCount(src, name)` | `xPlayer.getInventoryItem(name).count` |
| Room | `CanCarryItem(src, name, n)` | `CanAddItem(src, name, n)` | `xPlayer.canCarryItem(name, n)` |

`AddItem` of ox_inventory answers `false, 'inventory_full'` when there is no room. `RemoveItem` of qb-inventory without a slot looks at the first stack only and accepts negative numbers.

## Writing or extending an inventory of your own

- **All-or-nothing exchanges:** take-then-give-then-refund loses goods because the refund can also fail when pockets filled meanwhile. Offer one `Exchange(src, take, give)` plus `CanExchange(src, take, give)` that counts the slots freed by taken items and applies both lists in memory without a yield.
- **No wait between choosing a slot and writing:** when adding an item needs a database-generated id (serial, phone number, bag id), fetch the id **first**, then pick the free slot and write with no `await` in between — otherwise two concurrent adds claim the same slot.
- **Two-inventory swaps/transfers:** check room and weight on **both** inventories before mutating either side.
- **Verify the character after every wait:** after any `await` during load or transfer, verify the same character is still loaded on `source` — a quick relog may have assigned the id to someone else.
- **Overflow money:** when cash cannot fit in pockets, route or queue it safely (bank or pending payout) instead of dropping it silently.

## Usable items

| | |
|---|---|
| ESX | `ESX.RegisterUsableItem(name, function(src, name) end)` |
| QBCore | `QBCore.Functions.CreateUseableItem(name, function(src, item) end)` |
| Qbox | `exports.qbx_core:CreateUseableItem(name, function(src, item) end)` |
| ox_core, ND_Core | the item's `server.export` below, or `AddEventHandler('ox_inventory:usedItem', function(src, name, slot, metadata) end)` |

With ox_inventory the framework function is only called for a plain item. As soon as the item has `consume`, `client.usetime`, `client.status`, `client.export` or `server.export`, ox_inventory does everything itself and takes one, unless `consume` says otherwise:

```lua
-- ox_inventory/data/items.lua
['repairkit'] = {
    label = 'Repair kit',
    weight = 2500, -- grams
    stack = true,
    consume = 1, -- 0.2 takes 20 % of its durability; 0 keeps it, and then only 'usingItem' comes, before the bar
    client = { usetime = 8000, cancel = true, anim = { dict = 'mini@repair', clip = 'fixing_a_ped' }, disable = { move = true } },
    server = { export = 'myresource.repairkit' },
},
```

```lua
-- server
exports('repairkit', function(event, item, inventory)
    if event == 'usingItem' then
        local vehicle = GetVehiclePedIsIn(GetPlayerPed(inventory.id), false)
        return vehicle == 0 and GetPlayerRoutingBucket(inventory.id) == 0 -- false stops it, nothing is taken
    end

    if event == 'usedItem' then TriggerClientEvent('myresource:repair', inventory.id) end
end)
```

## Item data

Metadata makes one item different from another: `AddItem(src, 'key', 1, { plate = 'ABC 123', description = 'ABC 123' })`. Items with different metadata do not stack. In ox_inventory `label`, `description`, `weight` and `image` change what the player sees; `image` is the file name without `.png`. Read it with `GetSlot(src, slot).metadata`; change it with `SetMetadata(src, slot, metadata)`, which replaces the whole table, so take the old one, change a field, write it back. On qb-inventory the field is `info`, on ESX without ox_inventory there is none.

Metadata travels to the client. No secrets in it.

## Stashes and shops

```lua
-- server
CreateThread(function()
    exports.ox_inventory:RegisterStash('police_evidence', 'Evidence', 100, 200000, false, { police = 2 }, vec3(441.8, -996.8, 30.7))
    exports.ox_inventory:RegisterStash('locker', 'Locker', 30, 50000, true) -- true: one for each player
end)
```

Register at every start: the content is stored, the definition is not. The client opens it with `exports.ox_inventory:openInventory('stash', 'locker')`, and the server checks groups and distance to `coords`. Without coords or groups anyone can open it from anywhere, and with `true` as owner a changed client can ask for the locker of somebody else. For your own check, leave the client out and call `exports.ox_inventory:forceOpenInventory(src, 'stash', id)` on the server.

qb-inventory: `exports['qb-inventory']:OpenInventory(src, id, { label = 'Locker', maxweight = 50000, slots = 30 })` on the server. It checks neither job nor distance: do that before, and never take the id from the client.

Shops: `fivemforge add shop` writes the entry; from a script `RegisterShop(type, { name, inventory = { { name = 'water', price = 5 } }, locations, groups })`. Without `locations` it opens from anywhere, an item without `price` is free. Crafting: an ingredient with the amount 0 can make the whole recipe free, so use 0.01, a share of its durability. Stashes nobody opens for six months are deleted (`inventory:clearstashes`). What else the inventories leave open, and what closes it: `fivemforge guide shops`.

## Hooks

Refuse or notice what happens in ox_inventory:

```lua
-- server
CreateThread(function()
    exports.ox_inventory:registerHook('swapItems', function(payload)
        if payload.toType == 'stash' and payload.toInventory == 'police_evidence' then return false end
    end, { itemFilter = { money = true } })
end)
```

Others: `buyItem`, `craftItem`, `createItem`, `openInventory`, `openShop`, `usingItem`. A handler must answer at once: no database in it. Only `false` refuses, and a handler with an error allows the action, so test it.

`LocalPlayer.state.invBusy` stops a player from using the inventory during an action. It is a convenience for honest players, not protection.

## From qb-inventory to ox_inventory

This means moving the server to Qbox. Order: copy the database, install Qbox and ox_inventory, set `inventory:framework`, run the item converter of Qbox (`convertqbitems`) and check `data/items.lua`, then port the scripts with `fivemforge port <resource> --to qbox`. What changes in code: argument order of `AddItem`, `item.info` becomes `item.metadata`, `item.amount` becomes `item.count`, and pictures move to `ox_inventory/web/images`.
