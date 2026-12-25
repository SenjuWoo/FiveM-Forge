describe('discord roles', function()
    local sim, roles

    local function start(convars, setup)
        sim = Sim.new({
            convars = convars or {
                ['{{name}}:bot_token'] = 'test',
                ['{{name}}:guild'] = '42',
                ['{{name}}:roles'] = '{"777":"group.police"}',
            },
            setup = setup or function(world)
                world:allow('resource.{{name}}', 'command.add_principal')
                world:allow('resource.{{name}}', 'command.remove_principal')
            end,
        })
        sim:allow('group.police', 'police.armoury')
        sim:http('discord%.com/api', function(request) return type(roles) == 'function' and roles(request) or roles end)
    end

    local function join(name, id)
        local p = sim:join({ name = name, identifiers = { 'license:' .. name, 'discord:' .. (id or '99') } })
        sim:advance(1000)
        return p
    end

    local function allowed(p) return sim:eval('{{name}}', 'return IsPlayerAceAllowed(..., "police.armoury") and true or false', p.id) end

    local function sync(p)
        sim:eval('{{name}}', 'DiscordRoles.sync(...)', p.id)
        sim:advance(1000)
    end

    it('grants the group of a role and takes it back when the role is gone', function()
        start()
        roles = { status = 200, body = { roles = { '1', '777' } } }
        local p = join('Officer')
        expect(allowed(p)):is(true)
        expect(sim:requests('discord%.com')[1].url):has('/guilds/42/members/99')
        expect(sim:requests('discord%.com')[1].headers.Authorization):is('Bot test')

        roles = { status = 200, body = { roles = { '1' } } }
        sync(p)
        expect(allowed(p)):is(false)
    end)

    it('keeps the rights when Discord is down', function()
        start()
        roles = { status = 200, body = { roles = { '777' } } }
        local p = join('Officer')
        roles = { status = 503 }
        sync(p)
        expect(allowed(p)):is(true)
    end)

    it('leaves nothing on the number of a player who left, also when the answer comes later', function()
        start()
        roles = { status = 200, body = { roles = { '777' } } }
        local p = join('Officer')
        p:drop()
        sim:advance(500)
        expect(allowed(p)):is(false)

        roles = { status = 200, body = { roles = { '777' } }, delay = 3000 }
        local slow = join('Slow', '100')
        slow:drop()
        sim:advance(5000)
        expect(allowed(slow)):is(false)
    end)

    it('asks once for somebody who comes back', function()
        start()
        roles = { status = 200, body = { roles = { '777' } } }
        join('Officer'):drop()
        local back = join('Officer')
        expect(allowed(back)):is(true)
        back:drop()
        expect(sim:requests('discord%.com')):count(1)
        sim:advance(301000)
        join('Officer', '99')
        expect(sim:requests('discord%.com')):count(2)
    end)

    it('asks one after the other and waits when Discord says so', function()
        start()
        local asked = {}
        roles = function()
            asked[#asked + 1] = sim:time()
            if #asked == 2 then return { status = 429, body = { message = 'slow down', retry_after = 3.5 } } end
            return { status = 200, body = { roles = { '777' } }, delay = 200 }
        end
        sim:eval('{{name}}', 'for i = 1, 5 do CreateThread(function() DiscordRoles.of(tostring(i)) end) end')
        sim:advance(9000)
        expect(asked):count(6)
        for i = 2, 6 do expect(asked[i] - asked[i - 1]):above(i == 3 and 3500 or 199) end
    end)

    it('pauses before the limit when Discord announces it', function()
        start()
        roles = { status = 200, body = { roles = {} }, headers = { ['x-ratelimit-remaining'] = '0', ['x-ratelimit-reset-after'] = '2.5' } }
        sim:eval('{{name}}', 'for i = 1, 2 do CreateThread(function() DiscordRoles.of(tostring(i)) end) end')
        sim:advance(2000)
        expect(sim:requests('discord%.com')):count(1)
        sim:advance(1000)
        expect(sim:requests('discord%.com')):count(2)
    end)

    it('stops asking when the token or the guild is wrong', function()
        for status, body in pairs({ [401] = { message = '401: Unauthorized', code = 0 }, [404] = { message = 'Unknown Guild', code = 10004 } }) do
            start()
            roles = { status = status, body = body }
            join('A', '1')
            join('B', '2')
            expect(sim:requests('discord%.com')):count(1)
            expect(sim:log('Discord roles are off until')):count(1)
        end
    end)

    it('tells the difference between somebody without the role and nobody there', function()
        start()
        roles = { status = 404, body = { message = 'Unknown Member', code = 10007 } }
        expect(sim:eval('{{name}}', 'local r = DiscordRoles.of("5") return r and #r')):is(0)
        roles = { status = 503 }
        expect(sim:eval('{{name}}', 'return DiscordRoles.of("6") == nil')):is(true)
    end)

    it('does nothing for a player without Discord, or without a token', function()
        start()
        roles = { status = 404, body = { code = 10007 } }
        expect(allowed(sim:join({ name = 'A', identifiers = { 'license:a' } }))):is(false)
        start({})
        join('B', '1')
        expect(sim:requests('discord%.com')):count(0)
    end)

    it('names what is missing in server.cfg', function()
        start(nil, function() end)
        expect(sim:log('add_ace resource.{{name}} command.add_principal allow')):count(1)
        start({ ['{{name}}:bot_token'] = 'test', ['{{name}}:guild'] = '42', ['{{name}}:roles'] = '{777: group.police}' })
        expect(sim:log('is not valid JSON')):count(1)
    end)
end)
