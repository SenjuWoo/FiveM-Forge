-- One weather for everybody, in a GlobalState key that clients follow.
Weather = {}

local config <const> = Config.Weather
local KEY <const> = '{{ident}}_weather'
local KINDS <const> = {}
for _, kind in ipairs({ 'EXTRASUNNY', 'CLEAR', 'CLOUDS', 'OVERCAST', 'SMOG', 'FOGGY', 'CLEARING', 'RAIN', 'THUNDER', 'NEUTRAL', 'SNOW', 'SNOWLIGHT', 'BLIZZARD', 'XMAS', 'HALLOWEEN' }) do KINDS[kind] = true end

local now, till ---@type string, integer
local serial = 0 -- a newer event stops the older one

---@param range integer[]
---@return integer
local function between(range) return math.random(range[1], range[2]) end

---@return string?
local function other()
    for _, name in ipairs(config.others) do
        if GetResourceState(name) == 'started' then return name end
    end
end

---@param kind string
---@param minutes integer
---@param more { wind: number?, dark: boolean? }?
local function put(kind, minutes, more)
    now, till = kind, GetGameTimer() + minutes * 60000
    GlobalState[KEY] = { kind = kind, wind = more and more.wind or 0.0, dark = more and more.dark or false }
end

---One kind for some minutes; then it goes on by itself.
---@param kind string
---@param minutes integer?
---@return boolean
function Weather.set(kind, minutes)
    if not KINDS[kind] or other() then return false end
    serial = serial + 1
    put(kind, minutes or 30)
    return true
end

---@param text string
local function say(text) TriggerClientEvent('ox_lib:notify', -1, { description = locale(text), type = 'inform', duration = 10000 }) end

---@param name string
---@param warn integer? minutes before it begins
---@return boolean
function Weather.event(name, warn)
    local event = config.events[name]
    if not event or other() then return false end
    serial = serial + 1
    local mine = serial
    if event.text then say(event.text) end
    CreateThread(function()
        Wait((warn or 0) * 60000)
        if mine ~= serial then return end
        put(event.weather, event.minutes, event)
        Wait(event.minutes * 60000)
        if mine ~= serial then return end
        put('CLEARING', 5)
        say('weather_over')
    end)
    return true
end

CreateThread(function()
    local name = other()
    if name then return print(('^3weather: %s sets the weather on this server, so this module does nothing^7'):format(name)) end
    put(config.first, between(config.minutes))
    local event = GetGameTimer() + between(config.every) * 3600000
    while true do
        Wait(10000)
        if GetGameTimer() > till then
            local list = config.after[now] or { config.first }
            put(list[math.random(#list)], between(config.minutes))
        end
        if GetGameTimer() > event then
            event = GetGameTimer() + between(config.every) * 3600000
            local month, names = tonumber(os.date('%m')), {}
            for id, entry in pairs(config.events) do
                local fits = not entry.only
                for _, only in ipairs(entry.only or {}) do fits = fits or only == month end
                if fits then names[#names + 1] = id end
            end
            if #names > 0 then Weather.event(names[math.random(#names)], config.warn) end
        end
    end
end)

RegisterCommand('weather', function(src, args)
    local ok = args[1] and (Weather.event(args[1]) or Weather.set(args[1]:upper(), tonumber(args[2])))
    local names = {}
    for id in pairs(config.events) do names[#names + 1] = id end
    local text = ok and ('weather: %s'):format(args[1]) or ('/weather %s, or a kind such as RAIN and minutes'):format(table.concat(names, ' | '))
    if src == 0 then return print(text) end
    TriggerClientEvent('ox_lib:notify', src, { description = text, type = ok and 'success' or 'inform' })
end, true)
