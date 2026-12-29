-- The garages and rules of the test, so your own config can change without breaking it.
local CONFIG = [[

Config.Garages = {
    first = { label = 'First', take = vector3(100.0, 100.0, 30.0), store = vector3(110.0, 100.0, 30.0), spawns = { vector4(110.0, 100.0, 30.0, 90.0) } },
    second = { label = 'Second', take = vector3(500.0, 100.0, 30.0), store = vector3(510.0, 100.0, 30.0), spawns = { vector4(510.0, 100.0, 30.0, 90.0) } },
}
]]
local sim, player

local function setUp(rules)
    sim = Sim.new({ files = {
        ['{{name}}/config/shared.lua'] = function(text) return text .. CONFIG end,
        ['{{name}}/config/server.lua'] = function(text) return text .. '\nConfig.Shared, Config.RecoverPrice = true, 500\n' .. (rules or '') end,
    } })
    player = sim:join('Ann'):login({ bank = 1000 }):setCoords(100.0, 100.0, 30.0)
end
before_each(function() setUp() end)

--@if framework=own
local function core(name, ...) return sim:export('{{core}}', name, ...) end

---@param state 'garaged'|'lost'|'impounded'
local function own(p, plate, state, garage)
    local id = core('createVehicle', { charId = p:character() }, 'sultan',
        { garage = state == 'impounded' and 'impound' or garage or 'first', plate = plate, props = { color1 = 12 } })
    if state ~= 'lost' then return id end
    sim:eval('{{core}}', 'DeleteEntity(...)', (core('spawnVehicle', id, vector4(140.0, 100.0, 30.0, 0.0))))
    sim:advance(100)
end

local function row(plate)
    for _, vehicle in ipairs(core('getVehicles', { charId = player:character() })) do
        if vehicle.plate == plate then return { inside = not vehicle.entity, garage = vehicle.garage, props = vehicle.props } end
    end
end
--@else
---@param state 'garaged'|'out'|'impounded'
local function own(p, plate, state, garage)
--@if framework=esx
    sim:sql('INSERT INTO owned_vehicles (owner, plate, vehicle, stored, parking, pound) VALUES (?, ?, ?, ?, ?, ?)',
        { p:character(), plate, json.encode({ model = `sultan`, plate = plate, color1 = 12 }), state == 'garaged' and 1 or 0, garage or 'first', state == 'impounded' and 'police' or nil })
--@else
    local states = { out = 0, garaged = 1, impounded = 2 }
    sim:sql('INSERT INTO player_vehicles (license, citizenid, vehicle, hash, mods, plate, garage, state) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
        { 'license:test', p:character(), 'sultan', tostring(`sultan`), json.encode({ plate = plate, color1 = 12 }), plate, garage or 'first', states[state] })
--@end
end

local function row(plate)
--@if framework=esx
    local r = sim:sql('SELECT stored, parking, vehicle FROM owned_vehicles WHERE plate = ?', { plate })[1]
    return { inside = r.stored == 1 or r.stored == true, garage = r.parking, props = json.decode(r.vehicle) }
--@else
    local r = sim:sql('SELECT state, garage, mods FROM player_vehicles WHERE plate = ?', { plate })[1]
    return { inside = r.state == 1, garage = r.garage, props = json.decode(r.mods) }
--@end
end
--@end

it('spawns the vehicle on the server with the player at the wheel', function()
    own(player, 'AAA111', 'garaged')
    expect(player:callback('{{name}}:take', 'first', 'AAA111')):is('taken')
    sim:advance(1000)
    local vehicle = sim:entities('vehicle')[1]
    expect(vehicle.model):is(`sultan`)
    expect(vehicle.props.plate):matches('^AAA111')
    expect(player:entity().vehicle):is(vehicle)
    expect(row('AAA111').inside):is(false)
end)

