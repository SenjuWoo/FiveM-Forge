local CORE = '{{name}}'
local sim, ann, ben

local function api(name, ...) return sim:export(CORE, name, ...) end
local function total() return tonumber(sim:sql('SELECT SUM(balance) AS n FROM {{ident}}_accounts')[1].n) end -- MySQL answers with a string
local function stored(charId, kind)
    return sim:sql('SELECT balance FROM {{ident}}_accounts WHERE character_id = ? AND kind = ?', { charId, kind })[1].balance
end

local function enter(name)
    local p = sim:join(name)
    local _, id = p:callback(CORE .. ':create', { firstName = name, lastName = 'Lee', birthDate = '1990-05-17', gender = 'female' })
    p:callback(CORE .. ':select', id)
    return p
end

before_each(function()
    sim = Sim.new()
    ann, ben = enter('Ann'), enter('Ben')
end)

describe('money', function()
    it('gives, takes and never goes below zero', function()
        expect(api('addMoney', ann.id, 'bank', 500, 'pay')):is(true)
        expect(api('getMoney', ann.id, 'bank')):is(3000)
        expect(table.pack(api('removeMoney', ann.id, 'bank', 3001, 'shop'))):equals({ false, 'insufficient_balance', n = 2 })
        expect(api('removeMoney', ann.id, 'bank', 3000, 'shop')):is(true)
        expect(api('getMoney', ann.id, 'bank')):is(0)
        expect(stored(1, 'bank')):is(0)

        local account, balance, delta, reason = ann:last(CORE .. ':client:money')
        expect({ account, balance, delta, reason }):equals({ 'bank', 0, -3000, 'shop' })
    end)

    it('refuses amounts that are not whole and positive', function()
        for _, amount in ipairs({ 0, -5, 1.5, 0 / 0, 1 / 0, 2 ^ 40 }) do
            expect((select(2, api('addMoney', ann.id, 'cash', amount, 'x')))):is('invalid_amount')
            expect((select(2, api('removeMoney', ann.id, 'cash', amount, 'x')))):is('invalid_amount')
        end
        expect(api('getMoney', ann.id, 'cash')):is(500)
    end)

    it('raises an error for a wrong kind of argument, with the name of the caller', function()
        api('addMoney', ann.id, 'gold', 5, 'x')
        api('addMoney', '1', 'cash', 5, 'x')
        api('addMoney', ann.id, 'cash', 5)
        expect(sim:errors('addMoney: argument')):count(3)
        expect(total()):is(6000)
    end)

    it('moves money between players, accounts and groups', function()
        local from, to = { player = ann.id, account = 'bank' }, { player = ben.id, account = 'cash' }
        expect(api('transfer', from, to, 200, 'gift')):is(true)
        expect(api('getMoney', ann.id, 'bank')):is(2300)
        expect(api('getMoney', ben.id, 'cash')):is(700)
        expect((select(2, api('transfer', from, from, 5, 'self')))):is('unknown_account')
        expect((select(2, api('transfer', from, { player = 999, account = 'cash' }, 5, 'nobody')))):is('unknown_account')

        expect(api('transfer', from, { group = 'police' }, 300, 'fine')):is(true)
        expect(api('getGroupMoney', 'police')):is(300)
        expect((select(2, api('transfer', { group = 'police' }, to, 301, 'too much')))):is('insufficient_balance')
        expect(total()):is(6000)
        expect(sim:sql("SELECT resource, amount FROM {{ident}}_ledger WHERE reason = 'fine'")):count(1)
    end)

    it('runs a request once, however often it arrives', function()
        expect(api('addMoney', ann.id, 'bank', 100, 'sale', 'order-1')):is(true)
        expect((select(2, api('addMoney', ann.id, 'bank', 100, 'sale', 'order-1')))):is('duplicate_request')
        expect(api('getMoney', ann.id, 'bank')):is(2600)
    end)

    it('keeps the sum in 100 transfers at the same time', function()
        sim:eval(CORE, [[
            local a, b = ...
            Finished, Moved = 0, 0
            for i = 1, 100 do
                CreateThread(function()
                    local from, to = { character = a, account = 'bank' }, { character = b, account = 'bank' }
                    if i % 2 == 0 then from, to = to, from end
                    if Money.transfer(from, to, 100 + i * 7, 'race', nil, 'test') then Moved = Moved + 1 end
                    Finished = Finished + 1
                end)
            end
        ]], 1, 2)
        sim:waitFor(function() return sim:eval(CORE, 'Finished') == 100 end, 60000)

        expect(sim:eval(CORE, 'Moved')):above(50)
        expect(total()):is(6000)
        expect(api('getMoney', ann.id, 'bank')):is(stored(1, 'bank'))
        expect(api('getMoney', ben.id, 'bank')):is(stored(2, 'bank'))
        expect(stored(1, 'bank')):above(-1)
    end)

    it('spends the same money once', function()
        sim:eval(CORE, [[
            Bought = 0
            for _ = 1, 20 do
                CreateThread(function()
                    if Money.transfer({ character = 1, account = 'bank' }, nil, 2000, 'car', nil, 'test') then Bought = Bought + 1 end
                end)
            end
        ]])
        sim:advance(5000)
        expect(sim:eval(CORE, 'Bought')):is(1)
        expect(api('getMoney', ann.id, 'bank')):is(500)
    end)

    it('reaches a character who is not in the game', function()
        local id = api('getCharId', ben.id)
        ben:drop('quit')
        sim:advance(500)
        expect(api('transfer', { player = ann.id, account = 'bank' }, { charId = id, account = 'bank' }, 50, 'rent')):is(true)
        expect(stored(id, 'bank')):is(2550)
        expect((select(2, api('addMoney', ben.id, 'bank', 5, 'x')))):is('not_loaded')
    end)

    it('gives an old character an account that is new in the config', function()
        sim:eval(CORE, 'Config.StartMoney.crypto = 10')
        api('logout', ann.id)
        ann:callback(CORE .. ':select', ann:callback(CORE .. ':enter').characters[1].id)
        expect(api('getMoney', ann.id, 'crypto')):is(0)
        expect(api('addMoney', ann.id, 'crypto', 3, 'mined')):is(true)
        expect(stored(1, 'crypto')):is(3)
    end)

    it('changes nothing while the database is away', function()
        sim:database(false)
        expect(table.pack(api('addMoney', ann.id, 'bank', 100, 'pay'))):equals({ false, 'error', n = 2 })
        expect(api('getMoney', ann.id, 'bank')):is(2500)
        sim:database(true)
        expect(api('addMoney', ann.id, 'bank', 100, 'pay')):is(true)
        expect(stored(1, 'bank')):is(2600)
    end)

    it('asks the hooks first and tells them how it ended', function()
        sim:eval(CORE, [[
            local hook = lib.registerHook('{{name}}:transfer', function(t) return t.amount < 1000 end)
            hook:on(function(ok, t) Ended = { ok, t.amount } end)
        ]])
        expect((select(2, api('addMoney', ann.id, 'bank', 1000, 'win')))):is('refused')
        expect(sim:eval(CORE, 'Ended')):equals({ false, 1000 })
        expect(api('addMoney', ann.id, 'bank', 999, 'win')):is(true)
        expect(sim:eval(CORE, 'Ended')):equals({ true, 999 })
    end)
end)
