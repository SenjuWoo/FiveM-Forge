describe('missions', function()
    local sim, p

    local function start(plan, person)
        sim = Town.new({ items = { 'test_box' }, config = {
            missions = "Config.Missions.keep = 20 Config.Missions.givers = { { id = 'test', name = 'Otis', model = 's_m_m_dockwork_01', coords = vector4(900.0, 900.0, 30.0, 0.0), missions = { 'test' } } }",
            missions_server = 'Config.MissionList = { test = ' .. plan .. ' }',
        } })
        p = Town.person(sim, 'Ann', person)
        p:setCoords(900.0, 901.0, 30.0)
        sim:advance(1200)
    end
    local function begin(who)
        who = who or p
        who:emit('{{name}}:missionAsk', 'test')
        sim:advance(400)
        Screen.pick(who, 'test')
        sim:advance(500)
    end
    local function press(who)
        local _, now = nil, (who or p):last('{{name}}:mission')
        if now then (who or p):emit('{{name}}:missionPress', now.run, now.step) end
        sim:advance(4000)
    end
    local function mine(who) return sim:eval(RESOURCE, 'local run = Missions.of(...) return run and run.step or false', (who or p).id) end

    local TRIP <const> = [[{ title = 'Test', every = 600, seconds = 600, deposit = { cash = 100 }, reward = { cash = 40 }, steps = {
        { go = { vector3(950.0, 900.0, 30.0), vector3(950.0, 900.0, 30.0) }, radius = 5.0 },
        { work = vector3(950.0, 900.0, 30.0), label = 'Work', seconds = 2, reward = { items = { test_box = 1 } } },
        { hand = vector3(900.0, 900.0, 30.0), label = 'Hand in', price = { items = { test_box = 1 } } },
    } }]]

    it('go from step to step, by place, work and things', function()
        start(TRIP, { cash = 100 })
        begin()
        expect(Town.money(p, 'cash')):is(0)
        press() -- far away: nothing
        expect(mine()):is(1)
        p:setCoords(950.0, 900.0, 30.0)
        sim:advance(1500)
        expect(mine()):is(2)
        press()
        expect(mine()):is(3)
        expect(Town.has(p, 'test_box')):is(1)
        press()
        expect(mine()):is(3)
        p:setCoords(900.0, 901.0, 30.0)
        sim:advance(500)
        press()
        expect(mine()):is(false)
        expect(Town.money(p, 'cash')):is(140)
        begin()
        expect(mine()):is(false) -- not again yet
    end)

    it('fail when the time is up, and keep the deposit', function()
        start(TRIP, { cash = 100 })
        begin()
        sim:eval(RESOURCE, 'local real = os.time function os.time(t) return t and real(t) or real() + 700 end')
        sim:advance(1500)
        expect(mine()):is(false)
        expect(Town.money(p, 'cash')):is(0)
    end)

    it('give the deposit back after a restart of the server', function()
        start(TRIP, { cash = 100 })
        begin()
        sim:restart(RESOURCE)
        sim:advance(2000)
        expect(mine()):is(false)
        expect(Town.money(p, 'cash')):is(100)
        sim:restart(RESOURCE)
        sim:advance(2000)
        expect(Town.money(p, 'cash')):is(100)
    end)

    it('hold a place, clear guards, bring somebody home', function()
        start([[{ title = 'Test', steps = {
            { hold = vector3(900.0, 900.0, 30.0), radius = 10.0, seconds = 5 },
            { clear = { vector4(930.0, 900.0, 30.0, 0.0), vector4(932.0, 900.0, 30.0, 0.0) } },
            { escort = 'a_m_m_farmer_01', from = vector4(903.0, 900.0, 30.0, 0.0), to = vector3(960.0, 900.0, 30.0) },
        } }]])
        begin()
        sim:advance(7000)
        expect(mine()):is(2)
        sim:eval(RESOURCE, 'Alive = Peds.alive function Peds.alive() return false end')
        sim:advance(800)
        sim:eval(RESOURCE, 'Peds.alive = Alive')
        sim:advance(2000)
        expect(mine()):is(3)
        sim:eval(RESOURCE, 'local real = GetEntityCoords function GetEntityCoords(e) return Entity(e).state["{{ident}}_order"] and vector3(959.0, 900.0, 30.0) or real(e) end')
        sim:advance(1500)
        expect(mine()):is(false)
    end)

    it('give a vehicle, and are over when it is gone', function()
        start([[{ title = 'Test', steps = { { vehicle = 'mule', at = vector4(905.0, 900.0, 30.0, 0.0) }, { go = vector3(990.0, 900.0, 30.0), drive = true } } }]])
        begin()
        sim:advance(1000)
        local vehicle = sim:entities('vehicle')[1]
        expect(vehicle ~= nil):is(true)
        p:enter(vehicle, -1)
        sim:advance(1500)
        expect(mine()):is(2)
        sim:eval(RESOURCE, 'DeleteEntity(Missions.of(...).vehicle)', p.id)
        sim:advance(1500)
        expect(mine()):is(false)
    end)

    it('give the deposit back when a step cannot be set up', function()
        start("{ title = 'Test', deposit = { cash = 100 }, steps = { { jump = 3 } } }", { cash = 100 })
        begin()
        expect(mine()):is(false)
        expect(Town.money(p, 'cash')):is(100)
        expect(#sim:log('without a known word')):is(1)
    end)

    it('drive somebody from place to place', function()
        start([[{ title = 'Test', steps = {
            { vehicle = 'taxi', at = vector4(905.0, 900.0, 30.0, 0.0) },
            { ride = 'a_m_m_farmer_01', from = vector4(950.0, 900.0, 30.0, 0.0), to = vector3(990.0, 900.0, 30.0) },
        } }]])
        begin()
        local vehicle = sim:entities('vehicle')[1]
        p:enter(vehicle, -1)
        sim:advance(1500)
        expect(mine()):is(2)
        local function drive(x) sim:eval(RESOURCE, 'local car, x = ... SetEntityCoords(car, x, 900.0, 30.0)', vehicle, x) p:setCoords(x, 900.0, 30.0) sim:advance(1500) end
        drive(990.0) -- without the customer
        expect(mine()):is(2)
        drive(950.0)
        sim:advance(18000) -- nobody walks in the simulator: after a while he is put into the car
        expect(p:last('{{name}}:mission').place.coords.x):is(990.0)
        drive(990.0)
        expect(mine()):is(false)
    end)

    it('send one wave after the other', function()
        start("{ title = 'Test', steps = { { waves = { vector4(910.0, 900.0, 30.0, 0.0) }, sets = { 1, 2 }, pause = 2 } } }")
        begin()
        sim:advance(1500)
        local function guards() return sim:eval(RESOURCE, 'local run = Missions.of(...) return run and #run.data.guards or 0', p.id) end
        local function beat()
            sim:eval(RESOURCE, 'Alive = Peds.alive function Peds.alive() return false end')
            sim:advance(700)
            sim:eval(RESOURCE, 'Peds.alive = Alive')
        end
        expect(guards()):is(1)
        beat()
        expect(guards()):is(1)
        sim:advance(3000)
        expect(guards()):is(2)
        beat()
        expect(mine()):is(false)
    end)

    it('end with a boss who calls for help', function()
        start("{ title = 'Test', steps = { { waves = { vector4(910.0, 900.0, 30.0, 0.0) }, sets = { 1 }, pause = 1, boss = { model = 'g_m_m_chicold_01', health = 900, calls = 2 } } } }")
        begin()
        sim:advance(1500)
        sim:eval(RESOURCE, 'Alive = Peds.alive function Peds.alive() return false end')
        sim:advance(700)
        sim:eval(RESOURCE, 'Peds.alive = Alive')
        sim:advance(4000) -- he comes and gets his order
        local function data(what) return sim:eval(RESOURCE, 'local run = Missions.of(...) return ' .. what, p.id) end
        expect(data('#run.data.guards')):is(1)
        expect(data('GetEntityHealth(run.data.boss)')):is(900)
        p:eval(RESOURCE, 'SetEntityHealth(NetworkGetEntityFromNetworkId(...), 400)', data('NetworkGetNetworkIdFromEntity(run.data.boss)'))
        sim:advance(1500)
        expect(data('#run.data.guards')):is(3)
    end)

    it('wait a while for somebody who is gone', function()
        start(TRIP, { cash = 100 })
        begin()
        sim:eval(RESOURCE, 'Missions.onEnd(function(_, good) Ended = good end)')
        p:drop()
        sim:advance(5000)
        expect(sim:eval(RESOURCE, 'return Ended')):is(nil)
        sim:advance(30000)
        expect(sim:eval(RESOURCE, 'return Ended')):is(false)
    end)
end)
