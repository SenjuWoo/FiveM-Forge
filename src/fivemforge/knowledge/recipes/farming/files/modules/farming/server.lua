-- Beds remember what grows in them by the clock of the server's computer, so nothing has to run while they grow.
local config <const> = Config.Farming
local DAY <const> = 24 * 3600

---@class Bed
---@field seed string
---@field owner string
---@field grown integer seconds of growth until `at`
---@field at integer when it was watered last, 0: never
---@field ripe integer? since when it is ripe

local beds = {} ---@type table<integer, Bed?>
local busy = {} ---@type table<integer, true>

---@param index integer
---@return string
local function key(index) return ('bed:%d'):format(index) end

---@param bed Bed
---@return number share 0 to 1
---@return integer wet seconds of water left
local function growth(bed)
    local need, wet = config.harvest[bed.seed].minutes * 60, config.wet * 60
    if bed.at == 0 then return bed.grown / need, 0 end
    local passed = math.max(0, os.time() - bed.at) -- the clock of a computer can be set back
    return math.min(1, (bed.grown + math.min(passed, wet)) / need), math.max(0, wet - passed)
end

---Everybody sees the plant in one of four sizes.
---@param index integer
local function publish(index)
    local bed = beds[index]
    local share = bed and growth(bed) or 0
    local state = bed and { seed = bed.seed, size = share >= 1 and 4 or 1 + math.floor(share * 3) } or nil
    local before = GlobalState['{{ident}}_' .. key(index)]
    if (before and before.seed) ~= (state and state.seed) or (before and before.size) ~= (state and state.size) then
        GlobalState['{{ident}}_' .. key(index)] = state
    end
end

---@param index integer
local function save(index)
    if beds[index] then SetResourceKvp(key(index), json.encode(beds[index])) else DeleteResourceKvp(key(index)) end
    publish(index)
end

---@param src integer
---@param index integer
---@return table
local function window(src, index)
    local bed, rows = beds[index], {}
    if not bed then
        for seed, plant in pairs(config.plants) do
            local have = Framework.itemCount(src, seed)
            if have > 0 then rows[#rows + 1] = { id = seed, title = locale(plant.label), text = locale('farming_have', have), button = locale('farming_plant') } end
        end
        table.sort(rows, function(a, b) return a.title < b.title end)
        return { title = locale('farming_blip'), text = locale('farming_empty'), rows = rows, empty = locale('farming_no_seed') }
    end

    local share, wet = growth(bed)
    local mine = not config.owner or bed.owner == Framework.charId(src) or bed.ripe ~= nil and os.time() - bed.ripe > DAY
    if share >= 1 then
        rows[1] = { id = 'harvest', button = locale('farming_harvest'), tone = 'go', off = not mine and locale('farming_theirs') or nil }
    else
        local can = not config.can or Framework.itemCount(src, config.can) > 0
        local why = wet > 60 and locale('farming_wet', wet // 60) or not can and locale('farming_can', (config.can:gsub('_', ' '))) or nil
        rows[1] = { id = 'water', title = locale('farming_water'), button = locale('farming_water'), off = why }
        if mine then rows[2] = { id = 'pull', button = locale('farming_pull'), tone = 'stop' } end
    end
    return {
        title = locale(config.plants[bed.seed].label), rows = rows,
        text = locale('farming_grows', math.floor(share * 100)) .. (wet == 0 and share < 1 and '. ' .. locale('farming_dry') or ''),
    }
end

---@param src integer
---@param index integer
---@param picked string
---@return string? text
---@return boolean? good
local function act(src, index, picked)
    local ok, why = Can.check(src, config.needs)
    if not ok then return why, false end
    local bed = beds[index]
    local seed = not bed and config.plants[picked] and picked or nil
    if not seed and (not bed or picked ~= 'water' and picked ~= 'harvest' and picked ~= 'pull') then return end
    local label = locale(seed and 'farming_plant' or picked == 'water' and 'farming_water' or picked == 'pull' and 'farming_pull' or 'farming_harvest')
    if not Work.run(src, { seconds = config.seconds, label = label, coords = config.beds[index], distance = config.radius + 2.0, scenario = 'WORLD_HUMAN_GARDENER_PLANT' }) then return end
    if beds[index] ~= bed then return end

    if seed then
        if not Framework.removeItem(src, seed, 1) then return end
        beds[index] = { seed = seed, owner = Framework.charId(src), grown = 0, at = 0 } -- dry until it is watered
        save(index)
        return
    end
    if picked == 'water' then
        bed.grown = math.floor(growth(bed) * config.harvest[bed.seed].minutes * 60)
        bed.at = os.time()
    elseif picked == 'harvest' then
        local good, text = Reward.give(src, config.harvest[bed.seed].reward, 'farming')
        if not good then return text, false end
        beds[index] = nil
        save(index)
        Activity.done(src, 'farming')
        return text, true
    else
        beds[index] = nil
    end
    save(index)
end

RegisterNetEvent('{{name}}:bed', function(index)
    local src = source
    local at = type(index) == 'number' and config.beds[index]
    if not at or not Guard.allow(src, 'bed', 2, 4) or not Framework.charId(src) or not Guard.near(src, at, config.radius + 2.0) then return end
    Menu.show(src, window(src, index), function(_, picked)
        if busy[index] then return true end
        busy[index] = true
        Menu.close(src) -- the animation is worth seeing
        local done, text, good = pcall(act, src, index, picked)
        busy[index] = nil
        if not done then print(('^1%s^7'):format(text)) return end
        if text then TriggerClientEvent('ox_lib:notify', src, { description = text, type = good and 'success' or 'error' }) end
    end, { coords = at, distance = config.radius + 2.0 })
end)

for index in ipairs(config.beds) do
    local bed = json.decode(GetResourceKvpString(key(index)) or 'null')
    beds[index] = bed and config.harvest[bed.seed] and bed or nil
    publish(index)
end

CreateThread(function()
    while true do
        Wait(30000)
        for index, bed in pairs(beds) do
            if not bed.ripe and growth(bed) >= 1 then
                bed.ripe = os.time()
                save(index)
            end
            publish(index)
        end
    end
end)

Activity.offer('farming')
local lists = { { items = config.can and { [config.can] = 1 } or {} } }
for seed, harvest in pairs(config.harvest) do
    lists[#lists + 1] = harvest.reward
    lists[#lists + 1] = { items = { [seed] = 1 } }
end
Reward.expect('farming', lists)
