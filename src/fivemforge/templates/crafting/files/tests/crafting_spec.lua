-- The places and recipes of the test, so your own config can change without breaking it.
local CONFIG = [[

Config.Spots = {
    ore = { label = 'Ore', item = 'test_ore', tool = 'test_pick', seconds = 5, regrow = 60, places = { vector3(100.0, 100.0, 30.0) } },
}
Config.Recipes = {
    bar = { label = 'Bar', needs = { { name = 'test_ore', label = 'Ore', count = 2 }, { name = 'test_coal', label = 'Coal', count = 1 } }, gives = { name = 'test_bar', count = 1 }, seconds = 3 },
}
Config.Benches = {
    forge = { label = 'Forge', coords = vector3(200.0, 100.0, 30.0), recipes = { 'bar' }, jobs = { smith = 0 } },
    open = { label = 'Open', coords = vector3(300.0, 100.0, 30.0), recipes = { 'bar' } },
}
]]
local RULES = '\nConfig.Yield = { ore = { min = 2, max = 2 } }\n'
local sim, player

before_each(function()
    sim = Sim.new({
        items = { 'test_ore', 'test_coal', 'test_pick', 'test_bar' },
        jobs = { smith = { 'Helper', 'Master' } },
        files = {
            ['{{name}}/config/shared.lua'] = function(text) return text .. CONFIG end,
            ['{{name}}/config/server.lua'] = function(text) return text .. RULES end,
        },
    })
    player = sim:join('Ann'):login():give('test_pick'):setCoords(100.0, 100.0, 30.0)
end)

---Asks, waits as long as the server says and finishes.
local function complete(p, ...)
    local ms, message = p:callback(...)
    if not ms then return false, message end
    sim:advance(ms)
    return p:callback('{{name}}:finish')
end

it('gives material after the time, and the place grows back', function()
    expect((complete(player, '{{name}}:gather', 'ore', 1))):is(true)
    expect(player:items('test_ore')):is(2)
    expect(select(2, complete(player, '{{name}}:gather', 'ore', 1))):is('empty')
    sim:advance(61000)
    expect((complete(player, '{{name}}:gather', 'ore', 1))):is(true)
    expect(player:items('test_ore')):is(4)
end)

it('gives nothing to somebody who does not wait, walks away or asks twice', function()
    expect(player:callback('{{name}}:gather', 'ore', 1)):is(5000)
    expect((player:callback('{{name}}:finish'))):is(false)
    sim:advance(66000)

    expect(player:callback('{{name}}:gather', 'ore', 1)):is(5000)
    player:setCoords(0.0, 0.0, 30.0)
    sim:advance(6000)
    expect((player:callback('{{name}}:finish'))):is(false)
    player:setCoords(100.0, 100.0, 30.0)
    sim:advance(66000)

    expect(player:callback('{{name}}:gather', 'ore', 1)):is(5000)
    sim:advance(5000)
    player:flood(5, '{{name}}:finish')
    expect(player:items('test_ore')):is(2)
end)

it('frees the place of somebody who gives up', function()
    expect(player:callback('{{name}}:gather', 'ore', 1)):is(5000)
    player:emit('{{name}}:cancel')
    sim:advance(1000)
    expect(player:callback('{{name}}:gather', 'ore', 1)):is(5000)
    player:drop('Quit')

    local second = sim:join('Ben'):login():give('test_pick'):setCoords(100.0, 100.0, 30.0)
    expect(second:callback('{{name}}:gather', 'ore', 1)):is(5000)
end)

it('does not count a player who stands there in a private copy of the world', function()
    sim:eval('{{name}}', 'SetPlayerRoutingBucket(...)', player.id, 77)
    expect(select(2, player:callback('{{name}}:gather', 'ore', 1))):is('refused')
end)

