-- The rules of the test, so your own config can change without breaking it.
local RULES = [[

Config.Products = { { item = 'test_bag', label = 'tests', count = { 2, 2 }, price = { 100, 100 } } }
Config.Account, Config.PayAsItem, Config.RefuseChance, Config.CallChance = 'cash', false, 0, 100
Config.PoliceJobs, Config.MinPolice, Config.PoliceBonus, Config.MaxBonus = { police = true }, 0, 10, 50
]]
local PLACE = vector3(200.0, -900.0, 30.0)
local sim, dealer, officer, person

---@param coords vector3
local function pedestrian(coords)
    return sim:spawn('ped', 'a_m_m_business_01', coords, { population = 5 })
end

before_each(function()
    sim = Sim.new({
        items = { 'test_bag' },
        jobs = { police = { 'Cadet', 'Officer', 'Chief' } },
        files = { ['{{name}}/config/server.lua'] = function(text) return text .. RULES end },
    })
    dealer = sim:join('Dealer'):login({ cash = 0, items = { test_bag = 5 } }):setCoords(PLACE.x, PLACE.y, PLACE.z)
    officer = sim:join('Officer'):login({ job = 'police', grade = 1, duty = false }):setCoords(900.0, -900.0, 29.0)
    person = pedestrian(PLACE + vector3(1.0, 0.0, 0.0))
    sim:advance(1000)
end)

local function offer(ped) return dealer:callback('{{name}}:offer', ped.net) end
local function sell() return dealer:callback('{{name}}:sell') end

it('sells what was agreed for what was agreed', function()
    expect((offer(person))):equals({ label = 'tests', count = 2, pay = 200 })
    sim:advance(5000)
    expect((sell())):is(200)
    expect(dealer:items('test_bag')):is(3)
    expect(dealer:money('cash')):is(200)
    expect((sell()), 'a second time'):is(nil)
    expect(select(2, offer(person))):is('asked_before')
end)

it('takes time and ends when the customer is gone', function()
    offer(person)
    expect(select(2, sell())):is('refused')
    expect(dealer:items('test_bag')):is(5)

    sim:advance(5000)
    offer(pedestrian(PLACE))
    sim:advance(5000)
    dealer:setCoords(PLACE.x + 50.0, PLACE.y, PLACE.z)
    sim:advance(500)
    expect(select(2, sell())):is('too_far')
    expect(dealer:items('test_bag')):is(5)
end)

it('refuses players, shop keepers, vehicles, far people and nonsense', function()
    local keeper = sim:spawn('ped', 'mp_m_shopkeep_01', PLACE)
    local car = sim:spawn('vehicle', 'sultan', PLACE)
    local far = pedestrian(PLACE + vector3(30.0, 0.0, 0.0))
    officer:setCoords(PLACE.x, PLACE.y, PLACE.z)
    for _, netId in ipairs({ keeper.net, car.net, far.net, officer:entity().net, 99999, -1, 1.5, 0 / 0, 1 / 0, '3', {}, true }) do
        sim:advance(4000)
        expect((dealer:callback('{{name}}:offer', netId)), show(netId)):is(nil)
    end
    expect((dealer:callback('{{name}}:offer'))):is(nil)
end)

it('needs the goods, also at the handover', function()
    offer(person)
    sim:advance(5000)
    dealer:give('test_bag', 1)
    sim:eval('{{name}}', 'Framework.removeItem(...)', dealer.id, 'test_bag', 6)
    expect(select(2, sell())):is('nothing_to_sell')
    expect(dealer:money('cash')):is(0)
    expect(select(2, offer(pedestrian(PLACE)))):is('nothing_to_sell')
end)

it('pays more with police on duty and calls them when somebody refuses', function()
    officer:setJob('police', 1, true)
    expect(offer(person).pay):is(220)
    sim:advance(30000)

    sim:eval('{{name}}', 'Config.RefuseChance = 100')
    expect(select(2, offer(pedestrian(PLACE)))):is('not_interested')
    sim:advance(500)
    expect(officer:blips('{{name}}')):count(1)
    expect(dealer:blips('{{name}}')):count(0)
    sim:advance(91000)
    expect(officer:blips('{{name}}')):count(0)
end)

it('gives the goods back when the money cannot be paid', function()
    offer(person)
    sim:advance(5000)
    sim:eval('{{name}}', 'Framework.addMoney = function() return false end')
    expect(select(2, sell())):is('no_room')
    expect(dealer:items('test_bag')):is(5)
end)

it('holds one deal at a time', function()
    local other = pedestrian(PLACE)
    dealer:flood(1, '{{name}}:offer', person.net)
    expect(select(2, offer(other))):is('slow_down')
end)

it('plays through on the client', function()
    if sim.world.server.byName.ox_target then
        dealer:target('Offer something', person)
    else
        dealer:key('G')
    end
    sim:advance(1500)
    expect(dealer:progress()):has('2 x tests for $200')
    sim:advance(6000)
    expect(dealer:money('cash')):is(200)
    expect(dealer:notices()[1].text):is('You got $200.')
end)
