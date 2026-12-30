describe('the weather', function()
    local sim, p

    before_each(function()
        sim = Town.new({ config = { weather_server = 'Config.Weather.minutes = { 5, 5 } Config.Weather.every = { 100, 100 }' } })
        p = Town.person(sim, 'Ann')
        sim:advance(1000)
    end)
    local function now() return sim:eval(RESOURCE, "return GlobalState['{{ident}}_weather']") end

    it('changes by itself', function()
        local seen, count = {}, 0
        for _ = 1, 40 do
            if not seen[now().kind] then seen[now().kind], count = true, count + 1 end
            sim:advance(310000)
        end
        expect(count):above(2)
    end)

    it('has events that end again', function()
        expect(sim:eval(RESOURCE, "return Weather.event('storm', 1)")):is(true)
        expect(now().dark):is(false)
        sim:advance(61000)
        expect(now().kind):is('THUNDER')
        expect(now().dark):is(true)
        sim:advance(15 * 60000 + 2000)
        expect(now().dark):is(false)
    end)

    it('is only changed by staff', function()
        p:command('weather', 'XMAS', '60')
        sim:advance(300)
        expect(now().kind ~= 'XMAS'):is(true)
        expect(sim:warnings('may not use')):count(1)
        sim:console('weather', 'xmas', '60')
        sim:advance(300)
        expect(now().kind):is('XMAS')
        expect(sim:eval(RESOURCE, "return Weather.set('ROCKS')")):is(false)
    end)
end)
