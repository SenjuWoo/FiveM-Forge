describe('police alert', function()
    local sim, officer, resting, civilian

    before_each(function()
        sim = Town.new({ jobs = { police = { 'Recruit', 'Officer', 'Sergeant', 'Chief' } } })
        officer, resting = Town.person(sim, 'Officer', { job = 'police' }), Town.person(sim, 'Resting', { job = 'police' })
        civilian = Town.person(sim, 'Civilian')
        sim:advance(500)
        sim:eval('{{name}}', 'Framework.setDuty(..., false)', resting.id)
        sim:advance(1000)
    end)

    -- other parts of the resource may have blips of their own
    local function alerts(p)
        local list = {}
        for _, blip in ipairs(p:blips('{{name}}')) do
            if blip.name:find('Shop robbery') or blip.name:find('False alarm') then list[#list + 1] = blip end
        end
        return list
    end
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
        expect(alerts(officer)):count(1)
        expect(alerts(resting)):count(0)
        expect(alerts(civilian)):count(0)
    end)

    it('knows how many are on duty', function()
        expect(sim:eval('{{name}}', 'return Dispatch.count()')):is(1)
    end)

    it('lets the blip fade', function()
        alert()
        sim:advance(91000)
        expect(alerts(officer)):count(0)
    end)

    it('cannot be sent by a client', function()
        civilian:emit('{{name}}:dispatch', 'False alarm', '10-90', vector3(0.0, 0.0, 0.0), true)
        sim:advance(500)
        expect(alerts(officer)):count(0)
        expect(sim:unhandled('{{name}}:dispatch')):count(1)
    end)
end)
