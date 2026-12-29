-- The places and rules of the test, so your own config can change without breaking it.
local CONFIG = [[

Config.Depot.coords, Config.Deposit = vector4(100.0, 100.0, 30.0, 0.0), 250
Config.Stops = { vector3(1100.0, 100.0, 30.0), vector3(100.0, 2100.0, 30.0) }
]]
local RULES = [[

Config.Job, Config.StopsPerTour, Config.Pay = nil, 2, { base = 50, perKilometre = 100 }
Config.Spawns = { vector4(110.0, 100.0, 30.0, 0.0) }
]]
local sim, player

local function setUp(rules)
    sim = Sim.new({
        jobs = { forgedriver = { 'Driver', 'Boss' } },
        files = {
            ['{{name}}/config/shared.lua'] = function(text) return text .. CONFIG end,
            ['{{name}}/config/server.lua'] = function(text) return text .. RULES .. (rules or '') end,
        },
    })
    player = sim:join('Ann'):login({ bank = 1000 }):setCoords(100.0, 100.0, 30.0)
    sim:advance(1000)
end
before_each(function() setUp() end)

local function van() return sim:entities('vehicle')[1] end

---Drives to a stop: the van and the player are there after the time the way takes.
local function driveTo(stop, seconds)
    local coords = sim:eval('{{name}}', 'Config.Stops[...]', stop)
    sim:advance((seconds or 60) * 1000)
    if van() then van().pos = coords + vector3(10.0, 0.0, 0.0) end
    player:setCoords(coords)
end

it('pays for each stop by its distance and returns the deposit', function()
    local result, stop = player:callback('{{name}}:start')
    expect(result):is('started')
    expect(player:money('bank')):is(750)

    local expected = 750
    local from = vector3(100.0, 100.0, 30.0)
    for _ = 1, 2 do
        local coords = sim:eval('{{name}}', 'Config.Stops[...]', stop)
        expected = expected + math.floor(50 + #(coords - from) / 10)
        driveTo(stop)
        from = coords
        local _, nextStop, pay = player:callback('{{name}}:deliver')
        expect(pay):above(50)
        stop = nextStop
    end
    expect(stop):is(nil)
    expect(player:money('bank')):is(expected)
    sim:advance(5000)
    expect(player:callback('{{name}}:deliver')):is('refused')

    van().pos = vector3(105.0, 100.0, 30.0)
    player:setCoords(100.0, 100.0, 30.0)
    expect(player:callback('{{name}}:finish')):is('finished')
    expect(player:money('bank')):is(expected + 250)
    expect(sim:entities('vehicle')):count(0)
end)

it('does not pay for teleporting, for a wrong place or without the van', function()
    local _, stop = player:callback('{{name}}:start')
    expect(player:callback('{{name}}:deliver')):is('refused')
    sim:advance(4000)
    driveTo(stop, 2)
    expect(player:callback('{{name}}:deliver')):is('refused')
    sim:advance(60000)
    van().pos = vector3(0.0, 0.0, 30.0)
    expect(player:callback('{{name}}:deliver')):is('no_van')
    player:enter(van())
    sim:advance(4000)
    expect(player:callback('{{name}}:deliver')):is('refused')
    expect(player:money('bank')):is(750)
end)

it('starts one tour only, and pays a stop once', function()
    player:flood(5, '{{name}}:start')
    sim:advance(1000)
    expect(sim:entities('vehicle')):count(1)
    expect(player:money('bank')):is(750)

    local stop = sim:eval('{{name}}', 'Config.Stops[1].x > 500 and 1 or 2')
    driveTo(stop)
    player:flood(5, '{{name}}:deliver')
    local once = player:money('bank')
    driveTo(stop)
    player:flood(5, '{{name}}:deliver')
    expect(player:money('bank')):is(once)
end)

it('keeps the deposit when the van is gone, and needs it to begin', function()
    player:callback('{{name}}:start')
    van().pos = vector3(3000.0, 3000.0, 30.0)
    sim:advance(4000)
    expect(player:callback('{{name}}:finish')):is('van_lost')
    expect(player:money('bank')):is(750)

    player:setMoney('bank', 100)
    sim:advance(4000)
    expect(player:callback('{{name}}:start')):is('no_money')
    expect(player:money('bank')):is(100)
end)

it('gives the deposit back when no van fits', function()
    sim:spawn('vehicle', 'adder', vector3(110.0, 101.0, 30.0))
    expect(player:callback('{{name}}:start')):is('blocked')
    expect(player:money('bank')):is(1000)
end)

it('can be limited to a job on duty', function()
    setUp("Config.Job = 'forgedriver'")
    expect(player:callback('{{name}}:start')):is('wrong_job')
    player:setJob('forgedriver', 1)
    sim:advance(4000)
    expect(player:callback('{{name}}:start')):is('started')
end)

it('cleans up when the player leaves or the script stops', function()
    expect(player:callback('{{name}}:start')):is('started')
    player:drop('Quit')
    sim:advance(500)
    expect(sim:entities('vehicle')):count(0)

    local second = sim:join('Ben'):login({ bank = 1000 }):setCoords(100.0, 100.0, 30.0)
    second:callback('{{name}}:start')
    local ok, leftovers = sim:stop('{{name}}')
    expect(ok):is(true)
    expect(leftovers):count(0)
    expect(sim:entities('vehicle')):count(0)
end)

it('ends the tour when the character leaves the city, and keeps the note of the deposit for that character', function()
    expect(player:callback('{{name}}:start')):is('started')
    player:logout()
    sim:advance(1000)
    expect(sim:entities('vehicle')):count(0)
    expect(sim:eval('{{name}}', 'local n, h = 0, StartFindKvp("deposit:") while FindKvp(h) do n = n + 1 end EndFindKvp(h) return n')):is(1)
end)

it('returns the deposit of a shift that a restart ended', function()
    player:callback('{{name}}:start')
    expect(player:money('bank')):is(750)
    sim:restart('{{name}}')
    sim:advance(1000)
    expect(player:callback('{{name}}:start')):is('started')
    expect(player:money('bank')):is(750)
end)

it('plays through from the depot to the first door', function()
    if sim.world.server.byName.ox_target then player:target('Talk about work') else player:key('E') end
    player:confirm(true)
    sim:advance(1500)
    expect(player:notices()[1].text):has('The van is outside')
    local blip = player:blips('{{name}}')[2]
    local stop = sim:eval('{{name}}', '#(Config.Stops[1] - ...) < 1.0 and 1 or 2', blip.pos)
    driveTo(stop)
    sim:advance(1500)
    if sim.world.server.byName.ox_target then player:target('Deliver the parcel') else player:key('E') end
    sim:advance(6000)
    expect(player:notices()[2].text):matches('^Delivered')
end)
