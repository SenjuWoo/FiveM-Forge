describe('hunting', function()
    local sim, p

    before_each(function()
        sim = Town.new({ items = { 'hunting_knife', 'raw_meat' }, config = {
            hunting = 'Config.Hunting.areas = { { coords = vector3(900.0, 900.0, 30.0), radius = 80.0 } } Config.Hunting.seconds = 2',
            hunting_server = "Config.Hunting.most = 1 Config.Hunting.every = 4 Config.Hunting.animals = { { chance = 1, model = 'a_c_deer', reward = { items = { raw_meat = 2 } } } }",
        } })
        p = Town.person(sim, 'Ann', { items = { hunting_knife = 1 } })
        sim:mock('TestVerticalProbeAgainstAllWater', false, 'client')
    end)

    local function animals()
        local list = {}
        for _, ped in ipairs(sim:eval(RESOURCE, "local out = {} for _, ped in ipairs(GetAllPeds()) do if GetEntityModel(ped) == joaat('a_c_deer') then out[#out + 1] = ped end end return out")) do list[#list + 1] = ped end
        return list
    end
    local function shoot(ped)
        sim:eval(RESOURCE, "Peds.alive = (function(real) return function(ped) return ped ~= Shot and real(ped) end end)(Peds.alive) Shot = ...", ped)
        sim:advance(3000)
    end

    it('brings animals while somebody is there, and no more than allowed', function()
        sim:advance(6000)
        expect(animals()):count(0)
        p:setCoords(900.0, 900.0, 30.0)
        sim:advance(20000)
        expect(animals()):count(1)
        p:setCoords(2000.0, 900.0, 30.0)
        sim:advance(5000)
        expect(animals()):count(0)
    end)

    it('gives meat once for a dead animal', function()
        p:setCoords(900.0, 900.0, 30.0)
        sim:advance(8000)
        local ped = animals()[1]
        local at = sim:eval(RESOURCE, 'return GetEntityCoords(...)', ped)
        p:setCoords(at.x + 1.0, at.y, at.z)
        p:emit('{{name}}:huntSkin', 1)
        sim:advance(4000)
        expect(Town.has(p, 'raw_meat')):is(0)
        shoot(ped)
        for _ = 1, 3 do p:emit('{{name}}:huntSkin', 1) end
        sim:advance(6000)
        expect(Town.has(p, 'raw_meat')):is(2)
    end)

    it('refuses a spot outside the area', function()
        p:eval(RESOURCE, "vector3 = (function(real) return function(x, y, z) return real(x + 4000.0, y, z) end end)(vector3)") -- a client that lies
        p:setCoords(900.0, 900.0, 30.0)
        sim:advance(10000)
        expect(animals()):count(0)
    end)
end)
