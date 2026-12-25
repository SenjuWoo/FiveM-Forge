local function answer(source, ok, reason)
    local text = ok and locale('done') or locale('failed', reason)
    if source == 0 then return print(text) end
    TriggerClientEvent('ox_lib:notify', source, { description = text, type = ok and 'success' or 'error' })
end

lib.addCommand('setgroup', {
    help = locale('help_setgroup'),
    restricted = Config.AdminGroup,
    params = {
        { name = 'target', type = 'playerId' },
        { name = 'group', type = 'string' },
        { name = 'grade', type = 'number', help = locale('help_grade') },
    },
}, function(source, args)
    local character = Session.character(args.target)
    if not character then return answer(source, false, 'not_loaded') end
    answer(source, Groups.set(character.id, args.group, math.tointeger(args.grade) or -1))
end)

lib.addCommand('addmoney', {
    help = locale('help_addmoney'),
    restricted = Config.AdminGroup,
    params = {
        { name = 'target', type = 'playerId' },
        { name = 'account', type = 'string' },
        { name = 'amount', type = 'number' },
    },
}, function(source, args)
    local character = Session.character(args.target)
    if not character then return answer(source, false, 'not_loaded') end

    local reason = ('command of %s'):format(source == 0 and 'the console' or GetPlayerName(source))
    answer(source, Money.transfer(nil, { character = character.id, account = args.account }, args.amount, reason, nil, '{{name}}'))
end)

lib.addCommand('linkuser', {
    help = locale('help_linkuser'),
    restricted = Config.AdminGroup,
    params = {
        { name = 'target', type = 'playerId' },
        { name = 'identifier', type = 'string', help = locale('help_identifier') },
    },
}, function(source, args) answer(source, Users.link(args.target, args.identifier)) end)

lib.addCommand('logout', {
    help = locale('help_logout'),
    restricted = Config.AdminGroup,
    params = { { name = 'target', type = 'playerId', optional = true } },
}, function(source, args)
    answer(source, Session.logout(args.target or source))
end)
