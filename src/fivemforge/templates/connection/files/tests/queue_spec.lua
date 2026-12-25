local sim

---@param slots integer sv_maxClients
---@param reserved integer?
local function start(slots, reserved)
    sim = Sim.new({
        settle = 1000, -- until the tables are there
        convars = {
            sv_maxClients = tostring(slots),
--@if access=discord
            ['{{name}}:bot_token'] = 'x',
            ['{{name}}:guild'] = '42',
--@end
        },
        files = {
            ['{{name}}/config/server.lua'] = function(text)
                return text .. ('\nConfig.Queue.Reserved = %d'):format(reserved or 0)
--@if rules=yes
                    .. '\nConfig.Rules.Version = 0'
--@end
            end,
        },
    })
--@if access=discord
    sim:http('discord%.com', { status = 200, body = { roles = { '000000000000000000' } } })
    sim:eval('{{name}}', 'Config.Queue.Ranks[3] = nil') -- everybody here has this role
--@end
    sim:allow('identifier.license2:aa', '{{name}}.staff')
    sim:allow('identifier.license2:bb', '{{name}}.vip')
end

---@param id string two hex digits
---@param more table?
local function connect(id, more)
--@if access=list
    sim:sql('INSERT IGNORE INTO {{ident}}_whitelist (entry, added_by) VALUES (?, ?)', { 'license2:' .. id, 'spec' })
--@end
    local options = { name = 'P' .. id, identifiers = { 'license2:' .. id, 'discord:' .. tonumber(id, 16) } }
    for k, v in pairs(more or {}) do options[k] = v end
    local player = sim:connect(options)
    sim:advance(3000)
    return player
end

describe('the queue', function()
    it('lets everybody straight in while there is room', function()
        start(3)
        expect(connect('01'):connected()):is(true)
        expect(connect('02'):connected()):is(true)
    end)

    it('goes by rank, then by waiting time', function()
        start(1)
        local first = connect('01')
        local a, b, vip = connect('02'), connect('03'), connect('bb')
        expect(vip:connection().text):has('number 1 of 3')
        expect(a:connection().text):has('number 2 of 3')
        expect(b:connection().text):has('number 3 of 3')
        sim:advance(120000)
        expect(b:connection().text):has('waiting for 2 min')

        first:drop()
        sim:advance(3000)
        expect(vip:connected()):is(true)
        expect(a:connected()):is(false)
        expect(a:connection().text):has('number 1 of 2')
        vip:drop()
        sim:advance(3000)
        expect(a:connected()):is(true)
        expect(b:connected()):is(false)
    end)

    it('moves up when somebody in front gives up', function()
        start(1)
        connect('01')
        local a, b = connect('02'), connect('03')
        a:drop()
        sim:advance(3000)
        expect(b:connection().text):has('number 1 of 1')
    end)

    it('keeps slots for those with a reserved rank', function()
        start(2, 1)
        expect(connect('01'):connected()):is(true)
        local waiting = connect('02')
        expect(waiting:connected()):is(false)
        expect(connect('aa'):connected()):is(true)
        expect(waiting:connected()):is(false)
    end)

    it('counts people who are still loading, also when they never arrive', function()
        start(1)
        local loading = connect('01', { download = 60000 })
        expect(loading:connection().state):is('accepted')
        local waiting = connect('02')
        sim:advance(30000)
        expect(waiting:connected()):is(false)
        loading:drop() -- no event tells the server
        sim:advance(500000)
        expect(waiting:connected()):is(false)
        sim:advance(120000)
        expect(waiting:connected()):is(true)
    end)

    it('gives the slot of a broken download back to the same person', function()
        start(1)
        connect('01', { download = 60000 }):drop()
        expect(connect('01'):connected()):is(true)
    end)

    it('puts somebody who lost the connection in front of new people, a kicked one not', function()
        start(2)
        local a, b = connect('01'), connect('02')
        local new = connect('03')
        connect('04')
        a:drop('Timed out')
        sim:advance(3000)
        expect(new:connected()):is(true)
        expect(connect('01'):connection().text):has('number 1 of 2')
        sim:eval('{{name}}', 'DropPlayer(..., "kicked")', b.id)
        sim:advance(3000)
        expect(connect('02'):connection().text):has('number 2 of 2')
    end)

    it('lets somebody back in whose old connection still hangs after a crash', function()
        start(1)
        connect('01')
        expect(connect('01'):connected()):is(true)
    end)

    it('takes out somebody who is banned while waiting', function()
        start(1)
        connect('01')
        local eve = connect('02')
        sim:console('ban license2:02 perm Cheating')
        sim:advance(1000)
        expect(eve.refused):has('Cheating')
    end)

    it('shows staff who waits', function()
        start(1)
        sim:console('queue')
        expect(sim:log('Nobody is waiting')):count(1)
        connect('01')
        connect('02')
        sim:console('queue')
        expect(sim:log('1%. P02 account:2')):count(1)
        expect(#sim:export('{{name}}', 'getQueue')):is(1)
    end)

    it('does nothing while nobody waits', function()
        start(3)
        connect('01')
        sim:advance(5000)
        expect(sim:cost('{{name}}', 10000).ticks):below(10)
    end)
end)
