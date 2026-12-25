---@type BridgeScript[]
local clocks = {
    { 'Renewed-Weathersync', function()
        local now = GlobalState.currentTime
        return now.hour, now.minute
    end },
    { 'qb-weathersync', function() return exports['qb-weathersync']:getTime() end },
}

---@type BridgeScript[]
local skies = {
    { 'Renewed-Weathersync', function() return GlobalState.weather.weather end },
    { 'qb-weathersync', function() return exports['qb-weathersync']:getWeatherState() end },
}

---The time of day in the game. Without a script that keeps it, every client has its own clock and the server none: this answers
---the real time of the machine then, so that hours still pass and are the same for everybody.
---@return integer hour 0 to 23
---@return integer minute
function Bridge.time()
    local done, hour, minute = Bridge.call('clock', clocks)
    if done and tonumber(hour) then return math.floor(hour), math.floor(tonumber(minute) or 0) end
    return tonumber(os.date('%H')) or 0, tonumber(os.date('%M')) or 0
end

---@return string? weather 'RAIN' and the like; nil when no script keeps it
function Bridge.weather()
    local done, weather = Bridge.call('clock', skies)
    return done and type(weather) == 'string' and weather:upper() or nil
end
