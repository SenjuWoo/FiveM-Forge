local sim

before_each(function()
    sim = Sim.new({
        settle = 1000, -- until the tables are there
--@if access=discord
        convars = { ['{{name}}:bot_token'] = 'x', ['{{name}}:guild'] = '42' },
--@end
        files = {
            ['{{name}}/config/server.lua'] = function(text)
                return text .. "\nConfig.Rules = { Version = 2, Title = 'Rules', Lines = { 'Be kind.', 'No bikes.' } }"
            end,
        },
    })
--@if access=discord
    sim:http('discord%.com', { status = 200, body = { roles = { '000000000000000000' } } })
--@end
--@if access=list
    sim:sql("INSERT INTO {{ident}}_whitelist (entry, added_by) VALUES ('license2:01', 'spec')")
--@end
end)

local function connect()
    local ann = sim:connect({ name = 'Ann', identifiers = { 'license2:01', 'discord:55' } })
    sim:advance(3000)
    return ann
end

describe('the rules', function()
    it('are asked once and again when they change', function()
        local ann = connect()
        expect(show(ann:connection().card)):has('No bikes.')
        ann:submit({ accepted = 'true' })
        sim:advance(3000)
        expect(ann:connected()):is(true)
        ann:drop()
        expect(connect():connected()):is(true)

        sim:eval('{{name}}', 'Config.Rules.Version = 3')
        expect(connect():connection().card):exists()
    end)

    it('are not accepted by pressing the button alone', function()
        local ann = connect()
        for _ = 1, 2 do
            ann:submit({ accepted = 'false' })
            sim:advance(500)
            expect(show(ann:connection().card)):has('Tick the box')
        end
        ann:submit({ accepted = { 'true' } })
        sim:advance(500)
        expect(ann.refused):has('accept the rules')
    end)

    it('do not hold somebody who went away from the PC', function()
        local ann = connect()
        sim:advance(110000)
        expect(ann:connection().state):is('deferred')
        sim:advance(20000)
        expect(ann.refused):has('not accepted in time')
    end)
end)
