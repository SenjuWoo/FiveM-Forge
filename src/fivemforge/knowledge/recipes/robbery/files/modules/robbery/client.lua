for id, place in pairs(Config.Robbery) do
    local key = '{{ident}}_robbery:' .. id
    World.action({
        coords = place.open, radius = 1.2, label = locale('robbery_open'), icon = 'fa-solid fa-mask',
        can = function() return GlobalState[key] == nil end,
        onSelect = function() TriggerServerEvent('{{name}}:robberyOpen', id) end,
    })
    for index, spot in ipairs(place.spots) do
        World.action({
            coords = spot, radius = 1.2, label = locale('robbery_take'), icon = 'fa-solid fa-sack-dollar',
            can = function()
                local taken = GlobalState[key]
                return taken ~= nil and not taken[index]
            end,
            onSelect = function() TriggerServerEvent('{{name}}:robberyTake', id, index) end,
        })
    end
end
