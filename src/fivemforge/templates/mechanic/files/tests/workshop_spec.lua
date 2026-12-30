-- The workshops of the test, so your own config can change without breaking it.
local CONFIG = [[

Config.StockFactor = 0.0
Config.Workshops = {
    test = { label = 'Test Customs', place = vector3(100.0, 100.0, 30.0) },
    staff = { label = 'Staff', place = vector3(300.0, 100.0, 30.0), job = 'mechanic' },
    small = { label = 'Small', place = vector3(500.0, 100.0, 30.0), menus = { 'light' }, factor = 0.5 },
}
]]
local sim, player, car

---A vehicle with that plate which the database knows as somebody's.
---@param plate string
---@param at vector3
local function owned(plate, at)
--@if framework=own
    local id = sim:export('{{core}}', 'createVehicle', { charId = 1 }, 'sultan', { garage = 'motel', plate = plate })
    local entity = sim:export('{{core}}', 'spawnVehicle', id, vector4(at.x, at.y, at.z, 0.0))
    assert(entity, 'the core brought no vehicle')
    sim:advance(500)
    for _, vehicle in ipairs(sim:entities('vehicle')) do
        if #(vehicle.pos - at) < 5.0 then return vehicle end
    end
--@else
    local vehicle = sim:spawn('vehicle', 'sultan', at)
    vehicle.props.plate = ('%-8s'):format(plate)
--@if framework=esx
    sim:sql("INSERT INTO owned_vehicles (owner, plate, vehicle) VALUES ('test', ?, '{}')", { plate })
--@end
--@if framework=qbox,qbcore
    sim:sql("INSERT INTO player_vehicles (citizenid, plate, vehicle, mods) VALUES (?, ?, 'sultan', '{}')", { player:character(), plate })
--@end
--@if framework=ox
    sim:sql("INSERT INTO vehicles (plate, vin, model, data) VALUES (?, ?, 'sultan', '{}')", { plate, 'VIN' .. plate })
--@end
    return vehicle
--@end
end

local function drive(vehicle)
    player:enter(vehicle)
    sim:advance(500)
end

local function plateOf(vehicle) return (vehicle.props.plate:gsub('%s+$', '')) end

---@return table? work what the database keeps for a plate
local function work(plate)
    local row = sim:sql('SELECT work FROM {{ident}}_work WHERE plate = ?', { plate })[1]
    return row and json.decode(row.work)
end

before_each(function()
    sim = Sim.new({ files = {
        ['{{name}}/config/shared.lua'] = function(text) return text .. CONFIG end,
        ['{{name}}/config/server.lua'] = function(text) return text .. "\nConfig.Account = 'bank'\nConfig.OnlyOwned = true\n" end,
    } })
    player = sim:join('Ann'):login({ bank = 10000 }):setCoords(100.0, 100.0, 30.0)
    car = owned('TEST 1', vector3(100.0, 100.0, 30.0))
    drive(car)
end)

---@param key string
---@param choice any
---@param shop string?
local function fit(key, choice, shop)
    sim:advance(1000)
    local result = player:callback('{{name}}:fit', shop or 'test', key, choice)
    sim:advance(1000)
    return result
end

it('fits a part, takes the money and keeps it', function()
    expect(fit('modSpoilers', 3)):is('fitted')
    expect(player:money('bank')):is(8800)
    expect(car.props.mod0):is(1) -- 1 is the original (-1), 2 the first part (0)
    expect(work(plateOf(car)).props.modSpoilers):is(1)
    expect(sim:events('{{name}}:fitted')):count(1)
end)

it('gives the original back for nothing', function()
    fit('modSpoilers', 3)
    expect(fit('modSpoilers', 1)):is('fitted')
    expect(car.props.mod0):is(-1)
    expect(player:money('bank')):is(8800)
end)

it('asks more for every engine level', function()
    expect(fit('modEngine', 3)):is('fitted')
    expect(player:money('bank')):is(2000)
    expect(fit('modEngine', 5)):is('no_money')
    expect(work(plateOf(car)).props.modEngine):is(1)
end)

it('takes nothing for what is there already', function()
    fit('windowTint', 3)
    expect(fit('windowTint', 3)):is('already')
    expect(player:money('bank')):is(9400)
end)

