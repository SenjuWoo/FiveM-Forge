-- Client sync listener for live doorlock-sync updates (no server restart needed).

local syncedDoors = {}

RegisterNetEvent('{{name}}:doorsync:added', function(record)
    if type(record) ~= 'table' or not record.id then return end
    syncedDoors[record.id] = record
end)

RegisterNetEvent('{{name}}:doorsync:removed', function(id)
    if type(id) ~= 'string' then return end
    syncedDoors[id] = nil
end)

RegisterNetEvent('{{name}}:doorsync:denied', function()
    print('^1[{{name}}] you do not have permission to run doorsync^7')
end)

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() then syncedDoors = {} end
end)

exports('getSyncedDoors', function()
    return syncedDoors
end)
