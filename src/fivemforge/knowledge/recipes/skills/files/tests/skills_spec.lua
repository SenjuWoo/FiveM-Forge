describe('skills', function()
    local sim, p

    before_each(function()
        sim = Town.new({ config = { skills = "Config.Skills.first = 100 Config.Skills.growth = 2 Config.Skills.highest = 3 Config.Skills.list.test = { label = 'Test', activity = 'testing', points = 40 }" } })
        p = Town.person(sim, 'Ann')
        sim:advance(300)
    end)

    local function level() return sim:eval(RESOURCE, "return Skills.level(..., 'test')", p.id) end
    local function add(amount) sim:eval(RESOURCE, "local src, n = ... Skills.add(src, 'test', n)", p.id, amount) end

    it('grow with an activity, each level needs more', function()
        sim:eval(RESOURCE, "Activity.done(..., 'testing', 2)", p.id)
        expect(level()):is(0)
        sim:eval(RESOURCE, "Activity.done(..., 'testing')", p.id)
        sim:advance(200)
        expect(level()):is(1)
        expect(Town.notice(p)):has('Test')
        add(179)
        expect(level()):is(1)
        add(1)
        expect(level()):is(2)
        add(100000)
        expect(level()):is(3)
    end)

    it('stay after a restart, and belong to one person', function()
        add(100)
        sim:restart(RESOURCE)
        sim:advance(1000)
        expect(level()):is(1)
        local other = Town.person(sim, 'Bo')
        expect(sim:eval(RESOURCE, "return Skills.level(..., 'test')", other.id)):is(0)
    end)

    it('show in a window', function()
        add(150)
        p:command('skills')
        sim:advance(300)
        expect(Screen.row(p, 'test').plate):is('1')
        expect(Screen.row(p, 'test').bar):is(0.25)
    end)

    it('no client can give itself points', function()
        p:emit('{{name}}:activity', p.id, 'testing', 1000)
        sim:advance(200)
        expect(level()):is(0)
        sim:errors('not safe for net')
    end)

    it('open what asks for a level, when conditions and rewards are there', function()
        if not sim:eval(RESOURCE, 'return Can ~= nil and Reward ~= nil') then return end
        local function may() return (sim:eval(RESOURCE, 'return Can.check(..., { skill = { test = 1 } })', p.id)) end
        expect(may()):is(false)
        sim:eval(RESOURCE, "Reward.give(..., { xp = { test = 100 } }, 'test')", p.id)
        expect(may()):is(true)
    end)
end)
