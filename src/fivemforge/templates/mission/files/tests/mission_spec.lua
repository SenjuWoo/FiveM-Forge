-- One site and fixed rules, so your own config can change without breaking the test.
local SHARED = [[

Config.Contact.coords = vector4(100.0, 100.0, 30.0, 0.0)
Config.DropOff = vector3(120.0, 100.0, 30.0)
Config.Sites = { { label = 'Yard', coords = vector3(2000.0, 100.0, 30.0) } }
]]
local RULES = [[

Config.Minutes, Config.Cooldown, Config.Reward = 10, 45, { account = 'cash', amount = 1000 }
Config.Spots = { { truck = vector4(2000.0, 100.0, 30.0, 0.0), guards = { vector4(2005.0, 100.0, 30.0, 0.0), vector4(1995.0, 100.0, 30.0, 0.0) } } }
]]
local sim, p

before_each(function()
    sim = Sim.new({
        files = {
            ['{{name}}/config/shared.lua'] = function(text) return text .. SHARED end,
            ['{{name}}/config/server.lua'] = function(text) return text .. RULES end,
        },
    })
    p = sim:join('Driver'):login({ cash = 0 }):setCoords(100.0, 101.0, 30.0)
    sim:advance(1000)
end)

---The truck and the guards of the mission, without vehicles and peds of the game.
local function made(kind)
    local list = {}
    for _, entity in ipairs(sim:entities(kind)) do
        if entity.createdBy == '{{name}}' and entity.networked then list[#list + 1] = entity end
    end
    return list
end

local function start() return p:callback('{{name}}:start') end

---@return table truck
local function drive()
    p:setCoords(2000.0, 110.0, 30.0)
    sim:advance(3000)
    local truck = made('vehicle')[1]
    p:enter(truck)
    sim:advance(1500)
    return truck
end

local function arrive(truck)
    truck.pos = vector3(121.0, 100.0, 30.0)
    p:setCoords(121.0, 100.0, 30.0)
    sim:advance(1500)
end

it('leads from the contact to the money', function()
    expect((start())):is(true)
    expect(p:last('{{name}}:step')):is('travel')
    expect(made('vehicle')):count(0)

    local truck = drive()
    expect(made('ped')):count(2)
    expect(p:last('{{name}}:step')):is('return')
    arrive(truck)
    expect(p:money('cash')):is(1000)
    sim:advance(5000)
    expect(p:money('cash')):is(1000)
    expect(made('vehicle')):count(0)
    expect(made('ped')):count(0)
end)

it('pays less for a damaged truck', function()
    start()
    local truck = drive()
    truck.props.bodyHealth = 500.0
    arrive(truck)
    expect(p:money('cash')):is(750)
end)

it('pays nothing for a truck without the driver of the mission', function()
    start()
    local truck = drive()
    p:leave()
    local thief = sim:join('Thief'):login({ cash = 0 })
    thief:enter(truck)
    arrive(truck)
    expect(p:money('cash')):is(0)
    expect(thief:money('cash')):is(0)
end)

it('ends in every other way without money and cleans up', function()
    sim:eval('{{name}}', 'AddEventHandler("{{name}}:finished", function(_, result) GlobalState.result = result end)')
    for result, act in pairs({
        time = function() sim:advance(601000) end,
        dead = function() p:entity().health = 0 end,
        lost = function(truck) truck.props.engineHealth = -1.0 end,
        cancelled = function() p:emit('{{name}}:cancel') end,
        dropped = function() p:drop('Quit') end,
    }) do
        p = sim:join(result):login({ cash = 0 }):setCoords(100.0, 101.0, 30.0)
        sim:advance(1000)
        expect((start()), result):is(true)
        act(drive())
        sim:advance(2500)
        expect(sim:global('result')):is(result)
        expect(made('vehicle'), result):count(0)
        expect(made('ped'), result):count(0)
    end
end)

it('refuses a second mission, a far player, and the same character for a while', function()
    start()
    sim:advance(4000)
    expect(select(2, start())):is('running')

    local other = sim:join('Other'):login():setCoords(100.0, 101.0, 30.0)
    sim:advance(1000)
    expect(select(2, other:callback('{{name}}:start')), 'the only site is taken'):is('no_work')
    other:setCoords(300.0, 100.0, 30.0)
    sim:advance(4000)
    expect(select(2, other:callback('{{name}}:start'))):is('refused')

    p:emit('{{name}}:cancel')
    sim:advance(4000)
    sim:restart('{{name}}')
    sim:advance(4000)
    local _, message, minutes = start()
    expect(message):is('cooldown')
    expect(minutes):near(45, 1)
end)

it('leaves nothing behind when it stops', function()
    start()
    drive()
    sim:stop('{{name}}')
    sim:advance(500)
    expect(made('vehicle')):count(0)
    expect(made('ped')):count(0)
end)

it('gives the guards their orders on the client that controls them', function()
    local ordered = sim:watch('TaskGuardCurrentPosition')
    start()
    drive()
    sim:advance(3000)
    expect(ordered):count(2)
end)
