Character = {}

local current ---@type table? the character of this player, as the server described it

---@param gender 'male'|'female'
function Character.setModel(gender)
    local model = Config.Models[gender]
    if GetEntityModel(PlayerPedId()) == model then return end

    lib.requestModel(model)
    SetPlayerModel(PlayerId(), model)
    SetModelAsNoLongerNeeded(model)
    SetPedDefaultComponentVariation(PlayerPedId())
end

---Puts the ped somewhere and waits until there is ground below it.
---@param at vector4
function Character.place(at)
    local ped = PlayerPedId()
    RequestCollisionAtCoord(at.x, at.y, at.z)
    SetEntityCoordsNoOffset(ped, at.x, at.y, at.z, false, false, false)
    SetEntityHeading(ped, at.w)

    local deadline = GetGameTimer() + 5000
    while not HasCollisionLoadedAroundEntity(ped) and GetGameTimer() < deadline do Wait(0) end
end

local function nearestHospital(coords)
    local best = Config.Hospitals[1]
    for _, hospital in ipairs(Config.Hospitals) do
        if #(coords - hospital.xyz) < #(coords - best.xyz) then best = hospital end
    end
    return best
end

local function respawn()
    lib.notify({ description = locale('respawn_in', Config.RespawnSeconds), duration = Config.RespawnSeconds * 1000 })
    local deadline = GetGameTimer() + Config.RespawnSeconds * 1000
    while GetGameTimer() < deadline do
        Wait(500)
        if not IsEntityDead(PlayerPedId()) then return end -- somebody helped
    end

    DoScreenFadeOut(500)
    Wait(500)
    local at = nearestHospital(GetEntityCoords(PlayerPedId()))
    NetworkResurrectLocalPlayer(at.x, at.y, at.z, at.w, 0, false)
    ClearPedBloodDamage(PlayerPedId())
    Character.place(at)
    DoScreenFadeIn(500)
end

---The character is in the world: from here on other resources may work with it.
---@param data table
function Character.begin(data)
    current = data
    TriggerEvent('{{name}}:client:loaded', data)
    if not Config.RespawnSeconds then return end

    CreateThread(function()
        while current == data do
            if IsEntityDead(PlayerPedId()) then respawn() end
            Wait(1000)
        end
    end)
end

---@param data table
---@param at vector4
function Character.spawn(data, at)
    Character.setModel(data.gender)
    NetworkResurrectLocalPlayer(at.x, at.y, at.z, at.w, 0, false)
    Character.place(at)
    FreezeEntityPosition(PlayerPedId(), false)
    TriggerServerEvent('{{name}}:spawned')
    Character.begin(data)
    DoScreenFadeIn(500)
end

RegisterNetEvent('{{name}}:client:groups', function(groups)
    if current then current.groups = groups end
end)

RegisterNetEvent('{{name}}:client:money', function(account, balance)
    if current then current.accounts[account] = balance end
end)

RegisterNetEvent('{{name}}:client:statuses', function(statuses, minutePassed)
    if not current then return end
    current.statuses = statuses

    local ped = PlayerPedId()
    if not minutePassed or IsEntityDead(ped) then return end
    for _, value in pairs(statuses) do
        if value <= 0 then return SetEntityHealth(ped, math.max(0, GetEntityHealth(ped) - Config.StarveDamage)) end
    end
end)

RegisterNetEvent('{{name}}:client:unloaded', function() current = nil end)

---@return table? character nil while the player chooses one
exports('getCharacter', function() return current end)
