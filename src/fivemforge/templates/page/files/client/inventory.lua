-- The page shows what the server sends and asks for moves; nothing here owns an item.
local drops = {} ---@type table<string, vector3> bags on the ground

RegisterCommand('{{ident}}', function()
    if Page.open then return Page.hide() end
    if not IsPedDeadOrDying(PlayerPedId(), true) then TriggerServerEvent('{{name}}:open') end
end, false)
RegisterKeyMapping('{{ident}}', locale('key_name'), 'keyboard', Config.Key)

for slot = 1, Config.Hotkeys do
    local command = ('{{ident}}_%d'):format(slot)
    RegisterCommand(command, function()
        if not Page.open and not IsPauseMenuActive() then TriggerServerEvent('{{name}}:use', slot) end
    end, false)
    RegisterKeyMapping(command, locale('hotkey', slot), 'keyboard', tostring(slot))
end

---@param bags table[] the own one and the one beside it
---@param first boolean true opens the page; an answer to a move may arrive after it was closed
RegisterNetEvent('{{name}}:bags', function(bags, first)
    if Page.open then
        Page.send('bags', bags)
    elseif first then
        Page.show({ bags = bags, hotkeys = Config.Hotkeys }, function() TriggerServerEvent('{{name}}:closed') end)
    end
end)

RegisterNetEvent('{{name}}:said', function(text, good)
    if Page.open then Page.send('said', { text = text, good = good }) end
end)

RegisterNUICallback('move', function(data, cb)
    TriggerServerEvent('{{name}}:move', data.from, data.to, data.count)
    cb({})
end)

RegisterNUICallback('use', function(data, cb)
    TriggerServerEvent('{{name}}:use', data.slot)
    cb({})
end)

RegisterNUICallback('give', function(data, cb)
    local me, nearest, least = PlayerPedId(), nil, Config.GiveDistance
    local position = GetEntityCoords(me)
    for _, player in ipairs(GetActivePlayers()) do
        local ped = GetPlayerPed(player)
        local distance = #(GetEntityCoords(ped) - position)
        if ped ~= me and distance < least then nearest, least = GetPlayerServerId(player), distance end
    end
    if nearest then TriggerServerEvent('{{name}}:give', nearest, data.slot, data.count) end
    cb({ ok = nearest ~= nil })
end)

RegisterNetEvent('{{name}}:drops', function(all)
    drops = all
end)

CreateThread(function()
    TriggerServerEvent('{{name}}:drops')
    while true do
        local position, wait = GetEntityCoords(PlayerPedId()), 750
        local function mark(coords, r, g, b)
            if #(position - coords) > 12.0 then return end
            wait = 0 -- a marker lasts one frame
            DrawMarker(2, coords.x, coords.y, coords.z - 0.55, 0.0, 0.0, 0.0, 180.0, 0.0, 0.0, 0.22, 0.22, 0.18, r, g, b, 190, true, false, 2, true, nil, nil, false)
        end
        for _, coords in pairs(drops) do mark(coords, 255, 184, 28) end
        for _, stash in pairs(Config.Stashes) do mark(stash.coords, 120, 200, 255) end
        Wait(wait)
    end
end)

-- What an item does to the player who used it. The server has already taken it; add your own here.
local USE = {
    bandage = function(ped) SetEntityHealth(ped, math.min(GetEntityMaxHealth(ped), GetEntityHealth(ped) + 20)) end,
}

RegisterNetEvent('{{name}}:used', function(item)
    if USE[item] then USE[item](PlayerPedId()) end
    TriggerEvent('{{name}}:usedItem', item) -- for your other client scripts: hunger, thirst, animations
end)