it('gives a vehicle out once, however often it is asked for', function()
    own(player, 'AAA111', 'garaged')
    player:flood(5, '{{name}}:take', 'first', 'AAA111')
    sim:advance(2000)
    expect(sim:entities('vehicle')):count(1)
    player:leave():setCoords(100.0, 100.0, 30.0)
    expect(player:callback('{{name}}:take', 'first', 'AAA111')):is('out')
end)

it('knows its vehicle before the plate is on it, and when a cheater takes the plate off', function()
    setUp('Config.RecoverPrice = 0')
    own(player, 'AAA111', 'garaged')
    player:mock('SetVehicleNumberPlateText', function() end) -- his client never puts the plate on
    player:callback('{{name}}:take', 'first', 'AAA111')
    sim:entities('vehicle')[1].pos = vector3(140.0, 100.0, 30.0) -- the spawn place is free again
    player:leave():setCoords(100.0, 100.0, 30.0)
    sim:advance(4000)
    expect(player:callback('{{name}}:take', 'first', 'AAA111')):is('out')
    expect(sim:entities('vehicle')):count(1)
end)

it('does not park another vehicle under the plate of one that is out', function()
    own(player, 'AAA111', 'garaged')
    player:callback('{{name}}:take', 'first', 'AAA111')
    sim:advance(4000)
    local fake = sim:spawn('vehicle', 'adder', vector3(110.0, 100.0, 30.0), { props = { plate = 'AAA111' } })
    player:leave():setCoords(110.0, 100.0, 30.0):enter(fake)
    expect(player:callback('{{name}}:store', 'first')):is('not_yours')
    expect(row('AAA111').inside):is(false)
end)

it('calls a vehicle lost again once it is gone', function()
    own(player, 'AAA111', 'garaged')
    player:callback('{{name}}:take', 'first', 'AAA111')
    sim:advance(4000)
    sim:eval('{{name}}', 'DeleteEntity(GetAllVehicles()[1])')
    sim:advance(100)
    player:setCoords(100.0, 100.0, 30.0)
    expect(player:callback('{{name}}:list', 'first').list[1].state):is('lost')
end)

it('refuses vehicles of others, impounded ones, junk and the wrong place', function()
    local other = sim:join('Ben'):login():setCoords(100.0, 100.0, 30.0)
    own(other, 'BBB222', 'garaged')
    own(player, 'CCC333', 'impounded')
    expect(player:callback('{{name}}:take', 'first', 'BBB222')):is('refused')
    sim:advance(4000)
    expect(player:callback('{{name}}:take', 'first', 'CCC333')):is('impounded')
    for _, junk in ipairs({ 5, {}, true, "' OR 1=1 --" }) do
        sim:advance(4000)
        expect(player:callback('{{name}}:take', 'first', junk)):is('refused')
    end
    sim:advance(4000)
    expect(player:callback('{{name}}:take', 'second', 'CCC333')):is('refused')
    expect(player:callback('{{name}}:list', 'second')):falsy()
    expect(sim:entities('vehicle')):count(0)
end)

it('parks with the condition the server sees', function()
    own(player, 'AAA111', 'garaged')
    player:callback('{{name}}:take', 'first', 'AAA111')
    sim:advance(1000)
    local vehicle = player:entity().vehicle
    vehicle.props.engineHealth = 400.0
    player:setCoords(510.0, 100.0, 30.0)
    vehicle.pos = vector3(510.0, 100.0, 30.0)
    sim:advance(4000)
    expect(player:callback('{{name}}:store', 'second')):is('stored')
    expect(sim:entities('vehicle')):count(0)
    expect(row('AAA111')):has({ inside = true, garage = 'second', props = { engineHealth = 400.0, color1 = 12 } })
end)

it('does not park what is not yours', function()
    local other = sim:join('Ben'):login():setCoords(100.0, 100.0, 30.0)
    own(other, 'BBB222', 'garaged')
    other:callback('{{name}}:take', 'first', 'BBB222')
    sim:advance(1000)
    local vehicle = other:entity().vehicle
    other:leave()
    player:setCoords(110.0, 100.0, 30.0):enter(vehicle)
    expect(player:callback('{{name}}:store', 'first')):is('not_yours')
    player:leave():enter(vehicle, 0)
    sim:advance(4000)
    expect(player:callback('{{name}}:store', 'first')):is('refused')
end)

