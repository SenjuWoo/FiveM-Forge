local dead = {} ---@type table<integer, fun()> animal = takes its action away

---@param list { id: integer, coords: vector3 }[]?
local function show(list)
    local there = {}
    for _, animal in ipairs(list or {}) do
        there[animal.id] = true
        dead[animal.id] = dead[animal.id] or World.action({
            coords = animal.coords, radius = 2.0, label = locale('hunting_skin'), icon = 'fa-solid fa-drumstick-bite',
            onSelect = function() TriggerServerEvent('{{name}}:huntSkin', animal.id) end,
        })
    end
    for id, clear in pairs(dead) do
        if not there[id] then
            clear()
            dead[id] = nil
        end
    end
end

AddStateBagChangeHandler('{{ident}}_hunt', 'global', function(_, _, list) show(list) end)
show(GlobalState['{{ident}}_hunt'])

-- A place on the ground near this player, not in front of his eyes.
lib.callback.register('{{name}}:huntSpot', function(centre, radius)
    local here = GetEntityCoords(PlayerPedId())
    for _ = 1, 20 do
        local angle, away = math.random() * 2 * math.pi, 40.0 + math.random() * 60.0
        local x, y = here.x + math.cos(angle) * away, here.y + math.sin(angle) * away
        local found, z = GetGroundZFor_3dCoord(x, y, here.z + 60.0, false)
        if found and #(vector2(x, y) - centre.xy) < radius and not TestVerticalProbeAgainstAllWater(x, y, z + 1.0, 1) then return vector3(x, y, z + 0.5) end
        Wait(0)
    end
    return nil
end)

for _, area in ipairs(Config.Hunting.areas) do
    World.blip({ coords = area.coords, sprite = Config.Hunting.blip.sprite, colour = Config.Hunting.blip.colour, scale = 0.8, label = locale('hunting_blip') })
end
