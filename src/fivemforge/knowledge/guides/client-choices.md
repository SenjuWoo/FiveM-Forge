---
title: What a client may choose
summary: Rows, prices, places, keys of a cooldown, names of a storage, whole tables, two requests at once: the holes behind values that look fine, and the form that holds
group: code
keywords: row of another player, someone else's id, cooldown bypass, cooldown key, client coords, distance to client position, price from client, plate, trunk, glovebox, stash owner, locker, double payout, race condition, pays twice, await, client table saved, tattoo price, fake job spot, search again, dumpster
runs: yes
---
`fivemforge guide hostile-values` stops values that are broken. This page is about values that are fine in themselves and still not the client's to choose. `fivemforge check` names each case with the rule in the first column; `fivemforge check --explain CLIENT-ROW` says more about one.

| Rule | The code does | What a player makes of it | The form that holds |
|---|---|---|---|
| CLIENT-PRICE | `pay(src, data.price)`, `if price <= 0 then return true end` | sends 0 | the client names the goods, the server looks the price up |
| CLIENT-ROW | `UPDATE ... WHERE id = ?` with an id from the client | counts through all ids | `AND owner = ?` with the sender's own identifier, or an ownership check before it |
| CLIENT-SPOT | measures from the ped to a position in the message | names the position he stands on | the client sends the name of a place, the server has the position |
| CLIENT-KEY | `done[key]` with a key made from the message | a metre further, or `'01'` for `1`, is not done yet | the key is the player, or the name of an entry the server found |
| CLIENT-CART | checks one line of a list at a time | sends the last piece twice | add up per item first |
| CLIENT-FRACTION | uses a number as slot, rank or index | 7.5 is a slot nobody finds, `ranks[0.5] or ranks[#ranks]` is the boss | `math.type(n) == 'integer'`, and the lowest entry as the fallback |
| CLIENT-SAVED | `json.encode(data)` into the database | adds the turbo that costs 50,000 | copy the fields you know, one by one |
| CLIENT-PLATE | `'trunk_' .. plate`, or a state of the vehicle in the name | changes the plate and opens somebody else's trunk | note the plate on the server when the vehicle is made |
| STASH-OWNER | `RegisterStash('locker_' .. id, ...)` without an owner | opens it by name | give the owner, or groups |
| WAIT-TWICE | looks, waits for the database, then marks | asks twice at once and is paid twice | mark first, or let one `UPDATE` do both |

NaN, wrapped products and endless loops (CLIENT-NAN, CLIENT-WRAP, CLIENT-LOOP) are in `hostile-values`. When many ways lead to one function that takes the money, `check` reports that function once, with the ways: repair it there, and all of them hold.

## Places, keys and prices come from a list of the server

The client says which bin. Everything else is looked up, and the cooldown hangs on what was found.

```lua
-- server
local BIN <const> = {
    market = { at = vector3(28.6, -1339.1, 29.5), item = 'bottle', most = 3 },
    pier = { at = vector3(-1604.9, -1029.3, 13.0), item = 'can', most = 5 },
}
local emptied = {} ---@type table<string, integer>

lib.callback.register('bins:search', function(src, name)
    local bin = BIN[name]
    if not bin or #(GetEntityCoords(GetPlayerPed(src)) - bin.at) > 2.5 then return false end
    if (emptied[name] or 0) > os.time() then return false end
    emptied[name] = os.time() + 1800 -- before anything that waits
    return exports.ox_inventory:AddItem(src, bin.item, math.random(bin.most))
end)
```

- A number that comes as text is converted in the first line, and only the converted value is used from there on: `id = math.tointeger(tonumber(id))`. A look at `doors[tonumber(id)]` with the cooldown under `id` gives one door many keys.
- When the world decides where something lies (any bin on the map), the cooldown belongs to the player, not to the position.
- The way from A to B is paid only when the server drew A and B, or measured the ped at both ends, and with a time that such a way takes at least.

## Whose row it is

```lua
-- server
RegisterNetEvent('notes:rename', function(id, title)
    local src = source
    local owner = GetPlayerIdentifierByType(src, 'license')
    if math.type(id) ~= 'integer' or type(title) ~= 'string' or #title > 40 then return end
    if MySQL.update.await('UPDATE notes SET title = ? WHERE id = ? AND owner = ?', { title, id, owner }) == 1 then
        TriggerClientEvent('notes:renamed', src, id, title)
    end
end)
```

That a row was found, or that the menu only shows the own ones, says nothing about the sender.

## Paid once

Between a look at the row and the mark on it, a second request sees the old state. Let the statement that marks also check, and pay only when it changed a row.

```lua
-- server
local function refund(id)
    if MySQL.update.await("UPDATE orders SET status = 'refunded' WHERE id = ? AND status = 'paid'", { id }) ~= 1 then return false end
    local order = MySQL.single.await('SELECT owner, total FROM orders WHERE id = ?', { id })
    return exports.bank:AddMoney(order.owner, order.total)
end
exports('Refund', refund)
```

For something that lives in memory: `if busy[src] then return end busy[src] = true`, and only then the first call that waits. A callback to the client waits as well, for as long as the client likes.

## Asked again at every move

An inventory, a boss menu or a storage that asks for the right only when it opens can be used after the player was fired, walked away or was cuffed. No rule finds that, because remembering who opened what is right in itself. Ask again in the handler that moves the item or the money, with the same function that decides about opening.

## Prove it

`fivemforge surface <resource>` shows these findings with the way they belong to and what is worth sending. `--spec` writes the calls down: NaN, infinity, fractions, huge numbers and doubled entries in every place of a good call, as a new player each time. A balance that is no number any more, a script error, or a gain above that of the good call fails the test.
