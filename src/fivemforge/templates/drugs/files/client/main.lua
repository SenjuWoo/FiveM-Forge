local ALERT_SECONDS <const> = 90
local useTarget = GetResourceState('ox_target') == 'started'
local busy = false
local blips = {} ---@type table<integer, true>

---Mirrors the checks of the server, so the option only shows where it can work.
---@param ped integer
---@return boolean
local function canBuy(ped)
    return NetworkGetEntityIsNetworked(ped) and not IsPedAPlayer(ped) and IsPedHuman(ped) and not IsPedDeadOrDying(ped, true)
        and not IsPedInAnyVehicle(ped, false) and not IsEntityAMissionEntity(ped)
end

---@param message string?
---@param kind 'error'|'success'
---@param ... any
local function tell(message, kind, ...)
    lib.notify({ title = locale('title'), description = locale(message or 'refused', ...), type = kind })
end

---Keeps the customer in place; only the client that controls the ped can do that.
---@param ped integer
local function hold(ped)
    local limit = GetGameTimer() + 1000
    while not NetworkHasControlOfEntity(ped) and GetGameTimer() < limit do
        NetworkRequestControlOfEntity(ped)
        Wait(50)
    end
    if not NetworkHasControlOfEntity(ped) then return end
    TaskTurnPedToFaceEntity(ped, cache.ped, 1000)
    TaskStandStill(ped, 30000)
end

---@param ped integer
local function deal(ped)
    if busy or cache.vehicle or lib.progressActive() then return end
    busy = true
    local offer, message = lib.callback.await('{{name}}:offer', false, NetworkGetNetworkIdFromEntity(ped))
    if not offer then
        busy = false
        return tell(message, 'error')
    end

    hold(ped)
    local finished = lib.progressBar({
        label = locale('dealing', offer.count, offer.label, offer.pay),
        duration = Config.DealSeconds * 1000,
        canCancel = true,
        disable = { move = true, car = true, combat = true },
        anim = { dict = 'mp_common', clip = 'givetake1_a' },
    })
    if finished then
        local pay, problem = lib.callback.await('{{name}}:sell', false)
        if pay then tell('sold', 'success', pay) else tell(problem, 'error') end
    end
    if DoesEntityExist(ped) and NetworkHasControlOfEntity(ped) then ClearPedTasks(ped) end
    busy = false
end

if useTarget then
    exports.ox_target:addGlobalPed({
        {
            name = '{{ident}}_offer',
            label = locale('offer'),
            icon = 'fa-solid fa-handshake',
            distance = Config.Distance,
            canInteract = function(ped) return not busy and canBuy(ped) end,
            onSelect = function(data) deal(data.entity) end,
        },
    })
else
    lib.addKeybind({
        name = '{{ident}}_offer',
        description = locale('offer'),
        defaultKey = Config.Key,
        onPressed = function()
            if IsNuiFocused() then return end
            local ped = lib.getClosestPed(GetEntityCoords(cache.ped), Config.Distance)
            if ped and canBuy(ped) then deal(ped) end
        end,
    })
end

RegisterNetEvent('{{name}}:alert', function(coords)
    lib.notify({ title = locale('alert_title'), description = locale('alert_text'), type = 'warning', duration = 8000 })

    local blip = AddBlipForCoord(coords.x, coords.y, coords.z)
    blips[blip] = true
    SetBlipSprite(blip, 51)
    SetBlipColour(blip, 1)
    BeginTextCommandSetBlipName('STRING')
    AddTextComponentSubstringPlayerName(locale('alert_title'))
    EndTextCommandSetBlipName(blip)
    SetTimeout(ALERT_SECONDS * 1000, function()
        if blips[blip] then RemoveBlip(blip) end
        blips[blip] = nil
    end)
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= cache.resource then return end
    for blip in pairs(blips) do RemoveBlip(blip) end
    if useTarget then exports.ox_target:removeGlobalPed('{{ident}}_offer') end
end)
