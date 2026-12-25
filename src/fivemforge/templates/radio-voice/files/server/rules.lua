-- Who may use which channel. Asked before tuning in, every few seconds after that, and by pma-voice when a client goes past this script.
Rules = {}

---@param src integer
---@return boolean
function Rules.hasRadio(src)
    return Framework.charId(src) ~= nil and (not Config.Item or Framework.hasItem(src, Config.Item))
end

---Answers at once, without a Wait: pma-voice asks in the middle of a request.
---@param src integer
---@param channel integer
---@return boolean
function Rules.mayUse(src, channel)
    if not Rules.hasRadio(src) then return false end

    local entry = Config.Channels[channel]
    if not entry then return channel >= Config.Open.first and channel <= Config.Open.last end

    local job = Framework.job(src)
    local lowest = job and job.duty and entry.jobs[job.name]
    return lowest and job.grade >= lowest or false
end

---@param src integer
---@return { channel: integer, label: string }[] the job channels this player may use
function Rules.channels(src)
    local list = {}
    for channel, entry in pairs(Config.Channels) do
        if Rules.mayUse(src, channel) then list[#list + 1] = { channel = channel, label = entry.label } end
    end
    table.sort(list, function(a, b) return a.channel < b.channel end)
    return list
end
