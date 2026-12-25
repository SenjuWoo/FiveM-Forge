---@type BridgeScript[]
local readers = {
    { 'ox_fuel', function(vehicle) return Entity(vehicle).state.fuel end },
    { 'qb-fuel', function(vehicle) return exports['qb-fuel']:GetFuel(vehicle) end },
    { 'cdn-fuel', function(vehicle) return exports['cdn-fuel']:GetFuel(vehicle) end },
    { 'lc_fuel', function(vehicle) return exports.lc_fuel:GetFuel(vehicle) end },
    { 'LegacyFuel', function(vehicle) return exports.LegacyFuel:GetFuel(vehicle) end },
}

---@type BridgeScript[]
local writers = {
    { 'ox_fuel', function() end }, -- the server has written its state
    { 'qb-fuel', function(vehicle, level) exports['qb-fuel']:SetFuel(vehicle, level) end },
    { 'cdn-fuel', function(vehicle, level) exports['cdn-fuel']:SetFuel(vehicle, level) end },
    { 'lc_fuel', function(vehicle, level) exports.lc_fuel:SetFuel(vehicle, level) end },
    { 'LegacyFuel', function(vehicle, level) exports.LegacyFuel:SetFuel(vehicle, level) end },
}

---@param vehicle integer
---@return number level 0 to 100
function Bridge.getFuel(vehicle)
    local _, level = Bridge.call('fuel', readers, vehicle)
    return tonumber(level) or GetVehicleFuelLevel(vehicle)
end

RegisterNetEvent('{{name}}:bridge:fuel', function(netId, level) -- goes to the player who controls the vehicle
    if not NetworkDoesNetworkIdExist(netId) then return end
    local vehicle = NetworkGetEntityFromNetworkId(netId)
    SetVehicleFuelLevel(vehicle, level)
    Bridge.call('fuel', writers, vehicle, level)
end)
