-- Trade with somebody who may move. Which place he has follows from the clock, so it is the same after a restart.
local REACH <const> = 4.0
local dealers = {} ---@type table<string, table>

---@param dealer table
---@return integer
local function placeOf(dealer)
    if not dealer.moves or #dealer.places < 2 then return 1 end
    local turn = os.time() // (dealer.moves * 3600)
    return (turn * 7 + #dealer.id) % #dealer.places + 1
end

---@param id string
---@param item string
---@return string
local function good(id, item) return id .. ':' .. item end

---@param item string
---@return string
local function pretty(item) return (item:gsub('_', ' '):gsub('^%l', string.upper)) end

for _, dealer in ipairs(Config.Dealer) do
    dealers[dealer.id] = dealer
    GlobalState['{{ident}}_dealer:' .. dealer.id] = placeOf(dealer)
    for item, price in pairs((Config.Trade[dealer.id] or {}).buys or {}) do Price.add(good(dealer.id, item), price) end
end

---@param src integer
---@param id string
---@param tab 'sell'|'buy'
---@return table
local function window(src, id, tab)
    local trade, rows = Config.Trade[id], {}
    if tab == 'sell' then
        for item in pairs(trade.buys or {}) do
            local have = Framework.itemCount(src, item)
            if have > 0 then
                rows[#rows + 1] = {
                    id = 'sell:' .. item, title = pretty(item), text = locale('dealer_have', have), plate = ('$%d'):format(Price.of(good(id, item))),
                    button = locale('dealer_sell'), ask = { max = math.min(have, Config.TradeMost) },
                }
            end
        end
    else
        for item, price in pairs(trade.sells or {}) do
            if Framework.itemKnown(item) then
                rows[#rows + 1] = { id = 'buy:' .. item, title = pretty(item), plate = ('$%d'):format(price), button = locale('dealer_buy'), ask = { max = Config.TradeMost } }
            end
        end
    end
    table.sort(rows, function(a, b) return a.title < b.title end)
    return {
        title = dealers[id].name, text = locale(trade.text), rows = rows, tab = tab, empty = locale('dealer_nothing'),
        tabs = next(trade.sells or {}) and { { id = 'sell', label = locale('dealer_sell') }, { id = 'buy', label = locale('dealer_buy') } } or nil,
    }
end

---@param src integer
---@param id string
---@param item string
---@param count integer
---@return string? text
---@return boolean? done
local function sell(src, id, item, count)
    local trade, name = Config.Trade[id], good(id, item)
    if not Framework.removeItem(src, item, count) then return nil end
    local money = Price.sell(name, count) -- the price falls before the payment, which can wait
    local ok, text = false, nil
    if money then ok, text = Reward.give(src, { cash = money }, 'dealer') end
    if not ok then
        if money then Price.undo(name, count) end
        Framework.returnItem(src, item, count)
        return text, false
    end
    Activity.done(src, 'trade')
    if Dispatch and math.random() * 100 < (trade.alert or 0) then
        Dispatch.alert({ title = locale('dealer_alert'), code = '10-66', coords = GetEntityCoords(GetPlayerPed(src)) })
    end
    return locale('dealer_paid', text), true
end

RegisterNetEvent('{{name}}:dealer', function(id)
    local src = source
    local dealer, trade = dealers[id], Config.Trade[id]
    if not dealer or not trade or not Guard.allow(src, 'dealer', 1, 3) or not Framework.charId(src) then return end
    local at = dealer.places[placeOf(dealer)].xyz
    if not Guard.near(src, at, REACH) then return end
    local ok, why = Can.check(src, trade.needs)
    if not ok then return TriggerClientEvent('ox_lib:notify', src, { description = why, type = 'error' }) end

    local wares = {} -- what a player can pick here, by the name of its row
    for item in pairs(trade.buys or {}) do wares['sell:' .. item] = { item = item } end
    for item, price in pairs(trade.sells or {}) do wares['buy:' .. item] = { item = item, price = price } end

    local tab = 'sell'
    Menu.show(src, window(src, id, tab), function(_, picked, count)
        if picked == 'sell' or picked == 'buy' then
            tab = picked
            return window(src, id, tab)
        end
        local ware = wares[picked]
        if not ware or math.type(count) ~= 'integer' or count < 1 or count > Config.TradeMost then return true end
        local text, done
        if not ware.price then
            text, done = sell(src, id, ware.item, count)
        else
            local price = { cash = ware.price * count }
            done, text = Reward.take(src, price, 'dealer')
            if done then
                done, text = Reward.give(src, { items = { [ware.item] = count } }, 'dealer')
                if done then text = locale('dealer_bought', text) else Reward.refund(src, price, 'dealer') end
            end
        end
        return window(src, id, tab), text, done
    end, { coords = at, distance = REACH })
end)

CreateThread(function()
    while true do
        Wait(60000)
        for id, dealer in pairs(dealers) do
            local key, place = '{{ident}}_dealer:' .. id, placeOf(dealer)
            if GlobalState[key] ~= place then GlobalState[key] = place end
        end
    end
end)

Activity.offer('trade')
local lists = {}
for _, trade in pairs(Config.Trade) do
    lists[#lists + 1] = { items = trade.buys }
    lists[#lists + 1] = { items = trade.sells }
end
Reward.expect('dealer', lists)
