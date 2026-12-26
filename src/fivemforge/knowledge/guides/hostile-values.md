---
title: Values from clients
summary: NaN, infinity, fractions, negative and huge numbers, repeated entries, tables: what each one does to a script, and the functions that stop them
group: code
keywords: nan, not a number, infinity, math.huge, fraction, negative amount, overflow, integer wrap, tonumber, math.floor, math.min, clamp, validate input, sanitize, validation, client table, cart, duplicate entries, repeated entries, type check, schema, hostile values
runs: yes
---
A client sends any value Lua or JavaScript can make, under any registered name. `type(x) == 'number'` lets five of the seven below through.

| Value | Where it slips through | What happens |
|---|---|---|
| NaN (`0/0`) | `if n < 1 or n > balance then return end`: every comparison with NaN is false | the payment goes through and the balance itself becomes NaN. From then on every price is affordable, and it is saved |
| infinity (`1/0`) | `if n > 0` | `for i = 1, n` never ends and freezes the server; `inf - inf` is NaN |
| fraction (`0.5`) | `if rank < 1`, `slots[n]`, a price rounded down | a rank no list has, a slot nobody finds, an item for 0 |
| negative (`-5`) | `n * price`, "remove n" | paying -500 is earning 500 |
| huge (`2^62`) | whole numbers wrap: `4611686018427387904 * 4` is 0 | a free cart. As a float it becomes an error in the middle of the handler, after the first half has run |
| the same entry twice | each line of a cart is checked alone | two lines of 5 pass a stock of 5 |
| a table, or a table with more in it | `data.name .. '!'` stops the handler; `save(data)` keeps every field the client added | money taken and nothing given; `admin = true` in the database |

Habits that do not help: `tonumber(NaN)` and `math.floor(NaN)` are still NaN. Clamping depends on the order: `math.max(1, math.min(n, 10))` makes 1 out of NaN, `math.min(10, math.max(n, 1))` makes 10.

## One function per kind

Copy the ones you need. Each returns a clean value or nil, never an error, so one `if not` is enough. `Guard.int` in `fivemforge guide security` is the first of them under another name: keep one.

```lua
-- shared
Take = {}

--- A whole number from min to max. 5.0 counts as 5, because JavaScript and msgpack may send it that way.
function Take.whole(value, min, max)
    if math.type(value) == 'float' then value = math.tointeger(value) end
    if math.type(value) ~= 'integer' or value < min or value > max then return nil end
    return value
end

--- Any number from min to max. Written as "is inside", not as "is not outside": NaN is neither.
function Take.number(value, min, max)
    if type(value) == 'number' and value >= min and value <= max then return value end
end

--- One of the keys of a table that the server owns.
function Take.key(value, known)
    if type(value) == 'string' and known[value] ~= nil then return value end
end

--- Text of min to max characters, without line breaks and other control characters, ends trimmed.
function Take.text(value, min, max)
    if type(value) ~= 'string' or #value > max * 4 then return nil end
    value = value:gsub('%c', ' '):match('^%s*(.-)%s*$')
    local length = utf8.len(value) -- nil when it is no valid UTF-8
    if length and length >= min and length <= max then return value end
end

--- A place on the map. Whether the player stands there is another question: ask the server for the position of the ped.
function Take.point(value)
    local kind = type(value)
    if kind ~= 'vector3' and kind ~= 'vector4' and kind ~= 'table' then return nil end
    local x, y, z = Take.number(value.x, -10000, 10000), Take.number(value.y, -10000, 10000), Take.number(value.z, -500, 3000)
    if x and y and z then return vector3(x, y, z) end
end

--- A list of at most `most` entries. `entry` turns each raw one into a clean one; one wrong entry refuses the whole list.
function Take.list(value, most, entry)
    if type(value) ~= 'table' then return nil end
    local count, out = 0, {}
    for _ in pairs(value) do
        count = count + 1
        if count > most then return nil end
    end
    for i = 1, count do -- a gap or a name instead of a number shows up as nil here
        out[i] = entry(value[i])
        if out[i] == nil then return nil end
    end
    return out
end

--- { water = 7 } from { { item = 'water', count = 5 }, { item = 'water', count = 2 } }: limits and stock see the sum.
function Take.cart(value, most, known, max)
    local lines = Take.list(value, most, function(raw)
        if type(raw) ~= 'table' then return nil end
        local item, count = Take.key(raw.item, known), Take.whole(raw.count, 1, max)
        return item and count and { item = item, count = count } or nil
    end)
    if not lines or not lines[1] then return nil end
    local sum = {}
    for _, line in ipairs(lines) do
        sum[line.item] = (sum[line.item] or 0) + line.count
        if sum[line.item] > max then return nil end
    end
    return sum
end
```

