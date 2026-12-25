describe('exemptions', function()
    local sim, p

    before_each(function()
        sim = Sim.new()
        p = sim:join('Ann')
        sim:eval('{{name}}', [[
            Told = {}
            AddEventHandler('{{name}}:exempt', function(src, what, on, ms) Told[#Told + 1] = { src, what, on, ms } end)
        ]])
    end)

    local function told() return sim:eval('{{name}}', 'return Told') end
    local function exempt(...) sim:eval('{{name}}', 'Exempt(...)', ...) end

    it('are announced before and closed after', function()
        exempt(p.id, 'teleport', 2000)
        expect(told()):equals({ { p.id, 'teleport', true, 2000 } })
        sim:advance(2100)
        expect(told()[2]):equals({ p.id, 'teleport', false, 0 })
    end)

    it('close once when they overlap, at the later end', function()
        exempt(p.id, 'health', 1000)
        sim:advance(500)
        exempt(p.id, 'health', 2000)
        exempt(p.id, 'health', 100)
        sim:advance(1000)
        expect(told()):count(2)
        sim:advance(1100)
        expect(told()):count(3)
        expect(told()[3]):equals({ p.id, 'health', false, 0 })
    end)

    it('never last longer than half a minute', function()
        sim:export('{{name}}', 'exempt', p.id, 'noclip', 3600000)
        expect(told()[1][4]):is(30000)
    end)

    it('are for players who are here, and for known kinds', function()
        exempt(999, 'teleport')
        expect(told()):count(0)
        expect(function() exempt(p.id, 'everything') end):fails('no such exemption')
        exempt(p.id, 'teleport', 1000)
        p:drop()
        sim:advance(2000)
        expect(told()):count(1)
    end)

    it('cannot be had by asking', function()
        p:emit('{{name}}:exempt', p.id, 'teleport', true, 30000)
        expect(told()):count(0)
        expect(sim:errors('not safe for net')):count(1)
    end)
end)
