local sim, player

---Asks in a thread of the resource itself. Returns a function that reads { value, done } at any later time.
local function ask(name, options)
    local index = player:eval('{{name}}', [[
        local name, options = ...
        local result = { done = false }
        Asked = Asked or {}
        Asked[#Asked + 1] = result
        CreateThread(function()
            local me = exports[GetCurrentResourceName()]
            result.value = me[name](me, options)
            result.done = true
        end)
        return #Asked
    ]], name, options)
    sim:advance(200)
    return function() return player:eval('{{name}}', 'return Asked[...]', index) end
end

before_each(function()
    sim = Sim.new()
    player = sim:join('Ann')
    player:nui('ready')
end)

describe('dialogs', function()
    it('return what the player chose', function()
        local pick = ask('choose', { title = 'Garage', options = { { value = 'a', label = 'Blista' } } })
        expect(player:nuiFocus()):is(true)
        expect(player:nuiMessages('open')[1].data):has({ kind = 'choose', title = 'Garage' })
        expect(pick().done):is(false)

        player:nui('answer', { value = 'a' })
        sim:advance(100)
        expect(pick().value):is('a')
        expect(player:nuiFocus()):is(false)
    end)

    it('answer with false or nil when the player closes them', function()
        local yes = ask('confirm', { title = 'Sell?' })
        player:nui('close')
        sim:advance(100)
        expect(yes().done):is(true)
        expect(yes().value):is(false)

        local form = ask('input', { title = 'Plate', fields = { { name = 'plate', label = 'Plate' } } })
        player:nui('close')
        sim:advance(100)
        expect(form().done):is(true)
        expect(form().value):is(nil)
    end)

    it('show one at a time', function()
        local first = ask('confirm', { title = 'First' })
        local second = ask('confirm', { title = 'Second' })
        expect(second().done):is(true)
        expect(second().value):is(false)

        player:nui('answer', { value = true })
        sim:advance(100)
        expect(first().value):is(true)
    end)

    it('never keep a script waiting when the player dies', function()
        local yes = ask('confirm', { title = 'Sell?' })
        player:mock('IsPedDeadOrDying', true)
        sim:advance(200)
        expect(yes().value):is(false)
        expect(player:nuiFocus()):is(false)
    end)
end)
