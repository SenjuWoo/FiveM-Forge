-- What stands in the app. A page is the table of Menu.show, and every press is checked against what was shown last.
--   Phone.tab('news', 'News', function(src) return { title = 'News', rows = rows } end, function(src, id, value) return nil, 'text', true end)
Phone = {}

local config <const> = Config.PhoneApp
local tabs = {} ---@type { id: string, label: string, show: (fun(src: integer): MenuData?), pick: Pick? }[]
local open = {} ---@type table<integer, { tab: table, data: MenuData, busy: boolean? }>

---@param id string
---@param label string a text or a key from locales/
---@param show fun(src: integer): MenuData?
---@param pick Pick? returns the next page or nil for the same one again, then a text for the player, then true for good news
function Phone.tab(id, label, show, pick) tabs[#tabs + 1] = { id = id, label = label, show = show, pick = pick } end

---@param src integer
---@param tab table
---@param data MenuData?
---@param note string?
---@param good boolean?
---@return table?
local function page(src, tab, data, note, good)
    data = data or tab.show(src)
    if not data then return nil end
    open[src] = { tab = tab, data = data }
    local bar = {}
    for i, entry in ipairs(tabs) do bar[i] = { id = entry.id, label = locale(entry.label) } end
    return {
        page = tab.id, pages = bar, title = data.title, text = data.text, tabs = data.tabs, tab = data.tab, rows = data.rows,
        empty = data.empty or locale('phone_empty'), choose = locale('phone_choose'), note = note, good = good == true,
    }
end

---@param src integer
---@return boolean
---@return string? why
local function may(src)
    if not Framework.charId(src) then return false end
    return Can.check(src, config.needs)
end

lib.callback.register('{{name}}:phone', function(src, id)
    if not Guard.allow(src, 'phone', 2, 6) then return nil end
    local ok, why = may(src)
    if not ok then return { title = config.name, text = why, rows = {}, pages = {}, empty = '' } end
    local wanted = tabs[1]
    for _, tab in ipairs(tabs) do
        if tab.id == id then wanted = tab end
    end
    return wanted and page(src, wanted)
end)

lib.callback.register('{{name}}:phonePick', function(src, id, value)
    local mine = open[src]
    if not mine or mine.busy or not mine.tab.pick or not Guard.allow(src, 'phonePick', 2, 6) or not may(src) then return nil end
    local ok, clean = Menu.allowed(mine.data, id, value)
    if not ok then return nil end
    mine.busy = true
    local done, data, text, good = pcall(mine.tab.pick, src, id, clean)
    mine.busy = nil
    if not done then print(('^1phone %s: %s^7'):format(mine.tab.id, data)) end
    return page(src, mine.tab, done and type(data) == 'table' and data or nil, done and text or nil, good)
end)

AddEventHandler('playerDropped', function() open[source] = nil end)

-- ---- small ads

if config.ads then
    local rules <const> = config.ads --[[@as table]]
    local ads = json.decode(GetResourceKvpString('ads') or '[]') or {} ---@type { n: integer, owner: string, name: string, text: string, at: integer }[]
    local last = 0
    for _, ad in ipairs(ads) do last = math.max(last, ad.n) end

    local function tidy()
        for i = #ads, 1, -1 do
            if os.time() - ads[i].at > rules.hours * 3600 then table.remove(ads, i) end
        end
    end

    Phone.tab('ads', 'phone_ads', function(src)
        tidy()
        local me, rows, mine = Framework.charId(src), {}, 0
        for i = #ads, 1, -1 do
            local ad = ads[i]
            local own = ad.owner == me
            mine = mine + (own and 1 or 0)
            rows[#rows + 1] = { id = own and 'drop:' .. ad.n or nil, title = ad.name, text = ad.text, button = own and locale('phone_ad_drop') or false, tone = own and 'stop' or nil }
        end
        if mine < rules.most then
            table.insert(rows, 1, { id = 'new', title = locale('phone_ad_new'), button = locale('phone_ad_post'), tone = 'go', ask = { text = true, min = 5, max = rules.letters } })
        end
        return { title = locale('phone_ads'), rows = rows }
    end, function(src, id, value)
        local me = Framework.charId(src) --[[@as string]]
        if id == 'new' then
            last = last + 1
            ads[#ads + 1] = { n = last, owner = me, name = Framework.charName(src) or ('ID %d'):format(src), text = value, at = os.time() }
        else
            for i, ad in ipairs(ads) do
                if 'drop:' .. ad.n == id and ad.owner == me then table.remove(ads, i) break end
            end
        end
        SetResourceKvp('ads', json.encode(ads))
        return nil, locale(id == 'new' and 'phone_ad_posted' or 'phone_ad_gone'), true
    end)
end

if Skills then Phone.tab('skills', 'phone_skills', Skills.window) end
if Daily then
    local spans = {} ---@type table<integer, string>
    Phone.tab('daily', 'phone_daily', function(src) return Daily.window(src, spans[src] or 'day') end, function(src, id)
        if id == 'day' or id == 'week' then
            spans[src] = id
            return nil
        end
        local text, good = Daily.collect(src, spans[src] or 'day', id)
        return nil, text, good
    end)
end

if config.command then
    RegisterCommand(config.command, function(src)
        if src ~= 0 then TriggerClientEvent('{{name}}:phoneOpen', src) end
    end, false)
end

-- ---- gksphone takes its apps on the server

local function tellGks()
    CreateThread(function()
        Wait(1000)
        if GetResourceState('gksphone') ~= 'started' then return end
        local origin = 'https://cfx-nui-' .. GetCurrentResourceName() .. '/'
        local labels = {}
        for _, language in ipairs({ 'en', 'de', 'es', 'fr', 'nl', 'tr' }) do labels[language] = config.name end
        local ok, why = pcall(function()
            exports.gksphone:AddCustomApp({
                name = config.id, icons = origin .. config.icon, categori = 'mix', appurl = origin .. 'web/phone/index.html', url = '/customapp',
                blockedjobs = {}, allowjob = {}, signal = true, show = config.installed, labelLangs = labels,
            })
        end)
        if not ok then print(('^3gksphone did not take the app: %s^7'):format(why)) end
    end)
end
AddEventHandler('onResourceStart', function(name)
    if name == 'gksphone' or name == GetCurrentResourceName() then tellGks() end
end)
