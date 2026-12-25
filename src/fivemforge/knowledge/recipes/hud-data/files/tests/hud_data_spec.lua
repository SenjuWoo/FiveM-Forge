describe('hud data', function()
    local sim, p

    before_each(function()
        sim = Sim.new()
        p = sim:join('Player')
        p:eval('{{name}}', 'Calls = 0 HudData.on(function(data) Calls = Calls + 1 Seen = data end)')
    end)

    local function seen() return p:eval('{{name}}', 'return Seen') end

    it('has nothing without a character', function()
        sim:advance(1000)
        expect(seen()):is(nil)
    end)

    it('follows money, job and logout', function()
        p:login({ job = 'police', grade = 1, duty = true, cash = 500, bank = 900 })
        sim:advance(1000)
        expect(seen()):has({ cash = 500, bank = 900, duty = true })
        expect(seen().hunger):above(50)
        expect(seen().job):matches('%a')

        p:setMoney('cash', 450)
        sim:advance(1000)
        expect(seen().cash):is(450)

        local before = seen().job
--@if framework=own
        p:setJob('ambulance', 1, true)
--@else
        p:setJob('mechanic', 0, true)
--@end
        sim:advance(1000)
        expect(seen().job).never:is(before)

        p:logout()
        sim:advance(1000)
        expect(seen()):is(nil)
    end)

    it('is quiet while nothing changes', function()
        p:login({ cash = 500 })
        sim:advance(2000)
        local calls = p:eval('{{name}}', 'return Calls')
        sim:advance(5000)
        expect(p:eval('{{name}}', 'return Calls') - calls):below(2)
    end)
end)
