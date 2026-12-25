-- The shop and rules of the test, so your own config can change without breaking it.
local CONFIG = [[

Config.Shops = {
    test = {
        label = 'Test Motors', counter = vector3(100.0, 100.0, 30.0), preview = vector4(110.0, 110.0, 30.0, 0.0),
        delivery = { vector4(120.0, 100.0, 30.0, 90.0) }, testDrive = vector4(140.0, 100.0, 30.0, 90.0), garage = 'pillboxgarage',
        vehicles = {
            { model = 'sultan', price = 1000, category = 'Cars' },
            { model = 'comet2', price = 5000, category = 'Cars', stock = 1 },
--@if framework=own
            { model = 'bati', price = 10, category = 'Bikes', type = 'bike' },
--@else
            { model = 'bati', price = 10, category = 'Bikes' },
--@end
        },
    },
    far = {
        label = 'Far away', counter = vector3(900.0, 900.0, 30.0), preview = vector4(910.0, 910.0, 30.0, 0.0),
        delivery = {}, garage = 'pillboxgarage', vehicles = { { model = 'sultan', price = 1, category = 'Cars' } },
    },
}
]]
local sim, player

local function setUp()
    sim = Sim.new({ files = {
        ['{{name}}/config/shared.lua'] = function(text) return text .. CONFIG end,
        ['{{name}}/config/server.lua'] = function(text)
            return text .. "\nConfig.Account = 'bank'\nConfig.TestDrive = { seconds = 30, pause = 60 }\n"
        end,
    } })
    player = sim:join('Ann'):login({ bank = 6000 }):setCoords(100.0, 100.0, 30.0)
end
before_each(setUp)

---Opens the list like a player: with ox_target where it runs, else with the key.
local function openList()
    sim:advance(1000)
    if sim.world.server.byName.ox_target then player:target('Open Test Motors') else player:key('E') end
    sim:advance(500)
end

--@if framework=own
local CORE_TABLES <const> = ('{{core}}'):gsub('%W', '_')

--@end
---What the database knows: every owned vehicle with owner, plate, saved properties and whether it stands in the garage.
local function owned()
--@if framework=esx
    local rows = sim:sql('SELECT owner, plate, vehicle AS saved, stored FROM owned_vehicles')
--@end
--@if framework=qbox,qbcore
    local rows = sim:sql('SELECT citizenid AS owner, plate, mods AS saved, state AS stored FROM player_vehicles')
--@end
--@if framework=ox
    local rows = sim:sql('SELECT owner, plate, data AS saved, stored IS NOT NULL AS stored FROM vehicles')
--@end
--@if framework=own
    local rows = sim:sql(('SELECT id, character_id AS owner, plate, type, props AS saved FROM %s_vehicles'):format(CORE_TABLES))
    for _, row in ipairs(rows) do row.stored = not sim:export('{{core}}', 'getVehicle', row.id).entity end
--@end
    for _, row in ipairs(rows) do
        local saved = json.decode(row.saved)
        row.props = saved.properties or saved
        row.inside = row.stored == 1 or row.stored == true
    end
    return rows
end

local function sold() return sim:sql("SELECT sold FROM {{ident}}_sold WHERE shop = 'test' AND model = 'comet2'")[1].sold end

it('sells a vehicle and hands it over', function()
    expect(player:callback('{{name}}:buy', 'test', 'sultan', 4)):is('bought')
    sim:advance(1000)
    expect(player:money('bank')):is(5000)
    local rows = owned()
    expect(rows):count(1)
    expect(tostring(rows[1].owner)):is(tostring(player:character()))
    expect(rows[1].inside):is(false)
    expect(rows[1].props.color1):is(27)

    local vehicle = player:entity().vehicle
    expect(vehicle.model):is(`sultan`)
    expect(vehicle.props.plate):matches('^' .. rows[1].plate:gsub('%s+$', ''))
    expect(vehicle.props.color1):is(27)
    expect(vehicle.pos):near(vector3(120.0, 100.0, 30.0), 1.0)
end)

--@if framework=own
it('tells the core what kind of vehicle it is', function()
    expect(player:callback('{{name}}:buy', 'test', 'bati', 1)):is('bought')
    expect(owned()[1].type):is('bike')
end)

