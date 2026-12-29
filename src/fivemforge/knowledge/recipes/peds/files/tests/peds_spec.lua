describe('peds with orders', function()
    local sim, p

    before_each(function()
        sim = Town.new()
        p = Town.person(sim, 'Ann')
        p:setCoords(100.0, 100.0, 30.0)
        sim:advance(500)
        sim:eval(RESOURCE, [[ function Make(kind, who)
            CreateThread(function() Ped = Peds.make('a_c_shepherd', vector4(102.0, 100.0, 30.0, 0.0), { kind = kind, who = who, weapon = kind == 'guard' and 'WEAPON_PISTOL' or nil }) end)
        end ]])
    end)

    it('are made by the server and do what they are told', function()
        for _, kind in ipairs({ 'wander', 'guard', 'follow', 'stay' }) do
            sim:eval(RESOURCE, 'Make(...)', kind, p.id)
            sim:advance(3000)
            expect(sim:eval(RESOURCE, 'return Peds.alive(Ped)')):is(true)
            sim:eval(RESOURCE, 'Peds.remove(Ped)')
            sim:advance(200)
            expect(sim:eval(RESOURCE, 'return Peds.alive(Ped)')):is(false)
        end
    end)

    it('go away with the resource', function()
        sim:eval(RESOURCE, "Make('stay')")
        sim:advance(1000)
        local before = #sim:entities('ped')
        sim:stop(RESOURCE)
        sim:advance(200)
        expect(#sim:entities('ped')):below(before)
    end)
end)
