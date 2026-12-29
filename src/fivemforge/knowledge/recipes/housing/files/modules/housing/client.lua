local config <const> = Config.Housing
local undo = {} ---@type fun()[] what is offered inside
local blips = {} ---@type integer[]

for _, home in ipairs(config.homes) do
    World.action({
        coords = home.door, radius = 1.6, label = locale('home_door', home.label), icon = 'fa-solid fa-house',
        onSelect = function() TriggerServerEvent('{{name}}:homeDoor', home.id) end,
    })
end

RegisterNetEvent('{{name}}:homes', function(list)
    for _, blip in ipairs(blips) do World.removeBlip(blip) end
    blips = {}
    for _, home in ipairs(config.homes) do
        for _, id in ipairs(list) do
            if id == home.id then blips[#blips + 1] = World.blip({ coords = home.door, sprite = config.blip.sprite, colour = config.blip.colour, scale = 0.7, label = locale('home_blip') }) end
        end
    end
end)

RegisterNetEvent('{{name}}:homeMove', function(at, inside)
    for _, fn in ipairs(undo) do fn() end
    undo = {}
    DoScreenFadeOut(400)
    Wait(450)
    local ped = PlayerPedId()
    RequestCollisionAtCoord(at.x, at.y, at.z)
    FreezeEntityPosition(ped, true)
    SetEntityCoords(ped, at.x, at.y, at.z, false, false, false, false)
    SetEntityHeading(ped, at.w)
    local till = GetGameTimer() + 5000
    while not HasCollisionLoadedAroundEntity(ped) and GetGameTimer() < till do Wait(50) end
    FreezeEntityPosition(ped, false)
    DoScreenFadeIn(400)
    if not inside then return end

    local place = config.insides[inside]
    undo[1] = World.action({
        coords = place.door.xyz, radius = 1.6, label = locale('home_out'), icon = 'fa-solid fa-door-open',
        onSelect = function() TriggerServerEvent('{{name}}:homeLeave') end,
    })
    if place.stash and GetResourceState('ox_inventory') == 'started' then
        undo[2] = World.action({
            coords = place.stash, radius = 1.6, label = locale('home_stash'), icon = 'fa-solid fa-box-open',
            onSelect = function() TriggerServerEvent('{{name}}:homeStash') end,
        })
    end
end)
