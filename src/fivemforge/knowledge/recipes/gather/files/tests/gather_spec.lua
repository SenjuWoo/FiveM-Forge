describe('gathering', function()
    local sim, p

    before_each(function()
        sim = Town.new({ items = { 'test_herb', 'test_knife' }, config = {
            gather = [[ Config.Gather.list = { test = { label = 'Pick', spots = { vector3(900.0, 900.0, 30.0), vector3(905.0, 900.0, 30.0) }, radius = 1.5, tool = 'test_knife', seconds = 2 } } ]],
            gather_server = [[ Config.Gather.yield = { test = { times = 2, back = 60, breaks = 0, needs = {}, reward = { items = { test_herb = 1 } } } } ]],
        } })
        p = Town.person(sim, 'Ann', { items = { test_knife = 1 } })
        p:setCoords(900.0, 900.5, 30.0)
        sim:advance(1000)
    end)

    local function pick()
        Town.act(p, 'Pick')
        sim:advance(3200)
    end

    it('gives something, runs empty and comes back', function()
        pick()
        pick()
        expect(Town.has(p, 'test_herb')):is(2)
        p:emit('{{name}}:gather', 'test', 1)
        sim:advance(3500)
        expect(Town.has(p, 'test_herb')):is(2)
        sim:advance(60000)
        pick()
        expect(Town.has(p, 'test_herb')):is(3)
    end)

    it('needs the tool, the place and the time', function()
        p:emit('{{name}}:gather', 'test', 2)
        for _, wrong in ipairs({ { 'test', 9 }, { 'test' }, { 'nothing', 1 }, { 1, 1 }, { 'test', 'x' } }) do p:emit('{{name}}:gather', wrong[1], wrong[2]) end
        sim:advance(4000)
        expect(Town.has(p, 'test_herb')):is(0)
        local other = Town.person(sim, 'Bo')
        other:setCoords(900.0, 900.0, 30.0)
        sim:advance(1000)
        Town.act(other, 'Pick')
        sim:advance(3500)
        expect(Town.has(other, 'test_herb')):is(0)
        expect(Town.notice(other)):has('test knife')
    end)

    it('gives nothing to somebody who walks away', function()
        Town.act(p, 'Pick')
        sim:advance(700)
        p:setCoords(950.0, 900.0, 30.0)
        sim:advance(4000)
        expect(Town.has(p, 'test_herb')):is(0)
    end)
end)
