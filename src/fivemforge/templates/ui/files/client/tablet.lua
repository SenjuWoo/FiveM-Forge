local NOTES = 'notes'
local ANIMATION = 'amb@code_human_in_bus_passenger_idles@female@tablet@base'
local PROP = `prop_cs_tablet`
local BONE_RIGHT_HAND = 28422

local prop ---@type integer?

local function putAway()
    ClearPedSecondaryTask(PlayerPedId())
    if prop then DeleteEntity(prop) end
    prop = nil
end

local function takeOut()
    if prop then return end

    RequestAnimDict(ANIMATION)
    RequestModel(PROP)
    local till = GetGameTimer() + 3000
    while not (HasAnimDictLoaded(ANIMATION) and HasModelLoaded(PROP)) do
        if GetGameTimer() > till then return end -- the page works without it
        Wait(50)
    end

    if Page.open and not prop then -- it may have been closed while this was loading
        local ped = PlayerPedId()
        local position = GetEntityCoords(ped)
        prop = CreateObject(PROP, position.x, position.y, position.z, true, false, false)
        AttachEntityToEntity(prop, ped, GetPedBoneIndex(ped, BONE_RIGHT_HAND), -0.05, 0.0, 0.0, 0.0, 0.0, 0.0, true, true, false, true, 0, true)
        TaskPlayAnim(ped, ANIMATION, 'base', 3.0, 3.0, -1, 49, 0.0, false, false, false)
    end
    SetModelAsNoLongerNeeded(PROP)
    RemoveAnimDict(ANIMATION)
end

---@return string
local function clock()
    return ('%02d:%02d'):format(GetClockHours(), GetClockMinutes())
end

local function runClock()
    local shown = clock()
    while Page.open do
        Wait(500)
        local now = clock()
        if now ~= shown and Page.open then
            shown = now
            Page.send('clock', now)
        end
    end
end

RegisterCommand('{{ident}}', function()
    if Page.open then return Page.hide() end
    if IsPedDeadOrDying(PlayerPedId(), true) then return end

    local places, position = {}, GetEntityCoords(PlayerPedId()).xy
    for i, place in ipairs(Config.Places) do
        places[i] = { id = i, label = place.label, area = place.area, metres = math.floor(#(position - place.coords)) }
    end
    table.sort(places, function(a, b) return a.metres < b.metres end)

    local shown = Page.show({
        clock = clock(),
        metric = ShouldUseMetricMeasurements(),
        places = places,
        notes = json.decode(GetResourceKvpString(NOTES) or '[]') or {},
        maxNotes = Config.MaxNotes,
    }, putAway)
    if shown then
        CreateThread(runClock)
        CreateThread(takeOut)
    end
end, false)
RegisterKeyMapping('{{ident}}', locale('key_name'), 'keyboard', Config.Key)

RegisterNUICallback('waypoint', function(data, cb)
    local place = Config.Places[data.id]
    if place then SetNewWaypoint(place.coords.x, place.coords.y) end
    cb({ ok = place ~= nil })
end)

-- Notes stay on this player's PC. Send them to the server instead if others should read them.
RegisterNUICallback('notes', function(notes, cb)
    SetResourceKvp(NOTES, json.encode(notes))
    cb({ ok = true })
end)

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() and prop then putAway() end
end)
