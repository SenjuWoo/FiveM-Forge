describe('postal codes', function()
    local sim, ann, first

    before_each(function()
        sim = Sim.new()
        ann = sim:join('Ann')
        first = ann:eval('{{name}}', "json.decode(LoadResourceFile(GetCurrentResourceName(), 'postals.json'))[1]")
    end)

    it('knows the nearest one', function()
        local code, metres = ann:export('{{name}}', 'nearest', vec3(first.x, first.y, 30.0))
        expect(code):is(first.code)
        expect(metres):near(0.0, 0.1)
    end)

    it('sets the waypoint', function()
        local x, y
        sim:mock('SetNewWaypoint', function(...) x, y = ... end)
        ann:command('postal ' .. first.code)
        expect(x):near(first.x, 0.1)
        expect(y):near(first.y, 0.1)
    end)

    it('says when there is none', function()
        ann:command('postal no-such-code')
        expect(#ann:notifications()):is(1)
    end)
end)
