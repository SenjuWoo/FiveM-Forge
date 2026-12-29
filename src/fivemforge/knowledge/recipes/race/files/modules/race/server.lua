-- The server watches where the drivers are, so no client can report a checkpoint. Times are taken here too.
local config <const> = Config.Race
local LOOK_MS <const> = 100
local BEST <const> = 'race:'

---@class Driver
---@field src integer
---@field id string
---@field name string
---@field point integer points passed, over all laps
---@field place integer?

local tracks = {} ---@type table<string, table>
local races = {} ---@type table<string, { track: table, drivers: Driver[], starts: integer?, began: integer?, done: integer, pot: integer }>
for _, track in ipairs(config.tracks) do tracks[track.id] = track end

---@param src integer
---@param text string
---@param kind string
local function tell(src, text, kind) TriggerClientEvent('ox_lib:notify', src, { description = text, type = kind }) end

---@param ms integer
---@return string
local function clock(ms) return ('%d:%02d.%d'):format(ms // 60000, ms // 1000 % 60, ms // 100 % 10) end

---@param track table
---@return integer
local function total(track) return track.laps > 1 and #track.points * track.laps + 1 or #track.points end

---@param track table
---@param n integer
---@return vector3
local function pointAt(track, n) return track.points[(n - 1) % #track.points + 1] end

---@param src integer
---@return boolean
local function atWheel(src)
    local ped = GetPlayerPed(src)
    local vehicle = GetVehiclePedIsIn(ped, false)
    return vehicle ~= 0 and GetPedInVehicleSeat(vehicle, -1) == ped
end

---@param id string
---@return { name: string, ms: integer, id: string }[]
local function best(id) return json.decode(GetResourceKvpString(BEST .. id) or '[]') or {} end

---@param track table
---@param driver Driver
---@param ms integer
local function record(track, driver, ms)
    local list, old = best(track.id), nil
    for i, entry in ipairs(list) do
        if entry.id == driver.id then old = i end
    end
    if old and list[old].ms <= ms then return end
    if old then table.remove(list, old) end
    list[#list + 1] = { id = driver.id, name = driver.name, ms = ms }
    table.sort(list, function(a, b) return a.ms < b.ms end)
    for i = #list, 11, -1 do list[i] = nil end
    SetResourceKvp(BEST .. track.id, json.encode(list))
end

---@param race table
---@param driver Driver
local function show(race, driver)
    local n = driver.point + 1
    if n > total(race.track) then return end
    TriggerClientEvent('{{name}}:racePoint', driver.src, pointAt(race.track, n), n < total(race.track) and pointAt(race.track, n + 1) or nil)
    Objective.show(driver.src, { title = race.track.label, text = locale('race_point'), step = ('%d / %d'):format(driver.point, total(race.track) - 1) })
end

---@param race table
---@param driver Driver
---@param text string?
local function out(race, driver, text)
    TriggerClientEvent('{{name}}:racePoint', driver.src, false)
    Objective.hide(driver.src)
    if text then tell(driver.src, text, 'inform') end
    for i, other in ipairs(race.drivers) do
        if other == driver then table.remove(race.drivers, i) break end
    end
end

---@param race table
---@param driver Driver
local function arrived(race, driver)
    race.done = race.done + 1
    driver.place = race.done
    local ms = GetGameTimer() - race.began
    record(race.track, driver, ms)
    out(race, driver, locale('race_place', driver.place, clock(ms)))
    local share = config.shares[driver.place] or 0
    if driver.place == 1 then
        for place = race.count + 1, #config.shares do share = share + config.shares[place] end
    end
    local money = race.pot * share // 100
    if money > 0 then
        local _, text = Reward.give(driver.src, { cash = money }, 'race')
        tell(driver.src, text, 'success')
    end
    Activity.done(driver.src, 'race')
end

---@param race table
local function drive(race)
    race.began, race.count = GetGameTimer(), #race.drivers
    for _, driver in ipairs(race.drivers) do
        driver.point = 1
        tell(driver.src, locale('race_go'), 'success')
        show(race, driver)
    end
    local ends = race.began + config.minutes * 60000
    while #race.drivers > 0 and GetGameTimer() < ends do
        for _, driver in ipairs(table.clone(race.drivers)) do
            if Guard.near(driver.src, pointAt(race.track, driver.point + 1), config.radius) and atWheel(driver.src) then
                driver.point = driver.point + 1
                if driver.point == total(race.track) then arrived(race, driver) else show(race, driver) end
            end
        end
        Wait(LOOK_MS)
    end
    for _, driver in ipairs(table.clone(race.drivers)) do out(race, driver, locale('race_late')) end
end

---@param track table
local function open(track)
    local race = { track = track, drivers = {}, starts = os.time() + config.wait, done = 0, pot = 0 }
    races[track.id] = race
    CreateThread(function()
        Wait(config.wait * 1000)
        race.starts = nil
        for _, driver in ipairs(table.clone(race.drivers)) do
            if not Guard.near(driver.src, track.points[1], 40.0) or not atWheel(driver.src) then out(race, driver, locale('race_out')) end
        end
        if #race.drivers < config.fewest then
            for _, driver in ipairs(table.clone(race.drivers)) do
                Reward.refund(driver.src, { cash = config.fee }, 'race')
                out(race, driver, locale('race_few'))
            end
        elseif #race.drivers > 0 then
            drive(race)
        end
        races[track.id] = nil
    end)
end

---@param src integer
---@return boolean
local function drives(src)
    for _, race in pairs(races) do
        for _, driver in ipairs(race.drivers) do
            if driver.src == src then return true end
        end
    end
    return false
end

---@param src integer
---@param track table
---@return string? why
local function join(src, track)
    if not atWheel(src) then return locale('race_wheel') end
    local ok, why = Can.check(src, config.needs)
    if not ok then return why end
    if drives(src) then return locale('race_wait') end
    local race = races[track.id]
    if race and (not race.starts or #race.drivers >= config.most) then return locale('race_running') end
    ok, why = Reward.take(src, { cash = config.fee }, 'race')
    if not ok then return why end
    race = races[track.id]
    if race and not race.starts or drives(src) then -- it began, or he joined another one, while the money was taken
        Reward.refund(src, { cash = config.fee }, 'race')
        return locale('race_running')
    end
    if not race then
        open(track)
        race = races[track.id]
    end
    race.drivers[#race.drivers + 1] = { src = src, id = Framework.charId(src), name = Framework.charName(src) or ('ID %d'):format(src), point = 0 }
    race.pot = race.pot + config.fee
    Objective.show(src, { title = track.label, text = locale('race_wait'), seconds = race.starts - os.time() })
end

---@param src integer
---@param track table
---@param tab string
---@return table
local function window(src, track, tab)
    local rows, race = {}, races[track.id]
    if tab == 'best' then
        for i, entry in ipairs(best(track.id)) do rows[i] = { title = ('%d. %s'):format(i, entry.name), plate = clock(entry.ms), button = false } end
    else
        local text = race and race.starts and locale('race_waiting', math.max(0, race.starts - os.time()), #race.drivers) or locale('race_text', config.fee, track.laps, config.fewest)
        rows[1] = { id = 'join', title = track.label, text = text, button = locale(race and 'race_join' or 'race_start'), tone = 'go', off = race and not race.starts and locale('race_running') or nil }
    end
    return {
        title = track.label, rows = rows, tab = tab, empty = locale('race_none'),
        tabs = { { id = 'race', label = locale('race_race') }, { id = 'best', label = locale('race_best') } },
    }
end

RegisterNetEvent('{{name}}:race', function(id)
    local src = source
    local track = type(id) == 'string' and tracks[id]
    if not track or not Guard.allow(src, 'race', 1, 3) or not Framework.charId(src) or not Guard.near(src, track.points[1], config.radius + 5.0) then return end
    Menu.show(src, window(src, track, 'race'), function(_, picked)
        if picked ~= 'join' then return window(src, track, picked --[[@as string]]) end
        local why = join(src, track)
        if why then return window(src, track, 'race'), why end
        return nil
    end, { coords = track.points[1], distance = config.radius + 10.0 })
end)

AddEventHandler('playerDropped', function()
    for _, race in pairs(races) do
        for i, driver in ipairs(race.drivers) do
            if driver.src == source then table.remove(race.drivers, i) break end
        end
    end
end)

RegisterCommand(config.draw, function(src)
    if src ~= 0 and IsPlayerAceAllowed(src, config.draws) then TriggerClientEvent('{{name}}:raceDraw', src) end
end, false)

Activity.offer('race')