it('brings a lost vehicle back for the fee', function()
--@if framework=own
    own(player, 'AAA111', 'lost')
--@else
    setUp('Config.ReturnOnStart = false')
    own(player, 'AAA111', 'out')
--@end
    expect(player:callback('{{name}}:list', 'first').list[1].state):is('lost')
    expect(player:callback('{{name}}:take', 'first', 'AAA111')):is('taken')
    expect(player:money('bank')):is(500)
    sim:advance(4000)
    player:leave():setCoords(100.0, 100.0, 30.0)
    expect(player:callback('{{name}}:list', 'first').list[1].state):is('out')
end)

it('does not spawn into another vehicle', function()
    own(player, 'AAA111', 'garaged')
    sim:spawn('vehicle', 'adder', vector3(110.0, 101.0, 30.0))
    expect(player:callback('{{name}}:take', 'first', 'AAA111')):is('blocked')
    expect(row('AAA111').inside):is(true)
end)

--@if framework=own
it('leaves an impounded vehicle where it is until it is released', function()
    local id = own(player, 'AAA111', 'garaged')
    player:callback('{{name}}:take', 'first', 'AAA111')
    sim:advance(1000)
    expect(core('storeVehicle', id, 'impound')):is(true)
    player:setCoords(100.0, 100.0, 30.0)
    sim:advance(4000)
    expect(player:callback('{{name}}:take', 'first', 'AAA111')):is('impounded')
    core('setVehicleGarage', id, 'first')
    sim:advance(4000)
    expect(player:callback('{{name}}:take', 'first', 'AAA111')):is('taken')
end)

it('finds the vehicles on the road again after its own restart', function()
    own(player, 'AAA111', 'garaged')
    player:callback('{{name}}:take', 'first', 'AAA111')
    sim:advance(1000)
    sim:restart('{{name}}')
    player:setCoords(110.0, 100.0, 30.0)
    sim:advance(1000)
    expect(sim:entities('vehicle')):count(1)
    expect(player:callback('{{name}}:store', 'first')):is('stored')
    expect(row('AAA111').inside):is(true)
end)
--@else
it('knows a vehicle with a changed plate also after its own restart', function()
    setUp('Config.RecoverPrice = 0')
    own(player, 'AAA111', 'garaged')
    player:callback('{{name}}:take', 'first', 'AAA111')
    sim:advance(1000)
    local car = sim:entities('vehicle')[1]
    car.props.plate, car.pos = 'CHEATER', vector3(140.0, 100.0, 30.0)
    sim:restart('{{name}}')
    player:leave():setCoords(100.0, 100.0, 30.0)
    sim:advance(4000)
    expect(player:callback('{{name}}:take', 'first', 'AAA111')):is('out')
    expect(sim:entities('vehicle')):count(1)
end)

it('returns vehicles after a server restart but leaves those that still drive', function()
    own(player, 'AAA111', 'garaged')
    own(player, 'BBB222', 'out')
    player:callback('{{name}}:take', 'first', 'AAA111')
    sim:advance(1000)
    sim:restart('{{name}}')
    sim:advance(1000)
    expect(row('AAA111').inside):is(false)
    expect(row('BBB222').inside):is(true)
    expect(sim:entities('vehicle')):count(1)
end)
--@end

it('works from the list to the road and back', function()
    own(player, 'AAA111', 'garaged')
    sim:advance(1500)
    if sim.world.server.byName.ox_target then player:target('Open First') else player:key('E') end
    sim:advance(500)
    player:choose('AAA111')
    sim:advance(4000)
    expect(player:entity().vehicle):exists()
    expect(player:notices()[1].text):is('Drive safely.')

    player:setCoords(110.0, 100.0, 30.0)
    sim:advance(1500)
    player:key('E')
    sim:advance(1000)
    expect(row('AAA111').inside):is(true)
end)
