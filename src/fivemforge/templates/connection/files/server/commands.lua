-- Commands of the staff, in the chat and in the server console. <who> is a server id, account:12, or an identifier such as discord:123.
local UNITS <const> = { m = 60, h = 3600, d = 86400, w = 604800 }

---@param src integer 0 = console
---@param text string
local function answer(src, text)
    if src == 0 then return print(text) end
    TriggerClientEvent('chat:addMessage', src, { color = { 255, 170, 0 }, args = { GetCurrentResourceName(), text } })
end

---@param src integer
---@return string
local function nameOf(src) return src == 0 and 'console' or GetPlayerName(src) or tostring(src) end

---@param text string 30m, 12h, 7d, 4w or perm
---@return integer? seconds nil = without an end
---@return boolean valid
local function duration(text)
    if text == 'perm' then return nil, true end
    local number, unit = text:match('^(%d+)([mhdw])$')
    number = math.tointeger(tonumber(number))
    if not number or number < 1 then return nil, false end
    return number * UNITS[unit], true
end

---@param ban Ban
---@return string
local function describe(ban)
    return ('#%d %s: %s'):format(ban.id, ban.expires and os.date('!%Y-%m-%d %H:%M UTC', ban.expires) or 'perm', ban.reason)
end

lib.addCommand('ban', {
    help = locale('help_ban'),
    restricted = Config.StaffGroup,
    params = {
        { name = 'who', help = locale('help_who') },
        { name = 'time', help = locale('help_time') },
        { name = 'reason', type = 'longString' },
    },
}, function(source, args)
    local seconds, valid = duration(args.time)
    if not valid then return answer(source, locale('bad_time', args.time)) end
    local account, src = Accounts.parse(args.who)
    if not account then return answer(source, locale('unknown', args.who)) end

    local id = Bans.add(account, seconds, args.reason, nameOf(source), src)
    answer(source, id and locale('banned', account, id) or locale('failed'))
end)

lib.addCommand('unban', {
    help = locale('help_unban'),
    restricted = Config.StaffGroup,
    params = { { name = 'number', type = 'number', help = locale('help_number') } },
}, function(source, args)
    local id = math.tointeger(args.number)
    answer(source, id and Bans.lift(id) and locale('unbanned', id) or locale('no_ban', args.number))
end)

lib.addCommand('account', {
    help = locale('help_account'),
    restricted = Config.StaffGroup,
    params = { { name = 'who', help = locale('help_who') } },
}, function(source, args)
    local account, src = Accounts.parse(args.who)
    if not account then return answer(source, locale('unknown', args.who)) end

    local name, ids = Accounts.describe(account)
    answer(source, ('account:%d %s%s'):format(account, name, src and (' [%d]'):format(src) or ''))
    for _, id in ipairs(ids) do answer(source, id) end
    for _, ban in ipairs(Bans.of(account)) do answer(source, describe(ban)) end
end)

lib.addCommand('linkaccount', {
    help = locale('help_link'),
    restricted = Config.StaffGroup,
    params = {
        { name = 'new', help = locale('help_link_new') },
        { name = 'old', help = locale('help_link_old') },
    },
}, function(source, args)
    local from, src = Accounts.parse(args.new)
    local to = Accounts.parse(args.old)
    if not from or not to or from == to then return answer(source, locale('unknown', from and args.old or args.new)) end
    if not Accounts.merge(from, to) then return answer(source, locale('failed')) end

    print(('%s: %s linked account:%d to account:%d'):format(GetCurrentResourceName(), nameOf(source), from, to))
    if src then DropPlayer(src, locale('linked_kick')) end
    answer(source, locale('linked', from, to))
end)
--@if access=list

---@param who string
---@return string? entry of the whitelist; an identifier nobody has shown yet is one too
---@return integer? account
local function entryOf(who)
    local account = Accounts.parse(who)
    return Accounts.isIdentifier(who) and who or account and 'account:' .. account or nil, account
end

lib.addCommand('invite', {
    help = locale('help_invite'),
    restricted = Config.StaffGroup,
    params = { { name = 'who', help = locale('help_who') } },
}, function(source, args)
    local entry = entryOf(args.who)
    if not entry then return answer(source, locale('unknown', args.who)) end
    answer(source, locale(Whitelist.add(entry, nameOf(source)) and 'invited' or 'invited_before', entry))
end)

lib.addCommand('uninvite', {
    help = locale('help_uninvite'),
    restricted = Config.StaffGroup,
    params = { { name = 'who', help = locale('help_who') } },
}, function(source, args)
    local entry, account = entryOf(args.who)
    if not entry then return answer(source, locale('unknown', args.who)) end
    answer(source, locale(Whitelist.remove(entry, account) > 0 and 'uninvited' or 'not_on_list', entry))
end)
--@end
--@if queue=yes

lib.addCommand('queue', { help = locale('help_queue'), restricted = Config.StaffGroup }, function(source)
    local rows = Queue.list()
    if #rows == 0 then return answer(source, locale('queue_empty')) end
    for i, row in ipairs(rows) do
        answer(source, ('%d. %s account:%s, %g, %d min'):format(i, row.name, row.account or '?', row.points, row.minutes))
    end
end)
--@end
