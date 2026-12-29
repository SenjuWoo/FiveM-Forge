describe('door locks', function()
    local CELLS = vector3(463.45, -992.6, 25.1)
    local sim, officer, stranger

    local function locked(id) return sim:global('{{name}}:' .. id) end

    before_each(function()
--@if framework=auto
        sim = Town.new({ jobs = { police = { 'Recruit', 'Officer', 'Sergeant', 'Chief' } } })
        officer = Town.person(sim, 'Officer', { job = 'police', grade = 3 })
        stranger = Town.person(sim, 'Stranger')
--@else if framework=standalone
        sim = Sim.new()
--@else
        sim = Sim.new({ jobs = { police = { 'Recruit', 'Officer', 'Sergeant', 'Chief' } } })
--@end
--@if framework!=auto
        officer = sim:join({ name = 'Officer', coords = CELLS })
        stranger = sim:join({ name = 'Stranger', coords = CELLS })
--@end
--@if framework=standalone
        officer:login():allow('doors.police')
        stranger:login()
--@else if framework!=auto
        officer:login({ job = 'police', grade = 2, duty = true })
        stranger:login({})
--@end
        officer:setCoords(CELLS.x, CELLS.y, CELLS.z)
        stranger:setCoords(CELLS.x, CELLS.y, CELLS.z)
        sim:advance(1000)
    end)

    it('opens for the police and locks itself again', function()
        expect(locked('mrpd_cells')):is(true)
        officer:key('E')
        expect(locked('mrpd_cells')):is(false)
        sim:advance(21000)
        expect(locked('mrpd_cells')):is(true)
    end)

    it('stays shut for everybody else', function()
        stranger:key('E')
        expect(locked('mrpd_cells')):is(true)
        expect(stranger:notifications()):has('no key')
    end)

    it('refuses a player far away and nonsense', function()
        officer:emit('{{name}}:toggleDoor', 'mrpd_front')
        for _, id in ipairs({ 'nope', 1, true, {}, 0 / 0 }) do officer:emit('{{name}}:toggleDoor', id) end
        officer:emit('{{name}}:toggleDoor')
        expect(locked('mrpd_front')):is(false)
        expect(locked('mrpd_cells')):is(true)
    end)

    it('switches once when the key is hammered', function()
        for _ = 1, 10 do officer:emit('{{name}}:toggleDoor', 'mrpd_cells') end
        expect(locked('mrpd_cells')):is(false)
    end)

    it('opens for other scripts', function()
        sim:export('{{name}}', 'setDoor', 'mrpd_front', true)
        expect(locked('mrpd_front')):is(true)
    end)
end)
