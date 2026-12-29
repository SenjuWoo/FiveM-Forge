describe('crafting', function()
    local sim, p

    before_each(function()
        sim = Town.new({ items = { 'test_ore', 'test_bar' }, config = {
            crafting = "Config.Crafting.benches = { { id = 'test', label = 'bench', coords = vector3(900.0, 900.0, 30.0), radius = 1.5 } }",
            crafting_server = [[ Config.Crafting.recipes = { test = {
                { id = 'bar', label = 'Bar', from = { test_ore = 2 }, gives = { items = { test_bar = 1 } }, seconds = 2 },
                { id = 'secret', label = 'Secret', from = { test_ore = 1 }, gives = { items = { test_bar = 50 } }, seconds = 1, needs = { cash = 1000000 } },
            } } ]],
        } })
        p = Town.person(sim, 'Ann', { items = { test_ore = 5 } })
        p:setCoords(900.0, 900.5, 30.0)
        sim:advance(800)
        p:emit('{{name}}:bench', 1)
        sim:advance(400)
    end)

    it('makes as many as asked', function()
        Screen.pick(p, 'bar', 2)
        sim:advance(8000)
        expect(Town.has(p, 'test_bar')):is(2)
        expect(Town.has(p, 'test_ore')):is(1)
    end)

    it('gives the parts back when somebody walks away', function()
        Screen.pick(p, 'bar', 1)
        expect(Town.has(p, 'test_ore')):is(3)
        p:setCoords(950.0, 900.0, 30.0)
        sim:advance(6000)
        expect(Town.has(p, 'test_ore')):is(5)
        expect(Town.has(p, 'test_bar')):is(0)
    end)

    it('makes nothing that is closed, too much, or from far away', function()
        Screen.pick(p, 'secret')
        Screen.pick(p, 'bar', 50)
        sim:advance(5000)
        p:setCoords(950.0, 900.0, 30.0)
        Screen.pick(p, 'bar', 1)
        sim:advance(5000)
        expect(Town.has(p, 'test_ore')):is(5)
        expect(Town.has(p, 'test_bar')):is(0)
    end)
end)
