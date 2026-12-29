describe('menu', function()
    local sim, p

    before_each(function()
        sim = Town.new()
        p = Town.person(sim, 'Ann')
        sim:advance(300)
        sim:eval(RESOURCE, [[
            Picked = {}
            function Open(src, at)
                Menu.show(src, { title = 'Shop', tabs = { { id = 'b', label = 'B' } }, rows = {
                    { id = 'axe', title = 'Axe', ask = { max = 5 } }, { id = 'off', title = 'Off', off = 'No' }, { id = 'read', title = 'Read', button = false },
                    { id = 'name', title = 'Name', ask = { text = true, max = 5 } }, { id = 'end', button = 'Bye' }, { id = 'bad', button = 'Bad' },
                } }, function(_, id, value)
                    Picked[#Picked + 1] = id .. ':' .. tostring(value)
                    if id == 'bad' then error('broken') end
                    if id == 'end' then return nil, 'Goodbye' end
                    return true
                end, at)
            end
        ]])
        sim:eval(RESOURCE, 'Open(...)', p.id)
        sim:advance(200)
    end)

    local function picked() return sim:eval(RESOURCE, 'return Picked') end

    it('shows what the server said, and closes when it says so', function()
        expect((p:nuiFocus())):is(true)
        expect(Screen.menu(p).title):is('Shop')
        Screen.pick(p, 'end')
        expect((p:nuiFocus())):is(false)
        expect(Town.notice(p)):is('Goodbye')
        Screen.pick(p, 'axe', 1)
        expect(picked()):equals({ 'end:nil' })
    end)

    it('takes only what it offered, within the limits', function()
        for _, wrong in ipairs({ { 'nothing' }, { 'off' }, { 'read' }, { 'axe' }, { 'axe', 6 }, { 'axe', 0 }, { 'axe', 0 / 0 }, { 'axe', '2' }, { 'name', 'toolong' }, { 'name', '   ' }, { 'name', 5 }, { {} } }) do
            Screen.pick(p, wrong[1], wrong[2])
        end
        expect(picked()):equals({})
        Screen.pick(p, 'axe', 5)
        Screen.pick(p, 'name', ' Bo ')
        Screen.pick(p, 'b')
        expect(picked()):equals({ 'axe:5', 'name:Bo', 'b:nil' })
    end)

    it('ignores another menu, a flood, and a player who walked away', function()
        local token = (p:last('{{name}}:menu'))
        p:emit('{{name}}:menuPick', token - 1, 'axe', 1)
        for _ = 1, 50 do p:emit('{{name}}:menuPick', token, 'axe', 1) end
        sim:advance(300)
        expect(#picked()):below(25)
        sim:advance(3000)
        sim:eval(RESOURCE, 'Open(..., { coords = vector3(0.0, 0.0, 70.0) })', p.id)
        sim:advance(200)
        p:setCoords(50.0, 0.0, 70.0)
        local before = #picked()
        Screen.pick(p, 'axe', 1)
        expect(picked()):count(before)
        expect((p:nuiFocus())):is(false)
    end)

    it('closes when the script behind it breaks', function()
        Screen.pick(p, 'bad')
        expect((p:nuiFocus())):is(false)
    end)
end)
