describe('speed cameras', function()
    local sim, ann, speed

    before_each(function()
        sim = Town.new()
        speed = 10.0
        sim:mock('GetEntitySpeed', function() return speed end, 'server')
        ann = Town.person(sim, 'Ann', { bank = 1000 })
        ann:allow('group.admin')
        ann:setCoords(100.0, 100.0, 30.0)
        sim:advance(500)
        ann:command('speedcam 80')
        sim:advance(500)
    end)

    ---Sits at the wheel near the camera.
    local function drive(p, seat)
        p:enter(sim:spawn('vehicle', 'sultan', vector3(105.0, 100.0, 30.0)), seat)
        sim:advance(1000)
    end
    local function bank(p) return Town.money(p, 'bank') end

    it('take a fine once, by how much too fast it was', function()
        drive(ann, -1)
        expect(bank(ann)):is(1000)
        speed = 30.0 -- 108 km/h, 28 over
        sim:advance(3000)
        expect(bank(ann)):is(750)
        expect(Town.notice(ann)):has('108')
        sim:advance(25000)
        expect(bank(ann)):is(500)
    end)

    it('leave alone who is a little over, on duty, or not at the wheel', function()
        speed = 24.0 -- 86 km/h
        drive(ann, -1)
        sim:advance(2000)
        expect(bank(ann)):is(1000)
        ann:leave()
        speed = 40.0
        local bo = Town.person(sim, 'Bo', { bank = 1000, job = 'police' })
        bo:setCoords(100.0, 100.0, 30.0)
        drive(bo, -1)
        local cid = Town.person(sim, 'Cid', { bank = 1000 })
        cid:setCoords(100.0, 100.0, 30.0)
        drive(cid, 0)
        sim:advance(1000)
        expect(bank(bo)):is(1000)
        expect(bank(cid)):is(1000)
    end)

    it('are put up and taken away by staff only, and stay after a restart', function()
        local bo = Town.person(sim, 'Bo')
        bo:setCoords(100.0, 100.0, 30.0)
        sim:advance(300)
        local function count() return #(sim:eval(RESOURCE, "return json.decode(GetResourceKvpString('cameras') or '[]')")) end
        bo:command('speedcam 0')
        for _, wrong in ipairs({ 'speedcam', 'speedcam x', 'speedcam -5', 'speedcam 1e9' }) do ann:command(wrong) end
        sim:advance(300)
        expect(count()):is(1)
        sim:restart(RESOURCE)
        sim:advance(1500)
        expect(#sim:global('{{ident}}_cameras')):is(1)
        ann:command('speedcam 0')
        sim:advance(300)
        expect(count()):is(0)
    end)
end)
