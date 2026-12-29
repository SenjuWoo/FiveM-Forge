local config <const> = Config.Race
local mark ---@type { checkpoint: integer, blips: integer[] }?

local function clear()
    if not mark then return end
    DeleteCheckpoint(mark.checkpoint)
    for _, blip in ipairs(mark.blips) do RemoveBlip(blip) end
    mark = nil
end

RegisterNetEvent('{{name}}:racePoint', function(at, after)
    clear()
    if not at then return end
    PlaySoundFrontend(-1, 'CHECKPOINT_NORMAL', 'HUD_MINI_GAME_SOUNDSET', true)
    local look = after or at
    -- 47: a cylinder that needs no direction, on both editions
    local checkpoint = CreateCheckpoint(47, at.x, at.y, at.z - 1.0, look.x, look.y, look.z, config.radius, 255, 200, 40, 110, 0)
    SetCheckpointCylinderHeight(checkpoint, 8.0, 8.0, config.radius)
    mark = { checkpoint = checkpoint, blips = {} }
    for i, coords in ipairs({ at, after }) do
        local blip = AddBlipForCoord(coords.x, coords.y, coords.z)
        SetBlipColour(blip, i == 1 and 5 or 4)
        SetBlipScale(blip, i == 1 and 1.0 or 0.6)
        mark.blips[i] = blip
    end
    SetBlipRoute(mark.blips[1], true)
end)

for _, track in ipairs(config.tracks) do
    World.action({
        coords = track.points[1], radius = config.radius, label = locale('race_line', track.label), icon = 'fa-solid fa-flag-checkered', driving = true,
        onSelect = function() TriggerServerEvent('{{name}}:race', track.id) end,
    })
    World.blip({ coords = track.points[1], sprite = config.blip.sprite, colour = config.blip.colour, scale = 0.8, label = locale('race_line', track.label) })
end

local drawing ---@type string[]?
RegisterNetEvent('{{name}}:raceDraw', function()
    if drawing then
        print(("points = {\n%s\n},"):format(table.concat(drawing, '\n')))
        lib.hideTextUI()
        drawing = nil
        return
    end
    drawing = {}
    lib.showTextUI('[G] +1')
    CreateThread(function()
        while drawing do
            if IsControlJustPressed(0, 47) then -- G
                local at = GetEntityCoords(PlayerPedId())
                drawing[#drawing + 1] = ('    vector3(%.1f, %.1f, %.1f),'):format(at.x, at.y, at.z)
                lib.showTextUI(('[G] +1 (%d)'):format(#drawing))
            end
            Wait(0)
        end
    end)
end)

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() then clear() end
end)