it('offers the nearest of two benches that overlap, and the other one again after it', function()
    if sim.world.server.byName.ox_target then return end -- there the player looks at one of them
    player:unload('{{name}}')
    sim = Sim.new({ files = { ['{{name}}/config/shared.lua'] = function(text)
        return text .. CONFIG .. [[
Config.Spots = {}
Config.Benches = {
    a = { label = 'Bench A', coords = vector3(300.0, 100.0, 30.0), recipes = { 'bar' } },
    b = { label = 'Bench B', coords = vector3(303.0, 100.0, 30.0), recipes = { 'bar' } },
}
]]
    end } })
    local p = sim:join('Ann'):login():setCoords(299.0, 100.0, 30.0)
    local function at(x)
        p:setCoords(x, 100.0, 30.0)
        sim:advance(1000)
        return p:textUI()
    end
    expect(at(299.0)):has('Bench A')
    expect(at(301.6)):has('Bench B') -- inside both
    expect(at(301.4)):has('Bench A') -- still inside both
    expect(at(299.0)):has('Bench A') -- has left B
    expect(at(200.0)):falsy()
end)

it('refuses what it does not know', function()
    for _, call in ipairs({ { 'gold', 1 }, { 'ore', 2 }, { 'ore', 0 }, { 'ore', 'x' }, { 'ore', 0 / 0 }, { {}, 1 }, { 'ore' }, {} }) do
        expect(select(2, player:callback('{{name}}:gather', table.unpack(call, 1, 2)))):is('refused')
        sim:advance(2000)
    end
    player:setCoords(300.0, 100.0, 30.0):give('test_ore', 10):give('test_coal', 10)
    for _, call in ipairs({ { 'open', 'x', 1 }, { 'open', 'bar', 0 }, { 'open', 'bar', 11 }, { 'open', 'bar', 1.5 }, { 'forge', 'bar', 1 }, { 1, 2, 3 }, {} }) do
        expect(select(2, player:callback('{{name}}:craft', table.unpack(call, 1, 3)))):is('refused')
        sim:advance(2000)
    end
end)

it('needs the tool', function()
    local other = sim:join('Ben'):login():setCoords(100.0, 100.0, 30.0)
    expect(select(2, other:callback('{{name}}:gather', 'ore', 1))):is('needs_tool')
end)

it('turns materials into the product', function()
    player:setCoords(300.0, 100.0, 30.0):give('test_ore', 7):give('test_coal', 3)
    expect((complete(player, '{{name}}:craft', 'open', 'bar', 3))):is(true)
    expect(player:items('test_bar')):is(3)
    expect(player:items('test_ore')):is(1)
    expect(player:items('test_coal')):is(0)
    expect(select(2, complete(player, '{{name}}:craft', 'open', 'bar', 1))):is('missing')
end)

it('gives everything back when something is missing at the end', function()
    player:setCoords(300.0, 100.0, 30.0):give('test_ore', 2):give('test_coal', 1)
    local ms = player:callback('{{name}}:craft', 'open', 'bar', 1)
    sim:eval('{{name}}', [[local remove = Framework.removeItem
        function Framework.removeItem(src, item, count) return item ~= 'test_coal' and remove(src, item, count) end]])
    sim:advance(ms)
    expect(select(2, player:callback('{{name}}:finish'))):is('missing')
    expect(player:items('test_ore')):is(2)
end)

it('keeps a bench with a job to that job on duty', function()
    player:setCoords(200.0, 100.0, 30.0):give('test_ore', 2):give('test_coal', 1)
    expect(select(2, player:callback('{{name}}:craft', 'forge', 'bar', 1))):is('refused')
    player:setJob('smith', 1)
    expect(player:callback('{{name}}:craft', 'forge', 'bar', 1)):is(3000)
end)

it('plays through from the bench to the item', function()
    player:setCoords(300.0, 100.0, 30.0):give('test_ore', 4):give('test_coal', 2)
    sim:advance(1500)
    if sim.world.server.byName.ox_target then player:target('Use: Open') else player:key('E') end
    sim:advance(500)
    player:choose('Bar')
    player:answer({ 2 })
    sim:advance(8000)
    expect(player:items('test_bar')):is(2)
    expect(player:notices()[1].text):is('You made 2.')
end)
