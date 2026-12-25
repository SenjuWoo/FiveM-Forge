local current ---@type string? the point the player stands at
--@if example=full
local blips = {}
--@end

---@param result string? a key in locales/
---@param value integer?
local function show(result, value)
    if result then lib.notify({ description = locale(result, value), type = result == 'claimed' and 'success' or 'error' }) end
end

--@if example=full
---@param seconds integer
local function search(seconds)
    lib.hideTextUI()
    local done = lib.progressBar({
        duration = seconds * 1000,
        label = locale('searching'),
        canCancel = true,
        disable = { move = true, combat = true, car = true },
        anim = { scenario = Config.SearchScenario },
    })

    if done then
        show(lib.callback.await('{{name}}:finish', false))
    else
        TriggerServerEvent('{{name}}:cancel')
    end
    if current then lib.showTextUI(locale('help', Config.Key)) end
end

--@end
local key = lib.addKeybind({
    name = '{{ident}}',
    description = locale('key_name'),
    defaultKey = Config.Key,
    onPressed = function()
--@if example=full
        if not current or lib.progressActive() then return end

        local result, value = lib.callback.await('{{name}}:start', false, current)
        if result == 'search' then search(value) else show(result, value) end
--@else
        if current then show(lib.callback.await('{{name}}:use', false, current)) end
--@end
    end,
})

for id, point in pairs(Config.Points) do
    lib.points.new({
        coords = point.coords,
        distance = Config.MarkerDistance,
        onExit = function()
            if current ~= id then return end
            current = nil
            lib.hideTextUI()
        end,
        nearby = function(self)
            DrawMarker(1, self.coords.x, self.coords.y, self.coords.z - 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
                1.5, 1.5, 0.6, Config.MarkerColour[1], Config.MarkerColour[2], Config.MarkerColour[3], Config.MarkerColour[4],
                false, false, 2, false, nil, nil, false)

            local inside = self.currentDistance < Config.Distance
            if inside and current ~= id then
                current = id
                lib.showTextUI(locale('help', key:getCurrentKey()))
            elseif not inside and current == id then
                current = nil
                lib.hideTextUI()
            end
        end,
    })
--@if example=full

    local blip = AddBlipForCoord(point.coords.x, point.coords.y, point.coords.z)
    SetBlipSprite(blip, Config.Blip.sprite)
    SetBlipColour(blip, Config.Blip.colour)
    SetBlipScale(blip, Config.Blip.scale)
    SetBlipAsShortRange(blip, true)
    BeginTextCommandSetBlipName('STRING')
    AddTextComponentSubstringPlayerName(point.label)
    EndTextCommandSetBlipName(blip)
    blips[#blips + 1] = blip
--@end
end

AddEventHandler('onResourceStop', function(resource)
    if resource ~= cache.resource then return end

    if current then lib.hideTextUI() end
--@if example=full
    if lib.progressActive() then lib.cancelProgress() end
    for _, blip in ipairs(blips) do RemoveBlip(blip) end
--@end
end)
