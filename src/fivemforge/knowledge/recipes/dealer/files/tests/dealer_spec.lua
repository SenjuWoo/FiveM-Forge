describe('a dealer', function()
    local sim, p

    local function start(more)
        sim = Town.new({ items = { 'test_fish', 'test_rod' }, config = {
            dealer = "Config.Dealer = { { id = 'test', name = 'Rosa', model = 'a_f_m_salton_01', moves = 2, places = { vector4(900.0, 900.0, 30.0, 0.0), vector4(900.0, 960.0, 30.0, 0.0) } } }",
            dealer_server = "Config.Trade = { test = { text = 'Hi', buys = { test_fish = { price = 10, fall = 0.5, floor = 0.1, hours = 1 } }, sells = { test_rod = 30 } } } " .. (more or ''),
        } })
        p = Town.person(sim, 'Ann', { cash = 50, items = { test_fish = 4 } })
        sim:advance(500)
    end
    local function talk()
        local place = sim:eval(RESOURCE, "return GlobalState['{{ident}}_dealer:test']")
        p:setCoords(900.0, place == 1 and 901.0 or 961.0, 30.0)
        sim:advance(1200)
        Town.act(p, 'Trade with Rosa')
        sim:advance(400)
    end

    it('pays less for every piece', function()
        start()
        talk()
        expect(Screen.row(p, 'sell:test_fish').plate):is('$10')
        Screen.pick(p, 'sell:test_fish', 2)
        expect(Town.money(p, 'cash')):is(65)
        expect(Town.has(p, 'test_fish')):is(2)
        Screen.pick(p, 'sell:test_fish', 4)
        expect(Town.has(p, 'test_fish')):is(2)
    end)

    it('sells for money, and only what can be paid', function()
        start()
        talk()
        Screen.pick(p, 'buy')
        Screen.pick(p, 'buy:test_rod', 2)
        expect(Town.has(p, 'test_rod')):is(0)
        Screen.pick(p, 'buy:test_rod', 1)
        expect(Town.has(p, 'test_rod')):is(1)
        expect(Town.money(p, 'cash')):is(20)
    end)

    it('trades only where he stands, and with whom he wants', function()
        start()
        p:setCoords(1200.0, 900.0, 30.0)
        for _, id in ipairs({ 'test', 'x', 1, {} }) do p:emit('{{name}}:dealer', id) end
        sim:advance(500)
        expect(Screen.menu(p)):is(nil)
        start('Config.Trade.test.needs = { cash = 1000 }')
        talk()
        expect(Screen.menu(p)):is(nil)
    end)
end)
