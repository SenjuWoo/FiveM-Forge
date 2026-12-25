-- The voice on Enhanced: channels of the server itself. The client only says that a key went down; who hears whom is decided here.
--   near    one spatial channel for each routing bucket: the normal voice
--   radio   one flat channel for each radio channel, everybody in it muted until the talk key is down
--   call    one flat channel for each telephone call
-- The state bags have the names pma-voice uses, so a HUD made for it shows the range and the radio here too.
if not CreateVoiceChannel then return end -- Legacy

Voice = {}

local FLAT <const>, SPATIAL <const> = 0, 1
local NONE <const> = 65535 -- what CreateVoiceChannel returns when it could not make one
local SLOTS <const> = { 'near', 'radio', 'call' }

local channels = {} ---@type table<string, { id: integer, members: table<integer, true> }>
local players = {} ---@type table<integer, { near: string?, radio: string?, call: string?, tuned: integer?, talking: boolean, muted: boolean }>

local farthest = 0.0
for _, range in ipairs(Config.Ranges or {}) do farthest = math.max(farthest, range.metres) end

---@param src integer
local function playerOf(src)
    players[src] = players[src] or { talking = false, muted = false }
    return players[src]
end

---Somebody who is added to a channel is not muted in it, so this runs after every change.
---@param src integer
local function applyMute(src)
    local player = players[src]
    for _, slot in ipairs(SLOTS) do
        local channel = channels[player[slot]]
        if channel then SetPlayerMutedInVoiceChannel(channel.id, src, player.muted or slot == 'radio' and not player.talking) end
    end
end

---Takes the player out of the channel it has in this slot and puts it into another one.
---@param src integer
---@param slot 'near'|'radio'|'call'
---@param key string? nil only takes it out
---@return boolean
local function move(src, slot, key)
    local player = playerOf(src)
    local old = channels[player[slot]]
    if old then
        RemovePlayerFromVoiceChannel(old.id, src)
        old.members[src] = nil
        if not next(old.members) then
            DeleteVoiceChannel(old.id)
            channels[player[slot]] = nil
        end
    end
    player[slot] = nil
    if not key then return true end

    if not channels[key] then
        local spatial = slot == 'near'
        local id = CreateVoiceChannel(spatial and SPATIAL or FLAT, spatial and farthest or 0.0) -- a flat one with a distance is refused
        if id == NONE then
            print(('^1%s: the server has no voice channel left^7'):format(GetCurrentResourceName()))
            return false
        end
        channels[key] = { id = id, members = {} }
    end
    AddPlayerToVoiceChannel(channels[key].id, src)
    channels[key].members[src] = true
    player[slot] = key
    applyMute(src)
    return true
end

---@param src integer
---@param on boolean
local function talk(src, on)
    local player = players[src]
    if not player or not player.radio or player.talking == on then return end

    player.talking = on
    applyMute(src)
    for member in pairs(channels[player.radio].members) do TriggerClientEvent('{{name}}:onAir', member, src, on) end
end

---@param src integer
---@return integer?
function Voice.radioOf(src) return players[src] and players[src].tuned end

---@param src integer
---@param channel integer 0 switches the radio off
---@return boolean
function Voice.setRadio(src, channel)
    if not GetPlayerName(src) then return false end
    talk(src, false)
    local done = move(src, 'radio', channel ~= 0 and 'radio:' .. channel or nil)
    players[src].tuned = done and channel ~= 0 and channel or nil
    Player(src).state:set('radioChannel', done and channel or 0, true)
    return done
end

---@param src integer
---@param call integer 0 hangs up
---@return boolean
function Voice.setCall(src, call)
    if not GetPlayerName(src) then return false end
    local done = move(src, 'call', call ~= 0 and 'call:' .. call or nil)
    Player(src).state:set('callChannel', done and call or 0, true)
    return done
end

---@param src integer
---@param muted boolean
function Voice.setMuted(src, muted)
    if not GetPlayerName(src) then return end
    playerOf(src).muted = muted
    applyMute(src)
end

---@param src integer
---@return boolean
function Voice.isMuted(src) return players[src] ~= nil and players[src].muted end

---@param src integer
---@param index integer
local function setRange(src, index)
    local range = Config.Ranges[index]
    SetPlayerVoiceProximityRange(src, range.metres + 0.0)
    Player(src).state:set('proximity', { index = index, distance = range.metres, mode = range.name }, true)
end

RegisterNetEvent('{{name}}:talk', function(on)
    local src = source
    if on ~= true then return talk(src, false) end -- switching off is never refused, or the microphone would stay open

    local ped = GetPlayerPed(src)
    if ped == 0 or GetEntityHealth(ped) <= 100 then return end -- 100 and less is dead or down
    if Guard.allow(src, 'talk', 2, 6) then talk(src, true) end
end)

if Config.Ranges then
    ---Comes from the client when it is in the game: somebody added earlier can be missing from the channel. Harmless when it comes again.
    RegisterNetEvent('{{name}}:ready', function()
        local src = source
        if not Guard.allow(src, 'ready', 0.2, 3) then return end
        move(src, 'near', nil)
        move(src, 'near', 'near:' .. GetPlayerRoutingBucket(src))
        setRange(src, Config.StartRange)
    end)

    RegisterNetEvent('{{name}}:range', function(index)
        local src = source
        index = Guard.int(index, 1, #Config.Ranges)
        if index and Guard.allow(src, 'range', 3, 6) then setRange(src, index) end
    end)

    AddEventHandler('onPlayerBucketChange', function(id, bucket)
        local src = tonumber(id) --[[@as integer]]
        local key = 'near:' .. bucket
        if players[src] and players[src].near and players[src].near ~= key then move(src, 'near', key) end
    end)
end

AddEventHandler('playerDropped', function()
    local src = source
    if not players[src] then return end
    for _, slot in ipairs(SLOTS) do move(src, slot, nil) end
    players[src] = nil
end)

AddEventHandler('onResourceStop', function(resource) -- channels outlive the resource that made them
    if resource ~= GetCurrentResourceName() then return end
    for _, channel in pairs(channels) do DeleteVoiceChannel(channel.id) end
    for src, player in pairs(players) do
        if player.radio then Player(src).state:set('radioChannel', 0, true) end
        if player.call then Player(src).state:set('callChannel', 0, true) end
    end
end)
