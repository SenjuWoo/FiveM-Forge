describe('a price that follows the market', function()
    local sim

    before_each(function()
        sim = Sim.new({ files = {
            ['{{name}}/server/market_price.lua'] = function(text) return (text:gsub('hours = %d+', 'hours = 0.01')) end, -- 36 seconds
        } })
        sim:advance(1000) -- the rest of the resource has started too, before a restart
    end)

    ---@param call string
    local function price(call) return sim:eval('{{name}}', 'Price.' .. call) end

    it('falls with every piece, never below its floor', function()
        expect(price("of('trout')")):is(40)
        expect(price("sell('trout', 1)")):is(40)
        expect(price("of('trout')")):is(39)
        price("sell('trout', 1000)")
        expect(price("of('trout')")):is(16)
    end)

    it('pays the same for one large sale as for many small ones, but for the cents', function()
        local together, single = price("quote('gold_ring', 10)"), 0
        for _ = 1, 10 do single = single + price("sell('gold_ring', 1)") end
        expect(single):near(together, 10)
    end)

    it('comes back with time and outlives a restart', function()
        price("sell('trout', 50)")
        local low = price("of('trout')")
        sim:restart('{{name}}')
        expect(price("of('trout')")):is(low)
        sim:advance(36000) -- half of the 50 pieces are forgotten: 40 * 0.99 ^ 25
        expect(price("of('trout')")):is(31)
        sim:advance(360000)
        expect(price("of('trout')")):is(39)
    end)

    it('goes back when a sale fell through', function()
        price("sell('trout', 20)")
        price("undo('trout', 20)")
        expect(price("of('trout')")):is(40)
    end)

    it('takes goods from other scripts', function()
        price("add('copper', { price = 10, fall = 0.5, floor = 0.1, hours = 1 })")
        expect(price("sell('copper', 1)")):is(10)
        expect(price("of('copper')")):is(5)
    end)

    it('knows no price for a wrong name or count', function()
        for _, what in ipairs({ "'nothing', 1", "'trout', 0", "'trout', -5", "'trout', 1.5", "'trout', 1001", "'trout', '5'", 'nil, nil' }) do
            expect(price(('sell(%s)'):format(what))):is(nil)
        end
    end)
end)
