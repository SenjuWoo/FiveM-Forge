local TYPES <const> = { automobile = true, bike = true, boat = true, heli = true, plane = true, submarine = true, trailer = true }
local spawned = {} -- [player] = vehicle

local function remove(player)
    local vehicle = spawned[player]
    spawned[player] = nil
    if vehicle and DoesEntityExist(vehicle) then DeleteEntity(vehicle) end
end

---@param player integer
---@param model string
---@param kind string a key of TYPES
local function spawn(player, model, kind)
    local ped = GetPlayerPed(player)
    if ped == 0 then return end
    local pos, heading = GetEntityCoords(ped), GetEntityHeading(ped)
    remove(player)
    local vehicle = CreateVehicleServerSetter(joaat(model), kind, pos.x, pos.y, pos.z + 0.5, heading)
    spawned[player] = vehicle

    local tries = 0
    while not DoesEntityExist(vehicle) and tries < 100 do
        tries = tries + 1
        Wait(50)
    end
    if spawned[player] ~= vehicle or not DoesEntityExist(vehicle) then return end
    if kind ~= 'trailer' then TaskWarpPedIntoVehicle(ped, vehicle, -1) end
end

-- /{{ident}} car <model> [type], accel, brake, grip, dump [word], set <field> <value>, reset, save
-- Restricted: allow it with  add_ace group.admin command.{{ident}} allow
RegisterCommand('{{ident}}', function(source, args)
    if source == 0 then
        print('This command needs a player.')
        return
    end
    if args[1] ~= 'car' then
        TriggerClientEvent('{{name}}:run', source, args)
        return
    end
    local model, kind = args[2], args[3] or 'automobile'
    if not model or not TYPES[kind] then
        TriggerClientEvent('{{name}}:run', source, { 'help' })
        return
    end
    spawn(source, model, kind)
end, true)

AddEventHandler('playerDropped', function() remove(source) end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for player in pairs(spawned) do remove(player) end
end)
