describe('police alert', function()
    local sim, officer, resting, civilian

    before_each(function()
        sim = Sim.new({ jobs = { police = { 'Recruit', 'Officer', 'Sergeant', 'Chief' } } })
        officer, resting, civilian = sim:join('Officer'), sim:join('Resting'), sim:join('Civilian')
        officer:login({ job = 'police', grade = 1, duty = true })
        resting:login({ job = 'police', grade = 1, duty = false })
        civilian:login({})
        sim:advance(1000)
    end)

    local function alert()
        local told = sim:eval('{{name}}', [[
            return Dispatch.alert({ title = 'Shop robbery', code = '10-90', coords = vector3(25.0, -1347.0, 29.5), urgent = true })
        ]])
        sim:advance(500)
        return told
    end

    it('tells officers on duty and nobody else', function()
        expect(alert()):is(1)
        expect(officer:notifications()):has('Shop robbery')
        expect(officer:blips('{{name}}')):count(1)
        expect(resting:blips('{{name}}')):count(0)
        expect(civilian:blips('{{name}}')):count(0)
    end)

    it('lets the blip fade', function()
        alert()
        sim:advance(91000)
        expect(officer:blips('{{name}}')):count(0)
    end)

    it('cannot be sent by a client', function()
        civilian:emit('{{name}}:dispatch', 'False alarm', '10-90', vector3(0.0, 0.0, 0.0), true)
        sim:advance(500)
        expect(officer:blips('{{name}}')):count(0)
        expect(sim:unhandled('{{name}}:dispatch')):count(1)
    end)
end)
