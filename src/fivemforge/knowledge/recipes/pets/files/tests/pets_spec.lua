describe('pets', function()
    local sim, p

    before_each(function()
        sim = Town.new()
        p = Town.person(sim, 'Ann', { cash = 600 })
        p:setCoords(100.0, 100.0, 30.0)
        sim:advance(500)
        p:command('pet')
        sim:advance(400)
    end)

    local function animals()
        local n = 0
        for _, ped in ipairs(sim:entities('ped')) do
            if ped.model == joaat('a_c_shepherd') then n = n + 1 end
        end
        return n
    end

    it('are adopted, called, told to sit, and go with their owner', function()
        Screen.pick(p, 'adopt:shepherd')
        expect(Town.money(p, 'cash')):is(100)
        Screen.pick(p, 'call')
        sim:advance(2000)
        Screen.pick(p, 'call')
        expect(animals()):is(1)
        Screen.pick(p, 'sit')
        expect(Screen.row(p, 'come') ~= nil):is(true)
        Screen.pick(p, 'home')
        expect(animals()):is(0)
        Screen.pick(p, 'call')
        sim:advance(2000)
        p:drop()
        sim:advance(500)
        expect(animals()):is(0)
    end)

    it('keep their name over a restart', function()
        Screen.pick(p, 'adopt:shepherd')
        Screen.pick(p, 'name', 'Rex')
        sim:restart(RESOURCE)
        sim:advance(1000)
        p:command('pet')
        sim:advance(400)
        expect(Screen.menu(p).title):is('Rex')
    end)

    it('cost money', function()
        Screen.pick(p, 'adopt:husky')
        expect(Town.money(p, 'cash')):is(600)
        expect(Screen.row(p, 'adopt:pug') ~= nil):is(true)
    end)
end)
