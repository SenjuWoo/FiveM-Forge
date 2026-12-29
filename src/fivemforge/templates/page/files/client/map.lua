local picture = LoadResourceFile(GetCurrentResourceName(), 'web/map.webp') and 'map.webp' or nil -- `fivemforge ui map` makes it

---@return { x: number, y: number, heading: number }?
local function me()
    if not Config.ShowPlayer then return nil end
    local ped = PlayerPedId()
    local coords = GetEntityCoords(ped)
    return { x = coords.x, y = coords.y, heading = GetEntityHeading(ped) }
end

RegisterCommand('{{ident}}', function()
    if Page.open then return Page.hide() end
    local places = {}
    for i, place in ipairs(Config.Places) do
        places[i] = { id = i, label = place.label, text = place.text, category = place.category, x = place.coords.x, y = place.coords.y }
    end
    if not Page.show({ places = places, categories = Config.Categories, me = me(), picture = picture, metric = ShouldUseMetricMeasurements() }) then return end

    CreateThread(function()
        while Page.open and Config.ShowPlayer do
            Wait(1000)
            if Page.open then Page.send('me', me()) end
        end
    end)
end, false)
RegisterKeyMapping('{{ident}}', locale('key_name'), 'keyboard', Config.Key)

RegisterNUICallback('waypoint', function(data, cb)
    local x, y = tonumber(data.x), tonumber(data.y)
    if x and y then SetNewWaypoint(x + 0.0, y + 0.0) end
    cb({ ok = x ~= nil and y ~= nil })
end)
