-- The panel for staff. The menu shows only what somebody may do, and every press is checked again.
Admin = {}

local config <const> = Config.Admin
local RIGHT <const> = '{{name}}.admin'
local BAN <const> = 'ban:'

local reports = {} ---@type { id: integer, src: integer, name: string, text: string, at: string }[]
local frozen = {} ---@type table<integer, boolean>
local count = 0

---@param src integer
---@param right string
---@return boolean
local function may(src, right) return IsPlayerAceAllowed(src, RIGHT) or IsPlayerAceAllowed(src, RIGHT .. '.' .. right) end

---@param src integer
---@return string
local function nameOf(src) return Framework.charName(src) or ('ID %d'):format(src) end

---Staff see the account too: it is what stands in the logs.
---@param src integer
---@return string
local function full(src) return ('%s [%d]'):format(nameOf(src), src) end

---@param src integer
---@param text string
function Admin.log(src, text)
    print(('[staff] %s (%s): %s'):format(full(src), GetPlayerName(src) or '?', text))
    TriggerEvent('{{name}}:admin', src, text)
end

---@param src integer
---@param text string
---@param kind string?
local function tell(src, text, kind) TriggerClientEvent('ox_lib:notify', src, { description = text, type = kind or 'inform' }) end

---@param src integer
---@param to integer
local function move(src, to)
    local at = GetEntityCoords(GetPlayerPed(to))
    SetPlayerRoutingBucket(src, GetPlayerRoutingBucket(to))
    SetEntityCoords(GetPlayerPed(src), at.x + 1.0, at.y, at.z, false, false, false, false)
end

---@param src integer
---@return string? licence
local function licenceOf(src) return GetPlayerIdentifierByType(src --[[@as string]], 'license2') or GetPlayerIdentifierByType(src --[[@as string]], 'license') end

---@param ban { till: integer, why: string }
---@return string
local function refusal(ban)
    if ban.till == 0 then return locale('admin_banned_ever', ban.why) end
    return locale('admin_banned', os.date('%Y-%m-%d %H:%M', ban.till), ban.why)
end

-- What can be done with one player: the word is the right, the row and the action. Returns what goes into the log, or nil.
local ACTIONS <const> = {
    { id = 'goto', run = function(src, to)
        move(src, to)
        return 'went to'
    end },
    { id = 'bring', run = function(src, to)
        move(to, src)
        return 'brought'
    end },
    { id = 'heal', run = function(_, to)
        TriggerClientEvent('{{name}}:adminHeal', to)
        return 'healed'
    end },
    { id = 'freeze', run = function(_, to)
        frozen[to] = not frozen[to] or nil
        FreezeEntityPosition(GetPlayerPed(to), frozen[to] == true)
        return frozen[to] and 'held' or 'let go'
    end },
    { id = 'money', ask = { max = config.mostMoney }, run = function(_, to, value)
        return Framework.addMoney(to, 'cash', value, 'staff') and ('gave $%d to'):format(value) or nil
    end },
    { id = 'item', ask = { text = true, max = 60 }, run = function(_, to, value)
        local item, number = value:match('^([%w_%-]+)%s*(%d*)$')
        number = Guard.int(tonumber(number) or 1, 1, config.mostItems)
        if not item or not number or not Framework.itemKnown(item) or not Framework.canCarry(to, item, number) then return nil end
        return Framework.addItem(to, item, number) and ('gave %dx %s to'):format(number, item) or nil
    end },
    { id = 'kick', ask = { text = true, max = 120, min = 3 }, tone = 'stop', run = function(_, to, value)
        SetTimeout(500, function() DropPlayer(to --[[@as string]], value) end)
        return ('kicked (%s)'):format(value)
    end },
    { id = 'ban', ask = { text = true, max = 120, min = 3 }, tone = 'stop', text = 'admin_ban_hint', run = function(src, to, value)
        local hours, why = value:match('^(%d+)%s+(.+)$')
        hours = Guard.int(tonumber(hours), 0, 100000)
        local licence = licenceOf(to)
        if not hours or not licence then return nil end
        local ban = { till = hours == 0 and 0 or os.time() + hours * 3600, why = why, name = nameOf(to), by = nameOf(src) }
        SetResourceKvp(BAN .. licence, json.encode(ban))
        SetTimeout(500, function() DropPlayer(to --[[@as string]], refusal(ban)) end)
        return ('banned for %s (%s)'):format(hours == 0 and 'ever' or hours .. ' h', why)
    end },
}

---@param licence string
---@return { till: integer, why: string, name: string }?
local function banOf(licence)
    local ban = json.decode(GetResourceKvpString(BAN .. licence) or 'null')
    if ban and ban.till ~= 0 and ban.till < os.time() then
        DeleteResourceKvp(BAN .. licence)
        return nil
    end
    return ban or nil
end

Gate.add('bans', function(player)
    for _, licence in ipairs({ player.ids.license2 or false, player.ids.license or false }) do
        local ban = licence and banOf(licence)
        if ban then return refusal(ban) end
    end
end)

