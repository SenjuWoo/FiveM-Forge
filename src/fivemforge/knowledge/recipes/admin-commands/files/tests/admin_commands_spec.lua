describe('staff commands', function()
    local sim, staff, guest

    before_each(function()
        sim = Sim.new()
        staff, guest = sim:join('Staff'), sim:join('Guest')
        sim:advance(3000) -- a framework may show its character screen first: somewhere else, in a bucket of its own
        for player, at in pairs({ [staff] = vector3(100.0, 100.0, 30.0), [guest] = vector3(900.0, 900.0, 30.0) }) do
            sim:eval('{{name}}', 'SetPlayerRoutingBucket(...)', player.id, 0)
            player:setCoords(at.x, at.y, at.z)
        end
        for _, name in ipairs({ 'goto', 'bring', 'return', 'freeze', 'dv', 'announce' }) do staff:allow('command.' .. name) end
        sim:advance(500)
    end)

    it('brings a player and sends it back', function()
        if #sim:log('/bring exists already') > 0 then return end -- the framework has its own
        staff:command('bring ' .. guest.id)
        sim:advance(500)
        expect(#(guest:coords() - staff:coords())):below(3)

        staff:command('return ' .. guest.id)
        sim:advance(500)
        expect(guest:coords().x):near(900.0, 2)
    end)

    it('does nothing without the right', function()
        guest:command('bring ' .. staff.id)
        guest:command('dv 50')
        sim:advance(500)
        expect(staff:coords().x):near(100.0, 2)
        expect(sim:warnings('may not use')):count(2)
    end)

    it('deletes empty vehicles only', function()
        if #sim:log('/dv exists already') > 0 then return end -- the framework has its own
        sim:spawn('vehicle', 'sultan', vector3(105.0, 100.0, 30.0))
        local used = sim:spawn('vehicle', 'adder', vector3(95.0, 100.0, 30.0))
        guest:enter(used)
        sim:advance(200)
        staff:command('dv 20')
        sim:advance(500)
        expect(sim:entities('vehicle')):count(1)
    end)

    it('answers a wrong id', function()
        for _, id in ipairs({ '', '99', 'abc', '1.5', '-1', '1e999' }) do staff:command('goto ' .. id) end
        sim:advance(500)
        expect(staff:coords().x):near(100.0, 2)
    end)

    it('survives a player that leaves while frozen', function()
        staff:command('freeze ' .. guest.id)
        guest:drop()
        sim:advance(500)
        expect(sim:stop('{{name}}')):is(true)
    end)
end)
