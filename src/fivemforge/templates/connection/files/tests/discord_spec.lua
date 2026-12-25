local MEMBER <const> = '000000000000000000' -- the role in config/server.lua
local sim, answer

before_each(function()
    sim = Sim.new({
        settle = 1000, -- until the tables are there
        convars = { ['{{name}}:bot_token'] = 'x', ['{{name}}:guild'] = '42' },
        files = {
            ['{{name}}/config/server.lua'] = function(text)
                return text
--@if rules=yes
                    .. '\nConfig.Rules.Version = 0'
--@end
            end,
        },
    })
    answer = { status = 200, body = { roles = { MEMBER } } }
    sim:http('discord%.com', function() return answer end)
end)

local function join() return sim:join({ name = 'Ann', identifiers = { 'license2:01', 'discord:55' } }) end

describe('the Discord whitelist', function()
    it('lets in who has the role, and asks once for several visits', function()
        expect(join().refused):is(nil)
        expect(join().refused):is(nil)
        local requests = sim:requests('discord')
        expect(#requests):is(1)
        expect(requests[1].url):has('/guilds/42/members/55')
        sim:advance(600000)
        join()
        expect(#sim:requests('discord')):is(2)
    end)

    it('refuses without the role, without membership and without Discord', function()
        answer = { status = 200, body = { roles = { '1' } } }
        expect(join().refused):has('need a role')
        sim:advance(600000)
        answer = { status = 404, body = '{}' }
        expect(join().refused):has('need a role')
        expect(sim:join({ name = 'Bob', identifiers = { 'license2:02' } }).refused):has('needs your Discord')
    end)

    it('trusts a role seen lately while Discord is down, and only that', function()
        join():drop()
        sim:advance(600000)
        answer = { status = 500, body = '' }
        local ann = join()
        expect(ann.refused):is(nil)
        ann:drop()
        expect(sim:join({ name = 'Bob', identifiers = { 'license2:02', 'discord:56' } }).refused):has('Discord does not answer')
        sim:advance(80 * 3600000)
        expect(join().refused):has('Discord does not answer')
        expect(#sim:log('did not tell the roles')):above(2)
    end)

    it('names a wrong token in the console and never shows it', function()
        answer = { status = 401, body = '' }
        expect(join().refused):has('Discord does not answer')
        expect(sim:log('the token is wrong')):count(1)
    end)

    it('waits when Discord asks for it', function()
        local first = true
        sim:http('discord%.com', function()
            if not first then return answer end
            first = false
            return { status = 429, body = '{"retry_after": 0.5}' }
        end)
        expect(join().refused):is(nil)
    end)

    it('lets staff in when nothing works', function()
        sim:allow('identifier.license2:01', '{{name}}.staff')
        answer = { status = 500, body = '' }
        expect(join().refused):is(nil)
    end)
--@if queue=yes

    it('gives a role its place in the queue', function()
        sim:eval('{{name}}', "Config.Queue.Ranks = { { role = '777', points = 10 } } Config.Queue.Reserved = 0")
        sim:convar('sv_maxClients', '1')
        expect(join().refused):is(nil)
        local bob = sim:connect({ name = 'Bob', identifiers = { 'license2:02', 'discord:56' } })
        sim:advance(3000)
        answer = { status = 200, body = { roles = { MEMBER, '777' } } }
        local cat = sim:connect({ name = 'Cat', identifiers = { 'license2:03', 'discord:57' } })
        sim:advance(3000)
        expect(cat:connection().text):has('number 1 of 2')
        expect(bob:connection().text):has('number 2 of 2')
    end)
--@end
end)

it('stays shut without a token', function()
    sim = Sim.new()
    sim:http('discord%.com', { status = 401, body = '' })
    expect(sim:log(':bot_token')):count(1)
    expect(join().refused):has('Discord does not answer')
end)
