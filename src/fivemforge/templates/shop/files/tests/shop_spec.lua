local sim, player

local function standIn(p, shopId)
    p:setCoords(sim:eval('{{name}}', 'Config.Shops[...].locations[1].xyz', shopId))
end

---Uses the clerk like a player: with ox_target where it runs, else with the key.
local function use(p)
    if sim.world.server.byName.ox_target then p:target('Open') else p:key('E') end
    sim:advance(500)
end

before_each(function()
    sim = Sim.new({ jobs = { police = { 'Cadet', 'Officer', 'Chief' } } })
    player = sim:join('Ann'):login():setMoney('cash', 1000):setMoney('bank', 1000)
    standIn(player, 'general')
end)

it('sells an item for the price in the config', function()
    expect((player:callback('{{name}}:buy', 'general', 'bandage', 3, 'cash'))):is(true)
    expect(player:items('bandage')):is(3)
    expect(player:money('cash')):is(880)
    expect((player:callback('{{name}}:buy', 'general', 'bandage', 1, 'bank'))):is(true)
    expect(player:money('bank')):is(960)
end)

it('refuses amounts, items, accounts and shops it does not know', function()
    for _, count in ipairs({ 0, -1, 1.5, 0 / 0, 1 / 0, 51, 2 ^ 53, '3', {}, true }) do
        expect((player:callback('{{name}}:buy', 'general', 'bandage', count, 'cash'))):is(false)
        sim:advance(600)
    end
    for _, call in ipairs({
        { 'general', 'nothing', 1, 'cash' }, { 'general', { 'bandage' }, 1, 'cash' }, { 'general', 'bandage', 1, 'black' },
        { 'nowhere', 'bandage', 1, 'cash' }, { 7 }, {},
    }) do
        expect((player:callback('{{name}}:buy', table.unpack(call, 1, 4)))):is(false)
        sim:advance(600)
    end
    expect(player:money('cash')):is(1000)
    expect(player:items('bandage')):is(0)
end)

it('needs the money, the place and the job', function()
    player:setMoney('cash', 10)
    expect(select(2, player:callback('{{name}}:buy', 'general', 'bandage', 1, 'cash'))):is('no_money')

    player:setCoords(0.0, 0.0, 70.0)
    expect(select(2, player:callback('{{name}}:buy', 'general', 'bandage', 1, 'bank'))):is('refused')

    standIn(player, 'policeArmoury')
    sim:advance(1000)
    expect(player:callback('{{name}}:open', 'policeArmoury')):falsy()
    player:setJob('police', 1)
    expect(player:callback('{{name}}:open', 'policeArmoury')):exists()
    player:setJob('police', 1, false)
    expect(player:callback('{{name}}:open', 'policeArmoury')):falsy()
end)

it('never sells more than the stock, also to two customers at once', function()
    local second = sim:join('Ben'):login():setMoney('cash', 100000)
    player:setMoney('cash', 100000)
    standIn(second, 'general')
    player:flood(3, '{{name}}:buy', 'general', 'radio', 4, 'cash')
    second:flood(3, '{{name}}:buy', 'general', 'radio', 4, 'cash')
    expect(player:items('radio') + second:items('radio')):is(8)
    expect(player:callback('{{name}}:open', 'general').radio):is(2)
end)

it('fills its shelves after the minutes of the config, also when they are no part of an hour', function()
    sim = Sim.new({ files = { ['{{name}}/config/server.lua'] = function(text) return text .. '\nConfig.RestockMinutes = 45\n' end } })
    player = sim:join('Ann'):login():setMoney('cash', 100000)
    standIn(player, 'general')
    player:callback('{{name}}:buy', 'general', 'radio', 4, 'cash')
    local function left() return player:callback('{{name}}:open', 'general').radio end
    sim:advance(40 * 60000)
    expect(left()):is(6)
    sim:advance(6 * 60000)
    expect(left()):is(10)
end)

it('gives the money and the stock back when the item cannot be handed over', function()
    sim:eval('{{name}}', 'function Framework.addItem() return false end')
    expect(select(2, player:callback('{{name}}:buy', 'general', 'radio', 2, 'cash'))):is('no_room')
    expect(player:money('cash')):is(1000)
    expect(player:callback('{{name}}:open', 'general').radio):is(10)
end)

it('buys what the player really has', function()
    player:give('phone', 2)
    standIn(player, 'scrapyard')
    expect((player:callback('{{name}}:sell', 'scrapyard', 'phone', 2))):is(true)
    expect(player:money('cash')):is(1240)
    expect(select(2, player:callback('{{name}}:sell', 'scrapyard', 'phone', 1))):is('no_item')
    expect((player:callback('{{name}}:sell', 'scrapyard', 'bandage', 1))):is(false)
end)

it('works from the clerk to the item', function()
    sim:advance(1500)
    use(player)
    player:choose('Phone')
    player:answer({ 1, 'cash' })
    sim:advance(500)
    expect(player:items('phone')):is(1)
    expect(player:notices()[1].text):is('Thank you, come again.')
end)

it('leaves nothing behind when it stops', function()
    sim:advance(1500)
    expect(sim:entities('ped')):count(1)
    local ok, leftovers = sim:stop('{{name}}')
    expect(ok):is(true)
    expect(leftovers):count(0)
    expect(sim:entities('ped')):count(0)
    expect(player:blips('{{name}}')):count(0)
end)
