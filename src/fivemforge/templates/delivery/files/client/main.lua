local working = false
local stopBlip ---@type integer?
local removeStop ---@type fun()?

local GOOD <const> = { started = true, delivered = true, last_delivered = true, finished = true }

---@param result string a key in locales/
---@param value integer?
local function show(result, value)
    lib.notify({ title = Config.Depot.label, description = locale(result, value), type = GOOD[result] and 'success' or 'error' })
end

local function clearStop()
    if removeStop then removeStop() end
    if stopBlip then World.removeBlip(stopBlip) end
    removeStop, stopBlip = nil, nil
end

---@param stop integer?
local function goTo(stop)
    clearStop()
    if not stop then return SetNewWaypoint(Config.Depot.coords.x, Config.Depot.coords.y) end

    local coords = Config.Stops[stop]
    stopBlip = World.blip({ coords = coords, sprite = 501, colour = 5, scale = 0.9, label = locale('stop') })
    SetBlipRoute(stopBlip, true)
    removeStop = World.action({
        coords = coords,
        radius = Config.Distance,
        label = locale('deliver'),
        icon = 'fa-solid fa-box',
        onSelect = function()
            local finished = lib.progressBar({
                label = locale('delivering'),
                duration = 4000,
                canCancel = true,
                disable = { move = true, car = true, combat = true },
                anim = { dict = 'anim@heists@box_carry@', clip = 'idle' },
                prop = { model = `prop_cs_cardbox_01`, bone = 28422, pos = vec3(0.01, -0.02, -0.12), rot = vec3(0.0, 0.0, 0.0) },
            })
            if not finished then return end

            local result, nextStop, pay = lib.callback.await('{{name}}:deliver', false)
            show(result, pay)
            if result == 'delivered' or result == 'last_delivered' then goTo(nextStop) end
        end,
    })
end

local function useDepot()
    if working then
        local result = lib.callback.await('{{name}}:finish', false)
        show(result, Config.Deposit)
        if result == 'finished' or result == 'van_lost' then
            working = false
            clearStop()
        end
        return
    end

    local answer = lib.alertDialog({
        header = Config.Depot.label,
        content = locale('offer', Config.Deposit),
        centered = true,
        cancel = true,
    })
    if answer ~= 'confirm' then return end

    local result, stop = lib.callback.await('{{name}}:start', false)
    show(result, Config.Deposit)
    if result == 'started' then
        working = true
        goTo(stop)
    end
end

World.npc({ model = Config.Depot.ped, coords = Config.Depot.coords, scenario = 'WORLD_HUMAN_CLIPBOARD' })
World.action({
    coords = Config.Depot.coords.xyz,
    radius = Config.Distance,
    label = locale('depot'),
    icon = 'fa-solid fa-truck',
    onSelect = useDepot,
})
World.blip({
    coords = Config.Depot.coords.xyz,
    sprite = Config.Depot.blip.sprite,
    colour = Config.Depot.blip.colour,
    scale = Config.Depot.blip.scale,
    label = Config.Depot.label,
})
