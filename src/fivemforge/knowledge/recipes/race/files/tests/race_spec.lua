describe('races', function()
    local sim, ann, bo

    local function driver(name, cash)
        local p = Town.person(sim, name, { cash = cash })
        p:setCoords(900.0, 900.0, 30.0)
        local car = sim:spawn('vehicle', 'sultan', vector3(900.0, 900.0, 30.0))
        p:enter(car, -1)
        sim:advance(600)
        return p
    end
    before_each(function()
        sim = Town.new({ config = {
            race = "Config.Race.radius = 10.0 Config.Race.tracks = { { id = 'test', label = 'Test', laps = 2, points = { vector3(900.0, 900.0, 30.0), vector3(1000.0, 900.0, 30.0) } } }",
            race_server = 'Config.Race.fee = 100 Config.Race.fewest = 2 Config.Race.wait = 5 Config.Race.shares = { 60, 30, 10 }',
        } })
        sim:mock('CreateCheckpoint', 1, 'client')
        ann, bo = driver('Ann', 100), driver('Bo', 100)
    end)

    local function join(p)
        p:emit('{{name}}:race', 'test')
        sim:advance(400)
        Screen.pick(p, 'join')
    end
    local function to(p, x)
        p:setCoords(x, 900.0, 30.0)
        sim:advance(500)
    end

    it('pay the first ones from the pot, once every point was passed', function()
        join(ann)
        join(bo)
        expect(Town.money(ann, 'cash') + Town.money(bo, 'cash')):is(0)
        sim:advance(6000)
        to(bo, 900.0) -- stands on the finish without driving
        expect(Town.money(bo, 'cash')):is(0)
        for _, x in ipairs({ 1000.0, 900.0, 1000.0, 900.0 }) do to(ann, x) end
        expect(Town.money(ann, 'cash')):is(140)
        for _, x in ipairs({ 1000.0, 900.0, 1000.0, 900.0 }) do to(bo, x) end
        expect(Town.money(bo, 'cash')):is(60)
        ann:emit('{{name}}:race', 'test')
        sim:advance(400)
        Screen.pick(ann, 'best')
        expect(Screen.menu(ann).rows[1].title):has(Town.name(ann))
    end)

    it('give the money back when nobody else comes', function()
        join(ann)
        sim:advance(7000)
        expect(Town.money(ann, 'cash')):is(100)
    end)

    it('take nobody without a car or money', function()
        bo:leave()
        sim:advance(300)
        join(bo)
        expect(Town.money(bo, 'cash')):is(100)
        local cid = driver('Cid', 50)
        join(cid)
        expect(Town.money(cid, 'cash')):is(50)
    end)
end)
