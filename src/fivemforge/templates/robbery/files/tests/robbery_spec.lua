-- The places and rules of the test, so your own config can change without breaking it.
local CONFIG = [[

Config.Places = {
    first = { label = 'First', coords = vector3(24.47, -1344.99, 29.49), seconds = 30 },
    second = { label = 'Second', coords = vector3(-706.08, -915.42, 19.21), seconds = 30 },
}
Config.SkillCheck = false
]]
local RULES = [[

Config.MinPolice, Config.PlaceCooldown, Config.GlobalCooldown, Config.NeedsWeapon = 1, 60, 10, true
Config.StayWithin, Config.Reward = 12.0, { account = 'cash', min = 500, max = 500 }
]]
local sim, robber, officer

before_each(function()
    sim = Sim.new({
        jobs = { police = { 'Cadet', 'Officer', 'Chief' } },
        files = {
            ['{{name}}/config/shared.lua'] = function(text) return text .. CONFIG end,
            ['{{name}}/config/server.lua'] = function(text) return text .. RULES end,
        },
    })
    robber = sim:join('Robber'):login({ cash = 0 }):setCoords(24.4, -1344.9, 29.5)
    officer = sim:join('Officer'):login({ job = 'police', grade = 1 }):setCoords(400.0, -900.0, 29.0)
    robber:mock('GetSelectedPedWeapon', `WEAPON_PISTOL`)
    sim:mock('GetSelectedPedWeapon', `WEAPON_PISTOL`)
    sim:advance(1000)
end)

---Lets the stored cooldowns look older, which is faster than letting an hour pass.
local function later(minutes)
    local stored = sim:kvp('{{name}}')
    for key, time in pairs(stored) do stored[key] = time - minutes * 60 end
end

local function start(p, place)
    sim:advance(5000)
    return p:callback('{{name}}:start', place)
end

it('pays once after the full time', function()
    expect((start(robber, 'first'))):is(true)
    expect(robber:callback('{{name}}:start', 'first')):is(false)
    sim:advance(28000)
    expect(robber:money('cash')):is(0)
    sim:advance(5000)
    expect(robber:money('cash')):is(500)
    sim:advance(60000)
    expect(robber:money('cash')):is(500)
end)

it('alerts the police on duty and nobody else', function()
    start(robber, 'first')
    expect(officer:last('{{name}}:alert')):is('first')
    expect(robber:received('{{name}}:alert')):count(0)
    sim:advance(500)
    expect(officer:blips('{{name}}')):count(1)
end)

it('needs police, a weapon, a living robber and the right place', function()
    officer:setJob('police', 1, false)
    expect(select(2, start(robber, 'first'))):is('no_police')
    officer:setJob('police', 1, true)

    sim:mock('GetSelectedPedWeapon', `WEAPON_UNARMED`)
    expect(select(2, start(robber, 'first'))):is('needs_weapon')
    sim:mock('GetSelectedPedWeapon', `WEAPON_PISTOL`)

    expect(select(2, start(robber, 'second'))):is('refused')
    for _, junk in ipairs({ 'nowhere', 7, {}, true }) do expect(select(2, start(robber, junk))):is('refused') end
    expect((start(robber, nil))):is(false)

    robber:entity().health = 0
    expect(select(2, start(robber, 'first'))):is('refused')
end)

it('ends without money when the robber leaves, dies, cancels or quits', function()
    sim:eval('{{name}}', 'AddEventHandler("{{name}}:stopped", function(_, _, reason) GlobalState.reason = reason end)')
    for reason, act in pairs({
        left = function() robber:setCoords(200.0, -900.0, 30.0) end,
        cancelled = function() robber:emit('{{name}}:cancel') end,
        dropped = function() robber:drop('Quit') end,
    }) do
        robber = sim:join(reason):login({ cash = 0 }):setCoords(24.4, -1344.9, 29.5)
        later(60)
        expect((start(robber, 'first')), reason):is(true)
        sim:advance(5000)
        act()
        sim:advance(30000)
        expect(sim:global('reason')):is(reason)
        if robber:connected() then expect(robber:money('cash')):is(0) end
    end
end)

it('keeps its cooldowns through a restart', function()
    expect((start(robber, 'first'))):is(true)
    sim:advance(40000)
    robber:setCoords(-706.0, -915.4, 19.2)
    expect(select(2, start(robber, 'second'))):is('cooldown')
    sim:restart('{{name}}')
    expect(select(2, start(robber, 'second'))):is('cooldown')
    later(10)
    expect((start(robber, 'second'))):is(true)

    sim:advance(40000)
    later(11)
    robber:setCoords(24.4, -1344.9, 29.5)
    local _, message, minutes = start(robber, 'first')
    expect(message):is('cooldown')
    expect(minutes):near(38, 1) -- 60 minus the 21 above and the seconds between
end)

it('lets only one of two robbers start', function()
    local second = sim:join('Second'):login():setCoords(24.6, -1344.9, 29.5)
    sim:advance(5000)
    robber:flood(1, '{{name}}:start', 'first')
    second:flood(1, '{{name}}:start', 'first')
    sim:advance(1000)
    expect(officer:received('{{name}}:alert')):count(1)
end)

it('plays through from the register to the money', function()
    if sim.world.server.byName.ox_target then robber:target('Rob the register') else robber:key('E') end
    sim:advance(500)
    expect(robber:progress()):is('Emptying the register')
    sim:advance(35000)
    expect(robber:money('cash')):is(500)
    expect(robber:notices()[1].text):is('You got away with $500.')
end)
