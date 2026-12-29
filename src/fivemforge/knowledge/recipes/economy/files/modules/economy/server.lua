-- The book: what each activity paid out and took in. Reward.give and Reward.take report here.
--   Economy.pot()                  what the taxes brought
--   Economy.spend(500, 'roads')    takes it from the pot; false when it does not hold that much
Economy = {}

local config <const> = Config.Economy
local SAVE_MS <const> = 60000

local day ---@type string
local book = {} ---@type table<string, { out: integer, into: integer, times: integer }> today
local earned = {} ---@type table<string, { sum: integer, till: integer, told: boolean? }> by character and activity
local dirty = false

local function save()
    if dirty then SetResourceKvp('book:' .. day, json.encode(book)) end
    dirty = false
end

---@param date string
---@return table
local function read(date) return json.decode(GetResourceKvpString('book:' .. date) or '{}') or {} end

---@param reason string
---@return { out: integer, into: integer, times: integer }
local function line(reason)
    local today = os.date('%Y-%m-%d') --[[@as string]]
    if day ~= today then
        if day then save() end
        day, book = today, read(today)
        DeleteResourceKvp('book:' .. os.date('%Y-%m-%d', os.time() - config.days * 86400))
    end
    book[reason] = book[reason] or { out = 0, into = 0, times = 0 }
    dirty = true
    return book[reason]
end

---@return integer
function Economy.pot() return GetResourceKvpInt('pot') end

---@param amount integer
---@param reason string
---@return boolean
function Economy.spend(amount, reason)
    if amount < 1 or Economy.pot() < amount then return false end
    SetResourceKvpInt('pot', Economy.pot() - amount)
    local entry = line(reason)
    entry.out, entry.times = entry.out + amount, entry.times + 1
    return true
end

---What is left of the limit for this hour.
---@param src integer
---@param amount integer
---@param reason string
---@return integer
local function limited(src, amount, reason)
    local most = config.hourly[reason]
    if not most then return amount end
    local key = ('%s:%s'):format(Framework.charId(src), reason)
    local mine = earned[key]
    if not mine or mine.till < os.time() then
        mine = { sum = 0, till = os.time() + 3600 }
        earned[key] = mine
    end
    amount = math.min(amount, most - mine.sum)
    mine.sum = mine.sum + amount
    if mine.sum >= most and not mine.told then
        mine.told = true
        TriggerClientEvent('ox_lib:notify', src, { description = locale('economy_limit'), type = 'inform' })
    end
    return amount
end

Reward.adjust(function(src, _, amount, reason)
    amount = limited(src, amount, reason)
    local tax = config.untaxed[reason] and 0 or amount * config.tax // 100
    if tax > 0 then SetResourceKvpInt('pot', Economy.pot() + tax) end
    local entry = line(reason)
    entry.out, entry.times = entry.out + amount - tax, entry.times + 1
    return amount - tax
end)

Reward.onTake(function(_, _, amount, reason)
    local entry = line(reason)
    entry.into, entry.times = entry.into + amount, entry.times + 1
end)

---@param days integer
---@return table
local function window(days)
    line('') -- turns the page at midnight
    book[''] = nil
    local sums = {}
    for back = 0, days - 1 do
        for reason, entry in pairs(back == 0 and book or read(os.date('%Y-%m-%d', os.time() - back * 86400) --[[@as string]])) do
            local sum = sums[reason] or { out = 0, into = 0, times = 0 }
            sums[reason] = sum
            for field, value in pairs(entry) do sum[field] = sum[field] + value end
        end
    end
    local rows, most = {}, 1
    for reason, sum in pairs(sums) do
        rows[#rows + 1] = { title = reason, sum = sum, id = reason, button = false }
        most = math.max(most, sum.out, sum.into)
    end
    table.sort(rows, function(a, b) return a.sum.out > b.sum.out end)
    for _, row in ipairs(rows) do
        local sum = row.sum
        row.text = locale('economy_row', lib.math.groupdigits(sum.out), lib.math.groupdigits(sum.into), sum.times)
        row.plate, row.bar, row.sum = ('$%s'):format(lib.math.groupdigits(sum.out - sum.into)), sum.out / most, nil
    end
    return {
        title = locale('economy_title'), text = locale('economy_pot', lib.math.groupdigits(Economy.pot())), rows = rows, empty = locale('economy_empty'),
        tab = tostring(days), tabs = { { id = '1', label = locale('economy_today') }, { id = '7', label = locale('economy_week') } },
    }
end

RegisterCommand(config.command, function(src)
    if src == 0 then
        for _, row in ipairs(window(1).rows) do print(('%s: %s'):format(row.title, row.text)) end
        return
    end
    Menu.show(src, window(1), function(_, picked) return window(tonumber(picked) --[[@as integer]]) end)
end, true)

CreateThread(function()
    while true do
        Wait(SAVE_MS)
        save()
        for key, mine in pairs(earned) do
            if mine.till < os.time() then earned[key] = nil end
        end
    end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() then save() end
end)
