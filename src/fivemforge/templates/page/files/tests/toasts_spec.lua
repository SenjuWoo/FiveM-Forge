local sim, ann

before_each(function()
    sim = Sim.new()
    ann = sim:join('Ann')
    ann:nui('ready')
end)

describe('messages', function()
    it('come from the server and from other client scripts', function()
        sim:broadcast('{{name}}:notify', { text = 'Paid.', tone = 'good' })
        sim:advance(200)
        ann:export('{{name}}', 'notify', 'Only words')
        local shown = ann:nuiMessages('toast')
        expect(shown):count(2)
        expect(shown[2].data):has({ text = 'Only words' })
        expect(shown[1].data):has({ text = 'Paid.', tone = 'good', time = 5000 })
        expect(ann:nuiFocus()):is(false)
    end)
end)

describe('the progress bar', function()
    ---@param options string Lua
    local function work(options)
        ann:eval('{{name}}', ("Done = nil CreateThread(function() Done = exports['{{name}}']:progress(%s) end)"):format(options))
        sim:advance(100)
    end
    local function done() return ann:eval('{{name}}', 'return Done') end

    it('is true when it was full', function()
        work("{ label = 'Repairing', seconds = 3 }")
        sim:advance(2000)
        expect(done()):is(nil)
        sim:advance(1500)
        expect(done()):is(true)
    end)

    it('is false when the player stops it, dies, or another one runs', function()
        work("{ label = 'Repairing', seconds = 3, cancel = true }")
        ann:press(73)
        sim:advance(200)
        expect(done()):is(false)

        work("{ label = 'Repairing', seconds = 3 }")
        expect(ann:export('{{name}}', 'progress', { label = 'Another', seconds = 1 })):is(false)
        ann:mock('IsPedDeadOrDying', true)
        sim:advance(200)
        expect(done()):is(false)
    end)
end)
