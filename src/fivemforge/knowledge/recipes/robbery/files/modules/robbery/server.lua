-- A place is closed, open for a while, then rests. Who emptied which spot is known here only.
local open = {} ---@type table<string, { till: integer, taken: table<integer, boolean> }>
local busy = {} ---@type table<string, true>

---@param id string
---@param key string
---@return any
local function rule(id, key)
    local own = Config.RobberyRules.places[id]
    if own and own[key] ~= nil then return own[key] end
    return Config.RobberyRules[key]
end

---@param src integer
---@param text string
---@param kind string
local function tell(src, text, kind) TriggerClientEvent('ox_lib:notify', src, { description = text, type = kind }) end

---@param id string
local function publish(id)
    local now, taken = open[id], {}
    for i = 1, #Config.Robbery[id].spots do taken[i] = now and now.taken[i] or false end
    GlobalState['{{ident}}_robbery:' .. id] = now and taken or nil
end

---@param id string
---@return boolean ok
---@return string? why
local function free(id)
    local left = math.max(Cooldown.left('robbery:' .. id), Cooldown.left('robbery'))
    if left > 0 then return false, locale('robbery_rest', Cooldown.text(left)) end
    local officers = 0
    for _, job in ipairs(rule(id, 'jobs')) do officers = officers + Framework.onDuty(job) end
    if officers < rule(id, 'police') then return false, locale('robbery_police') end
    return true
end

RegisterNetEvent('{{name}}:robberyOpen', function(id)
    local src = source
    local place = type(id) == 'string' and Config.Robbery[id]
    if not place or open[id] or busy[id] or Work.busy(src) or not Guard.allow(src, 'robbery', 1, 2) or not Guard.near(src, place.open, 3.5) then return end
    local ok, why = free(id)
    if ok then ok, why = Can.check(src, rule(id, 'needs')) end
    if not ok then return tell(src, why --[[@as string]], 'error') end

    busy[id] = true
    ok = Work.run(src, { seconds = rule(id, 'seconds'), label = locale('robbery_open'), coords = place.open, distance = 3.5, scenario = 'PROP_HUMAN_BUM_BIN', game = rule(id, 'game') or nil })
    busy[id] = nil
    local tool = (rule(id, 'needs') or {}).item
    if type(tool) == 'string' and math.random() * 100 < rule(id, 'breaks') then Framework.removeItem(src, tool, 1) end
    if not ok or not free(id) or open[id] then return end

    local seconds = rule(id, 'open')
    open[id] = { till = os.time() + seconds, taken = {} }
    Cooldown.start('robbery:' .. id, seconds + rule(id, 'rest'))
    Cooldown.start('robbery', rule(id, 'pause'))
    publish(id)
    tell(src, locale('robbery_started', Cooldown.text(seconds)), 'inform')
    Dispatch.alert({ title = locale('robbery_alert', place.label), code = '10-90', coords = place.open, urgent = true })
    SetTimeout(seconds * 1000, function()
        open[id] = nil
        publish(id)
    end)
end)

RegisterNetEvent('{{name}}:robberyTake', function(id, index)
    local src = source
    local place, now = type(id) == 'string' and Config.Robbery[id], open[id]
    local spot = place and now and type(index) == 'number' and place.spots[index]
    if not spot or now.taken[index] or Work.busy(src) or not Guard.allow(src, 'robbery', 1, 2) or not Guard.near(src, spot, 3.0) then return end
    now.taken[index] = true -- the spot is his while he works on it
    publish(id)
    local ok, text = Work.run(src, { seconds = rule(id, 'empty'), label = locale('robbery_take'), coords = spot, distance = 3.0, scenario = 'PROP_HUMAN_BUM_BIN' }), nil
    if ok and open[id] == now then ok, text = Reward.give(src, rule(id, 'reward'), 'robbery') else ok = false end
    if text then tell(src, ok and locale('robbery_got', text) or text, ok and 'success' or 'error') end
    if ok then
        Activity.done(src, 'robbery')
    elseif open[id] == now then
        now.taken[index] = nil
        publish(id)
    end
end)

Activity.offer('robbery')
local lists = { Config.RobberyRules.reward }
for id in pairs(Config.Robbery) do
    publish(id)
    lists[#lists + 1] = rule(id, 'reward')
end
local tool = (Config.RobberyRules.needs or {}).item
if type(tool) == 'string' then lists[#lists + 1] = { items = { [tool] = 1 } } end
Reward.expect('robbery', lists)
