local undo = {} ---@type fun()[] what belongs to the current step

local function clear()
    for _, fn in ipairs(undo) do fn() end
    undo = {}
end

RegisterNetEvent('{{name}}:mission', function(now)
    clear()
    local place = now and now.place
    if not place then return end

    local at = place.coords
    local blip = World.blip({ coords = at, sprite = 1, colour = 5, scale = 0.9, label = locale('mission_blip') })
    SetBlipAsShortRange(blip, false)
    if place.route then SetBlipRoute(blip, true) end
    undo[#undo + 1] = function() World.removeBlip(blip) end
    if place.circle then
        local circle = AddBlipForRadius(at.x, at.y, at.z, place.circle)
        SetBlipColour(circle, 5)
        SetBlipAlpha(circle, 90)
        undo[#undo + 1] = function() RemoveBlip(circle) end
    end
    if place.npc then undo[#undo + 1] = World.npc({ model = place.model, coords = place.npc }) end
    if place.press then
        undo[#undo + 1] = World.action({
            coords = at, radius = 2.5, label = place.label, icon = 'fa-solid fa-location-dot',
            onSelect = function() TriggerServerEvent('{{name}}:missionPress', now.run, now.step) end,
        })
    end
end)

for _, giver in ipairs(Config.Missions.givers) do
    World.npc(giver)
    World.action({
        coords = giver.coords.xyz, radius = 2.0, label = locale('mission_talk', giver.name), icon = 'fa-solid fa-clipboard-list',
        onSelect = function() TriggerServerEvent('{{name}}:missionAsk', giver.id) end,
    })
    if giver.blip then World.blip({ coords = giver.coords.xyz, sprite = giver.blip.sprite, colour = giver.blip.colour, scale = 0.8, label = giver.name }) end
end

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() then clear() end
end)
