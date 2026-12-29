---@param key string
---@return boolean
local function full(key)
    local empty = GlobalState['{{name}}:empty']
    return not (empty and empty[key])
end

for kind, place in pairs(Config.Gather.list) do
    for index, spot in ipairs(place.spots) do
        local key = ('%s:%d'):format(kind, index)
        World.action({
            coords = spot,
            radius = place.radius,
            label = locale(place.label),
            icon = place.icon or 'fa-solid fa-hand',
            can = function() return full(key) end,
            onSelect = function() TriggerServerEvent('{{name}}:gather', kind, index) end,
        })
    end
    if place.blip then
        World.blip({ coords = place.spots[1], sprite = place.blip.sprite, colour = place.blip.colour, scale = 0.8, label = locale(place.blip.label) })
    end
end
