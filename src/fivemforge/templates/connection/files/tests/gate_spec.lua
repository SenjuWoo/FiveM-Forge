local STAFF <const> = 'identifier.license2:aa'
local sim

-- Lets everybody past the checks this spec is not about. `config` is Lua behind the end of config/server.lua.
local function start(options)
    options = options or {}
    local config <const> = options.config or ''
    options.config = nil
    options.settle = 1000 -- until the tables are there
    options.files = {
        ['{{name}}/config/server.lua'] = function(text)
            return text .. config
--@if rules=yes
                .. '\nConfig.Rules.Version = 0'
--@end
        end,
    }
--@if access=discord
    options.convars = { ['{{name}}:bot_token'] = 'x', ['{{name}}:guild'] = '1' }
--@end
    sim = Sim.new(options)
--@if access=discord
    sim:http('discord%.com', { status = 200, body = { roles = { '000000000000000000' } } })
--@end
end

---@param name string
---@param ids string[]? identifiers besides Discord
---@param more table? options of sim:join
local function person(name, ids, more)
    local options = { name = name, identifiers = ids or { 'license:' .. sim:time() .. #name, 'fivem:' .. #name }, tokens = { 'a:' .. name, 'b:' .. name } }
    for k, v in pairs(more or {}) do options[k] = v end
--@if access=discord
    local ids = options.identifiers
    if not table.concat(ids, ' '):find('discord:') then ids[#ids + 1] = ('discord:%d'):format(joaat(ids[1]) & 0xFFFFFFFF) end
--@end
--@if access=list
    sim:sql('INSERT IGNORE INTO {{ident}}_whitelist (entry, added_by) VALUES (?, ?)', { options.identifiers[1], 'spec' })
--@end
    return options
end

local function join(...) return sim:join(person(...)) end

---Runs a command of the console and returns what it printed.
local function console(line)
    local before = #sim:log()
    sim:console(line)
    sim:advance(300)
    local lines = sim:log()
    return table.concat(lines, '\n', before + 1)
end

describe('the entrance', function()
    it('lets a normal player in and knows the account', function()
        start()
        local ann = join('Ann', { 'license2:01', 'fivem:1' })
        expect(ann.refused):is(nil)
        expect(sim:export('{{name}}', 'getAccount', ann.id)):is(1)
        sim:restart('{{name}}')
        sim:advance(1500)
        expect(sim:export('{{name}}', 'getAccount', ann.id)):is(1)
    end)

    it('wants a licence and what the config asks for', function()
        start({ config = "\nConfig.Require = { 'steam' }" })
        expect(join('Ann', { 'fivem:1' }).refused):has('no Rockstar licence')
        expect(join('Ann', { 'license2:01' }).refused):has('needs Steam')
        expect(join('Ann', { 'license2:01', 'steam:110000100000001' }).refused):is(nil)
    end)

    it('refuses names that hide something', function()
        start()
        for _, name in ipairs({ 'A', ('x'):rep(33), '   ', 'Ann^1', '<b>Ann', 'An\u{200B}n', 'An\nn', '\xFF\xFE\xFD', 'Server ADMIN' }) do
            expect(join(name, { 'license2:01' }).refused, name):has('name')
        end
        for i, name in ipairs({ 'Zoë', 'Дмитрий', '名前です', "O'Neil [PD]" }) do
            expect(join(name, { 'license2:0' .. i }).refused, name):is(nil)
        end
        sim:allow(STAFF, '{{name}}.staff')
        expect(join('Admin Ann', { 'license2:aa' }).refused):is(nil)
    end)
end)

describe('accounts', function()
    it('finds a person again after the licence changed, by the Cfx.re account', function()
        start()
        join('Ann', { 'license2:01', 'fivem:7' }):drop()
        local ann = join('Ann', { 'license2:02', 'fivem:7' })
        expect(sim:export('{{name}}', 'getAccount', ann.id)):is(1)
        expect(sim:log('came back with a new licence')):count(1)
    end)

    it('does not give an account to a friend with the same Discord', function()
        start()
        join('Ann', { 'license2:01', 'discord:5' })
        join('Bob', { 'license2:02', 'discord:5' })
        expect(sim:sql('SELECT COUNT(*) AS n FROM {{ident}}_accounts')[1].n):is(2)
        expect(sim:sql("SELECT account_id FROM {{ident}}_identifiers WHERE identifier = 'discord:5'")[1].account_id):is(1)
    end)

    it('are joined by staff, with bans', function()
        start()
        join('Ann', { 'license2:01' }):drop()
        local ann = join('Ann', { 'license2:02' })
        sim:advance(100)
        expect(console('linkaccount ' .. ann.id .. ' account:1')):has('account:2 is now part of account:1')
        expect(ann:connected()):is(false)
        expect(console('account license2:02')):has('license2:01')
        expect(console('linkaccount account:1 account:1')):has('Nobody is known')
        expect(console('linkaccount account:99 account:1')):has('Nobody is known as account:99')
        console('ban license2:01 perm Cheating')
        expect(join('Ann', { 'license2:02' }).refused):has('Cheating')
    end)
end)

describe('bans', function()
    it('kick at once and tell why, until when, and the number', function()
        start()
        local ann = join('Ann', { 'license2:01' })
        expect(console(('ban %d 7d Ramming people with cars'):format(ann.id))):has('account:1 is banned, number 1')
        expect(ann:connected()):is(false)
        local text = join('Ann', { 'license2:01' }).refused
        expect(text):has('banned until')
        expect(text):has('Ramming people with cars')
        expect(text):has('number: 1')
        expect(text):has('our Discord')
        sim:advance(8 * 86400 * 1000)
        expect(join('Ann', { 'license2:01' }).refused):is(nil)
    end)

    it('hold for a new account on the same PC, and for the same Discord', function()
        start()
        local ann = join('Ann', { 'license2:01', 'discord:5' }, { tokens = { 't:1', 't:2', 't:3' } })
        console(('ban %d perm Cheating'):format(ann.id))
        expect(join('Eve', { 'license2:09' }, { tokens = { 't:1', 't:3', 't:9' } }).refused):has('Cheating')
        expect(join('Eve', { 'license2:08', 'discord:5' }, { tokens = { 't:7' } }).refused):has('Cheating')
        expect(join('Bob', { 'license2:03' }, { tokens = { 't:1', 't:8' } }).refused):is(nil) -- one token alone may be chance
    end)

    it('learn the PC of somebody who was offline', function()
        start()
        join('Ann', { 'license2:01' }, { tokens = { 't:1', 't:2' } }):drop()
        sim:advance(100)
        console('ban license2:01 perm Cheating')
        expect(sim:sql('SELECT COUNT(*) AS n FROM {{ident}}_ban_tokens')[1].n):is(0)
        join('Ann', { 'license2:01' }, { tokens = { 't:1', 't:2' } })
        expect(join('Eve', { 'license2:09' }, { tokens = { 't:1', 't:2' } }).refused):has('Cheating')
    end)

    it('end with /unban', function()
        start()
        join('Ann', { 'license2:01' })
        console('ban 1 12h Test')
        expect(console('unban 1')):has('Ban 1 is over')
        expect(console('unban 1')):has('no active ban 1')
        expect(join('Ann', { 'license2:01' }).refused):is(nil)
    end)

    it('turn down what is no command', function()
        start()
        join('Ann', { 'license2:01' })
        expect(console('ban 1 soon Test')):has('soon is no time')
        expect(console('ban 1 0d Test')):has('0d is no time')
        expect(console('ban 77 7d Test')):has('Nobody is known as 77')
        expect(console("ban license2:x'_OR_1=1 7d Test")):has('Nobody is known')
        expect(sim:sql('SELECT COUNT(*) AS n FROM {{ident}}_bans')[1].n):is(0)
    end)

    it('are given by staff only', function()
        start()
        local ann, bob = join('Ann', { 'license2:01' }), join('Bob', { 'license2:02' }, { groups = { 'admin' } })
        ann:command('ban', bob.id, 'perm', 'Revenge')
        expect(bob:connected()):is(true)
        expect(sim:warnings('may not use /ban')):count(1)
        bob:command('ban', ann.id, '1h', 'Shouting')
        sim:advance(500)
        expect(ann:connected()):is(false)
        expect(sim:sql('SELECT banned_by FROM {{ident}}_bans')[1].banned_by):is('Bob')
    end)

    it('come from other scripts through the export', function()
        start()
        local ann = join('Ann', { 'license2:01' })
        expect(sim:export('{{name}}', 'ban', ann.id, 'Aimbot', 3600)):is(1)
        expect(sim:export('{{name}}', 'ban', 99, 'Aimbot')):is(nil)
        expect(ann:connected()):is(false)
    end)
end)

describe('when something fails', function()
    it('keeps people out while the database is down, but not the staff', function()
        start()
        sim:allow(STAFF, '{{name}}.staff')
        sim:database(false)
        expect(join('Ann', { 'license2:01' }).refused):has('could not check')
        expect(join('Boss', { 'license2:aa' }).refused):is(nil)
        expect(#sim:log('check account failed')):above(1)
        sim:errors()
        sim:database(true)
        expect(join('Ann', { 'license2:01' }).refused):is(nil)
    end)

    it('gives up on a database that answers too late', function()
        start()
        sim:database(true, 20000)
        local before = sim:time()
        expect(join('Ann', { 'license2:01' }).refused):has('could not check')
        expect(sim:time() - before):below(17000)
    end)

    it('forgets somebody who closes the window', function()
        start()
        sim:database(true, 3000)
        local ann = sim:connect(person('Ann', { 'license2:01' }))
        sim:advance(1000)
        ann:drop()
        sim:advance(20000)
        expect(sim:log('Ann')):count(0)
    end)

    it('answers everybody who waits when it is stopped', function()
        start()
        sim:database(true, 5000)
        local ann = sim:connect(person('Ann', { 'license2:01' }))
        sim:advance(1000)
        sim:stop('{{name}}')
        sim:advance(100)
        expect(ann.refused):has('restarted')
    end)
end)