it('keeps neon, extras, plate, livery and stance side by side', function()
    for _, choice in ipairs({ { 'neon', 3 }, { 'extra_2', 2 }, { 'extra_5', 1 }, { 'plateIndex', 2 }, { 'livery', 2 }, { 'height', 9 }, { 'trackRear', 11 } }) do
        expect(fit(table.unpack(choice)), choice[1]):is('fitted')
    end
    local kept = work(plateOf(car))
    expect(kept.props.neonColor):equals({ 2, 21, 255 })
    expect(kept.props.neonEnabled):equals({ true, true, true, true })
    expect(kept.props.extras):equals({ ['2'] = 1, ['5'] = 0 })
    expect(kept.props.plateIndex):is(1)
    expect(kept.props.livery):is(1)
    expect(kept.stance.height):near(0.02, 0.001)
    expect(kept.stance.trackRear):near(0.02, 0.001)
end)

it('brings the work back when the vehicle comes out of a garage', function()
    fit('modSpoilers', 2)
    fit('height', 9)
    local plate = plateOf(car)
    player:leave()
    sim:advance(1000)
--@if framework=own
    car.props.mod0 = nil
    sim:restart('{{name}}')
    drive(car)
    expect(car.props.mod0):is(0)
--@else
    local again = sim:spawn('vehicle', 'sultan', vector3(110.0, 100.0, 30.0))
    again.props.plate = ('%-8s'):format(plate)
    drive(again)
    sim:advance(1000)
    expect(again.props.mod0):is(0)
--@end
    expect(work(plate).stance.height):near(0.02, 0.001)
end)

it('refuses vehicles nobody owns', function()
    player:leave()
    local stolen = sim:spawn('vehicle', 'sultan', vector3(100.0, 100.0, 30.0))
    drive(stolen)
    expect(player:callback('{{name}}:open', 'test')):is('not_owned')
    expect(fit('modSpoilers', 2)):is('not_owned')
    expect(player:money('bank')):is(10000)
end)

it('lets only its own people work in a workshop with a job', function()
    player:setCoords(300.0, 100.0, 30.0)
    car.pos = vector3(300.0, 100.0, 30.0)
    expect(fit('modSpoilers', 2, 'staff')):is('staff_only')
    expect(player:money('bank')):is(10000)
end)

it('offers only the menus of the workshop, for its own prices', function()
    player:setCoords(500.0, 100.0, 30.0)
    car.pos = vector3(500.0, 100.0, 30.0)
    expect(fit('modSpoilers', 2, 'small')):is('refused')
    expect(fit('windowTint', 3, 'small')):is('fitted')
    expect(player:money('bank')):is(9700)
end)

it('refuses junk, the wrong place and people on foot', function()
    for _, call in ipairs({
        { 'modSpoilers', 0 }, { 'modSpoilers', 257 }, { 'modSpoilers', 1.5 }, { 'modSpoilers', 0 / 0 }, { 'modSpoilers' }, { 'modSpoilers', '2' },
        { 'neon', 99 }, { 'extra', 1 }, { 'extra_15', 1 }, { 'plate', 1 }, { {}, 1 }, {},
    }) do
        expect(fit(call[1], call[2])):is('refused')
    end
    expect(player:callback('{{name}}:fit', 'nowhere', 'modSpoilers', 2)):is('refused')
    player:leave()
    expect(fit('modSpoilers', 2)):is('refused')
    expect(player:money('bank')):is(10000)
    expect(work('TEST 1')):falsy()
end)

it('charges once, however often the button is pressed', function()
    player:flood(10, '{{name}}:fit', 'test', 'modSpoilers', 2)
    sim:advance(3000)
    expect(player:money('bank')):is(8800)
end)

it('gives the money back when the work cannot be kept', function()
    sim:mockSql('INSERT INTO {{ident}}_work', function() error('disk full') end)
    expect(fit('modSpoilers', 2)):is('refused')
    sim:errors('disk full')
    expect(player:money('bank')):is(10000)
    expect(car.props.mod0):falsy()
end)

it('shows a choice before it is paid and takes it back when the menu closes', function()
    -- ox_lib asks by the older name of this native, which the simulator does not have
    player:eval('ox_lib', 'GetVehicleDashboardColour = GetVehicleDashboardColour or GetVehicleDashboardColor')
    sim:advance(1000)
    player:key('E')
    sim:advance(500)
    player:nui('confirmSelected', { 2 }, 'ox_lib') -- the menu Paint
    sim:advance(500)
    local before = car.props.color1
    player:nui('changeIndex', { 0, 4 }, 'ox_lib')
    sim:advance(200)
    expect(car.props.color1):is(27)
    player:nui('closeMenu', 'Escape', 'ox_lib')
    sim:advance(200)
    expect(car.props.color1 or 0):is(before or 0)
    expect(player:money('bank')):is(10000)
end)
