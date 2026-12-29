describe('farming', function()
    local sim, ann

    before_each(function()
        sim = Town.new({ items = { 'watering_can', 'test_seed', 'test_crop' }, config = {
            farming = "Config.Farming.beds = { vector3(900.0, 900.0, 30.0) } Config.Farming.seconds = 1 Config.Farming.plants = { test_seed = { label = 'Test', prop = 'prop_veg_crop_03_cab' } }",
            farming_server = 'Config.Farming.owner = true Config.Farming.wet = 10 Config.Farming.harvest = { test_seed = { minutes = 15, reward = { items = { test_crop = 2 } } } }',
        } })
        ann = Town.person(sim, 'Ann', { items = { watering_can = 1, test_seed = 1 } })
        ann:setCoords(900.0, 900.5, 30.0)
        sim:advance(1000)
    end)

    local function act(p, what)
        p:emit('{{name}}:bed', 1)
        sim:advance(300)
        Screen.pick(p, what)
        sim:advance(2500)
    end
    local function later(minutes) sim:eval(RESOURCE, 'local n, real = ..., os.time function os.time(t) return t and real(t) or real() + n * 60 end', minutes) end

    it('needs a seed, water and time', function()
        act(ann, 'test_seed')
        expect(Town.has(ann, 'test_seed')):is(0)
        later(600)
        act(ann, 'harvest')
        expect(Town.has(ann, 'test_crop')):is(0)
        act(ann, 'water')
        later(60)
        act(ann, 'harvest')
        expect(Town.has(ann, 'test_crop')):is(0) -- ten wet minutes of fifteen
        act(ann, 'water')
        later(6)
        act(ann, 'harvest')
        expect(Town.has(ann, 'test_crop')):is(2)
        act(ann, 'harvest')
        expect(Town.has(ann, 'test_crop')):is(2)
    end)

    it('grows on over a restart, and belongs to the one who planted', function()
        act(ann, 'test_seed')
        act(ann, 'water')
        later(11)
        act(ann, 'water')
        sim:restart(RESOURCE)
        sim:advance(1000)
        later(30)
        local bo = Town.person(sim, 'Bo')
        bo:setCoords(900.0, 900.5, 30.0)
        sim:advance(500)
        act(bo, 'harvest')
        expect(Town.has(bo, 'test_crop')):is(0)
        act(ann, 'harvest')
        expect(Town.has(ann, 'test_crop')):is(2)
    end)

    it('lets nobody work from far away', function()
        ann:setCoords(950.0, 900.0, 30.0)
        for _, wrong in ipairs({ 1, 2, 0, 1.5, 'x' }) do ann:emit('{{name}}:bed', wrong) end
        sim:advance(500)
        expect(Screen.menu(ann)):is(nil)
    end)
end)
