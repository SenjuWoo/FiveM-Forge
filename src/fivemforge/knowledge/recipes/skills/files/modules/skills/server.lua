-- Levels that grow by doing things.
--   Skills.level(src, 'fishing')       0 to Config.Skills.highest
--   Skills.add(src, 'fishing', 20)     points, for example from a quest
-- In configs of other modules: needs = { skill = { fishing = 3 } } and reward = { xp = { fishing = 50 } }
Skills = {}

local KEY <const> = 'skills:'
local list <const> = Config.Skills.list
local points = {} ---@type table<string, table<string, integer>> points by character

---@param src integer
---@return table<string, integer>? mine
---@return string? id
local function of(src)
    local id = Framework.charId(src)
    if not id then return nil end
    if not points[id] then points[id] = json.decode(GetResourceKvpString(KEY .. id) or '{}') or {} end
    return points[id], id
end

---@param all integer
---@return integer level
---@return integer have points towards the next level
---@return integer need 0 on the highest level
local function split(all)
    local level, need = 0, Config.Skills.first
    while level < Config.Skills.highest and all >= math.floor(need) do
        all = all - math.floor(need)
        level = level + 1
        need = need * Config.Skills.growth
    end
    return level, all, level < Config.Skills.highest and math.floor(need) or 0
end

---@param src integer
---@param name string
---@return integer
function Skills.level(src, name)
    local mine = of(src)
    return mine and (split(mine[name] or 0)) or 0
end

---@param src integer
---@param name string
---@param amount integer
function Skills.add(src, name, amount)
    local mine, id = of(src)
    if not mine or not list[name] or amount <= 0 then return end

    local before = split(mine[name] or 0)
    mine[name] = (mine[name] or 0) + math.floor(amount)
    SetResourceKvp(KEY .. id, json.encode(mine))
    local level = split(mine[name])
    if level > before then
        TriggerClientEvent('ox_lib:notify', src, { description = locale('skills_up', locale(list[name].label), level), type = 'success' })
    end
end

Activity.on(function(src, kind, amount)
    for name, skill in pairs(list) do
        if skill.activity == kind then Skills.add(src, name, (skill.points or 1) * amount) end
    end
end)

if Can then
    Can.rule('skill', function(src, wanted)
        for name, level in pairs(wanted) do
            if Skills.level(src, name) < level then return false, ('%s %d'):format(locale(list[name] and list[name].label or name), level) end
        end
        return true
    end, 'can_skill')
end

if Reward then
    Reward.kind('xp', function(src, value)
        local text = {}
        for name, amount in pairs(value) do
            Skills.add(src, name, amount)
            if list[name] then text[#text + 1] = locale('skills_points', amount, locale(list[name].label)) end
        end
        return table.concat(text, ', ')
    end)
end

---What Menu.show takes.
---@param src integer
---@return MenuData?
function Skills.window(src)
    local mine = of(src)
    if not mine then return nil end

    local rows = {}
    for name, skill in pairs(list) do
        if not skill.activity or Activity.exists(skill.activity) or mine[name] then
            local level, have, need = split(mine[name] or 0)
            rows[#rows + 1] = {
                id = name, title = locale(skill.label), plate = tostring(level), button = false,
                text = need > 0 and locale('skills_row', level, Config.Skills.highest, have, need) or locale('skills_full'),
                bar = need > 0 and have / need or 1,
            }
        end
    end
    table.sort(rows, function(a, b) return a.title < b.title end)
    return { title = locale('skills_title'), rows = rows }
end

RegisterCommand(Config.Skills.command, function(src)
    local data = src ~= 0 and Skills.window(src)
    if data then Menu.show(src, data, function() return true end) end
end, false)

AddEventHandler('playerDropped', function()
    local id = Framework.charId(source)
    if id then points[id] = nil end
end)
