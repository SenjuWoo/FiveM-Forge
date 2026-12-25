describe('minigame', function()
    local sim, p

    before_each(function()
        sim = Sim.new()
        p = sim:join('Thief')
        sim:advance(500)
        sim:eval('{{name}}', [[
            Results = {}
            function Play(src) CreateThread(function() Results[#Results + 1] = Minigame.play(src, 'lockpick') end) end
        ]])
    end)

    local function play()
        sim:eval('{{name}}', 'Play(...)', p.id)
        sim:advance(300)
    end

    local function results() return sim:eval('{{name}}', 'return Results') end

    it('reports a game that was won and one that was lost', function()
        play()
        sim:advance(2000)
        p:skillCheck(true)
        sim:advance(300)
        play()
        sim:advance(2000)
        p:skillCheck(false)
        sim:advance(300)
        expect(results()):equals({ true, false })
    end)

    it('refuses an answer faster than a person, or for no game at all', function()
        p:emit('{{name}}:minigameResult', 1, true)
        play()
        p:emit('{{name}}:minigameResult', 99, true)
        expect(results()):equals({})
        p:emit('{{name}}:minigameResult', 1, true)
        expect(results()):equals({ false })
    end)

    it('takes one game at a time', function()
        play()
        play()
        expect(results()):equals({ false })
    end)

    it('is lost without an answer and when the player leaves', function()
        play()
        sim:advance(31000)
        expect(results()):equals({ false })
        play()
        p:drop()
        sim:advance(300)
        expect(results()):equals({ false, false })
    end)
end)
