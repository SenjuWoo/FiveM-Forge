describe('things made by the server', function()
    local sim, p

    before_each(function()
        sim = Sim.new({ convars = { sv_entityLockdown = 'strict' } })
        p = sim:join('Ann'):login():setCoords(0.0, 0.0, 70.0)
        sim:advance(500)
    end)

    local function cone(src, bucket)
        return sim:eval('{{name}}', [[local src, bucket = ... return Spawner.object('prop_roadcone02a', vector4(1.0, 2.0, 70.0, 90.0), src, bucket)]], src, bucket)
    end

    it('exist at once, with entity lockdown strict', function()
        sim:eval('{{name}}', [[
            Spawner.ped('s_m_y_cop_01', vector4(1.0, 0.0, 70.0, 0.0))
            Spawner.vehicle('sultan', 'automobile', vector4(5.0, 0.0, 70.0, 0.0))
        ]])
        cone()
        expect(#sim:entities('ped') + #sim:entities('vehicle')):above(1)
        sim:advance(200)
        local object = sim:entities('object')[1]
        expect(object.model):is(`prop_roadcone02a`)
        expect(object.heading):near(90.0, 0.1)
    end)

    it('have a limit per player', function()
        for _ = 1, 5 do expect((cone(p.id))):above(0) end
        local entity, reason = cone(p.id)
        expect(entity):is(nil)
        expect(reason):is('player_limit')
        expect((cone())):above(0)
    end)

    it('have a limit in total, and room again after a removal', function()
        for _ = 1, 200 do cone() end
        expect((select(2, cone()))):is('total_limit')
        sim:eval('{{name}}', "DeleteEntity(GetAllObjects()[1])")
        sim:advance(100)
        local entity = cone()
        expect(entity):above(0)
        sim:eval('{{name}}', 'Spawner.remove(...)', entity)
        expect(sim:entities('object')):count(199)
    end)

    it('appear in the world of the player', function()
        sim:eval('{{name}}', 'SetPlayerRoutingBucket(..., 7)', p.id)
        cone(p.id)
        cone(nil, 9)
        expect(sim:entities('object')[1].bucket):is(7)
        expect(sim:entities('object')[2].bucket):is(9)
    end)

    it('go with the player, the others stay', function()
        cone(p.id)
        cone()
        p:drop()
        sim:advance(200)
        expect(sim:entities('object')):count(1)
    end)

    it('go when the resource stops', function()
        cone(p.id)
        cone()
        sim:stop('{{name}}')
        sim:advance(200)
        expect(sim:entities('object')):count(0)
    end)
end)
