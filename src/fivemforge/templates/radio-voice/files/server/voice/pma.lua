-- The voice on Legacy: pma-voice carries it and does the talking range, the keys, the animation and the clicks.
if CreateVoiceChannel then return end -- a native only Enhanced has

Voice = {}

local pma = exports['pma-voice']
local tuned = {} ---@type table<integer, integer> player -> the channel it was let into last

---@return boolean
local function running()
    return GetResourceState('pma-voice') == 'started'
end

-- Every client can ask pma-voice for every channel by itself, and a channel without a check is open to all.
local function guardChannels()
    local function guard(channel)
        pma:addChannelCheck(channel, function(src)
            if not Rules.mayUse(src, channel) then return false end
            tuned[src] = channel
            return true
        end)
    end
    for channel in pairs(Config.Channels) do guard(channel) end
    for channel = Config.Open.first, Config.Open.last do
        if not Config.Channels[channel] then guard(channel) end
    end
end

---@param src integer
---@return integer?
function Voice.radioOf(src)
    local channel = tuned[src]
    if channel and running() and pma:getPlayersInRadioChannel(channel)[src] ~= nil then return channel end
end

---@param src integer
---@param channel integer 0 switches the radio off
---@return boolean
function Voice.setRadio(src, channel)
    if not running() then return false end
    tuned[src] = nil
    pma:setPlayerRadio(src, channel) -- asks the check above, which fills tuned
    return channel == 0 or tuned[src] == channel
end

---@param src integer
---@param call integer 0 hangs up
---@return boolean
function Voice.setCall(src, call)
    if not running() then return false end
    pma:setPlayerCall(src, call)
    return true
end

---@param src integer
---@param muted boolean
function Voice.setMuted(src, muted) MumbleSetPlayerMuted(src, muted) end

---@param src integer
---@return boolean
function Voice.isMuted(src) return MumbleIsPlayerMuted(src) and true or false end

if running() then
    guardChannels()
else
    print(('^3%s: pma-voice is not running, so the radio is silent. Start it before this resource.^7'):format(GetCurrentResourceName()))
end

AddEventHandler('onServerResourceStart', function(resource) -- pma-voice forgets the checks when it restarts
    if resource == 'pma-voice' then guardChannels() end
end)

AddEventHandler('playerDropped', function() tuned[source] = nil end)

AddEventHandler('onResourceStop', function(resource)
    if resource == 'pma-voice' then tuned = {} end
    if resource ~= GetCurrentResourceName() then return end
    for src in pairs(tuned) do Voice.setRadio(src, 0) end -- the checks go with this resource, so nobody may stay in a channel
end)
