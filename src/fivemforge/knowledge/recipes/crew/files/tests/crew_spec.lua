describe('a crew', function()
    local sim, ann, bo, cid

    before_each(function()
        sim = Town.new({ config = { crew = 'Config.Crew.most = 2' } })
        ann, bo, cid = Town.person(sim, 'Ann'), Town.person(sim, 'Bo'), Town.person(sim, 'Cid')
        for i, p in ipairs({ ann, bo, cid }) do p:setCoords(100.0 + i, 100.0, 30.0) end
        sim:advance(500)
    end)

    local function size(p) return #sim:eval(RESOURCE, 'return Crew.of(...)', p.id) end
    local function invite(from, to)
        from:command('crew')
        sim:advance(300)
        Screen.pick(from, 'ask:' .. to.id)
    end

    it('grows when somebody says yes', function()
        expect(size(ann)):is(1)
        invite(ann, bo)
        expect(size(ann)):is(1)
        Screen.pick(bo, 'yes')
        expect(size(ann)):is(2)
        expect(sim:eval(RESOURCE, 'return Crew.leader(...)', bo.id)):is(ann.id)
    end)

    it('takes nobody who said no, is far away, or comes too late', function()
        invite(ann, bo)
        Screen.pick(bo, 'no')
        expect(size(ann)):is(1)
        cid:setCoords(500.0, 100.0, 30.0)
        invite(ann, cid)
        expect(Screen.menu(cid)):is(nil)
        cid:setCoords(101.0, 100.0, 30.0)
        invite(ann, bo)
        invite(ann, cid)
        Screen.pick(bo, 'yes')
        Screen.pick(cid, 'yes')
        expect(size(ann)):is(2)
    end)

    it('gets smaller when somebody leaves', function()
        invite(ann, bo)
        Screen.pick(bo, 'yes')
        ann:drop()
        sim:advance(300)
        expect(size(bo)):is(1)
    end)
end)
