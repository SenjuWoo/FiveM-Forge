-- One line in the water: wait, a bite, a short game, a fish; then again, until the player stops, leaves or has no bait.
local config <const> = Config.Fishing
local fishing = {} ---@type table<integer, true>

---@param src integer
---@param key string
---@param kind string
---@param value string?
local function tell(src, key, kind, value) TriggerClientEvent('ox_lib:notify', src, { description = locale(key, value), type = kind }) end

---@param src integer
---@return table?
local function placeOf(src)
    local here = GetEntityCoords(GetPlayerPed(src))
    if GetPlayerRoutingBucket(src) ~= 0 then return nil end
    for _, place in ipairs(config.places) do
        if #(here.xy - place.coords.xy) <= place.radius then return place end
    end
    return nil
end

---@param src integer
---@param place table
---@return table
local function bite(src, place)
    local list, all = {}, 0
    for _, entry in ipairs(config.fish[place.fish]) do
        if Can.check(src, entry.needs) then
            list[#list + 1] = entry
            all = all + entry.chance
        end
    end
    local at = math.random() * all
    for _, entry in ipairs(list) do
        at = at - entry.chance
        if at < 0 then return entry.reward end
    end
    return list[#list] and list[#list].reward or {}
end

---@param src integer
---@param place table
---@return boolean goOn
local function cast(src, place)
    if Framework.itemCount(src, config.rod) < 1 then
        tell(src, 'fishing_no_rod', 'error')
        return false
    end
    if config.bait and Framework.itemCount(src, config.bait) < 1 then
        tell(src, 'fishing_no_bait', 'error')
        return false
    end
    if not Work.run(src, { seconds = math.random(config.seconds[1], config.seconds[2]), label = locale('fishing_wait'), scenario = 'WORLD_HUMAN_STAND_FISHING' }) then return false end
    if config.bait and not Framework.removeItem(src, config.bait, 1) then return false end

    if not Minigame.play(src, 'timing', config.level) then
        tell(src, 'fishing_away', 'inform')
        return true
    end
    local ok, text = Reward.give(src, bite(src, place), 'fishing')
    if not ok then
        TriggerClientEvent('ox_lib:notify', src, { description = text, type = 'error' })
        return false
    end
    tell(src, 'fishing_got', 'success', text)
    Activity.done(src, 'fishing')
    return true
end

-- The page of the game knows whether there is water in front of a player. Who lies about it still needs rod, bait, place and time.
RegisterNetEvent('{{name}}:fish', function()
    local src = source
    if fishing[src] or Work.busy(src) or not Guard.allow(src, 'fish', 1, 2) or not Framework.charId(src) then return end
    local place = placeOf(src)
    if not place then return tell(src, 'fishing_no_place', 'inform') end

    fishing[src] = true
    while fishing[src] and placeOf(src) == place and cast(src, place) do Wait(500) end
    fishing[src] = nil
end)

Framework.onUse(config.rod, function(src) TriggerClientEvent('{{name}}:fishHere', src) end)
Activity.offer('fishing')

AddEventHandler('playerDropped', function() fishing[source] = nil end)

local lists = { { items = { [config.rod] = 1, [config.bait or config.rod] = 1 } } }
for _, list in pairs(config.fish) do
    for _, entry in ipairs(list) do lists[#lists + 1] = entry.reward end
end
Reward.expect('fishing', lists)
