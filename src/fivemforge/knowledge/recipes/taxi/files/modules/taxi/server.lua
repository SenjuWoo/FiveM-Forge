-- A round is a mission of the module missions: the cab, a few customers one after the other, and back to the rank.
local config <const> = Config.Taxi
local rounds = {} ---@type table<string, table> the round a character was offered: opening the window again does not change it

---@param from vector4
---@param to vector4
---@return integer
local function fare(from, to) return math.floor(config.fare.start + #(from.xyz - to.xyz) / 1000 * config.fare.km) end

Missions.add('taxi', function(src)
    local id = Framework.charId(src)
    if not id then return nil end
    if rounds[id] then return rounds[id] end

    local steps = { { vehicle = config.model, at = config.car, text = 'taxi_car' } }
    local count, last = math.random(config.rides[1], config.rides[2]), nil
    for _ = 1, count do
        local places = table.clone(config.places)
        for i = #places, 1, -1 do
            if places[i] == last and #places > 2 then table.remove(places, i) end -- the next one does not wait where the last one got out
        end
        local from = table.remove(places, math.random(#places))
        last = places[math.random(#places)]
        steps[#steps + 1] = { ride = config.people, from = from, to = last.xyz, text = 'taxi_ride', reward = { cash = fare(from, last) } }
    end
    steps[#steps + 1] = { go = config.car.xyz, radius = 10.0, drive = true, text = 'taxi_back' }
    rounds[id] = {
        title = 'taxi_title', text = locale('taxi_text', count), seconds = config.seconds, deposit = config.deposit, reward = config.bonus,
        activity = 'taxi', steps = steps,
    }
    return rounds[id]
end)

Missions.onEnd(function(run)
    if run.plan.activity == 'taxi' then rounds[run.payer] = nil end
end)

Framework.onLeave(function(src)
    local id = Framework.charId(src)
    if id then rounds[id] = nil end
end)

Activity.offer('taxi')
