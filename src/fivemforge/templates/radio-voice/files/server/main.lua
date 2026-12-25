local CHECK_EVERY <const> = 5000 -- ms

---@param src integer
---@return { current: integer?, channels: table[], first: integer, last: integer }? radio nil without a radio
lib.callback.register('{{name}}:open', function(src)
    if not Guard.allow(src, 'open', 1, 4) or not Rules.hasRadio(src) then return nil end
    return { current = Voice.radioOf(src), channels = Rules.channels(src), first = Config.Open.first, last = Config.Open.last }
end)

---@param src integer
---@param channel integer 0 switches the radio off
---@return boolean
local function setRadio(src, channel)
    return (channel == 0 or Rules.mayUse(src, channel)) and Voice.setRadio(src, channel)
end

---@return boolean
lib.callback.register('{{name}}:tune', function(src, channel)
    channel = Guard.int(channel, 0, 100000)
    return channel ~= nil and Guard.allow(src, 'tune', 1, 5) and setRadio(src, channel)
end)

---Whoever lost the radio, the job or the duty leaves the channel.
---@param src integer
local function check(src)
    local channel = Voice.radioOf(src)
    if not channel or Rules.mayUse(src, channel) then return end

    Voice.setRadio(src, 0)
    TriggerClientEvent('ox_lib:notify', src, { type = 'error', description = locale('lost', channel) })
end

Framework.onJobChange(function(src) check(src) end)

CreateThread(function()
    while true do
        Wait(CHECK_EVERY)
        for _, id in ipairs(GetPlayers()) do check(tonumber(id) --[[@as integer]]) end
    end
end)

if Config.Item then
    Framework.onUse(Config.Item, function(src) TriggerClientEvent('{{name}}:use', src) end)
end

-- For other server scripts. setCall is what a telephone needs: everybody with the same number hears each other, 0 hangs up.
exports('setRadio', setRadio)
exports('setCall', Voice.setCall)
exports('setMuted', Voice.setMuted)

RegisterCommand('voicemute', function(src, args)
    local id = math.tointeger(tonumber(args[1]))
    local name = id and GetPlayerName(id)
    local text = 'voicemute <server id>'
    if name then
        Voice.setMuted(id, not Voice.isMuted(id))
        text = ('%s [%d]: %s'):format(name, id, Voice.isMuted(id) and 'muted' or 'can speak again')
        print(('[voice] %s %s'):format(src == 0 and 'console' or GetPlayerName(src), text))
    end
    if src ~= 0 then TriggerClientEvent('chat:addMessage', src, { args = { 'Voice', text } }) end
end, true) -- restricted: needs the ace command.voicemute
