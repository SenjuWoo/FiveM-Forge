-- What a player gets or pays, as one table in a config.
--   local ok, text = Reward.give(src, reward, 'fishing')     text: "$75, 2x water", or why it did not work
--   local ok, why = Reward.take(src, price, 'fishing')       all of it or nothing; { cash, bank, items }
--
--   { cash = 50, bank = { 100, 200 }, items = { water = 1, fish = { 1, 3 } } }           { a, b } is a random number from a to b
--   { oneOf = { { chance = 70, cash = 50 }, { chance = 30, items = { gold_ring = 1 } } } }   one of them; bigger numbers come more often
-- Other modules add more words: Reward.kind('xp', function(src, value, reason) end)
Reward = {}

local ACCOUNTS <const> = { 'cash', 'bank' }
local WORDS <const> = { cash = true, bank = true, items = true, oneOf = true, chance = true }

local kinds = {} ---@type table<string, fun(src: integer, value: any, reason: string): string?>
local adjusters = {} ---@type (fun(src: integer, account: string, amount: integer, reason: string): integer)[]
local takers = {} ---@type fun(src: integer, account: string, amount: integer, reason: string)[]
local told = {} ---@type table<string, true>

---A new word for rewards. fn may return a text such as "20 points" for the player.
---@param word string
---@param fn fun(src: integer, value: any, reason: string): string?
function Reward.kind(word, fn) kinds[word] = fn end

---Lets fn change every amount of money that is paid out: taxes, limits, statistics.
---@param fn fun(src: integer, account: string, amount: integer, reason: string): integer
function Reward.adjust(fn) adjusters[#adjusters + 1] = fn end

---@param fn fun(src: integer, account: string, amount: integer, reason: string)
function Reward.onTake(fn) takers[#takers + 1] = fn end

---@param value integer|integer[]|nil
---@return integer
local function number(value)
    if type(value) == 'table' then return math.random(value[1], value[2]) end
    return value or 0
end

---@param list table[]
---@return table
local function pick(list)
    local all = 0
    for _, entry in ipairs(list) do all = all + (entry.chance or 1) end
    local at = math.random() * all
    for _, entry in ipairs(list) do
        at = at - (entry.chance or 1)
        if at < 0 then return entry end
    end
    return list[#list]
end

---@param reward table
---@param out { cash: integer, bank: integer, items: table<string, integer>, more: table<string, any> }
local function add(reward, out)
    for _, account in ipairs(ACCOUNTS) do out[account] = out[account] + number(reward[account]) end
    for item, count in pairs(reward.items or {}) do out.items[item] = (out.items[item] or 0) + number(count) end
    for word, value in pairs(reward) do
        if not WORDS[word] then out.more[word] = value end
    end
    if reward.oneOf then add(pick(reward.oneOf), out) end
    return out
end

---@param src integer
---@param items table<string, integer>
---@return boolean
local function hand(src, items)
    local given = {}
    for item, count in pairs(items) do
        if count > 0 and not Framework.addItem(src, item, count) then
            for back, much in pairs(given) do Framework.removeItem(src, back, much) end
            return false
        end
        given[item] = count > 0 and count or nil
    end
    return true
end

---@param src integer
---@param reward table?
---@param reason string goes into the logs of the framework
---@return boolean ok false: the player has no room or is gone, and got nothing
---@return string text what it was, or why not
function Reward.give(src, reward, reason)
    if not reward then return true, '' end
    local all = add(reward, { cash = 0, bank = 0, items = {}, more = {} })
    if not Framework.charId(src) or not hand(src, all.items) then return false, locale('reward_no_room') end

    local text = {}
    for _, account in ipairs(ACCOUNTS) do
        local amount = all[account]
        if amount > 0 then
            for _, fn in ipairs(adjusters) do amount = math.max(0, math.floor(fn(src, account, amount, reason))) end
            if amount > 0 and Framework.addMoney(src, account, amount, reason) then text[#text + 1] = ('$%d'):format(amount) end
        end
    end
    for item, count in pairs(all.items) do
        if count > 0 then text[#text + 1] = ('%dx %s'):format(count, (item:gsub('_', ' '))) end
    end
    for word, value in pairs(all.more) do
        if kinds[word] then
            text[#text + 1] = kinds[word](src, value, reason)
        elseif not told[word] then
            told[word] = true
            print(('^3a reward for %s holds %q, and no module knows that word: it was left out^7'):format(reason, word))
        end
    end
    return true, table.concat(text, ', ')
end

---@param src integer
---@param price { cash: integer?, bank: integer?, items: table<string, integer>? }?
---@param reason string
---@return boolean ok
---@return string? why
function Reward.take(src, price, reason)
    price = price or {}
    for item, count in pairs(price.items or {}) do
        if Framework.itemCount(src, item) < count then return false, ('%s %dx %s'):format(locale('reward_cannot_pay'), count, (item:gsub('_', ' '))) end
    end

    local paid = {}
    for _, account in ipairs(ACCOUNTS) do
        local amount = price[account] or 0
        if amount > 0 then
            if not Framework.removeMoney(src, account, amount, reason) then
                for back, much in pairs(paid) do Framework.addMoney(src, back, much, reason .. ' refund') end
                return false, ('%s $%d'):format(locale('reward_cannot_pay'), amount)
            end
            paid[account] = amount
        end
    end

    local taken = {}
    for item, count in pairs(price.items or {}) do
        if not Framework.removeItem(src, item, count) then -- used or dropped meanwhile
            for back, much in pairs(taken) do Framework.returnItem(src, back, much) end
            for back, much in pairs(paid) do Framework.addMoney(src, back, much, reason .. ' refund') end
            return false, locale('reward_cannot_pay')
        end
        taken[item] = count
    end
    for account, amount in pairs(paid) do
        for _, fn in ipairs(takers) do fn(src, account, amount, reason) end
    end
    return true
end

---Gives back what Reward.take took, when the step after it failed.
---@param src integer
---@param price { cash: integer?, bank: integer?, items: table<string, integer>? }?
---@param reason string
function Reward.refund(src, price, reason)
    for _, account in ipairs(ACCOUNTS) do
        local amount = price and price[account] or 0
        if amount > 0 then Framework.addMoney(src, account, amount, reason .. ' refund') end
    end
    for item, count in pairs(price and price.items or {}) do Framework.returnItem(src, item, count) end
end

---Names items of a config that the inventory of this server does not have: the owner reads it at the start, before a player does.
---@param where string
---@param lists table[] rewards, prices or { item = count } tables
function Reward.expect(where, lists)
    CreateThread(function()
        Wait(5000)
        local missing = {}
        local function look(list)
            for item in pairs(list.items or {}) do
                if not Framework.itemKnown(item) then missing[item] = true end
            end
            for _, entry in ipairs(list.oneOf or {}) do look(entry) end
        end
        for _, list in pairs(lists) do look(list) end
        local names = {}
        for item in pairs(missing) do names[#names + 1] = item end
        if #names == 0 then return end
        table.sort(names)
        print(('^3%s uses items that the inventory does not know: %s. Add them: fivemforge add items <this script> --server <folder>^7'):format(where, table.concat(names, ', ')))
    end)
end
