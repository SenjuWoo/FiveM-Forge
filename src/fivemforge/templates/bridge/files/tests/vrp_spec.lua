-- A small vRP that answers like the real ones: two families, and two ways in which the proxy sends its answers.
local FAKE = [[
    local family, byEvent, src = ...
    local USER <const> = 7
    World = { cash = 500, bank = 500, items = {}, job = '', level = 2, duty = true }
    local function known(user) return user == USER end

    local classic = {
        getUserId = function(player) if player == src then return USER end end,
        getUserSource = function(user) if known(user) then return src end end,
        getMoney = function() return World.cash end,
        giveMoney = function(_, n) World.cash = World.cash + n end,
        tryPayment = function(_, n)
            if World.cash < n then return false end
            World.cash = World.cash - n
            return true
        end,
        getBankMoney = function() return World.bank end,
        giveBankMoney = function(_, n) World.bank = World.bank + n end,
        setBankMoney = function(_, n) World.bank = n end,
        getInventoryItemAmount = function(_, item) return World.items[item] or 0 end,
        giveInventoryItem = function(_, item, n) World.items[item] = (World.items[item] or 0) + n end,
        tryGetInventoryItem = function(_, item, n)
            if (World.items[item] or 0) < n then return false end
            World.items[item] = World.items[item] - n
            return true
        end,
        getInventoryMaxWeight = function() return 100 end,
        getInventoryWeight = function() return 0 end,
        getItemWeight = function() return 1 end,
        getUserGroupByType = function() return World.job end,
        addUserGroup = function(user, group)
            if group ~= 'miner' then return end
            World.job = group
            TriggerEvent('vRP:playerJoinGroup', user, group, 'job')
        end,
    }

    local creative = {
        Passport = function(player) return player == src and USER end,
        Identity = function(user) return known(user) and { Bank = World.bank } or nil end,
        GiveBank = function(_, n) World.bank = World.bank + n end,
        PaymentBank = function(_, n)
            if World.bank < n then return false end
            World.bank = World.bank - n
            return true
        end,
        ItemAmount = classic.getInventoryItemAmount,
        GenerateItem = classic.giveInventoryItem,
        TakeItem = classic.tryGetInventoryItem,
        CheckWeight = function(_, _, n) return n <= 1000 end,
        GetUserType = function() return World.job ~= '' and World.job or nil end,
        GetUserHierarchy = function() return World.level end,
        HasService = function() return World.duty end,
    }

    local vRP = family == 'classic' and classic or creative
    if family == 'creative' then World.items.dollars = 500 end
    AddEventHandler('vRP:proxy', function(name, args, back, id)
        local values = vRP[name] and { vRP[name](table.unpack(args)) } or {}
        if byEvent then TriggerEvent(('vRP:%s:proxy_res'):format(back), id, values) else back(values) end
    end)
]]

for _, family in ipairs({ 'classic', 'creative' }) do
    for _, byEvent in ipairs({ false, true }) do
        describe(('{{name}} on %s vRP, answers %s'):format(family, byEvent and 'as an event' or 'to a callback'), function()
            local sim, p
            local function call(name, ...) return sim:export('{{name}}', name, ...) end
            local function world(code, ...) return sim:eval('{{name}}', code, ...) end

            before_each(function()
                sim = Sim.new({
                    resources = { '{{name}}' }, -- without the framework that the other tests run with
                    setup = function(s)
                        s:mock('GetResourceState', function(name) return name == 'vrp' and 'started' or 'missing' end)
                        s:mock('LoadResourceFile', function() return byEvent and "TriggerEvent(name .. ':' .. from .. ':proxy_res', id, values)" or 'proxy_resolve' end)
                    end,
                })
                p = sim:join('Ann')
                sim:eval('{{name}}', FAKE, family, byEvent, p.id)
                sim:eval('{{name}}', 'TriggerEvent(...)', family == 'classic' and 'vRP:playerSpawn' or 'Connect', 7, p.id, true)
                sim:advance(200)
            end)

            it('knows the character until it leaves', function()
                expect(call('getFramework')):is('vrp')
                expect(call('charId', p.id)):is('7')
                expect(call('charId', 999)):is(nil)
                expect(call('getName', p.id)):is('Ann')
                expect((p:last('{{name}}:client:loaded'))):is('7')
                world('TriggerEvent(...)', family == 'classic' and 'vRP:playerLeave' or 'Disconnect', 7, p.id)
                sim:advance(200)
                expect(call('isLoaded', p.id)):is(false)
            end)
--@if money=yes

            it('moves money and never below zero', function()
                for _, account in ipairs({ 'cash', 'bank' }) do
                    expect(call('getMoney', p.id, account)):is(500)
                    expect(call('addMoney', p.id, account, 100, 'test')):is(true)
                    expect(call('removeMoney', p.id, account, 601, 'test')):is(false)
                    expect(call('removeMoney', p.id, account, -5, 'test')):is(false)
                    expect(call('removeMoney', p.id, account, 600, 'test')):is(true)
                    expect(call('getMoney', p.id, account)):is(0)
                end
                expect(call('addMoney', 999, 'bank', 5, 'test')):is(false)
            end)
--@end
--@if items=yes

            it('gives and takes items as a whole', function()
                expect(call('addItem', p.id, 'iron', 3)):is(true)
                expect(call('removeItem', p.id, 'iron', 4)):is(false)
                expect(call('removeItem', p.id, 'iron', 3)):is(true)
                expect(call('itemCount', p.id, 'iron')):is(0)
                expect(call('addItem', p.id, 'iron', 2000)):is(false)
            end)
--@end
--@if job=yes

            it('reads the job', function()
                expect(call('getJob', p.id)):is(nil)
                if family == 'classic' then
                    expect(call('setJob', p.id, 'nothing', 0)):is(false)
                    expect(call('setJob', p.id, 'miner', 0)):is(true)
                    sim:advance(200)
                    expect(p:last('{{name}}:client:job')):has({ name = 'miner', boss = false })
                else
                    world("World.job, World.level = 'miner', 1")
                    expect(call('getJob', p.id)):has({ name = 'miner', grade = 1, duty = true, boss = true })
                end
                expect(call('countOnDuty', 'miner')):is(1)
                world('World.duty = false')
                expect(call('countOnDuty', 'miner')):is(family == 'classic' and 1 or 0)
            end)
--@end
        end)
    end
end