--@end
it('keeps the vehicle in the garage while something stands in the way', function()
    sim:spawn('vehicle', 'adder', vector3(120.0, 100.0, 30.0))
    expect(player:callback('{{name}}:buy', 'test', 'sultan', 1)):is('bought_garage')
    expect(owned()[1].inside):is(true)
    expect(sim:entities('vehicle')):count(1)
end)

it('gives the last one to one of two customers', function()
    local second = sim:join('Ben'):login({ bank = 6000 }):setCoords(100.0, 100.0, 30.0)
    player:flood(1, '{{name}}:buy', 'test', 'comet2', 1)
    second:flood(1, '{{name}}:buy', 'test', 'comet2', 1)
    sim:advance(3000)
    expect(owned()):count(1)
    expect(player:money('bank') + second:money('bank')):is(7000)
    expect(player:callback('{{name}}:open', 'test')):falsy() -- the buyer sits in the new car
    second:setCoords(100.0, 100.0, 30.0)
    expect(second:callback('{{name}}:open', 'test').left.comet2):is(0)
    expect(second:callback('{{name}}:buy', 'test', 'comet2', 1)):is('sold_out')
end)

it('sells once, however often the button is pressed', function()
    player:flood(10, '{{name}}:buy', 'test', 'sultan', 1)
    sim:advance(3000)
    expect(owned()):count(1)
    expect(player:money('bank')):is(5000)
end)

it('takes no money and no stock when the vehicle cannot be written', function()
--@if framework=esx
    sim:mockSql('INSERT INTO owned_vehicles', function() error('disk full') end)
--@end
--@if framework=qbox,qbcore
    sim:mockSql('INSERT INTO player_vehicles', function() error('disk full') end)
--@end
--@if framework=ox
    sim:mockSql('INSERT INTO vehicles', function() error('disk full') end)
--@end
--@if framework=own
    sim:mockSql(('INSERT INTO %s_vehicles'):format(CORE_TABLES), function() error('disk full') end)
--@end
    expect(player:callback('{{name}}:buy', 'test', 'comet2', 1)):is('refused')
    sim:errors('disk full')
    expect(player:money('bank')):is(6000)
    expect(sold()):is(0)
    expect(sim:entities('vehicle')):count(0)
end)

