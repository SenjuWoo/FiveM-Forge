---
title: Shops, purchases and crafting that cannot be robbed
summary: Which command makes which shop, the order of a sale that survives two buyers and a disconnect, holes of ox_inventory and qb-inventory and what closes them, crafting, shipped scripts with faults
group: code
keywords: shop, store, buy, sell, purchase, price, stock, dealer, vehicle shop, car dealer, crafting, recipe, ingredient, dupe, duplicate, exploit, registershop, createshop, openinventory, hook, buyitem, itembought, refund, two buyers
runs: qbox
---
## Which one

| Wish | Start |
|---|---|
| sells items at a counter, nothing else | `fivemforge add shop <name> --sells "water:5" --at "x,y,z"` (ox_inventory) |
| own rules: jobs, stock, buys items back | `fivemforge new shop <name>` |
| sells cars, with camera, test drive, garage and keys | `fivemforge new vehicle-shop <name>` |
| a car in the dealer the server already has | `fivemforge add vehicle <model> --price 85000` |
| crafting with places, time and tools | `fivemforge new crafting <name>` |
| the shops and benches of the inventory itself, safer | `fivemforge recipe inventory-guard --into <resource>` |
| a shop script of somebody else | `fivemforge audit <path>`, then `fivemforge surface <path>` |

## The order of a sale

The client sends which thing and how many. Everything else the server knows itself.

1. **Look up** the thing in the server's own table, never in what the client sent. The count is a whole number from 1 to a small limit.
2. **Check** place, job and room in the bag.
3. **Reserve** the stock. In memory that is one line without a wait between check and change; in the database one `UPDATE` with the condition in it.
4. **Take the money and look at the answer.** A balance that was enough a moment ago may be spent.
5. **Hand over**, and look at that answer, too.
6. **Undo** what was done when a later step fails: stock back, money back.

```lua
-- server
local WARES = { vest = { price = 500, left = 10 } }
local COUNTER = vector3(22.5, -1105.5, 29.8)

lib.callback.register('myshop:buy', function(src, name, count)
    local item = WARES[name]
    if not item or math.type(count) ~= 'integer' or count < 1 or count > 5 then return false end
    if #(GetEntityCoords(GetPlayerPed(src)) - COUNTER) > 3.0 or item.left < count then return false end

    item.left = item.left - count -- before anything can wait
    local paid = exports.ox_inventory:RemoveItem(src, 'money', item.price * count)
    if paid and exports.ox_inventory:AddItem(src, name, count) then return true end

    item.left = item.left + count
    if paid then exports.ox_inventory:AddItem(src, 'money', item.price * count) end
    return false
end)
```

**Goods that need the database** turn steps 4 and 5 around: write the row, take the money, delete the row when that fails. A server that stops in between then loses a sale and not the money of the customer. `new vehicle-shop` does it this way.

**Waiting lets others in.** Between a check and what depends on it there may be no `Wait`, no `await`, no callback, or two requests both pass. Where waiting cannot be avoided, lock the character, not the player id: a reconnect changes the id. The templates have `Guard.exclusive('customer:' .. owner, fn)`.

**A customer can leave while the script waits.** On ESX `ESX.GetPlayerFromId(src)` still answers for a player who just left, but he is saved already: money taken now is not gone, and the goods are free. Ask `DoesPlayerExist(src)` after every wait and before the money.

**Multi-item checkout & exchanges:** reserve stock for every line before the first wait and release all reservations if payment fails. Prefer an all-or-nothing `Exchange(src, take, give)` over take-then-give-then-refund (a refund can fail if pockets fill meanwhile). When cash cannot fit, queue or bank it rather than dropping it.

## What the inventories leave open

