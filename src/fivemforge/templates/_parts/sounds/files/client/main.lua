-- Plays what the server asks for, and keeps loops running for as long as the player is near them.
-- A sound bank is loaded when one of its sounds is needed and released half a minute after the last one ended.

local SET <const> = '{{name}}_sounds'
local LOOPS <const> = '{{name}}:loops'
local KEEP <const> = 30000

local playing = {} ---@type table<integer, string> sound id -> bank
local used = {} ---@type table<string, integer> bank -> last use
local watching = false
local warned = {}

local function load(bank)
    local deadline = GetGameTimer() + 5000
    while not RequestScriptAudioBank(bank, false) do
        if GetGameTimer() > deadline then
            if not warned[bank] then print(('^3the sound bank %s does not load; restart the client if this resource was just added^0'):format(bank)) end
            warned[bank] = true
            return false
        end
        Wait(0)
    end
    used[bank] = GetGameTimer()
    return true
end

local function watch()
    if watching then return end
    watching = true
    CreateThread(function()
        while next(used) do
            Wait(500)
            local now = GetGameTimer()
            for id, bank in pairs(playing) do
                if HasSoundFinished(id) then
                    ReleaseSoundId(id)
                    playing[id] = nil
                else
                    used[bank] = now
                end
            end
            for bank, last in pairs(used) do
                if now - last > KEEP then
                    ReleaseNamedScriptAudioBank(bank)
                    used[bank] = nil
                end
            end
        end
        watching = false
    end)
end

---@param name string
---@param place? vector3|integer coords, an entity, or nothing for a sound without a place
---@return integer? id
local function play(name, place)
    local sound = Sounds[name]
    if not sound then return print(('^3there is no sound %s^0'):format(name)) end
    if not load(sound.bank) then return end
    local id = GetSoundId()
    if id == -1 then return end
    if type(place) == 'vector3' then
        PlaySoundFromCoord(id, name, place.x, place.y, place.z, SET, false, 0, false)
    elseif place then
        PlaySoundFromEntity(id, name, place, SET, false, 0)
    else
        PlaySoundFrontend(id, name, SET, true)
    end
    playing[id] = sound.bank
    watch()
    return id
end

local function stop(id)
    if not playing[id] then return end
    StopSound(id)
    ReleaseSoundId(id)
    playing[id] = nil
end

local function entityOf(net)
    if not NetworkDoesNetworkIdExist(net) then return end
    local entity = NetworkGetEntityFromNetworkId(net)
    return DoesEntityExist(entity) and entity or nil
end

RegisterNetEvent('{{name}}:play', function(name, coords, net)
    local place = coords
    if net then
        place = entityOf(net)
        if not place then return end
    end
    play(name, place)
end)

-- ---- loops ------------------------------------------------------------------------------------------------

local loops = {} ---@type table<string, { sound: string, coords?: vector3, net?: integer }>
local running = {} ---@type table<string, integer> loop -> sound id
local tending = false

local function tend()
    if tending then return end
    tending = true
    CreateThread(function()
        while next(loops) or next(running) do
            local here = GetEntityCoords(PlayerPedId())
            for key, loop in pairs(loops) do
                if running[key] and not playing[running[key]] then running[key] = nil end
                local entity = loop.net and entityOf(loop.net)
                local at = loop.coords or entity and GetEntityCoords(entity)
                local near = at and #(here - at) < Sounds[loop.sound].distance + 10.0
                if near and not running[key] then
                    running[key] = play(loop.sound, entity or at)
                elseif not near and running[key] then
                    stop(running[key])
                    running[key] = nil
                end
            end
            for key, id in pairs(running) do
                if not loops[key] then
                    stop(id)
                    running[key] = nil
                end
            end
            Wait(500)
        end
        tending = false
    end)
end

AddStateBagChangeHandler(LOOPS, 'global', function(_, _, value)
    loops = value or {}
    tend()
end)
loops = GlobalState[LOOPS] or {}
tend()

AddEventHandler('onResourceStop', function(name)
    if name ~= GetCurrentResourceName() then return end
    for id in pairs(playing) do
        StopSound(id)
        ReleaseSoundId(id)
    end
    for bank in pairs(used) do ReleaseNamedScriptAudioBank(bank) end
end)

-- For sounds only this player hears, such as a button in a menu.
exports('play', play)
exports('stop', stop)
