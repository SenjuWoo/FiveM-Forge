-- The game has one speaker that scripts may place. It stands at the nearest place of the list; its sound carries about 50 metres.
local STATE <const> = '{{name}}:speakers'
local EMITTER <const> = 'SE_Script_Placed_Prop_Emitter_Boombox'
local HEARD <const>, SEEN <const> = 55.0, 120.0

local speakers = GlobalState[STATE] or {}
local things = {} ---@type table<string, integer>
local current, tuned ---@type string?, string?
local running = false

local function make(speaker)
    local model = speaker.prop
    if model and not IsModelInCdimage(model) then model = nil end
    local shown = model or `prop_boombox_01` -- without a prop the speaker hangs on something nobody sees
    RequestModel(shown)
    local deadline = GetGameTimer() + 5000
    while not HasModelLoaded(shown) do
        if GetGameTimer() > deadline then return end
        Wait(0)
    end
    local entity = CreateObjectNoOffset(shown, speaker.at.x, speaker.at.y, speaker.at.z, false, false, false)
    SetModelAsNoLongerNeeded(shown)
    if entity == 0 then return end
    SetEntityHeading(entity, speaker.heading)
    FreezeEntityPosition(entity, true)
    if not model then
        SetEntityVisible(entity, false, false)
        SetEntityCollision(entity, false, false)
    end
    return entity
end

local function drop(id)
    if current == id then
        SetStaticEmitterEnabled(EMITTER, false)
        current, tuned = nil, nil
    end
    if things[id] then DeleteEntity(things[id]) end
    things[id] = nil
end

local function nearest(here)
    local best, distance
    for id, speaker in pairs(speakers) do
        local d = #(here - speaker.at) - (id == current and 3.0 or 0.0) -- between two of them it does not jump to and fro
        if d < HEARD and speaker.station ~= 'OFF' and things[id] and (not distance or d < distance) then best, distance = id, d end
    end
    return best
end

local function tend()
    if running then return end
    running = true
    CreateThread(function()
        while next(speakers) or next(things) do
            local here = GetEntityCoords(PlayerPedId())
            for id in pairs(things) do
                if not speakers[id] or #(here - speakers[id].at) > SEEN + 10.0 then drop(id) end
            end
            for id, speaker in pairs(speakers) do
                if not things[id] and #(here - speaker.at) < SEEN then
                    local entity = make(speaker) -- waits for the model; the speaker may be gone by then
                    things[id] = entity
                    if entity and not speakers[id] then drop(id) end
                end
            end
            local id = nearest(here)
            if id ~= current then
                if id then LinkStaticEmitterToEntity(EMITTER, things[id]) end
                SetStaticEmitterEnabled(EMITTER, id ~= nil)
                current, tuned = id, nil
            end
            if id and tuned ~= speakers[id].station then
                tuned = speakers[id].station
                SetEmitterRadioStation(EMITTER, tuned)
            end
            Wait(500)
        end
        running = false
    end)
end

AddStateBagChangeHandler(STATE, 'global', function(_, _, value)
    speakers = value or {}
    tend()
end)
tend()

-- The desk of a DJ.
for index, place in ipairs(Config.places) do
    if place.dj then
        local id = ('s%d'):format(index)
        CreateThread(function()
            while true do
                local far = #(GetEntityCoords(PlayerPedId()) - place.dj)
                if far < 2.0 and speakers[id] then
                    BeginTextCommandDisplayHelp('STRING')
                    AddTextComponentSubstringPlayerName(('~INPUT_CONTEXT~ %s'):format(GetLabelText(speakers[id].station)))
                    EndTextCommandDisplayHelp(0, false, false, -1)
                    if IsControlJustPressed(0, 51) then TriggerServerEvent('{{name}}:next', id) end
                    Wait(0)
                else
                    Wait(far < 20.0 and 500 or 2000)
                end
            end
        end)
    end
end

AddEventHandler('onResourceStop', function(name)
    if name ~= GetCurrentResourceName() then return end
    for id in pairs(things) do drop(id) end
end)
