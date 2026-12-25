describe('safe zones', function()
    local INSIDE, OUTSIDE = vector3(298.6, -584.5, 43.3), vector3(1500.0, 1500.0, 50.0)
    local sim, attacker, victim

    ---What the server does with a hit: true when it was cancelled.
    local function hit(from, to)
        attacker:setCoords(from.x, from.y, from.z)
        victim:setCoords(to.x, to.y, to.z)
        sim:advance(1000)
        return sim:eval('{{name}}', [[
            local attacker, victim = ...
            TriggerEvent('weaponDamageEvent', attacker, { hitGlobalIds = { NetworkGetNetworkIdFromEntity(GetPlayerPed(victim)) }, weaponDamage = 50 })
            return not not WasEventCanceled()
        ]], attacker.id, victim.id)
    end

    before_each(function()
        sim = Sim.new()
        attacker, victim = sim:join('A'):login(), sim:join('B'):login()
    end)

    it('cancels a hit when one of the two stands inside', function()
        expect(hit(INSIDE, OUTSIDE)):is(true)
        expect(hit(OUTSIDE, INSIDE)):is(true)
        expect(hit(OUTSIDE, OUTSIDE)):is(false)
    end)

    it('cancels explosions inside', function()
        local code = [[
            TriggerEvent('explosionEvent', 1, { posX = (...).x, posY = (...).y, posZ = (...).z, explosionType = 1 })
            return not not WasEventCanceled()
        ]]
        expect(sim:eval('{{name}}', code, INSIDE)):is(true)
        expect(sim:eval('{{name}}', code, OUTSIDE)):is(false)
    end)

    it('tells the player on the way in and out', function()
        victim:setCoords(INSIDE.x, INSIDE.y, INSIDE.z)
        sim:advance(1000)
        victim:setCoords(OUTSIDE.x, OUTSIDE.y, OUTSIDE.z)
        sim:advance(1000)
        expect(victim:notifications()):has('safe zone')
        expect(victim:notifications()):has('left')
    end)
end)
