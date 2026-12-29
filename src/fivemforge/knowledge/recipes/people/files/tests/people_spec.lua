describe('people', function()
    local AT = vector4(100.0, 100.0, 30.0, 0.0)
    local sim, p

    before_each(function()
        sim = Town.new({ items = { 'test_fish' }, config = {
            people = "Config.People = { { id = 'test', name = 'Vera', model = 'a_f_m_beach_01', coords = vector4(100.0, 100.0, 30.0, 0.0) } }",
            people_server = [[ Config.Talk = { test = {
                start = { text = 'Hello', answers = {
                    { text = 'Trade', price = { items = { test_fish = 2 } }, reward = { cash = 50 }, goes = 'more' },
                    { text = 'Gift', reward = { cash = 5 }, every = 3600 },
                    { text = 'Rich', needs = { cash = 1000 } },
                    { text = 'Word', test = 3, goes = 'start' },
                } },
                more = { text = 'Thanks', answers = { { text = 'Bye' } } },
            } } ]],
        } })
        p = Town.person(sim, 'Ann', { items = { test_fish = 3 } })
        p:setCoords(AT.x, AT.y + 1.0, AT.z)
        sim:advance(1000)
    end)

    local function talk()
        Town.act(p, 'Talk to Vera')
        sim:advance(300)
        return Screen.menu(p)
    end

    it('trade once for every price, and go on talking', function()
        expect(talk().text):is('Hello')
        Screen.pick(p, 'start:1')
        expect(Town.money(p, 'cash')):is(50)
        expect(Screen.menu(p).text):is('Thanks')
        Screen.pick(p, 'more:1')
        talk()
        Screen.pick(p, 'start:1')
        expect(Town.money(p, 'cash')):is(50)
        expect(Town.has(p, 'test_fish')):is(1)
    end)

    it('give a gift only when it is time', function()
        talk()
        Screen.pick(p, 'start:2')
        talk()
        expect(Screen.row(p, 'start:2').off ~= nil):is(true)
        Screen.pick(p, 'start:2')
        expect(Town.money(p, 'cash')):is(5)
    end)

    it('do not offer what somebody may not choose', function()
        talk()
        expect(Screen.row(p, 'start:3').off ~= nil):is(true)
    end)

    it('call a word of another script', function()
        sim:eval(RESOURCE, "People.on('test', function(_, value) Heard = value end)")
        talk()
        Screen.pick(p, 'start:4')
        expect(sim:eval(RESOURCE, 'return Heard')):is(3)
    end)

    it('talk to nobody who is far away or invents a name', function()
        p:setCoords(200.0, 100.0, 30.0)
        for _, id in ipairs({ 'test', 'nobody', 1, {} }) do p:emit('{{name}}:talk', id) end
        sim:advance(500)
        expect(Screen.menu(p)):is(nil)
    end)
end)