---@return table<string, table>
local function bans()
    local list, handle = {}, StartFindKvp(BAN)
    local key = FindKvp(handle)
    while key do
        list[#list + 1] = key:sub(#BAN + 1)
        key = FindKvp(handle)
    end
    EndFindKvp(handle)
    local out = {}
    for _, licence in ipairs(list) do out[licence] = banOf(licence) end
    return out
end

---@param src integer
---@param tab string
---@return table
local function list(src, tab)
    local rows, tabs = {}, {}
    if may(src, 'players') then tabs[#tabs + 1] = { id = 'players', label = locale('admin_players') } end
    if may(src, 'reports') then tabs[#tabs + 1] = { id = 'reports', label = locale('admin_reports') } end
    if may(src, 'announce') or may(src, 'ban') then tabs[#tabs + 1] = { id = 'server', label = locale('admin_server') } end
    tab = tab or tabs[1] and tabs[1].id

    if tab == 'players' and may(src, 'players') then
        for _, player in ipairs(GetPlayers()) do
            local id = tonumber(player) --[[@as integer]]
            local job = Framework.charId(id) and Framework.job(id)
            rows[#rows + 1] = { id = 'p:' .. id, title = ('%d  %s'):format(id, nameOf(id)), text = job and ('%s, %s'):format(job.label, job.gradeLabel) or nil, plate = ('%d ms'):format(GetPlayerPing(player)), button = locale('admin_open') }
        end
    elseif tab == 'reports' and may(src, 'reports') then
        for i, report in ipairs(reports) do rows[i] = { id = 'r:' .. report.id, title = ('%s  %s'):format(report.at, report.name), text = report.text, button = locale('admin_open') } end
    elseif tab == 'server' then
        if may(src, 'announce') then rows[1] = { id = 'announce', title = locale('admin_announce'), button = locale('admin_announce'), ask = { text = true, max = 200, min = 3 } } end
        if may(src, 'ban') then
            for licence, ban in pairs(bans()) do rows[#rows + 1] = { id = 'u:' .. licence, title = ban.name, text = refusal(ban), button = locale('admin_unban') } end
        end
    end
    return { title = locale('admin_title'), tabs = tabs, tab = tab, rows = rows, empty = locale('admin_none') }
end

---@param src integer
---@param to integer
---@return table
local function person(src, to)
    local rows = { { id = 'players', button = locale('admin_back') } }
    for _, action in ipairs(ACTIONS) do
        if may(src, action.id) then
            local label = locale(action.id == 'freeze' and frozen[to] and 'admin_release' or 'admin_' .. action.id)
            rows[#rows + 1] = { id = ('do:%s:%d'):format(action.id, to), title = label, button = label, ask = action.ask, tone = action.tone, text = action.text and locale(action.text) or nil }
        end
    end
    return { title = full(to), rows = rows }
end

---@param src integer
---@param picked string
---@param value any
---@return table? window
---@return string? text
---@return boolean? good
local function choose(src, picked, value)
    if picked == 'players' or picked == 'reports' or picked == 'server' then return list(src, picked) end
    if picked == 'announce' and may(src, 'announce') then
        TriggerClientEvent('ox_lib:notify', -1, { title = locale('admin_title'), description = value, type = 'inform', duration = 12000 })
        Admin.log(src, 'told everybody: ' .. value)
        return list(src, 'server')
    end
    local licence = picked:match('^u:(.+)$')
    if licence and may(src, 'ban') then
        DeleteResourceKvp(BAN .. licence)
        Admin.log(src, 'lifted the ban of ' .. licence)
        return list(src, 'server'), locale('admin_done'), true
    end
    local report = tonumber(picked:match('^r:(%d+)$'))
    if report and may(src, 'reports') then
        for i, entry in ipairs(reports) do
            if entry.id == report then
                table.remove(reports, i)
                Admin.log(src, ('took the report of %s: %s'):format(entry.name, entry.text))
                return GetPlayerName(entry.src) and person(src, entry.src) or list(src, 'reports')
            end
        end
        return list(src, 'reports')
    end
    local what, id = picked:match('^do:(%a+):(%d+)$')
    local to = tonumber(id or picked:match('^p:(%d+)$')) --[[@as integer]]
    if not to or not GetPlayerName(to) then return list(src, 'players') end
    for _, action in ipairs(ACTIONS) do
        if action.id == what and may(src, what) then
            local name = full(to)
            local done = action.run(src, to, value)
            if done then Admin.log(src, ('%s %s'):format(done, name)) end
            return person(src, to), locale(done and 'admin_done' or 'admin_no'), done ~= nil
        end
    end
    return person(src, to)
end

RegisterCommand(config.command, function(src)
    if src == 0 then return end
    local first = list(src)
    if #first.tabs == 0 then return end
    Menu.show(src, first, function(_, picked, value) return choose(src, tostring(picked), value) end)
end, false)

if config.report then
    RegisterCommand(config.report, function(src)
        if src == 0 or not Guard.allow(src, 'report', 1 / 60, 2) then return end
        Menu.show(src, { title = locale('admin_reports'), text = locale('admin_report_ask'), rows = { { id = 'send', title = locale('admin_report_ask'), button = locale('admin_reports'), ask = { text = true, max = 200, min = 5 } } } }, function(_, _, text)
            count = count + 1
            reports[#reports + 1] = { id = count, src = src, name = full(src), text = text, at = os.date('%H:%M') --[[@as string]] }
            if #reports > 50 then table.remove(reports, 1) end
            for _, player in ipairs(GetPlayers()) do
                local id = tonumber(player) --[[@as integer]]
                if may(id, 'reports') then tell(id, locale('admin_report_new', full(src))) end
            end
            return nil, locale('admin_report_sent'), true
        end)
    end, false)
end

AddEventHandler('playerDropped', function() frozen[source] = nil end)
