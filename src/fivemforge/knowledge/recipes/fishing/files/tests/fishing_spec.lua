describe('fishing', function()
    local sim, p

    before_each(function()
        sim = Town.new({ items = { 'fishing_rod', 'fish_bait', 'test_fish' }, config = {
            fishing = "Config.Fishing.places = { { label = 'Test', coords = vector3(900.0, 900.0, 30.0), radius = 20.0, fish = 'test' } }",
            fishing_server = "Config.Fishing.seconds = { 2, 2 } Config.Fishing.fish = { test = { { chance = 1, reward = { items = { test_fish = 1 } } }, { chance = 1000, needs = { cash = 1000000 }, reward = { cash = 5000 } } } }",
        } })
        p = Town.person(sim, 'Ann', { items = { fishing_rod = 1, fish_bait = 2 } })
        p:setCoords(905.0, 900.0, 30.0)
        sim:advance(800)
        sim:eval(RESOURCE, 'Won = true function Minigame.play() Wait(1000) return Won end')
    end)

    it('catches until the bait is gone', function()
        p:emit('{{name}}:fish')
        sim:advance(15000)
        expect(Town.has(p, 'test_fish')):is(2)
        expect(Town.has(p, 'fish_bait')):is(0)
        expect(Town.money(p, 'cash')):is(0)
    end)

    it('loses the bait and not the rod when the fish gets away', function()
        sim:eval(RESOURCE, 'Won = false')
        p:emit('{{name}}:fish')
        sim:advance(15000)
        expect(Town.has(p, 'test_fish')):is(0)
        expect(Town.has(p, 'fish_bait')):is(0)
        expect(Town.has(p, 'fishing_rod')):is(1)
    end)

    it('fishes with one line, and only at a place with a rod', function()
        for _ = 1, 10 do p:emit('{{name}}:fish') end
        sim:advance(5000)
        expect(Town.has(p, 'test_fish')):is(1)
        sim:advance(15000)
        local other = Town.person(sim, 'Bo', { items = { fish_bait = 2 } })
        other:setCoords(905.0, 900.0, 30.0)
        sim:advance(500)
        other:emit('{{name}}:fish')
        sim:advance(6000)
        p:setCoords(990.0, 900.0, 30.0)
        p:emit('{{name}}:fish')
        sim:advance(6000)
        expect(Town.has(other, 'test_fish')):is(0)
        expect(Town.has(p, 'test_fish')):is(2)
    end)
end)
