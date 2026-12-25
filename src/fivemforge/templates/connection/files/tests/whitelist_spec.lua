local sim

before_each(function()
    sim = Sim.new({
        settle = 1000, -- until the tables are there
        files = {
            ['{{name}}/config/server.lua'] = function(text)
                return text
--@if rules=yes
                    .. '\nConfig.Rules.Version = 0'
--@end
            end,
        },
    })
end)

local function join(name, ids) return sim:join({ name = name, identifiers = ids }) end

---@return string
local function console(line)
    local before = #sim:log()
    sim:console(line)
    sim:advance(300)
    return table.concat(sim:log(), '\n', before + 1)
end

describe('the whitelist', function()
    it('tells a stranger the number to send to the staff, and lets them in with it', function()
        expect(join('Ann', { 'license2:01' }).refused):has('account:1')
        expect(console('invite account:1')):has('account:1 may join now')
        expect(console('invite account:1')):has('on the list already')
        expect(join('Ann', { 'license2:01' }).refused):is(nil)
    end)

    it('takes somebody who never joined, by Discord, and only the first who shows it', function()
        expect(console('invite discord:55')):has('may join now')
        expect(join('Ann', { 'license2:01', 'discord:55' }).refused):is(nil)
        expect(join('Bob', { 'license2:02', 'discord:55' }).refused):has('account:2')
    end)

    it('keeps an invitation when the licence changes', function()
        console('invite license2:01')
        join('Ann', { 'license2:01', 'fivem:7' }):drop()
        expect(join('Ann', { 'license2:99', 'fivem:7' }).refused):is(nil)
    end)

    it('forgets everything that let somebody in', function()
        console('invite license2:01')
        join('Ann', { 'license2:01', 'discord:55' }):drop()
        console('invite discord:55')
        expect(console('uninvite account:1')):has('off the list')
        expect(join('Ann', { 'license2:01', 'discord:55' }).refused):has('account:1')
        expect(console('uninvite account:1')):has('not on the list')
    end)

    it('does not take nonsense', function()
        for _, who in ipairs({ 'account:9', 'discord:abc', 'ip:127.0.0.1', '12' }) do
            expect(console('invite ' .. who), who):has('Nobody is known')
        end
        expect(sim:sql('SELECT COUNT(*) AS n FROM {{ident}}_whitelist')[1].n):is(0)
    end)

    it('lets staff in without an invitation', function()
        sim:allow('identifier.license2:aa', '{{name}}.staff')
        expect(join('Boss', { 'license2:aa' }).refused):is(nil)
    end)

    it('moves with an account that is joined to another', function()
        console('invite license2:01')
        join('Ann', { 'license2:01' }):drop()
        join('Ann', { 'license2:02' })
        console('invite account:2')
        console('linkaccount account:1 account:2')
        expect(join('Ann', { 'license2:01' }).refused):is(nil)
        expect(join('Ann', { 'license2:02' }).refused):is(nil)
    end)
end)
