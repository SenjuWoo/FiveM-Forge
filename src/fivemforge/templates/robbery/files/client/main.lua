local ALERT_SECONDS <const> = 120

---@param placeId string
---@param place Place
local function rob(placeId, place)
    if Config.SkillCheck and not lib.skillCheck(Config.SkillCheck) then return end

    local started, message, value = lib.callback.await('{{name}}:start', false, placeId)
    if not started then
        return lib.notify({ title = place.label, description = locale(message or 'refused', value), type = 'error' })
    end

    local finished = lib.progressBar({
        label = locale('robbing'),
        duration = place.seconds * 1000,
        canCancel = true,
        disable = { move = true, car = true, combat = true },
        anim = { dict = 'anim@heists@ornate_bank@grab_cash_heels', clip = 'grab' },
    })
    if not finished then TriggerServerEvent('{{name}}:cancel') end
end

---The server says how it ended: with an amount, or without one when the robber left, died or gave up.
RegisterNetEvent('{{name}}:ended', function(placeId, amount)
    if lib.progressActive() then lib.cancelProgress() end
    lib.notify({
        title = Config.Places[placeId].label,
        description = amount and locale('got_money', amount) or locale('stopped'),
        type = amount and 'success' or 'error',
    })
end)

RegisterNetEvent('{{name}}:alert', function(placeId)
    local place = Config.Places[placeId]
    lib.notify({ title = locale('alert_title'), description = place.label, type = 'warning', duration = 10000 })

    local blip = World.blip({ coords = place.coords, sprite = 161, colour = 1, scale = 1.2, label = locale('alert_title') })
    SetBlipFlashes(blip, true)
    SetTimeout(ALERT_SECONDS * 1000, function() World.removeBlip(blip) end)
end)

for placeId, place in pairs(Config.Places) do
    World.action({
        coords = place.coords,
        radius = Config.Distance,
        label = locale('rob'),
        icon = 'fa-solid fa-sack-dollar',
        onSelect = function() rob(placeId, place) end,
    })
end
