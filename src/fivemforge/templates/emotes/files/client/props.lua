-- Every client hangs the props into the hands of the players near it. The objects exist only on that client: they need no
-- network id, work with every sv_entityLockdown, and nothing is left behind when a player leaves.
local STATE = '{{ident}}'

local props = {} ---@type table<string, table> by emote
for _, emote in ipairs(Config.Emotes) do props[emote.id] = emote.prop end

local held = {} ---@type table<integer, { id: string, ped: integer, object: integer }> by server id

---@param player integer server id
local function drop(player)
    if DoesEntityExist(held[player].object) then DeleteEntity(held[player].object) end
    held[player] = nil
end

---@param prop table
---@param ped integer
---@return integer? object
local function attach(prop, ped)
    RequestModel(prop.model)
    local till = GetGameTimer() + 5000
    while not HasModelLoaded(prop.model) do
        if GetGameTimer() > till then return end
        Wait(0)
    end
    if not DoesEntityExist(ped) then return end

    local coords = GetEntityCoords(ped)
    local at, turn = prop.offset or vector3(0.0, 0.0, 0.0), prop.rotation or vector3(0.0, 0.0, 0.0)
    local object = CreateObjectNoOffset(prop.model, coords.x, coords.y, coords.z, false, false, false)
    SetModelAsNoLongerNeeded(prop.model)
    SetEntityCollision(object, false, false)
    AttachEntityToEntity(object, ped, GetPedBoneIndex(ped, prop.bone), at.x, at.y, at.z, turn.x, turn.y, turn.z, true, true, false, true, 1, true)
    return object
end

local function update()
    local seen = {}
    for _, player in ipairs(GetActivePlayers()) do -- only players in range are in this list
        local id, ped = GetPlayerServerId(player), GetPlayerPed(player)
        local wants = Player(id).state[STATE]
        if wants and props[wants] and DoesEntityExist(ped) then
            seen[id] = true
            local has = held[id]
            if has and (has.id ~= wants or has.ped ~= ped or not DoesEntityExist(has.object)) then
                drop(id)
                has = nil
            end
            local object = not has and attach(props[wants], ped)
            if object then held[id] = { id = wants, ped = ped, object = object } end
        end
    end
    for id in pairs(held) do
        if not seen[id] then drop(id) end
    end
end

CreateThread(function()
    while true do
        update()
        Wait(500)
    end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for id in pairs(held) do drop(id) end
end)
