local CORE = '{{name}}'
local sim, p

before_each(function()
    sim = Sim.new()
    p = sim:join('Ann')
    p:nui('ready')
    sim:advance(3000)
end)

local ANN = { firstName = 'Ann', lastName = 'Lee', birthDate = '1990-05-17', gender = 'female' }

describe('the selection', function()
    it('opens, creates, deletes and plays', function()
        local open = p:nuiMessages('open')[1]
        expect(open):has({ slots = 4 })
        expect(open.characters):count(0)
        expect(open.texts.play):is('Play')
        expect((p:nuiFocus())):is(true)

        expect(p:nui('create', { firstName = '1' }).error):matches('2 to 20 letters')
        local made = p:nui('create', ANN)
        expect(made.characters):count(1)
        expect(p:nui('delete', made.selected).characters):count(0)
        expect(p:nui('play', made.selected).error):matches('try again')

        made = p:nui('create', ANN)
        expect(p:nui('play', made.selected).done):is(true)
        sim:advance(8000)
        expect((p:nuiFocus())):is(false)
        expect(p:nuiMessages('close')):count(1)
        expect(p:export(CORE, 'getCharacter')):has({ name = 'Ann Lee', accounts = { cash = 500, bank = 2500 } })
        expect(p:coords().x):near(222.2, 0.1)
        expect(sim:eval(CORE, 'GetPlayerRoutingBucket(...)', p.id)):is(0)
    end)

    it('keeps players apart while they choose', function()
        local other = sim:join('Ben')
        sim:advance(3000)
        local function bucket(player) return sim:eval(CORE, 'GetPlayerRoutingBucket(...)', player.id) end
        expect(bucket(p)):above(0)
        expect(bucket(other)):above(0)
        expect(bucket(other) == bucket(p)):is(false)
    end)

    it('comes back after a logout', function()
        p:nui('play', p:nui('create', ANN).selected)
        sim:advance(8000)
        sim:export(CORE, 'logout', p.id)
        sim:advance(3000)
        expect(p:export(CORE, 'getCharacter')):is(nil)
        expect(p:nuiMessages('open')[2].characters[1].lastPlayed):type('number')
        expect((p:nuiFocus())):is(true)
    end)
end)

describe('the character', function()
    before_each(function()
        p:nui('play', p:nui('create', ANN).selected)
        sim:advance(8000)
    end)

    it('follows money and statuses', function()
        sim:export(CORE, 'addMoney', p.id, 'cash', 25, 'found')
        sim:export(CORE, 'setStatus', p.id, 'thirst', 0)
        sim:advance(200)
        local character = p:export(CORE, 'getCharacter')
        expect(character.accounts.cash):is(525)
        expect(character.statuses.thirst):is(0)

        local health = p:eval(CORE, 'GetEntityHealth(PlayerPedId())')
        sim:advance(61000)
        expect(p:eval(CORE, 'GetEntityHealth(PlayerPedId())')):is(health - 10)
    end)

    it('wakes up in the nearest hospital', function()
        local seconds = p:eval(CORE, 'Config.RespawnSeconds')
        if not seconds then return end -- another resource takes care of the dead
        p:setCoords(1800.0, 3600.0, 34.0)
        p:eval(CORE, 'SetEntityHealth(PlayerPedId(), 0)')
        sim:advance(seconds * 500)
        expect(p:eval(CORE, 'IsEntityDead(PlayerPedId())')):truthy()
        sim:advance(seconds * 500 + 5000)
        expect(p:eval(CORE, 'IsEntityDead(PlayerPedId())')):falsy()
        expect(p:coords().x):near(1839.4, 0.1)
    end)
end)
