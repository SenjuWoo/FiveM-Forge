-- Runs missions. Every step is judged here: by the position of players, vehicles and people as the server sees them.
--   Missions.start(src, 'scrap_run')            or a plan with the fields of config_server.lua; returns ok, why
--   Missions.add('delivery', function(src) return plan end)     a mission that is made up each time
--   Missions.kind('photo', { start, press, tick })              a step of your own, see below
--   Missions.of(src)                             the running one, or nil
--   Missions.onEnd(function(run, good) end)
Missions = {}

local TICK_MS <const> = 500
local SAVED <const> = 'mission:' -- deposits of running missions, in case the server stops

---@class Run
---@field id integer
---@field plan table
---@field people table<string, integer|false> character = player, or false while he is gone
---@field step integer
---@field data table what the current step keeps
---@field ends integer?
---@field vehicle integer?
---@field peds integer[]
---@field alone integer? since when nobody is there

local runs = {} ---@type table<integer, Run>
local made = {} ---@type table<string, fun(src: integer): table?>
local kinds = {} ---@type table<string, { start: fun(run: Run, step: table): table?, press: fun(run: Run, step: table, src: integer)?, tick: fun(run: Run, step: table): boolean?, string? }>
local listeners = {}
local count = 0

---A step of your own. start returns what clients need ({ coords, label, model }), press is called when a player used the place,
---tick twice a second: true = done, false and a text key = failed.
---@param word string
---@param kind table
function Missions.kind(word, kind) kinds[word] = kind end

---@param id string
---@param fn fun(src: integer): table?
function Missions.add(id, fn) made[id] = fn end

