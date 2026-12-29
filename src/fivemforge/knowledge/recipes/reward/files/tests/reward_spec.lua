describe('rewards', function()
    local sim, p

    local function give(reward) return sim:eval('{{name}}', "local src, r = ... return Reward.give(src, r, 'test')", p.id, reward) end
    local function take(price) return sim:eval('{{name}}', "local src, r = ... return Reward.take(src, r, 'test')", p.id, price) end

    before_each(function()
        sim = Town.new({ items = { 'test_fish', 'test_ring' } })
        p = Town.person(sim, 'Ann', { cash = 100, bank = 50 })
    end)

    it('give money and items, and say what it was', function()
        local ok, text = give({ cash = 25, bank = 10, items = { test_fish = 2 } })
        expect(ok):is(true)
        expect(text):has('$25')
        expect(text):has('2x test fish')
        expect(Town.money(p, 'cash')):is(125)
        expect(Town.money(p, 'bank')):is(60)
        expect(Town.has(p, 'test_fish')):is(2)
    end)

    it('roll a number and one of several', function()
        for _ = 1, 20 do give({ cash = { 1, 3 }, oneOf = { { chance = 1, items = { test_fish = 1 } }, { chance = 1, items = { test_ring = 1 } } } }) end
        expect(Town.money(p, 'cash')):above(119)
        expect(Town.money(p, 'cash')):below(161)
        expect(Town.has(p, 'test_fish') + Town.has(p, 'test_ring')):is(20)
        give({ oneOf = { { chance = 0, cash = 1000000 }, { chance = 5, cash = 0 } } })
        expect(Town.money(p, 'cash')):below(1000)
    end)

    it('give nothing when one item has no room', function()
        sim:eval('{{name}}', "local add = Framework.addItem function Framework.addItem(s, item, n) return item ~= 'test_ring' and add(s, item, n) end")
        expect((give({ cash = 25, items = { test_fish = 1, test_ring = 1 } }))):is(false)
        expect(Town.has(p, 'test_fish')):is(0)
        expect(Town.money(p, 'cash')):is(100)
    end)

    it('take all of a price or nothing', function()
        expect((take({ cash = 60, bank = 60 }))):is(false)
        expect(Town.money(p, 'cash')):is(100)
        expect((take({ cash = 60, items = { test_fish = 1 } }))):is(false)
        expect(Town.money(p, 'cash')):is(100)
        give({ items = { test_fish = 2 } })
        expect((take({ cash = 60, bank = 50, items = { test_fish = 1 } }))):is(true)
        expect(Town.money(p, 'cash')):is(40)
        expect(Town.money(p, 'bank')):is(0)
        expect(Town.has(p, 'test_fish')):is(1)
        sim:eval('{{name}}', "Reward.refund(..., { cash = 60, items = { test_fish = 1 } }, 'test')", p.id)
        expect(Town.money(p, 'cash')):is(100)
        expect(Town.has(p, 'test_fish')):is(2)
    end)

    it('let other modules change money and add words', function()
        sim:eval('{{name}}', [[
            Reward.adjust(function(_, _, amount) return amount / 2 end)
            Reward.kind('test_points', function(_, value) return value .. ' points' end)
        ]])
        local _, text = give({ cash = 50, test_points = 7 })
        expect(Town.money(p, 'cash')):is(125)
        expect(text):has('7 points')
        give({ unheard_of = 1 })
        expect(sim:log('unheard_of')):count(1)
    end)
end)
