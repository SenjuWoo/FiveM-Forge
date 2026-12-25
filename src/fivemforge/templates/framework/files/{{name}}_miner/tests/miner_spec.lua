local CORE, JOB = '{{name}}', '{{name}}_miner'
local sim, p, config

local function at(coords) p:setCoords(coords) end
local function ask(action, ...) return p:callback(JOB .. ':' .. action, ...) end
local function why(...) return (select(2, ...)) end

before_each(function()
    sim = Sim.new()
    p = sim:join('Ann')
    p:callback(CORE .. ':create', { firstName = 'Ann', lastName = 'Lee', birthDate = '1990-05-17', gender = 'female' })
    config = sim:eval(JOB, 'Config')
end)

local function enter() p:callback(CORE .. ':select', p:callback(CORE .. ':enter').characters[1].id) end

local function mine(rock)
    at(config.Rocks[rock])
    expect(ask('start', rock)):is(true)
    sim:advance(config.MineSeconds * 1000)
    return ask('finish')
end

describe('the quarry', function()
    it('pays for work', function()
        enter()
        at(config.Office)
        expect(ask('duty')):is(true)
        expect(mine(1)):is(1)
        expect(mine(2)):is(2)
        at(config.Office)
        expect(ask('sell')):is(2)
        expect(sim:export(CORE, 'getMoney', p.id, 'cash')):is(500 + 2 * config.Pay[1])
        expect(why(ask('sell'))):is('nothing')
    end)

    it('works with the keys and the menu', function()
        local function use(coords)
            at(coords)
            sim:advance(1000)
            p:press(38)
            sim:advance(500)
        end
        p:nui('ready', nil, CORE)
        p:nui('play', p:callback(CORE .. ':enter').characters[1].id, CORE)
        sim:advance(8000)

        use(config.Office)
        p:nui('clickContext', 0, 'ox_lib')
        sim:advance(500)
        expect(sim:export(CORE, 'getGroup', p.id, 'miner').active):is(true)

        use(config.Rocks[2])
        sim:advance(config.MineSeconds * 1000)
        p:nui('progressComplete', nil, 'ox_lib')
        sim:advance(500)
        use(config.Office)
        p:nui('clickContext', 1, 'ox_lib')
        sim:advance(500)
        expect(sim:export(CORE, 'getMoney', p.id, 'cash')):is(500 + config.Pay[1])
        expect(p:nuiMessages('notify')[2].data.description):is(('You sold 1 stones for $%d.'):format(config.Pay[1]))
    end)

    it('believes nothing the client says', function()
        enter()
        p:unload(JOB) -- only what the test sends arrives
        expect(why(ask('duty'))):is('too_far')
        at(config.Rocks[1])
        expect(why(ask('start', 1))):is('not_on_duty')
        at(config.Office)
        ask('duty')
        expect(why(ask('start', 1))):is('too_far')
        for _, rock in ipairs({ 99, -1, 'x', 1.5, {} }) do expect(why(ask('start', rock))):is('too_far') end
        expect(why(ask('finish'))):is('failed')

        at(config.Rocks[1])
        ask('start', 1)
        expect(why(ask('finish'))):is('too_fast')
        expect(why(ask('finish'))):is('failed')
        expect(mine(1)):is(1)
        expect(why(ask('start', 1))):is('resting')
    end)

    it('goes on after its own restart', function()
        enter()
        sim:restart(JOB)
        sim:advance(500)
        at(config.Office)
        expect(ask('duty')):is(true)
        expect(sim:export(CORE, 'countOnDuty', 'miner')):is(1)
    end)
end)
