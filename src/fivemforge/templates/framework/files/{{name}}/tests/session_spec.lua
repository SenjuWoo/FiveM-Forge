local CORE = '{{name}}'
local ANN = { firstName = 'Ann', lastName = 'Lee', birthDate = '1990-05-17', gender = 'female' }
local sim

local function api(name, ...) return sim:export(CORE, name, ...) end
local function row(id) return sim:sql('SELECT * FROM {{ident}}_characters WHERE public_id = ?', { id })[1] end

---Creates a character the way the page does. Returns its public id, or false and the reason.
local function create(p, change)
    local input = {}
    for k, v in pairs(ANN) do input[k] = v end
    for k, v in pairs(change or {}) do input[k] = v end
    local list, id = p:callback(CORE .. ':create', input)
    return list and id, id
end

local function play(p, id)
    local character = p:callback(CORE .. ':select', id)
    p:emit(CORE .. ':spawned')
    return character
end

local function countLoads()
    sim:eval(CORE, [[Loads = 0 AddEventHandler('{{name}}:characterLoaded', function() Loads = Loads + 1 end)]])
    return function() return sim:eval(CORE, 'Loads') end
end

before_each(function() sim = Sim.new() end)

describe('connecting', function()
    it('creates the tables once', function()
        sim:join('Ann')
        sim:advance(1000)
        expect(sim:sql('SELECT file FROM {{ident}}_migrations WHERE step = 0')):count(1)
        sim:restart(CORE)
        sim:advance(2000)
        expect(sim:sql('SELECT file FROM {{ident}}_migrations WHERE step = 0')):count(1)
        expect(#sim:queries('CREATE TABLE IF NOT EXISTS {{ident}}_users')):is(1)
    end)

    it('lets nobody in without a licence or while the server closes', function()
        expect(sim:join{ identifiers = { 'steam:1' } }.refused):matches('licence')
        sim:trigger('txAdmin:events:serverShuttingDown', { delay = 5000 })
        expect(sim:join('Late').refused):matches('not ready')
    end)

    it('lets a hook refuse', function()
        sim:eval(CORE, [[lib.registerHook('{{name}}:connecting', function(player) return player.name ~= 'Mallory' end)]])
        expect(sim:join('Mallory').refused):matches('not allowed')
        expect(sim:join('Ann').refused):is(nil)
    end)

    it('waits for the database at the start', function()
        sim = Sim.new{ setup = function(s) s:database(false) end }
        expect(sim:join('Early').refused):matches('not ready')
        sim:database(true)
        sim:advance(11000)
        expect(sim:join('Ann').refused):is(nil)
    end)
end)

describe('a licence that changed', function()
    local function join(...) return sim:join{ name = 'Ann', identifiers = { ... } } end
    local function characters(p) return p:callback(CORE .. ':enter').characters end

    it('finds the characters by the Cfx.re account, and by the new licence from then on', function()
        local p = join('license2:a', 'license:b', 'fivem:7')
        create(p)
        p:drop('quit')

        p = join('license2:c', 'license:d', 'fivem:7')
        expect(characters(p)):count(1)
        p:drop('quit')
        expect(characters(join('license2:c'))):count(1)
        expect(sim:sql('SELECT id FROM {{ident}}_users')):count(1)
    end)

    it('does not mix up people who share Discord or Steam', function()
        create(join('license:a', 'discord:5', 'steam:6'))
        expect(characters(join('license:b', 'discord:5', 'steam:6'))):count(0)
    end)

    it('lets staff join the two accounts, and nobody else', function()
        local p = join('license:old')
        create(p)
        p:drop('quit')

        p = join('license:new')
        create(p, { firstName = 'Bea' })
        p:command('linkuser', p.id, 'license:old')
        expect(p:connected()):is(true)
        sim:console('linkuser', p.id, 'license:unknown')
        sim:advance(200)
        expect(p:connected()):is(true)

        sim:console('linkuser', p.id, 'license:old')
        sim:advance(200)
        expect(p:connected()):is(false)
        p = join('license:new')
        expect(characters(p)):count(2)
        p:drop('quit')
        expect(characters(join('license:old'))):count(2)
    end)
end)

describe('characters', function()
    it('checks what the client sends', function()
        local p = sim:join('Ann')
        for reason, changes in pairs({
            bad_name = { { firstName = '' }, { firstName = 'A' }, { lastName = '<b>x</b>' }, { lastName = 7 }, { firstName = ('x'):rep(50) }, { firstName = '\xff\xfe' } },
            bad_birth_date = { { birthDate = '1990-02-30' }, { birthDate = '1801-01-01' }, { birthDate = 'soon' }, { birthDate = { 1 } } },
            bad_gender = { { gender = 'x' }, { gender = {} } },
        }) do
            for _, change in ipairs(changes) do expect((select(2, create(p, change)))):is(reason) end
        end
        expect(p:callback(CORE .. ':create', 'nonsense')):is(false)
        expect(sim:sql('SELECT id FROM {{ident}}_characters')):count(0)
        expect(create(p, { firstName = '  Zoë  Ann ', lastName = "O'Neil" })):type('string')
        expect(sim:sql('SELECT first_name AS name FROM {{ident}}_characters')[1].name):is('Zoë Ann')
    end)

    it('gives start money and counts the slots', function()
        local p = sim:join('Ann')
        for _ = 1, 4 do expect(create(p)):type('string') end
        expect((select(2, create(p)))):is('no_slot')
        expect(sim:sql('SELECT kind, balance FROM {{ident}}_accounts WHERE character_id = 1 ORDER BY kind')):equals({
            { kind = 'bank', balance = 2500 }, { kind = 'cash', balance = 500 },
        })
        expect(sim:sql('SELECT id FROM {{ident}}_ledger')):count(8)
    end)

    it('never touches the character of somebody else', function()
        local ann, ben = sim:join('Ann'), sim:join('Ben')
        local id = create(ann)
        expect((select(2, ben:callback(CORE .. ':select', id)))):is('not_found')
        expect((select(2, ben:callback(CORE .. ':delete', id)))):is('not_found')
        expect(ben:callback(CORE .. ':select', { id })):is(false)
        expect(play(ann, id)):has({ name = 'Ann Lee' })
    end)

    it('keeps a deleted character in the database and out of the list', function()
        local p = sim:join('Ann')
        local id = create(p)
        expect(p:callback(CORE .. ':delete', id)):count(0)
        expect(row(id).deleted_at):exists()
        expect((select(2, p:callback(CORE .. ':select', id)))):is('not_found')
    end)
end)

describe('the session', function()
    it('loads a character once when the player clicks twice', function()
        local loads = countLoads()
        local p = sim:join('Ann')
        local id = create(p)
        sim:database(true, 300)
        local event = '__ox_cb_' .. CORE .. ':select'
        for i = 1, 3 do p:emit(event, CORE, 'click' .. i, id) end
        sim:advance(5000)
        expect(loads()):is(1)
        expect(api('getPlayers')):equals({ p.id })
    end)

    it('forgets a player who leaves while the character loads', function()
        local loads = countLoads()
        local p = sim:join{ name = 'Ann', identifiers = { 'license:ann' } }
        local id = create(p)
        sim:database(true, 300)
        p:emit('__ox_cb_' .. CORE .. ':select', CORE, 'click', id)
        p:drop('crash')
        sim:advance(5000)
        expect(loads()):is(0)
        expect(api('getPlayers')):count(0)

        sim:database(true)
        local again = sim:join{ name = 'Ann', identifiers = { 'license:ann' } }
        expect(play(again, id)):has({ name = 'Ann Lee' })
    end)

    it('gives a player who is back within a second what was just saved', function()
        local p = sim:join{ name = 'Ann', identifiers = { 'license:ann' } }
        local id = create(p)
        play(p, id)
        api('setMetadata', p.id, 'badge', 77)
        p:setCoords(100.0, 200.0, 30.0)
        sim:database(true, 400) -- the save is still under way when the player is back
        p:drop('quit')

        local again = sim:join{ name = 'Ann', identifiers = { 'license:ann' } }
        play(again, id)
        sim:waitFor(function() return api('getCharId', again.id) end)
        expect(api('getMetadata', again.id, 'badge')):is(77)
        expect(row(id).x):is(100)
    end)

    it('closes the old connection of a player who joins again', function()
        local old = sim:join{ name = 'Ann', identifiers = { 'license:ann' } }
        play(old, create(old))
        sim:join{ name = 'Ann', identifiers = { 'license:ann' } }
        sim:advance(500)
        expect(old:connected()):is(false)
        expect(api('getPlayers')):count(0)
    end)

    it('goes back to the selection and keeps the character out of reach', function()
        local p = sim:join('Ann')
        local id = create(p)
        play(p, id)
        expect(api('logout', p.id)):is(true)
        expect(api('getCharacter', p.id)):is(nil)
        expect(api('getMoney', p.id, 'cash')):is(0)
        expect(p:state('name')):is(nil)
        expect((select(2, api('logout', p.id)))):is('bad_state')
        expect(play(p, id)):has({ name = 'Ann Lee' })
    end)

    it('does not save the place of the selection as the place of the character', function()
        local p = sim:join('Ann')
        local id = create(p)
        p:unload(CORE) -- the client never reports the spawn
        p:callback(CORE .. ':select', id)
        p:drop('quit')
        sim:advance(500)
        expect(row(id).x):near(222.2, 0.1)
    end)
end)

describe('saving', function()
    it('keeps the character until the database is back', function()
        local p = sim:join{ name = 'Ann', identifiers = { 'license:ann' } }
        local id = create(p)
        play(p, id)
        api('setMetadata', p.id, 'badge', 5)
        sim:database(false)
        p:drop('quit')
        sim:advance(12000)
        expect(row(id).metadata):is(nil)

        sim:database(true)
        sim:advance(6000)
        expect(row(id).metadata):matches('"badge":5')
    end)

    it('lets a player try again after the database was away', function()
        local p = sim:join('Ann')
        local id = create(p)
        sim:database(false)
        expect((select(2, p:callback(CORE .. ':select', id)))):is('error')
        sim:database(true)
        expect(play(p, id)):has({ name = 'Ann Lee' })
    end)

    it('saves everybody before txAdmin stops the server', function()
        local p = sim:join('Ann')
        local id = create(p)
        play(p, id)
        api('setMetadata', p.id, 'badge', 1)
        sim:trigger('txAdmin:events:scheduledRestart', { secondsRemaining = 300 })
        sim:advance(200)
        expect(row(id).metadata):is(nil)
        sim:trigger('txAdmin:events:scheduledRestart', { secondsRemaining = 60 })
        sim:advance(200)
        expect(row(id).metadata):matches('"badge":1')

        api('setMetadata', p.id, 'badge', 2)
        sim:trigger('txAdmin:events:serverShuttingDown', { delay = 5000 })
        sim:advance(200)
        expect(row(id).metadata):matches('"badge":2')
    end)

    it('goes on after a restart of the resource', function()
        local p = sim:join('Ann')
        play(p, create(p))
        api('setMetadata', p.id, 'badge', 9)
        api('addMoney', p.id, 'bank', 100, 'test')
        p:setCoords(10.0, 20.0, 30.0)
        sim:restart(CORE)
        sim:advance(2000)

        expect(api('getMetadata', p.id, 'badge')):is(9)
        expect(api('getMoney', p.id, 'bank')):is(2600)
        expect(p:export(CORE, 'getCharacter').name):is('Ann Lee')
        expect(p:coords().x):is(10)
    end)
end)
