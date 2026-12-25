---@type BridgeScript[]
local state = {
    { 'ox_fuel', function(vehicle, level) Entity(vehicle).state:set('fuel', level, true) end },
}

---@param vehicle integer
---@param level number 0 to 100
---@return boolean sent false when the vehicle is gone, or nobody is near it who could take over the level
function Bridge.setFuel(vehicle, level)
    if not DoesEntityExist(vehicle) then return false end
    level = math.max(0.0, math.min(100.0, level + 0.0))

    local written = Bridge.call('fuel', state, vehicle, level)
    local owner = NetworkGetEntityOwner(vehicle)
    if not owner or owner < 1 then return written end
    TriggerClientEvent('{{name}}:bridge:fuel', owner, NetworkGetNetworkIdFromEntity(vehicle), level)
    return true
end
