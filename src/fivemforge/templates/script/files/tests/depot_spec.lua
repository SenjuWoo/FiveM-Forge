local POINT = 'airport'
local sim, player

---Asks the server with any arguments, the way a modified client can.
---@return string? result
---@return integer? value
local function ask(name, ...)
--@if ui=ox
    return player:callback(name, ...)
--@else
    local before = #player:received('{{name}}:result')
    player:emit(name, ...)
    sim:advance(500)
    if #player:received('{{name}}:result') > before then return player:last('{{name}}:result') end
--@end
end

--@if example=full
local function use(...)
    local result, seconds = ask('{{name}}:start', ...)
    if result ~= 'search' then return result, seconds end
    sim:advance(seconds * 1000)
    return ask('{{name}}:finish')
end
--@else
local function use(...) return ask('{{name}}:use', ...) end
--@end

--@if framework=standalone
local function rewards() return #sim:watch('GiveWeaponToPed') end
--@else
local function rewards() return player:money('cash') / sim:eval('{{name}}', 'Config.Reward.cash') end
--@end

before_each(function()
    sim = Sim.new()
--@if framework=standalone
    sim:watch('GiveWeaponToPed')
    player = sim:join('Ann'):login()
--@else
    player = sim:join('Ann'):login():setMoney('cash', 0)
--@end
    player:setCoords(sim:eval('{{name}}', 'Config.Points[...].coords', POINT))
end)

describe('the server', function()
    before_each(function() player:unload('{{name}}') end) -- only what the test sends arrives

    it('gives the reward once per cooldown', function()
        expect(use(POINT)):is('claimed')
        expect(rewards()):is(1)
--@if framework!=standalone
        expect(player:items('bandage')):is(2)
--@end

        sim:advance(5000)
        local result, minutes = use(POINT)
        expect(result):is('cooldown')
        expect(minutes):is(sim:eval('{{name}}', 'Config.Cooldown'))
        expect(rewards()):is(1)
    end)

    it('remembers the cooldown when the script restarts', function()
        use(POINT)
        sim:restart('{{name}}')
        sim:advance(1000)
        expect((use(POINT))):is('cooldown')
    end)

    it('refuses points that do not exist and players who are too far away', function()
        for _, bad in ipairs({ 'nowhere', '', 0, -1, 1.5, 0 / 0, 1 / 0, true, { POINT }, ('x'):rep(5000) }) do
            expect(use(bad)):is(nil)
            sim:advance(1000)
        end
        expect(use()):is(nil)

        player:setCoords(0.0, 0.0, 70.0)
        sim:advance(1000)
        expect(use(POINT)):is(nil)
        expect(rewards()):is(0)
    end)

    it('pays once when forty requests arrive together', function()
--@if example=full
        local _, seconds = ask('{{name}}:start', POINT)
        sim:advance(seconds * 1000)
        player:flood(40, '{{name}}:finish')
--@else
        player:flood(40, '{{name}}:use', POINT)
--@end
        expect(rewards()):is(1)
    end)
--@if framework!=standalone

    it('gives nothing and starts no cooldown when there is no room', function()
        sim:eval('{{name}}', 'function Framework.canCarry() return false end')
        expect(use(POINT)):is('no_room')
        expect(rewards()):is(0)
        expect(sim:eval('{{name}}', 'Store.nextAt(Framework.charId(...), select(2, ...))', player.id, POINT)):is(0)
    end)
--@end
--@if example=full

    it('needs the whole search time, the place and no cancel', function()
        ask('{{name}}:start', POINT)
        expect(ask('{{name}}:finish')):is(nil)

        sim:advance(3000)
        local _, seconds = ask('{{name}}:start', POINT)
        player:emit('{{name}}:cancel')
        sim:advance(seconds * 1000)
        expect(ask('{{name}}:finish')):is(nil)

        sim:advance(3000)
        ask('{{name}}:start', POINT)
        sim:advance(seconds * 1000)
        player:setCoords(0.0, 0.0, 70.0)
        expect(ask('{{name}}:finish')):is(nil)
        expect(rewards()):is(0)
    end)

    it('lets admins reset a cooldown and nobody else', function()
        use(POINT)
        player:command('{{ident}}_reset ' .. player.id)
        expect(sim:warnings('may not use')):count(1)
        expect(sim:export('{{name}}', 'cooldownLeft', player.id, POINT)):above(0)

        sim:console('{{ident}}_reset ' .. player.id)
        sim:advance(500)
        expect(sim:export('{{name}}', 'cooldownLeft', player.id, POINT)):is(0)
    end)
--@end

end)

it('works from key press to message', function()
    sim:advance(1000)
--@if ui=ox
    player:key('E')
--@else
    expect(player:texts('help')):count(1)
    player:key('E')
--@if ui=nui
    expect(player:nuiFocus()):is(true)
    expect(player:nui('ready')):has({ use = 'Take supplies' })
    player:nui('use')
--@end
--@end
    sim:advance(12000)
    expect(rewards()):is(1)
--@if ui=none
    expect(player:notifications()):has('You took the supplies.')
--@end
--@if ui=nui
    expect(player:nuiMessages('result')):equals({ { action = 'result', data = { text = 'You took the supplies.', good = true } } })
    player:nui('close')
    expect(player:nuiFocus()):is(false)
--@end
end)
--@if ui=nui

it('gives the mouse back when the player is moved away', function()
    sim:advance(1000)
    player:key('E')
    player:setCoords(0.0, 0.0, 70.0)
    sim:advance(1000)
    expect(player:nuiFocus()):is(false)
end)
--@end

it('costs next to nothing while nobody is near', function()
    player:setCoords(0.0, 0.0, 70.0)
    sim:advance(1000)
    expect(sim:cost('{{name}}', 10000, player).ticks):below(60)
    expect(sim:cost('{{name}}', 10000).ticks):below(60)
end)
