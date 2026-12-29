-- Places that run empty and come back. Clients follow the list of empty ones and offer nothing there.
local EMPTY <const> = '{{name}}:empty'

local stock = {} ---@type table<string, { left: integer, back: integer? }>
local empty = {} ---@type table<string, true>

local function publish() GlobalState[EMPTY] = empty end

---@param key string
---@param yield table
---@return { left: integer, back: integer? }
local function at(key, yield)
    stock[key] = stock[key] or { left = yield.times or 1 }
    return stock[key]
end

---@param key string
---@param yield table
local function runsOut(key, yield)
    local mine = stock[key]
    mine.back = os.time() + (yield.back or 60)
    empty[key] = true
    publish()
    SetTimeout((yield.back or 60) * 1000, function()
        stock[key], empty[key] = nil, nil
        publish()
    end)
end

---@param src integer
---@param text string
---@param kind string
local function tell(src, text, kind) TriggerClientEvent('ox_lib:notify', src, { description = text, type = kind }) end

RegisterNetEvent('{{name}}:gather', function(kind, index)
    local src = source
    local place, yield = Config.Gather.list[kind], Config.Gather.yield[kind]
    local spot = place and yield and type(index) == 'number' and place.spots[index]
    if not spot or Work.busy(src) or not Guard.allow(src, 'gather', 1, 2) or not Guard.near(src, spot, place.radius + 1.5) then return end

    local key = ('%s:%d'):format(kind, index)
    local mine = at(key, yield)
    if mine.left < 1 then
        if mine.back then tell(src, locale('gather_empty', ('%d s'):format(math.max(1, mine.back - os.time()))), 'inform') end
        return
    end
    if place.tool and Framework.itemCount(src, place.tool) < 1 then return tell(src, locale('gather_tool', (place.tool:gsub('_', ' '))), 'error') end
    local ok, why = Can.check(src, yield.needs)
    if not ok then return tell(src, why --[[@as string]], 'error') end

    mine.left = mine.left - 1 -- taken now, so that two people do not work on the last piece
    ok = Work.run(src, {
        seconds = place.seconds, label = locale(place.label), coords = spot, distance = place.radius + 1.5,
        anim = place.anim, scenario = place.scenario, prop = place.prop, game = yield.game or nil,
    })
    local text
    if ok then
        ok, text = Reward.give(src, yield.reward, kind)
        if not ok then tell(src, text, 'error') end
    end
    if not ok then
        mine.left = mine.left + 1
        return
    end
    tell(src, locale('gather_got', text), 'success')
    if mine.left == 0 and not mine.back then runsOut(key, yield) end
    if place.tool and math.random() * 100 < (yield.breaks or 0) and Framework.removeItem(src, place.tool, 1) then tell(src, locale('gather_broken'), 'inform') end
    Activity.done(src, kind)
end)

publish()
local lists = {}
for kind, yield in pairs(Config.Gather.yield) do
    lists[#lists + 1] = yield.reward
    local tool = Config.Gather.list[kind] and Config.Gather.list[kind].tool
    if tool then lists[#lists + 1] = { items = { [tool] = 1 } } end
    Activity.offer(kind)
end
Reward.expect('gathering', lists)
