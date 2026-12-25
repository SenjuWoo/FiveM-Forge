AddStateBagChangeHandler('order', nil, function(bag, _, value)
    local entity = GetEntityFromStateBagName(bag)
    if value and entity ~= 0 and NetworkGetEntityOwner(entity) == PlayerId() then Mine = value end
end)

function MakeCar()
    RequestModel(`sultan`)
    while not HasModelLoaded(`sultan`) do Wait(0) end
    Car = CreateVehicle(`sultan`, 0.0, 0.0, 70.0, 0.0, true, false)
end

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() and Car then DeleteEntity(Car) end
end)

function Help()
    AddTextEntry('SIM_HELP', 'Press it')
    for _ = 1, 20 do
        DisplayHelpTextThisFrame('SIM_HELP', false)
        Wait(0)
    end
end