| Hole | ox_inventory | qb-inventory | `check` says |
|---|---|---|---|
| shop without a place | no `locations`: opens from anywhere | no `coords`: sells to anywhere | `SHOP-ANYWHERE` |
| item without a price | costs 0 | the purchase ends in an error | `SHOP-NO-PRICE` |
| open the shop, walk away, go on buying | yes | up to 10 m from `coords` | |
| amount 0.5 | becomes 1 | sold for half the price | |
| data on the bought item | from the shop | from the client | |
| crafting time | only the client waits | | |
| ingredient with the amount 0 | what comes after it is not taken | | `CRAFT-ZERO` |
| a hook that fails | counts as a yes | counts as a yes | `HOOK-ERROR` |
| a hook that waits | the same money buys twice | the same money buys twice | `HOOK-WAIT` |
| stash opened by the server for a client | `forceOpenInventory` asks nothing | `OpenInventory` asks nothing | `STASH-OPEN` |

`recipe inventory-guard` closes the rows without a rule: it remembers where a shop was opened, refuses parts of an item, puts the shop's own data on the item, and counts the time of a recipe on the server.

A tool that is needed but not used up: `0.01` as ingredient wears a tool with durability down a little; for one without, enter it in `TOOLS` of that recipe.

Licences, grades and groups belong into the shop entry, the inventory checks them on the server:

```lua
-- server
CreateThread(function()
    exports.ox_inventory:RegisterShop('gunstore', {
        name = 'Gun store',
        groups = { police = 0 }, -- job or gang = lowest grade
        inventory = {
            { name = 'ammo-9', price = 5 },
            { name = 'WEAPON_PISTOL', price = 1500, license = 'weapon', metadata = { registered = true }, count = 10 },
            { name = 'lockpick', price = 3, currency = 'black_money', grade = 2 },
        },
        locations = { vec3(22.5, -1105.5, 29.8) },
    })
end)
```

`exports['qb-inventory']:CreateShop` replaces the shop with that name, stock included: create it once at start, not at each opening. `amount` is the stock and has to be there. It takes cash only.

## Hooks

```lua
-- server
CreateThread(function()
    exports.ox_inventory:registerHook('swapItems', function(payload)
        local target = type(payload.toSlot) == 'table' and payload.toSlot.name -- a number when the slot is empty
        return target ~= 'evidence_bag'
    end)
end)
```

- Only `false` refuses. `nil`, an error and a missing `return` let it through.
- No database and no `Wait` in it. What the hook needs, load when the player joins.
- `buyItem` and `craftItem` of ox_inventory, `ItemBought` of qb-inventory run before the money is taken; `ItemAdded` with the reason `shop-purchase` after it: do not refuse there.
- What ox_inventory hands over: `fivemforge api "ox_inventory buyItem"`. qb-inventory calls `function(shopType, purchase)` with `purchase.toId` (the player), `shop`, `item`, `amount` and `totalPrice`.

## Crafting

Look first whether everything is there, then take everything, then give. Taking one ingredient after the other and leaving at the first that is missing loses the rest (`check`: `TAKE-HALF`). The server notes when a craft started and hands over when its time is up; a result the client reports is a wish. `new crafting` does both.

## Faults in shipped scripts

Seen in the current code of official repositories. Do not copy them, and look for them on a server that runs them:

| Event | Fault |
|---|---|
| `qb-crafting:server:addCraftingTable` | gives any item the client names |
| `qb-shops:server:PaySlip` | pays 500 for each delivery the client says it made |
| `qb-shops:server:RestockShopItems` | pays 500 near a shop, as often as it is called |
| `qb-inventory:server:openVending` | opens the machine at the place the client says |
| the purchase of `qb-vehicleshop` | writes the car first and ignores whether the money was taken |

## Done when

- `fivemforge test` has a spec for: too little money, count 0, -1, 0.5 and 1000, a thing the shop does not sell, a customer who is far away, the same request ten times at once, two customers for the last piece, a full bag.
- `fivemforge check` is silent about the rules above.
- In the game: buy, reconnect, and the goods are still there.
