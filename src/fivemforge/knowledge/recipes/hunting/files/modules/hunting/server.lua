-- Animals exist only while somebody is in an area. The server does not know the ground, so a player who is there names a free spot,
-- and the server accepts only one inside the area.
local config <const> = Config.Hunting
local LOOK_MS <const> = 2000

local animals = {} ---@type table<integer, { ped: integer, area: table, kind: table, dead: vector3?, till: integer?, busy: boolean? }>
local count = 0

---@param area table
---@return integer[]
local function hunters(area)
    local list = {}
    for _, player in ipairs(GetPlayers()) do
        local src = tonumber(player) --[[@as integer]]
        local ped = GetPlayerPed(src)
        if ped ~= 0 and GetPlayerRoutingBucket(src) == 0 and #(GetEntityCoords(ped).xy - area.coords.xy) < area.radius + 60.0 then list[#list + 1] = src end
    end
    return list
end

---@return table
local function anyAnimal()
    local all = 0
    for _, kind in ipairs(config.animals) do all = all + kind.chance end
    local at = math.random() * all
    for _, kind in ipairs(config.animals) do
        at = at - kind.chance
        if at < 0 then return kind end
    end
    return config.animals[1]
end

---@param area table
---@param src integer
local function bring(area, src)
    local ok, spot = pcall(lib.callback.await, '{{name}}:huntSpot', src, area.coords, area.radius)
    if not ok or type(spot) ~= 'vector3' or not (#(spot.xy - area.coords.xy) <= area.radius and math.abs(spot.z - area.coords.z) <= 150.0) then return end -- this way round NaN fails too
    local kind = anyAnimal()
    local ped = Peds.make(kind.model, vector4(spot.x, spot.y, spot.z, math.random(0, 359) + 0.0), { kind = 'wander' })
    if not ped then return end
    count = count + 1
    animals[count] = { ped = ped, area = area, kind = kind }
end

---Tells every player, also one who joins later, where a dead animal lies.
local function publish()
    local list = {}
    for id, animal in pairs(animals) do list[#list + 1] = animal.dead and { id = id, coords = animal.dead } or nil end
    GlobalState['{{ident}}_hunt'] = list
end

---@param id integer
---@return boolean seen whether players could see it lie there
local function gone(id)
    local animal = animals[id]
    animals[id] = nil
    Peds.remove(animal.ped)
    return animal.dead ~= nil
end

CreateThread(function()
    local next = {}
    while true do
        Wait(LOOK_MS)
        local now, changed = GetGameTimer(), false
        for _, area in ipairs(config.areas) do
            local there, living = hunters(area), 0
            for id, animal in pairs(animals) do
                if animal.area == area then
                    if not DoesEntityExist(animal.ped) or #there == 0 or animal.till and now > animal.till then
                        changed = gone(id) or changed
                    elseif not animal.dead and not Peds.alive(animal.ped) then
                        animal.dead, animal.till = GetEntityCoords(animal.ped), now + 5 * 60000
                        changed = true
                    elseif not animal.dead then
                        living = living + 1
                    end
                end
            end
            if #there > 0 and living < config.most and now >= (next[area] or 0) then
                next[area] = now + config.every * 1000
                bring(area, there[math.random(#there)])
            end
        end
        if changed then publish() end
    end
end)

RegisterNetEvent('{{name}}:huntSkin', function(id)
    local src = source
    local animal = animals[id]
    if not animal or not animal.dead or animal.busy or not Guard.allow(src, 'skin', 1, 2) or not Guard.near(src, animal.dead, 3.5) then return end
    if config.knife and Framework.itemCount(src, config.knife) < 1 then
        return TriggerClientEvent('ox_lib:notify', src, { description = locale('hunting_tool', (config.knife:gsub('_', ' '))), type = 'error' })
    end
    local ok, text = Can.check(src, config.needs)
    if ok then
        animal.busy = true
        ok = Work.run(src, { seconds = config.seconds, label = locale('hunting_skin'), coords = animal.dead, distance = 3.5, scenario = 'CODE_HUMAN_MEDIC_KNEEL' })
        if ok and animals[id] == animal then ok, text = Reward.give(src, animal.kind.reward, 'hunting') end
        animal.busy = nil
    end
    if ok and animals[id] == animal then
        gone(id)
        publish()
        Activity.done(src, 'hunting')
        TriggerClientEvent('ox_lib:notify', src, { description = locale('hunting_got', text), type = 'success' })
    elseif text and text ~= '' then
        TriggerClientEvent('ox_lib:notify', src, { description = text, type = 'error' })
    end
end)

Activity.offer('hunting')
local lists = { { items = config.knife and { [config.knife] = 1 } or {} } }
for _, kind in ipairs(config.animals) do lists[#lists + 1] = kind.reward end
Reward.expect('hunting', lists)
