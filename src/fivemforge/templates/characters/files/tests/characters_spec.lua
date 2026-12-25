local NAME <const> = '{{name}}'
local ANN <const> = { firstName = 'Ann', lastName = 'Lee', birthDate = '1990-05-17', gender = 'female', nationality = 'Irish' }
--@if framework=standalone
local TABLE <const>, KEY <const> = '{{ident}}_people', 'id'
--@else
local TABLE <const>, KEY <const> = 'players', 'citizenid'
--@end
local AIRPORT <const> = vec3(-1035.71, -2731.87, 12.86)

local sim, p

---@param licence integer
---@param name string
---@return table player with the page open
local function join(licence, name)
    local player = sim:join({
        name = name,
        identifiers = { ('license:%040x'):format(licence), ('license2:%040x'):format(licence), 'fivem:' .. licence },
    })
    player:nui('ready')
    sim:advance(6000)
    return player
end

---@return table view what the page shows
local function view(player)
    local messages = player:nuiMessages('open')
    return messages[#messages].data
end

local function bucket(player) return sim:eval(NAME, 'GetPlayerRoutingBucket(...)', player.id) end

---@return string? error key of a text
local function press(player, name, data)
    local answer = player:nui(name, data)
    sim:advance(8000)
    return answer.error
end

local function make(player, change)
    local input = {}
    for key, value in pairs(ANN) do input[key] = value end
    for key, value in pairs(change or {}) do input[key] = value end
--@if framework=qbox
    local problem = press(player, 'create', input)
    sim:errors('qbx_idcard') -- a starter item of the core that is not in this test
    return problem
--@else
    return press(player, 'create', input)
--@end
end

---Makes a character and goes to the airport.
local function enter(player)
    expect(make(player)):is(nil)
    expect(press(player, 'place', { key = 'airport' })):is(nil)
end

local function leaveAndReturn()
    p:drop('Exiting')
    sim:advance(3000)
    p = join(1, 'Ann')
end

local function count() return sim:sql('SELECT COUNT(*) AS n FROM ' .. TABLE)[1].n end

before_each(function()
    sim = Sim.new({
        settle = 1500,
--@if framework=qbox
        files = {
            ['qbx_core/config/client.lua'] = function(text) return (text:gsub('useExternalCharacters = false', 'useExternalCharacters = true')) end,
        },
--@end
    })
    p = join(1, 'Ann')
end)

describe('the selection', function()
    it('opens for everybody alone', function()
        local other = join(2, 'Ben')
        expect(view(p)):has({ view = 'choose' })
        expect(view(p).characters):count(0)
        expect((p:nuiFocus())):is(true)
        expect(bucket(p)):above(0)
        expect(bucket(other)):above(0)
        expect(bucket(other) == bucket(p)):is(false)
    end)

    it('leads a new character to the place the player picked', function()
        expect(make(p)):is(nil)
        expect(view(p).view):is('place')
        local keys = {}
        for i, place in ipairs(view(p).places) do keys[i] = place.key end
        expect(keys):equals({ 'square', 'airport', 'sandy' })
        expect(bucket(p)):above(0)

        expect(press(p, 'place', { key = 'airport' })):is(nil)
        expect(#(p:coords() - AIRPORT)):below(1.0)
        expect(bucket(p)):is(0)
        expect((p:nuiFocus())):is(false)
        expect(p:eval(NAME, 'Scene.isOpen()')):is(false)
        expect(p:eval(NAME, 'IsScreenFadedOut()')):falsy()
        expect(p:eval(NAME, 'IsEntityPositionFrozen(PlayerPedId())')):falsy()
--@if framework!=standalone
        expect(p:character()):exists()
        expect(p:eval(NAME, 'LocalPlayer.state.isLoggedIn')):is(true)
--@end
    end)

    it('offers the last place next time', function()
        enter(p)
        p:setCoords(100.0, 200.0, 30.0)
        leaveAndReturn()

        local ann = view(p).characters[1]
        expect(ann.name):is('Ann Lee')
        expect(ann.gender):is('female')
        expect(press(p, 'play', { id = ann.id })):is(nil)
        expect(view(p).places[1].key):is('last')
        expect(press(p, 'place', { key = 'last' })):is(nil)
        expect(#(p:coords() - vec3(100.0, 200.0, 30.0))):below(1.5)
    end)

    it('keeps the last place when the player gives up before the world', function()
        enter(p)
        p:setCoords(100.0, 200.0, 30.0)
        leaveAndReturn()
        press(p, 'play', { id = view(p).characters[1].id })
        leaveAndReturn()

        press(p, 'play', { id = view(p).characters[1].id })
        expect(press(p, 'place', { key = 'last' })):is(nil)
        expect(#(p:coords() - vec3(100.0, 200.0, 30.0))):below(1.5)
    end)

    it('deletes a character for good', function()
        enter(p)
        leaveAndReturn()
        expect(press(p, 'delete', { id = view(p).characters[1].id })):is(nil)
        expect(view(p).characters):count(0)
    end)

    it('comes back after a logout, not for everybody', function()
        enter(p)
        p:command('relog')
        sim:advance(6000)
        expect(bucket(p)):is(0)
        sim:warnings('may not use /relog')

        p:allow('command.relog')
        p:command('relog')
        sim:advance(8000)
        expect(view(p).view):is('choose')
        expect(view(p).characters):count(1)
        expect(bucket(p)):above(0)
        expect((p:nuiFocus())):is(true)
    end)

    it('comes back after a logout on the way into the world', function()
        make(p)
        p:mock('HasCollisionLoadedAroundEntity', false) -- the ground takes its five seconds
        p:nui('place', { key = 'airport' })
        sim:advance(1500)
        p:allow('command.relog')
        p:command('relog')
        sim:advance(12000)
        expect(view(p).view):is('choose')
        expect((p:nuiFocus())):is(true)
        expect(bucket(p)):above(0)
        expect(p:eval(NAME, 'IsScreenFadedOut()')):falsy()
    end)
--@if framework!=standalone

    it('comes back after a logout in front of the places', function()
        make(p)
        expect(view(p).view):is('place')
        sim:eval(NAME, 'Core.logout(...)', p.id)
        sim:advance(8000)
        expect(view(p).view):is('choose')
        expect(press(p, 'play', { id = view(p).characters[1].id })):is(nil)
        expect(press(p, 'place', { key = 'airport' })):is(nil)
        expect(bucket(p)):is(0)
    end)
--@end

    it('opens again after the pause menu', function()
        p:mock('IsPauseMenuActive', true)
        sim:advance(1000)
        expect((p:nuiFocus())):is(false)
        p:mock('IsPauseMenuActive', false)
        sim:advance(1000)
        expect((p:nuiFocus())):is(true)
    end)
end)

describe('a restart of the resource', function()
    it('leaves who is in the world alone', function()
        enter(p)
        sim:restart(NAME)
        p:nui('ready')
        sim:advance(6000)
        expect(bucket(p)):is(0)
        expect((p:nuiFocus())):is(false)
        expect(#(p:coords() - AIRPORT)):below(1.0)

        p:drop('Exiting')
        sim:advance(3000)
        p = join(1, 'Ann')
        press(p, 'play', { id = view(p).characters[1].id })
        expect(view(p).places[1].key):is('last')
    end)

    it('goes on where the player was', function()
        make(p)
        sim:restart(NAME)
        p:nui('ready')
        sim:advance(8000)
--@if framework=standalone
        expect(view(p).view):is('choose')
        press(p, 'play', { id = view(p).characters[1].id })
--@end
        expect(view(p).view):is('place')
        expect(press(p, 'place', { key = 'square' })):is(nil)
        expect(bucket(p)):is(0)
    end)

    it('gives the player the game back when it only stops', function()
        sim:stop(NAME)
        sim:advance(1000)
        expect(p:entity().frozen):falsy()
        expect((p:nuiFocus())):is(false)
    end)
end)

describe('a client that lies', function()
    it('gets no place without a character, and none twice', function()
        expect((p:callback(NAME .. ':spawn', 'airport'))):is(false)
        expect((p:callback(NAME .. ':arrive'))):is(false)
        enter(p)
        expect((p:callback(NAME .. ':spawn', 'sandy'))):is(false)
        expect((p:callback(NAME .. ':enter'))):is('playing')
        expect(bucket(p)):is(0)
    end)

    it('goes only where the server lets this character go', function()
        make(p)
        for _, key in ipairs({ 'hospital', 'last?', vec4(1.0, 2.0, 3.0, 4.0), 5, {} }) do
            expect((p:callback(NAME .. ':spawn', key))):is(false)
        end
        expect(bucket(p)):above(0)
    end)
--@if framework!=qbox

    it('cannot touch the characters of others', function()
        enter(p)
        local ben = join(2, 'Ben')
        local id = sim:sql(('SELECT MAX(%s) AS id FROM %s'):format(KEY, TABLE))[1].id
        for _, name in ipairs({ ':look', ':play', ':delete' }) do
            expect((ben:callback(NAME .. name, id))):is(false)
            expect((ben:callback(NAME .. name, { id }))):is(false)
            sim:advance(1000)
        end
        expect(ben:connected()):is(true)
        expect(count()):is(1)
    end)

    it('gets no character with wrong data', function()
        for change, reason in pairs({
            [{ firstName = '<b>Ann</b>' }] = 'bad_name',
            [{ firstName = 'A' }] = 'bad_name',
            [{ lastName = ('x'):rep(21) }] = 'bad_name',
            [{ lastName = {} }] = 'bad_name',
            [{ birthDate = '1990-02-30' }] = 'bad_birth_date',
            [{ birthDate = '2020-01-01' }] = 'bad_birth_date',
            [{ gender = 'dog' }] = 'bad_gender',
--@if framework=qbcore
            [{ nationality = 7 }] = 'bad_nationality',
--@end
        }) do
            expect(make(p, change)):is('error_' .. reason)
        end
        expect(select(2, p:callback(NAME .. ':create', 'Ann'))):is('other')
        expect(count()):is(0)
    end)

    it('gets one character for ten clicks', function()
        p:flood(10, NAME .. ':create', ANN)
        sim:advance(5000)
        expect(count()):is(1)
    end)

    it('gets no more characters than there are slots', function()
        sim:eval(NAME, 'Config.Slots = 1')
        enter(p)
        leaveAndReturn()
        expect(make(p)):is('error_no_slot')
        expect(count()):is(1)
    end)
--@end
end)

it('stays off when something else shows a selection, and says what to change', function()
    sim = Sim.new({
        settle = 1500,
--@if framework=standalone
        stubs = { ['basic-gamemode'] = { server = '' } },
--@else if framework=qbcore
        stubs = { ['qb-multicharacter'] = { server = '' } },
--@end
    })
    p = join(1, 'Ann')
    expect(p:nuiMessages('open')):count(0)
    expect(p:eval(NAME, 'Scene.isOpen()')):is(false)
    expect((p:callback(NAME .. ':enter'))):is('off')
--@if framework=standalone
    expect(#sim:log('spawns the players of this server')):above(0)
--@else if framework=qbcore
    expect(#sim:log('Remove it from server.cfg')):above(0)
--@else
    expect(#sim:log('useExternalCharacters = true')):above(0)
--@end
end)
--@if framework=standalone

it('says so when the characters cannot be loaded, and tries again', function()
    sim:database(false)
    local ben = join(2, 'Ben')
    sim:errors()
    expect(view(ben).problem):is('error_list')
    sim:database(true)
    press(ben, 'reload')
    expect(view(ben).problem):is(nil)
end)

it('finds the characters of a player whose licence changed', function()
    enter(p)
    p:drop('Exiting')
    p = sim:join({ name = 'Ann', identifiers = { ('license2:%040x'):format(77), 'fivem:1' } })
    p:nui('ready')
    sim:advance(6000)
    expect(view(p).characters[1].name):is('Ann Lee')
end)

it('tells other scripts who is in the world', function()
    expect(sim:export(NAME, 'getCharacter', p.id)):is(nil)
    make(p)
    expect(sim:export(NAME, 'getCharacter', p.id)):is(nil)
    press(p, 'place', { key = 'square' })
    expect(sim:export(NAME, 'getCharacter', p.id)):has({ firstName = 'Ann', gender = 'female' })
    sim:export(NAME, 'logout', p.id)
    expect(sim:export(NAME, 'getCharacter', p.id)):is(nil)
end)
--@end
