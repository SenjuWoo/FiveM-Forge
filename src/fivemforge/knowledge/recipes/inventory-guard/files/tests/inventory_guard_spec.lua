describe('inventory guard', function()
    local sim, p
    local HERE <const>, FAR <const> = vector3(10.0, 10.0, 70.0), vector3(500.0, 10.0, 70.0)
--@if framework=qbcore

    before_each(function()
        sim = Sim.new({ items = { 'water' } })
        p = sim:join('Ann'):login({ cash = 100 }):setCoords(HERE)
        sim:advance(1000)
        sim:export('qb-inventory', 'CreateShop', { name = 'kiosk', label = 'Kiosk', items = {
            { name = 'water', price = 10, amount = 50 }, { name = 'weapon_pistol', price = 50, amount = 5 },
        } })
    end)

    local function buy(amount)
        p:callback('qb-inventory:server:attemptPurchase', { item = { name = 'water', slot = 1 }, amount = amount or 1, shop = 'shop-kiosk' })
        return p:items('water')
    end
    local function visit() sim:export('qb-inventory', 'OpenShop', p.id, 'kiosk') end

    it('sells whole things only', function()
        visit()
        expect(buy(0.1)):is(0)
        expect(buy(2)):is(2)
        expect(p:money('cash')):is(80)
    end)

    it('writes on an item what the shop says', function()
        visit()
        for slot, name in ipairs({ 'water', 'weapon_pistol' }) do
            p:callback('qb-inventory:server:attemptPurchase',
                { item = { name = name, slot = slot, info = { worth = 99999, serie = 'FORGED', quality = 5000 } }, amount = 1, shop = 'shop-kiosk' })
        end
        expect(sim:export('qb-inventory', 'GetItemByName', p.id, 'water').info):equals({})
        local info = sim:export('qb-inventory', 'GetItemByName', p.id, 'weapon_pistol').info
        expect(info.quality):is(100)
        expect(info.worth):falsy()
        expect(info.serie):matches('^%x+$')
    end)
--@else
    local PLACE <const> = 'vec3(10.0, 10.0, 70.0)'
    local SHOPS <const> = ([[return { Kiosk = {
        name = 'Kiosk', inventory = { { name = 'water', price = 10 } },
        locations = { %s }, targets = { { loc = %s, minZ = 69.0, maxZ = 71.0 } },
    } }]]):format(PLACE, PLACE)
    local BENCHES <const> = ([[return { { name = 'bench', points = { %s }, zones = { { coords = %s, size = vec3(1.0, 1.0, 1.0) } },
        items = { { name = 'lockpick', ingredients = { scrapmetal = 1 }, duration = 5000 } } } }]]):format(PLACE, PLACE)

    before_each(function()
        sim = Sim.new({ items = { 'scrapmetal', 'lockpick', 'phone', 'water' }, files = {
            ['ox_inventory/data/shops.lua'] = function() return SHOPS end,
            ['ox_inventory/data/crafting.lua'] = function() return BENCHES end,
            ['{{name}}/server/inventory_guard.lua'] = function(text) return (text:gsub('TOOLS <const> = {}', "TOOLS <const> = { lockpick = 'phone' }", 1)) end,
        } })
        p = sim:join('Ann'):login({ items = { money = 100, scrapmetal = 5, phone = 1 } }):setCoords(HERE)
        sim:advance(1000)
    end)

    local function buy()
        p:callback('ox_inventory:buyItem', { toType = 'player', count = 1, fromSlot = 1, toSlot = 20 })
        return p:items('water')
    end
    local function visit() p:callback('ox_inventory:openShop', { type = 'Kiosk', id = 1 }) end
    local function craft(wait)
        p:flood(1, 'ox_inventory:craftItem', 'bench', 1, 1, 21)
        sim:advance(wait or 6000)
        return p:items('lockpick')
    end

    it('takes the time of the recipe, whatever the client says', function()
        p:eval('ox_inventory', 'lib.progressCircle = function() return true end') -- a client that skips the progress circle
        expect(craft(100)):is(1)
        expect(craft(100)):is(1)
        sim:advance(5000)
        expect(craft(100)):is(2)
        expect(p:items('scrapmetal')):is(3)
    end)

    it('needs the tool and leaves it', function()
        sim:export('ox_inventory', 'RemoveItem', p.id, 'phone', 1)
        expect(craft()):is(0)
        p:give('phone')
        expect(craft()):is(1)
        expect(p:items('phone')):is(1)
    end)
--@end

    it('sells where the shop was opened', function()
        expect(buy()):is(0)
        visit()
        expect(buy()):is(1)
        p:setCoords(FAR)
        expect(buy()):is(1)
        p:setCoords(HERE)
        expect(buy()):is(2)
    end)
end)
