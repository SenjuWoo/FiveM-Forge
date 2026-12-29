-- Orders: paid at once, ready after Config.Seconds, taken when there is room for all of it.
local goods = {} ---@type table<string, table>
for _, good in ipairs(Config.Goods) do goods[good.item] = good end

---@param src integer
---@return table[] orders the newest first
local function orders(src) return App.load('orders:' .. App.id(src)) end

---@param src integer
---@param list table[]
---@return table what the page shows
local function view(src, list)
    local now, shown = os.time(), {}
    for i, order in ipairs(list) do
        shown[i] = { id = order.id, lines = order.lines, total = order.total, left = math.max(0, order.ready - now) }
    end
    return { balance = Framework.getMoney(src, Config.Account), orders = shown }
end

function App.actions.start(src) return view(src, orders(src)) end

function App.actions.buy(src, data)
    local lines, total, seen = {}, Config.Fee, {}
    if type(data.lines) ~= 'table' or #data.lines < 1 or #data.lines > #Config.Goods then return { problem = 'not_now' } end
    for i, line in ipairs(data.lines) do
        local good = type(line) == 'table' and type(line.item) == 'string' and goods[line.item]
        local count = good and Guard.int(line.count, 1, Config.Most)
        if not good or not count or seen[line.item] then return { problem = 'not_now' } end
        seen[line.item] = true
        lines[i] = { item = good.item, count = count }
        total = total + good.price * count
    end

    local id = App.id(src) ---@cast id string
    local ran, answer = Guard.exclusive('orders:' .. id, function()
        local list = orders(src)
        if #list >= Config.Open then return { problem = 'too_many' } end
        if not Framework.removeMoney(src, Config.Account, total, '{{name}}') then return { problem = 'no_money' } end
        local newest = list[1] and list[1].id or 0
        table.insert(list, 1, { id = math.max(newest + 1, os.time()), lines = lines, total = total, ready = os.time() + Config.Seconds })
        App.save('orders:' .. id, list)
        SetTimeout(Config.Seconds * 1000, function()
            local there = App.online(id)
            if there then App.push(there, 'ready', view(there, orders(there)), locale('arrived')) end
        end)
        return view(src, list)
    end)
    return ran and answer or { problem = 'slow_down' }
end

function App.actions.take(src, data)
    local id, wanted = App.id(src), Guard.int(data.id, 1, 1 << 40)
    local ran, answer = Guard.exclusive('orders:' .. id, function()
        local list = orders(src)
        for i, order in ipairs(list) do
            if order.id == wanted then
                if order.ready > os.time() then return { problem = 'not_there_yet' } end
                for _, line in ipairs(order.lines) do
                    if not Framework.canCarry(src, line.item, line.count) then return { problem = 'no_room' } end
                end
                -- What does not fit after all stays in the order.
                local rest = {}
                for _, line in ipairs(order.lines) do
                    if not Framework.addItem(src, line.item, line.count) then rest[#rest + 1] = line end
                end
                if #rest > 0 then order.lines = rest else table.remove(list, i) end
                App.save('orders:' .. id, list)
                local answer = view(src, list)
                if #rest > 0 then answer.problem = 'no_room' end
                return answer
            end
        end
        return { problem = 'not_now' }
    end)
    return ran and answer or { problem = 'slow_down' }
end