## Guard the door first, then the handlers

If a resource or framework funnels callbacks through one net event dispatcher (`handlers[name](source, ...)`), validate every incoming argument for NaN and infinity (`v == v and math.abs(v) ~= math.huge`, recursively for tables) at that single door before dispatching. That stops NaN across every handler at once — handlers still need range checks for negative amounts, fractions and permissions.

## In a handler

Everything from the client goes through one of them before it is used, stored or sent on. A table from a client is never kept: build a new one from the fields you know.

```lua
-- server
local PRICE <const> = { water = 5, bread = 8 }
local notes = {} ---@type table<integer, { title: string, colour: integer }>

RegisterNetEvent('kiosk:order', function(cart)
    local src = source
    local order = Take.cart(cart, 10, PRICE, 20)
    if not order then return end

    local total = 0
    for item, count in pairs(order) do total = total + PRICE[item] * count end
    print(('player %d orders for %d'):format(src, total)) -- here: distance, then take the money, then give
end)

RegisterNetEvent('kiosk:note', function(data)
    local src = source
    if type(data) ~= 'table' then return end
    local note = { title = Take.text(data.title, 1, 40), colour = Take.whole(data.colour, 0, 12) }
    if not note.title or not note.colour then return end
    notes[src] = note
end)

AddEventHandler('playerDropped', function() notes[source] = nil end)
```

## The last line of defence

One function changes a balance, and every payment passes through it. It refuses what is no whole positive number, whoever calls: another script with a mistake sends NaN as well as a cheater does.

```lua
-- server
local balance = {} ---@type table<string, integer>

--- Takes money. False when it is no amount or when there is not enough; nothing has changed then.
function TakeMoney(owner, amount)
    amount = Take.whole(amount, 1, 100000000)
    local has = balance[owner] or 0
    if not amount or has < amount then return false end
    balance[owner] = has - amount
    return true
end
```

- `fivemforge check` says CLIENT-NAN at such a function when a way in reaches it with a number that may be NaN, CLIENT-WRAP for a product without a limit, CLIENT-LOOP for a loop the client ends. `if not (amount > 0 and amount <= has) then return false end` refuses NaN, `if amount <= 0 or amount > has then` does not. When you cannot add a function, turn the condition round.
- Ids from clients (vehicle, house, listing) are whole numbers too, and after that the question is whose they are: `WHERE id = ? AND owner = ?`. That and everything else a client may not choose: `fivemforge guide client-choices`.
- A network id from a client names any entity on the map. Check what it is (`GetEntityType`, `GetEntityModel`) and how far away before you delete, open or change it.

## Prove it

```lua
-- tests/values_spec.lua
it('survives every value', function()
    local sim = Sim.new()
    local cheater = sim:join('Cheater')
    local bad = { 0 / 0, 1 / 0, -1 / 0, 0.5, -1, 0, 2 ^ 53, math.maxinteger, true, 'x', ('x'):rep(5000), {}, { {} }, { x = 0 / 0 } }
    for _, value in ipairs(bad) do
        cheater:emit('kiosk:order', value)
        cheater:emit('kiosk:order', { { item = 'water', count = value } })
        cheater:emit('kiosk:note', { title = 'x', colour = value })
    end
    cheater:emit('kiosk:order', { { item = 'water', count = 15 }, { item = 'water', count = 15 } })
    sim:advance(1000)
    expect(sim:errors()):count(0)
end)
```

`fivemforge surface <resource> --spec` writes the first version: these values in every place of every way in, lists doubled, and a look at the balance after each call. Replace its guesses, or the calls end at the first check: `fivemforge guide testing#a-hostile-client`.