it('leaves a customer who disconnects in the middle with the money or with the vehicle', function()
    local bought = 0
    for _, ms in ipairs({ 100, 300, 500, 700, 900, 1100, 1300 }) do
        setUp()
        sim:database(true, 200)
        sim:after(ms, function() player:drop('gone') end)
        player:flood(1, '{{name}}:buy', 'test', 'comet2', 1)
        sim:advance(8000)
        sim:database(true)

        local rows, paid = owned(), #sim:events('{{name}}:bought')
        expect(#rows, ms):is(paid)
        expect(sold(), ms):is(paid)
--@if framework=esx
        local saved = json.decode(sim:sql('SELECT accounts FROM users')[1].accounts)
        expect(saved.bank, ms):is(6000 - 5000 * paid)
--@end
--@if framework=qbox,qbcore
        local saved = json.decode(sim:sql('SELECT money FROM players')[1].money)
        expect(saved.bank, ms):is(6000 - 5000 * paid)
--@end
--@if framework=own
        local saved = sim:sql(("SELECT balance FROM %s_accounts WHERE kind = 'bank' AND character_id = 1"):format(CORE_TABLES))
        expect(saved[1].balance, ms):is(6000 - 5000 * paid)
--@end
        expect(sim:entities('vehicle'), ms):count(rows[1] and not rows[1].inside and 1 or 0) -- in the garage or on the road, never both
        bought = bought + paid
    end
    expect(bought):above(0)
    expect(bought):below(7)
end)

it('refuses poor customers, junk and the wrong place', function()
    player:setMoney('bank', 4999)
    expect(player:callback('{{name}}:buy', 'test', 'comet2', 1)):is('no_money')
    expect(sold()):is(0)
    for _, call in ipairs({
        { 'test', 'adder', 1 }, { 'test', 'sultan', 0 }, { 'test', 'sultan', 99 }, { 'test', 'sultan', 1.5 }, { 'test', 'sultan' },
        { 'test', {}, 1 }, { 'far', 'sultan', 1 }, { 'nowhere', 'sultan', 1 }, { {}, 'sultan', 1 }, {},
    }) do
        sim:advance(3000)
        expect(player:callback('{{name}}:buy', table.unpack(call, 1, 3))):is('refused')
        sim:advance(3000)
        expect(player:callback('{{name}}:testDrive', table.unpack(call, 1, 3))):is('refused')
    end
    expect(player:callback('{{name}}:open', 'far')):falsy()
    expect(owned()):count(0)
    expect(sim:entities('vehicle')):count(0)
end)

it('lends a vehicle for a while, away from everybody else', function()
    expect(player:callback('{{name}}:testDrive', 'test', 'comet2', 2)):is('test_drive')
    local vehicle = player:entity().vehicle
    expect(vehicle.model):is(`comet2`)
    expect(vehicle.bucket):is(player:entity().bucket)
    expect(vehicle.bucket):above(0)
    expect(owned()):count(0)

    sim:advance(31000)
    expect(sim:entities('vehicle')):count(0)
    expect(player:entity().bucket):is(0)
    expect(player:coords()):near(vector3(100.0, 100.0, 29.0), 0.5)
    expect(player:callback('{{name}}:testDrive', 'test', 'comet2', 2)):is('test_pause')
end)

it('ends the test drive when the driver gets out, leaves or the script stops', function()
    player:callback('{{name}}:testDrive', 'test', 'sultan', 1)
    player:leave()
    sim:advance(1000)
    expect(sim:entities('vehicle')):count(0)
    expect(player:entity().bucket):is(0)

    local second = sim:join('Ben'):login():setCoords(100.0, 100.0, 30.0)
    second:callback('{{name}}:testDrive', 'test', 'sultan', 1)
    expect(sim:entities('vehicle')):count(1)
    second:drop('gone')
    sim:advance(1000)
    expect(sim:entities('vehicle')):count(0)

    sim:advance(100000)
    player:setCoords(100.0, 100.0, 30.0)
    player:callback('{{name}}:testDrive', 'test', 'sultan', 1)
    expect(sim:entities('vehicle')):count(1)
    expect((sim:stop('{{name}}'))):is(true)
    expect(sim:entities('vehicle')):count(0)
    expect(player:entity().bucket):is(0)
end)

it('remembers after a restart what was sold', function()
    player:callback('{{name}}:buy', 'test', 'comet2', 1)
    sim:advance(1000)
    sim:restart('{{name}}')
    player:leave():setCoords(100.0, 100.0, 30.0)
    expect(player:callback('{{name}}:open', 'test').left.comet2):is(0)
end)

it('shows the vehicles, then sells the one in front of the camera', function()
    openList()
    player:choose('Cars')
    sim:advance(500)
    local shown = player:eval('{{name}}', 'return GetGamePool("CVehicle")')
    expect(shown):count(1)
    expect(sim:entities('vehicle')[1].net):falsy() -- nobody else sees it

    player:nui('changeSelected', { 1, 0, 'isScroll' }, 'ox_lib') -- one down
    sim:advance(500)
    player:nui('changeIndex', { 1, 3 }, 'ox_lib') -- three colours to the right
    local vehicles = sim:entities('vehicle')
    expect(vehicles):count(1)
    expect(vehicles[1].model):is(`comet2`)
    expect(vehicles[1].props.color1):is(27)

    player:nui('confirmSelected', { 1, 3 }, 'ox_lib')
    player:choose('Buy')
    sim:advance(1500)
    expect(player:notices()):has({ type = 'success' })
    expect(sim:entities('vehicle')):count(1)
    expect(player:entity().vehicle.model):is(`comet2`)
end)

it('cleans up behind a customer who only looks', function()
    openList()
    player:choose('Bikes')
    sim:advance(500)
    expect(sim:entities('vehicle')):count(1)
    player:nui('closeMenu', 'Escape', 'ox_lib')
    expect(sim:entities('vehicle')):count(0)
end)
