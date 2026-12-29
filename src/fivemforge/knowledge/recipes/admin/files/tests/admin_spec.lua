describe('the staff panel', function()
    local sim, boss, mod, p

    before_each(function()
        sim = Town.new({ items = { 'test_item' } })
        boss, mod, p = Town.person(sim, 'Boss'), Town.person(sim, 'Mod'), Town.person(sim, 'Ann')
        boss:allow('{{name}}.admin')
        for _, right in ipairs({ 'players', 'kick', 'reports' }) do mod:allow('{{name}}.admin.' .. right) end
        sim:advance(500)
    end)
    local function open(who)
        who:command('staff')
        sim:advance(400)
    end

    it('opens for staff only', function()
        open(p)
        expect(Screen.menu(p)):is(nil)
        open(boss)
        expect(#Screen.menu(boss).tabs):is(3)
        open(mod)
        expect(#Screen.menu(mod).tabs):is(2)
    end)

    it('gives money and items to somebody', function()
        open(boss)
        Screen.pick(boss, 'p:' .. p.id)
        Screen.pick(boss, 'do:money:' .. p.id, 500)
        Screen.pick(boss, 'do:item:' .. p.id, 'test_item 3')
        Screen.pick(boss, 'do:item:' .. p.id, 'nothing_known 3')
        expect(Town.money(p, 'cash')):is(500)
        expect(Town.has(p, 'test_item')):is(3)
    end)

    it('lets nobody do more than his rights', function()
        open(mod)
        Screen.pick(mod, 'p:' .. p.id)
        expect(Screen.row(mod, 'do:money:' .. p.id)):is(nil)
        Screen.pick(mod, 'do:money:' .. p.id, 500)
        Screen.pick(mod, 'do:ban:' .. p.id, '0 test')
        sim:advance(1000)
        expect(Town.money(p, 'cash')):is(0)
        expect(sim:eval(RESOURCE, 'return GetPlayerName(...) ~= nil', p.id)):is(true)
    end)

    it('bans, and lifts it again', function()
        open(boss)
        Screen.pick(boss, 'p:' .. p.id)
        Screen.pick(boss, 'do:ban:' .. p.id, '24 cheating')
        sim:advance(1500)
        expect(sim:eval(RESOURCE, 'return GetPlayerName(...)', p.id)):is(nil)
        Screen.pick(boss, 'players')
        Screen.pick(boss, 'server')
        local row
        for _, entry in ipairs(Screen.menu(boss).rows) do
            if tostring(entry.id):find('^u:') then row = entry end
        end
        expect(row.text):has('cheating')
        Screen.pick(boss, row.id)
        for _, entry in ipairs(Screen.menu(boss).rows) do expect(tostring(entry.id)).never:has('u:') end
    end)

    it('brings reports to the team', function()
        p:command('report')
        sim:advance(400)
        Screen.pick(p, 'send', 'Somebody shoots at everyone')
        expect(Town.notice(mod)):has(Town.name(p))
        open(mod)
        Screen.pick(mod, 'reports')
        expect(Screen.menu(mod).rows[1].text):has('shoots')
    end)
end)
