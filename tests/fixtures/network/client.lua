local made = {}

function MakeCar(networked)
    RequestModel(`sultan`)
    while not HasModelLoaded(`sultan`) do Wait(0) end
    local at = GetEntityCoords(PlayerPedId())
    local car = CreateVehicle(`sultan`, at.x, at.y, at.z, 0.0, networked, false)
    SetModelAsNoLongerNeeded(`sultan`)
    made[#made + 1] = car
    return car
end

AddEventHandler('onResourceStop', function(name)
    if name ~= GetCurrentResourceName() then return end
    for _, car in ipairs(made) do DeleteEntity(car) end
end)
