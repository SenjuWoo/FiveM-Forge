describe('what clients create', function()
    local HERE <const> = vector3(0.0, 0.0, 70.0)
    local FILE <const> = '{{name}}/server/entity_watch.lua'
    local sim, p

    local function world(change)
        sim = Sim.new({ files = change and { [FILE] = change } })
        p = sim:join({ name = 'Ann', coords = HERE })
    end

    local function listed()
        sim:console('entitywatch')
        return sim:log('0x')
    end

    before_each(function() world() end)

    it('is counted by model, with the script and the player', function()
        p:create('vehicle', 'adder', HERE, { createdBy = 'carshow' })
        p:create('vehicle', 'adder', HERE, { createdBy = 'carshow' })
        p:create('object', 'prop_barrel_01a', HERE)
        expect(sim:entities()):count(3)
        local list = listed()
        expect(list):count(2)
        expect(list[1]):has(('0x%08X'):format(`adder` & 0xFFFFFFFF))
        expect(list[1]):has('2  vehicle')
        expect(list[1]):has('script carshow, last by Ann')
        expect(list[2]):has('script unknown')
    end)

    it('leaves out traffic, pedestrians and what the server makes', function()
        p:create('ped', 'a_m_m_business_01', HERE, { population = 5 })
        sim:eval('{{name}}', "CreateVehicleServerSetter(`adder`, 'automobile', 0.0, 0.0, 70.0, 0.0)")
        sim:advance(200)
        expect(listed()):count(0)
    end)

    it('refuses only when told to, and never what is allowed', function()
        world(function(text)
            return (text:gsub('REFUSE <const> = false', 'REFUSE <const> = true'):gsub('ALLOWED <const> = {}', 'ALLOWED <const> = { [`prop_barrel_01a`] = true }'))
        end)
        expect(p:create('vehicle', 'adder', HERE)):is(nil)
        expect(p:create('object', 'prop_barrel_01a', HERE)):exists()
        expect(p:create('ped', 'a_m_m_business_01', HERE, { population = 5 })):exists()
        expect(listed()):count(1)
    end)

    it('does not fill the memory with made up models', function()
        world(function(text) return (text:gsub('ROWS <const> = 500', 'ROWS <const> = 3')) end)
        for i = 1, 10 do p:create('object', 1000 + i, HERE) end
        expect(listed()):count(3)
        expect(sim:log('7 more not listed')):count(1)
    end)

    it('shows the list to nobody without the right', function()
        p:create('object', 'prop_barrel_01a', HERE)
        p:command('entitywatch')
        expect(sim:log('0x')):count(0)
        sim:warnings('entitywatch')
    end)
end)