---@param fn fun(run: Run, good: boolean)
function Missions.onEnd(fn) listeners[#listeners + 1] = fn end

---@param src integer
---@return Run?
function Missions.of(src)
    local id = Framework.charId(src)
    for _, run in pairs(runs) do
        if id and run.people[id] ~= nil then return run end
    end
end

---@param src integer
---@param text string
---@param kind string
local function tell(src, text, kind) TriggerClientEvent('ox_lib:notify', src, { description = text, type = kind }) end

---@param run Run
---@return integer[]
local function here(run)
    local list = {}
    for _, src in pairs(run.people) do
        if src then list[#list + 1] = src end
    end
    return list
end

---@param place any
---@return any
local function one(place) return type(place) == 'table' and place[1] ~= nil and place[math.random(#place)] or place end

---@param step table
---@return string
local function wordOf(step)
    for word in pairs(kinds) do
        if step[word] ~= nil then return word end
    end
    error(('a mission has a step without a known word: %s'):format(json.encode(step)))
end

---Whether somebody of the mission is there.
---@param run Run
---@param coords vector3
---@param radius number
---@return integer? src
local function near(run, coords, radius)
    for _, src in ipairs(here(run)) do
        if Guard.near(src, coords, radius) then return src end
    end
end

---@param run Run
---@param src integer
local function show(run, src)
    local step = run.plan.steps[run.step]
    Objective.show(src, {
        title = locale(run.plan.title), text = locale(step.text or run.plan.title), step = ('%d / %d'):format(run.step, #run.plan.steps),
        seconds = run.ends and math.max(0, run.ends - os.time()), bar = run.data.bar,
    })
end

---@param run Run
---@param src integer
local function send(run, src)
    TriggerClientEvent('{{name}}:mission', src, run.data.client and { run = run.id, step = run.step, place = run.data.client })
    show(run, src)
end

---@param run Run
---@param good boolean
---@param why string?
local function finish(run, good, why)
    if not runs[run.id] then return end
    runs[run.id] = nil
    local plan = run.plan
    for _, ped in ipairs(run.peds) do Peds.remove(ped) end
    local vehicle = run.vehicle
    if vehicle then
        SetTimeout(good and 20000 or 1000, function()
            if DoesEntityExist(vehicle) then DeleteEntity(vehicle) end
        end)
    end

    DeleteResourceKvp(SAVED .. run.payer)
    for id, src in pairs(run.people) do
        if plan.every and (good or run.step > 1) then Cooldown.start(('mission:%s:%s'):format(plan.id, id), plan.every) end
        if src then
            TriggerClientEvent('{{name}}:mission', src, false)
            Objective.hide(src)
            local title = locale(plan.title)
            if good then
                if id == run.payer and plan.deposit then Reward.refund(src, plan.deposit, plan.id) end
                local ok, text = Reward.give(src, plan.reward, plan.id)
                tell(src, ok and locale('mission_done', text ~= '' and text or title) or text, ok and 'success' or 'error')
                Activity.done(src, plan.activity or 'mission')
            else
                tell(src, locale('mission_failed', locale(why or title)), 'error')
            end
        end
    end
    for _, fn in ipairs(listeners) do fn(run, good) end
end

---@param run Run
local function begin(run)
    local step = run.plan.steps[run.step]
    run.data = {}
    local ok, err = pcall(function()
        run.data.word = wordOf(step)
        run.data.client = kinds[run.data.word].start(run, step)
    end)
    if ok then
        for _, src in ipairs(here(run)) do send(run, src) end
        return
    end

    -- A wrong model or a typing error in the config: nobody pays for that.
    print(('^1mission %s, step %d: %s^7'):format(run.plan.id, run.step, err))
    local deposit, payer = run.plan.deposit, run.people[run.payer]
    finish(run, false, 'mission_broken')
    if payer then Reward.refund(payer, deposit, run.plan.id) elseif deposit then SetResourceKvp(SAVED .. run.payer, json.encode(deposit)) end
end

---@param run Run
local function forward(run)
    local step = run.plan.steps[run.step]
    if step.reward then
        for _, src in ipairs(here(run)) do
            local ok, text = Reward.give(src, step.reward, run.plan.id)
            if text ~= '' then tell(src, text, ok and 'success' or 'error') end
        end
    end
    if run.step == #run.plan.steps then return finish(run, true) end
    run.step = run.step + 1
    begin(run)
end

---@param run Run
local function tick(run)
    if run.ends and os.time() > run.ends then return finish(run, false, 'mission_late') end
    if #here(run) == 0 then
        run.alone = run.alone or os.time()
        if os.time() - run.alone > Config.Missions.keep then finish(run, false) end
        return
    end
    run.alone = nil
    if run.vehicle and not run.wreck and (not DoesEntityExist(run.vehicle) or GetVehicleEngineHealth(run.vehicle) <= 0) then return finish(run, false, 'mission_wreck') end
    local kind, step = kinds[run.data.word], run.plan.steps[run.step]
    if not kind.tick then return end
    local done, why = kind.tick(run, step)
    if done then forward(run) elseif done == false then finish(run, false, why) end
end

local running = false
local function watch()
    if running then return end
    running = true
    CreateThread(function()
        while next(runs) do
            for _, run in pairs(runs) do
                local ok, err = pcall(tick, run)
                if not ok then
                    print(('^1mission %s: %s^7'):format(run.plan.id, err))
                    finish(run, false)
                end
            end
            Wait(TICK_MS)
        end
        running = false
    end)
end

---@param src integer
---@param plan table
---@return boolean ok
---@return string? why
local function may(src, plan)
    if Missions.of(src) then return false, locale('mission_busy') end
    local ok, why = Can.check(src, plan.needs)
    if not ok then return false, why end
    local left = plan.every and Cooldown.left(('mission:%s:%s'):format(plan.id, Framework.charId(src))) or 0
    if left > 0 then return false, locale('mission_wait', Cooldown.text(left)) end
    return true
end

---@param src integer
---@param id string
---@return table?
local function planOf(src, id)
    local plan = Config.MissionList[id] or made[id] and made[id](src)
    if plan then plan.id = plan.id or id end
    return plan
end

---@param src integer
---@param plan string|table
---@return boolean ok
---@return string? why
function Missions.start(src, plan)
    if type(plan) == 'string' then plan = planOf(src, plan) end
    if not plan or not Framework.charId(src) then return false, locale('mission_none') end
    plan.id = plan.id or 'mission'
    local ok, why = may(src, plan)
    if not ok then return false, why end

    ok, why = Reward.take(src, plan.deposit, plan.id)
    if not ok then return false, why end
    local id = Framework.charId(src) --[[@as string]]
    if Missions.of(src) then -- the framework may wait while it takes money
        Reward.refund(src, plan.deposit, plan.id)
        return false, locale('mission_busy')
    end
    if plan.deposit then SetResourceKvp(SAVED .. id, json.encode(plan.deposit)) end

    count = count + 1
    local run = { id = count, plan = plan, people = { [id] = src }, payer = id, step = 1, data = {}, peds = {}, ends = plan.seconds and os.time() + plan.seconds }
    for _, member in ipairs(Crew and Crew.of(src) or {}) do
        if member ~= src and may(member, plan) then run.people[Framework.charId(member)] = member end
    end
    runs[count] = run
    begin(run)
    watch()
    return runs[run.id] ~= nil
end

---Ends a mission; the ones who are on it hear why.
---@param run Run
---@param why string? a text or a key from locales/
function Missions.fail(run, why) finish(run, false, why) end

-- ---- the kinds of steps

Missions.kind('go', {
    start = function(run, step)
        run.data.at = one(step.go)
        return { coords = run.data.at, route = true }
    end,
    tick = function(run, step)
        local src = near(run, run.data.at, step.radius or 8.0)
        if not src then return nil end
        if step.drive and run.vehicle and GetVehiclePedIsIn(GetPlayerPed(src), false) ~= run.vehicle then return nil end
        return true
    end,
})

Missions.kind('work', {
    start = function(run, step)
        run.data.at = one(step.work)
        return { coords = run.data.at, label = locale(step.label), route = true, press = true }
    end,
    press = function(run, step, src)
        return Work.run(src, {
            seconds = step.seconds or 5, label = locale(step.label), coords = run.data.at, distance = 4.0,
            anim = step.anim, scenario = step.scenario, prop = step.prop, game = step.game,
        })
    end,
})

Missions.kind('hand', {
    start = function(run, step)
        run.data.at = one(step.hand)
        return { coords = run.data.at, label = locale(step.label), route = true, press = true }
    end,
    press = function(run, step, src)
        local ok, why = Reward.take(src, step.price, run.plan.id)
        if not ok then tell(src, why --[[@as string]], 'error') end
        return ok
    end,
})

Missions.kind('talk', {
    start = function(run, step)
        run.data.at = one(step.talk)
        return { coords = run.data.at.xyz, npc = step.model and run.data.at, model = step.model, label = locale(step.label), route = true, press = true }
    end,
    press = function(_, step, src)
        if step.says then tell(src, locale(step.says), 'inform') end
        return true
    end,
})

Missions.kind('vehicle', {
    start = function(run, step)
        local at = one(step.at)
        local vehicle = CreateVehicleServerSetter(joaat(step.vehicle), step.type or 'automobile', at.x, at.y, at.z, at.w)
        local till = GetGameTimer() + 5000
        while not DoesEntityExist(vehicle) do
            if GetGameTimer() > till then error(('the vehicle %s could not be made'):format(step.vehicle)) end
            Wait(50)
        end
        if not runs[run.id] then return DeleteEntity(vehicle) end
        run.vehicle = vehicle
        return { coords = at.xyz, route = true }
    end,
    tick = function(run)
        for _, src in ipairs(here(run)) do
            if GetPedInVehicleSeat(run.vehicle, -1) == GetPlayerPed(src) then return true end
        end
    end,
})

Missions.kind('clear', {
    start = function(run, step)
        run.data.guards = {}
        for _, at in ipairs(step.clear) do
            local ped = Peds.make(step.model or 's_m_y_blackops_01', at, { kind = 'guard', weapon = step.weapon or 'WEAPON_PISTOL', accuracy = step.accuracy or 25 })
            if ped then
                run.peds[#run.peds + 1] = ped
                run.data.guards[#run.data.guards + 1] = ped
            end
        end
        if not runs[run.id] then
            for _, ped in ipairs(run.data.guards) do Peds.remove(ped) end
        end
        return { coords = step.clear[1].xyz, route = true }
    end,
    tick = function(run)
        for _, ped in ipairs(run.data.guards) do
            if Peds.alive(ped) then return nil end
        end
        return true
    end,
})

Missions.kind('hold', {
    start = function(run, step)
        run.data.at, run.data.held, run.data.bar = one(step.hold), 0, 0
        return { coords = run.data.at, route = true, circle = step.radius or 15.0 }
    end,
    tick = function(run, step)
        local data = run.data
        if not near(run, data.at, step.radius or 15.0) then return nil end
        data.held = data.held + TICK_MS / 1000
        local bar = math.floor(data.held / step.seconds * 20) / 20
        if bar ~= data.bar then
            data.bar = bar
            for _, src in ipairs(here(run)) do show(run, src) end
        end
        return data.held >= step.seconds or nil
    end,
})

Missions.kind('escort', {
    start = function(run, step)
        run.data.at = one(step.to)
        run.data.person = Peds.make(step.escort, one(step.from))
        if not runs[run.id] then return Peds.remove(run.data.person) end
        if run.data.person then run.peds[#run.peds + 1] = run.data.person end
        return { coords = run.data.at, route = true }
    end,
    tick = function(run, step)
        local person = run.data.person
        if not Peds.alive(person) then return false, 'mission_dead' end
        local at = GetEntityCoords(person)
        if #(at - run.data.at) < (step.radius or 6.0) then return true end
        if not run.data.leader or not Guard.near(run.data.leader, at, 40.0) then
            local leader = near(run, at, 12.0)
            if leader and leader ~= run.data.leader then
                run.data.leader = leader
                Peds.order(person, { kind = 'follow', who = leader, run = true })
            end
        end
    end,
})

-- Somebody who wants to be driven: he waits, gets in when the vehicle of the mission stops beside him, and gets out where he wanted to go.
local STOPPED <const> = 1.5 -- metres in a second
local REAR_RIGHT <const> = 2

---@param run Run
---@param at vector3
---@param radius number
---@return boolean
local function stopsAt(run, at, radius)
    local car = run.vehicle
    return car ~= nil and #(GetEntityCoords(car) - at) < radius and GetEntitySpeed(car) < STOPPED
end

Missions.kind('ride', {
    start = function(run, step)
        local from, data = one(step.from), run.data
        data.to = one(step.to)
        data.person = Peds.make(one(step.ride), from, { kind = 'stay' })
        if not runs[run.id] then return Peds.remove(data.person) end
        if data.person then run.peds[#run.peds + 1] = data.person end
        data.from = from.xyz
        return { coords = data.from, route = true }
    end,
    tick = function(run)
        local data = run.data
        if not Peds.alive(data.person) then return false, 'mission_dead' end
        if not data.called then
            if stopsAt(run, data.from, 12.0) then
                data.called = GetGameTimer()
                Peds.order(data.person, { kind = 'enter', vehicle = NetworkGetNetworkIdFromEntity(run.vehicle), seat = REAR_RIGHT })
            end
        elseif not data.inside then
            if GetVehiclePedIsIn(data.person, false) == run.vehicle then
                data.inside = true
                data.client = { coords = data.to, route = true }
                for _, src in ipairs(here(run)) do send(run, src) end
            elseif GetGameTimer() - data.called > 15000 then -- his way or the door is blocked
                SetPedIntoVehicle(data.person, run.vehicle, REAR_RIGHT)
                data.called = GetGameTimer()
            end
        elseif stopsAt(run, data.to, 14.0) then
            Peds.order(data.person, { kind = 'leave' })
            return true
        end
    end,
})

---One more enemy for the wave that runs; `who` has model, weapon, accuracy and health.
---@param run Run
---@param step table
---@param who table
---@return integer? ped
local function enemy(run, step, who)
    local ped = Peds.make(one(who.model or step.model or 'g_m_y_lost_01'), one(step.waves), {
        kind = 'hunt', weapon = who.weapon or step.weapon, accuracy = who.accuracy or step.accuracy or 20, health = who.health,
    })
    if not runs[run.id] then return Peds.remove(ped) end
    if ped then
        run.peds[#run.peds + 1] = ped
        run.data.guards[#run.data.guards + 1] = ped
    end
    return ped
end

-- One group of enemies after the other: the next one comes a moment after the last one is beaten. A boss is the last of them.
Missions.kind('waves', {
    start = function(run, step)
        run.data.wave, run.data.guards, run.data.next, run.data.waves = 0, {}, 0, #step.sets + (step.boss and 1 or 0)
        return { coords = step.waves[1].xyz, route = true }
    end,
    tick = function(run, step)
        local data = run.data
        local health, half = 0, data.boss and (step.boss.health or 200) / 2
        if data.boss and Peds.alive(data.boss) then health = GetEntityHealth(data.boss) end
        if half and health >= half then
            data.whole = true -- a new ped starts with the health of anybody, the game of a player gives him his own a moment later
        elseif health > 0 and data.whole and not data.called then
            data.called = true
            for _ = 1, step.boss.calls or 0 do enemy(run, step, {}) end
        end
        for _, ped in ipairs(data.guards) do
            if Peds.alive(ped) then return nil end
        end
        if data.wave == data.waves then return true end
        if data.wave > 0 and not data.beaten then
            data.beaten, data.next = true, GetGameTimer() + (step.pause or 8) * 1000
            for _, src in ipairs(here(run)) do tell(src, locale('mission_wave', data.wave, data.waves), 'inform') end
        end
        if GetGameTimer() < data.next or not near(run, step.waves[1].xyz, step.radius or 80.0) then return nil end

        for _, ped in ipairs(data.guards) do Peds.remove(ped) end
        data.bar = data.wave / data.waves
        data.wave, data.beaten, data.guards = data.wave + 1, nil, {}
        if data.wave > #step.sets then data.boss = enemy(run, step, step.boss) end
        for _ = 1, step.sets[data.wave] or 0 do enemy(run, step, {}) end
        if not runs[run.id] then return nil end
        for _, src in ipairs(here(run)) do show(run, src) end
    end,
})

RegisterNetEvent('{{name}}:missionPress', function(id, index)
    local src = source
    local run = Missions.of(src)
    if not run or run.id ~= id or run.step ~= index or run.data.busy or not Guard.allow(src, 'mission', 1, 3) then return end
    local data, step = run.data, run.plan.steps[run.step]
    local kind = kinds[data.word]
    local at = data.client and data.client.coords
    if not kind.press or not at or not Guard.near(src, at, 5.0) then return end
    if step.drive and run.vehicle and #(GetEntityCoords(run.vehicle) - at) > 40.0 then return tell(src, locale('mission_drive'), 'error') end
    data.busy = true
    local ok, done = pcall(kind.press, run, step, src)
    data.busy = nil
    if not ok then print(('^1mission %s: %s^7'):format(run.plan.id, done)) end
    if ok and done and runs[run.id] and run.data == data then forward(run) end
end)

-- ---- people who offer missions, giving up, coming back

local givers = {}
for _, giver in ipairs(Config.Missions.givers) do givers[giver.id] = giver end

---@param src integer
---@param giver table
---@return table
local function offers(src, giver)
    local rows = {}
    for _, id in ipairs(giver.missions) do
        local plan = planOf(src, id)
        if plan then
            local ok, why = may(src, plan)
            local text = locale(plan.text or '')
            if plan.deposit and plan.deposit.cash then text = ('%s %s'):format(text, locale('mission_deposit', plan.deposit.cash)) end
            rows[#rows + 1] = { id = id, title = locale(plan.title), text = text, button = locale('mission_start'), tone = 'go', off = not ok and why or nil }
        end
    end
    return { title = giver.name, rows = rows, empty = locale('mission_none') }
end

RegisterNetEvent('{{name}}:missionAsk', function(id)
    local src = source
    local giver = type(id) == 'string' and givers[id]
    if not giver or not Guard.allow(src, 'missionAsk', 1, 3) or not Framework.charId(src) or not Guard.near(src, giver.coords.xyz, 4.0) then return end
    Menu.show(src, offers(src, giver), function(_, picked)
        local why
        for _, mission in ipairs(giver.missions) do
            if mission == picked then
                local ok
                ok, why = Missions.start(src, mission)
                if ok then return nil end
            end
        end
        return offers(src, giver), why
    end, { coords = giver.coords.xyz, distance = 4.0 })
end)

RegisterCommand(Config.Missions.command, function(src)
    local run = src ~= 0 and Missions.of(src)
    if not run then
        if src ~= 0 then tell(src, locale('mission_none'), 'inform') end
        return
    end
    Menu.show(src, {
        title = locale(run.plan.title), text = locale('mission_mine', locale(run.plan.steps[run.step].text or run.plan.title)),
        rows = { { id = 'end', button = locale('mission_giveup'), tone = 'stop' } },
    }, function()
        local id = Framework.charId(src)
        if not runs[run.id] or not id or run.people[id] == nil then return nil end
        if id == run.payer or #here(run) < 2 then
            finish(run, false, 'mission_given_up')
        else
            run.people[id] = nil
            TriggerClientEvent('{{name}}:mission', src, false)
            Objective.hide(src)
        end
        return nil
    end)
end, false)

Framework.onLeave(function(src)
    for _, run in pairs(runs) do
        for id, member in pairs(run.people) do
            if member == src then run.people[id] = false end
        end
    end
end)

Framework.onLoad(function(src)
    local id = Framework.charId(src)
    if not id then return end
    local run = Missions.of(src)
    if run then
        run.people[id] = src
        return send(run, src)
    end
    local saved = GetResourceKvpString(SAVED .. id)
    if saved then -- the server stopped while this character was on a mission
        DeleteResourceKvp(SAVED .. id)
        Reward.refund(src, json.decode(saved), 'mission')
        tell(src, locale('mission_back'), 'inform')
    end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for _, run in pairs(runs) do
        if run.vehicle and DoesEntityExist(run.vehicle) then DeleteEntity(run.vehicle) end
    end
end)

if People then -- an answer of the module people may start one: { text = 'I am in.', mission = 'scrap_run' }
    People.on('mission', function(src, id)
        local _, why = Missions.start(src, id)
        return why
    end)
end

Activity.offer('mission')
local lists = {}
for _, plan in pairs(Config.MissionList) do
    lists[#lists + 1], lists[#lists + 2] = plan.reward or {}, plan.deposit or {}
    for _, step in ipairs(plan.steps) do lists[#lists + 1], lists[#lists + 2] = step.reward or {}, step.price or {} end
end
Reward.expect('missions', lists)
