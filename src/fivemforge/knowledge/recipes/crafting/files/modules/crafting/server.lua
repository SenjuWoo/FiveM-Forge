-- The parts are taken first, then the work is done; who stops gets them back.
local config <const> = Config.Crafting
local REACH <const> = 2.0 -- metres more than the client shows

---@param list table<string, integer>
---@return string
local function names(list)
    local out = {}
    for item, count in pairs(list) do out[#out + 1] = ('%dx %s'):format(count, (item:gsub('_', ' '))) end
    table.sort(out)
    return table.concat(out, ', ')
end

---@param src integer
---@param bench table
---@return table
local function window(src, bench)
    local rows = {}
    for i, recipe in ipairs(config.recipes[bench.id] or {}) do
        local most = config.most
        for item, count in pairs(recipe.from) do most = math.min(most, Framework.itemCount(src, item) // count) end
        local ok, why = Can.check(src, recipe.needs)
        rows[i] = {
            id = recipe.id, title = locale(recipe.label), text = locale('crafting_text', names(recipe.from)), button = locale('crafting_make'),
            off = not ok and why or most < 1 and locale('reward_cannot_pay') or nil, ask = most > 1 and { max = most } or nil,
        }
    end
    return { title = locale(bench.label):gsub('^%l', string.upper), rows = rows }
end

---@param src integer
---@param bench table
---@param id string
---@param count integer
---@return string? text
---@return boolean? good
local function make(src, bench, id, count)
    local recipe
    for _, entry in ipairs(config.recipes[bench.id]) do
        if entry.id == id then recipe = entry end
    end
    local ok, why = Can.check(src, recipe.needs)
    if not ok then return why, false end
    for done = 1, count do
        local price = { items = recipe.from }
        ok, why = Reward.take(src, price, 'crafting')
        if not ok then return why, false end
        ok = Work.run(src, { seconds = recipe.seconds, label = locale(recipe.label), coords = bench.coords, distance = bench.radius + REACH, anim = config.anim, game = recipe.game })
        if ok then ok, why = Reward.give(src, recipe.gives, 'crafting') end
        if not ok then
            Reward.refund(src, price, 'crafting')
            return why, false
        end
        Activity.done(src, 'crafting')
        if done == count then return locale('crafting_made', ('%dx %s'):format(count, locale(recipe.label))), true end
    end
end

RegisterNetEvent('{{name}}:bench', function(index)
    local src = source
    local bench = type(index) == 'number' and config.benches[index]
    if not bench or Work.busy(src) or not Guard.allow(src, 'bench', 1, 3) or not Framework.charId(src) or not Guard.near(src, bench.coords, bench.radius + REACH) then return end
    Menu.show(src, window(src, bench), function(_, id, count)
        Menu.close(src)
        local text, good = make(src, bench, id --[[@as string]], count or 1)
        if text and text ~= '' then TriggerClientEvent('ox_lib:notify', src, { description = text, type = good and 'success' or 'error' }) end
    end, { coords = bench.coords, distance = bench.radius + REACH })
end)

Activity.offer('crafting')
local lists = {}
for _, recipes in pairs(config.recipes) do
    for _, recipe in ipairs(recipes) do
        lists[#lists + 1] = recipe.gives
        lists[#lists + 1] = { items = recipe.from }
    end
end
Reward.expect('crafting', lists)
