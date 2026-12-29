describe('timed work', function()
    local sim, p

    before_each(function()
        sim = Town.new()
        p = Town.person(sim, 'Ann'):setCoords(100.0, 100.0, 30.0)
        sim:advance(500)
        sim:eval('{{name}}', [[
            Results = {}
            function Start(src, o) CreateThread(function() Results[#Results + 1] = Work.run(src, o) end) end
        ]])
    end)

    local function start() sim:eval('{{name}}', 'Start(...)', p.id, { seconds = 4, label = 'Digging', scenario = 'WORLD_HUMAN_GARDENER_PLANT' }) sim:advance(300) end
    local function results() return sim:eval('{{name}}', 'return Results') end

    it('counts when the time is over', function()
        start()
        expect(p:progress()):has('Digging')
        sim:advance(2000)
        expect(results()):equals({})
        sim:advance(3000)
        expect(results()):equals({ true })
    end)

    it('does not count an answer that came too early or belongs to nothing', function()
        p:emit('{{name}}:workDone', 1, true)
        start()
        p:emit('{{name}}:workDone', 999, true)
        sim:advance(300)
        expect(results()):equals({})
        p:emit('{{name}}:workDone', (p:last('{{name}}:work')), true)
        sim:advance(300)
        expect(results()):equals({ false })
    end)

    it('does not count for somebody who walked away or left', function()
        start()
        p:setCoords(150.0, 100.0, 30.0)
        sim:advance(6000)
        expect(results()):equals({ false })
        p:setCoords(100.0, 100.0, 30.0)
        start()
        p:drop()
        sim:advance(1000)
        expect(results()):equals({ false, false })
    end)

    it('is one at a time', function()
        start()
        start()
        expect(results()):equals({ false })
    end)
end)
