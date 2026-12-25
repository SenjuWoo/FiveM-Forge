describe('scheduler', function()
    local sim

    ---Moves the saved last run back, as if the server had been off for that long.
    local function missed(id, seconds)
        local saved = sim:kvp('{{name}}', 'server')
        saved['schedule:' .. id] = saved['schedule:' .. id] - seconds
    end

    local function add(code)
        sim:eval('{{name}}', 'Ran = Ran or {} ' .. code .. ' ; return true')
    end

    local function ran(id) return sim:eval('{{name}}', 'return Ran[...] or 0', id) end

    before_each(function()
        sim = Sim.new()
        sim:advance(1000) -- the rest of the resource has started too, before a restart
    end)

    it('runs a daily job once for the time it missed', function()
        add([[Schedule.daily('wages', '00:00', function() Ran.wages = (Ran.wages or 0) + 1 end)]])
        sim:advance(16000)
        expect(ran('wages'), 'a new job waits for its next time'):is(0)

        missed('wages', 3 * 86400)
        sim:advance(60000)
        expect(ran('wages')):is(1)
    end)

    it('runs a weekly job on its day', function()
        add([[Schedule.weekly('race', 'sat', '20:30', function(due) Ran.race = os.date('%a %H:%M', due) end)]])
        missed('race', 8 * 86400)
        sim:advance(16000)
        expect(ran('race')):is('Sat 20:30')
    end)

    it('repeats every n minutes and counts across a restart', function()
        local code = [[Schedule.every('market', 45, function() Ran.market = (Ran.market or 0) + 1 end)]]
        add(code)
        missed('market', 40 * 60)
        sim:restart('{{name}}')
        add(code)
        sim:advance(16000)
        expect(ran('market')):is(0)

        missed('market', 5 * 60)
        sim:advance(16000)
        expect(ran('market')):is(1)
    end)

    it('goes on after a job that fails', function()
        add([[
            Schedule.every('broken', 1, function() error('boom') end)
            Schedule.every('good', 1, function() Ran.good = (Ran.good or 0) + 1 end)
        ]])
        missed('broken', 60)
        missed('good', 60)
        sim:advance(16000)
        expect(ran('good')):is(1)
        expect(sim:errors('boom')):count(1)
    end)

    it('refuses a wrong time, day or a second job with the same id', function()
        for _, code in ipairs({
            [[Schedule.daily('a', '25:00', print)]],
            [[Schedule.daily('a', 'noon', print)]],
            [[Schedule.weekly('a', 'caturday', '10:00', print)]],
            [[Schedule.every('a', 0, print)]],
            [[Schedule.daily('b', '10:00', print) Schedule.daily('b', '11:00', print)]],
        }) do
            expect(sim:eval('{{name}}', ('return (pcall(function() %s end))'):format(code)), code):is(false)
        end
    end)
end)
