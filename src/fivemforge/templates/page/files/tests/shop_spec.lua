local SHOP = 'strawberry'
local sim, player, goods

---@param account 'cash'|'bank'
local function balance(account)
--@if framework=standalone
    return sim:eval('{{name}}', 'Framework.getMoney(...)', player.id, account)
--@else
    return player:money(account)
--@end
end

---@param item string
local function owned(item)
--@if framework=standalone
    return sim:export('{{name}}', 'itemCount', player.id, item)
--@else
    return player:items(item)
--@end
end

---Sends a purchase the way a modified client can.
local function buy(...)
    local before = #player:received('{{name}}:result')
    player:emit('{{name}}:buy', ...)
    sim:advance(1500)
    if #player:received('{{name}}:result') > before then return player:last('{{name}}:result') end
end

before_each(function()
--@if framework=auto
    sim = Sim.new{ items = { 'burger', 'mustard' } } -- the first goods of config/shop.lua, which ESX and QBCore do not know
--@else
    sim = Sim.new()
--@end
--@if framework=standalone
    player = sim:join('Ann'):login()
--@else
    player = sim:join('Ann'):login():setMoney('cash', 500):setMoney('bank', 2500)
--@end
    player:nui('ready')
    player:setCoords(sim:eval('{{name}}', 'Config.Shops[...].coords', SHOP))
    goods = sim:eval('{{name}}', 'Config.Goods')
    sim:advance(1000)
end)

describe('a purchase', function()
    it('works from the counter to the bag', function()
        player:key('E')
        sim:advance(500)
        local shown = player:nuiMessages('open', '{{name}}')[1].data
        expect(shown.balance):equals({ cash = 500, bank = 2500 })
        expect(player:nuiFocus()):is(true)

        player:nui('buy', { account = 'cash', lines = { { item = goods[1].item, count = 2 }, { item = goods[2].item, count = 1 } } })
        sim:advance(500)
        local total = goods[1].price * 2 + goods[2].price
        expect(player:last('{{name}}:result')):has({ ok = true, text = 'bought', total = total })
        expect(balance('cash')):is(500 - total)
        expect(owned(goods[1].item)):is(2)
        expect(owned(goods[2].item)):is(1)
    end)

    it('takes nothing when the money is short', function()
        table.sort(goods, function(a, b) return a.price > b.price end)
        local line = { item = goods[1].item, count = 500 // goods[1].price + 1 }
        expect(buy(SHOP, 'cash', { line })):has({ ok = false, text = 'no_money' })
        expect(balance('cash')):is(500)
        expect(owned(line.item)):is(0)
    end)
end)

describe('the server', function()
    before_each(function() player:unload('{{name}}') end) -- only what the test sends arrives

    it('refuses baskets no honest page can send', function()
        local item = goods[1].item
        for _, lines in ipairs({
            {}, 'all', 7, { 'x' }, { { item = item } }, { { item = 'WEAPON_RPG', count = 1 } }, { { item = item, count = -5 } }, { { item = item, count = 0.5 } },
            { { item = item, count = 0 / 0 } }, { { item = item, count = 1e9 } }, { { item = item, count = 1 }, { item = item, count = 1 } }, { { item = item, count = '3' } },
        }) do
            expect(buy(SHOP, 'cash', lines)):has({ ok = false, text = 'refused' })
        end
        expect(buy(SHOP, 'crypto', { { item = item, count = 1 } })):has({ text = 'refused' })
        expect(buy('nowhere', 'cash', { { item = item, count = 1 } })):has({ text = 'refused' })
        expect(balance('cash')):is(500)
        expect(owned(item)):is(0)
    end)

    it('sells nothing to somebody who is far away', function()
        player:setCoords(0.0, 0.0, 70.0)
        sim:advance(1000)
        expect(buy(SHOP, 'cash', { { item = goods[1].item, count = 1 } })):has({ ok = false, text = 'refused' })
        player:emit('{{name}}:open', SHOP)
        sim:advance(500)
        expect(#player:received('{{name}}:open')):is(0)
    end)

    it('answers a flood without selling more than was paid for', function()
        player:flood(40, '{{name}}:buy', SHOP, 'cash', { { item = goods[1].item, count = 1 } })
        sim:advance(1000)
        expect(owned(goods[1].item)):below(5)
        expect(balance('cash')):is(500 - owned(goods[1].item) * goods[1].price)
    end)
end)

describe('the page', function()
    it('closes when the player is moved away', function()
        player:key('E')
        sim:advance(500)
        player:setCoords(0.0, 0.0, 70.0)
        sim:advance(1000)
        expect(player:nuiFocus()):is(false)
    end)
end)
