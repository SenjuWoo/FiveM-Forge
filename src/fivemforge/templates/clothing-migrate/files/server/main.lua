local BACKUP = [[
    CREATE TABLE IF NOT EXISTS clothing_migrate_backup (
        id INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
        run VARCHAR(20) NOT NULL,
        source VARCHAR(64) NOT NULL,
        field VARCHAR(64) NOT NULL,
        row_key VARCHAR(100) NOT NULL,
        old LONGTEXT NOT NULL,
        KEY run (run)
    )
]]
local busy = false

---The configured tables with the columns this database really has.
local function tables()
    local columns = {}
    local rows = MySQL.query.await('SELECT TABLE_NAME AS t, COLUMN_NAME AS c FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()')
    for _, row in ipairs(rows) do columns[row.t .. '.' .. row.c] = true end

    local found = {}
    for _, source in ipairs(Config.Tables) do
        local names = {}
        for _, column in ipairs(source.columns) do
            if columns[source.name .. '.' .. column] then names[#names + 1] = column end
        end
        if #names > 0 and columns[source.name .. '.' .. source.key] then
            local model = source.model and columns[source.name .. '.' .. source.model] and source.model or nil
            found[#found + 1] = { name = source.name, key = source.key, model = model, columns = names }
        end
    end
    return found
end

---Goes through every saved look and calls write(source, column, key, old, new) for those that change.
---@param convert Convert
---@param write fun(source: table, column: string, key: any, old: string, new: string)?
local function walk(convert, write)
    local lost = {}
    local function onLost(model, slot, number, collection)
        local why = collection and ('collection "%s" is not loaded any more'):format(collection) or ('number %d belongs to nothing'):format(number)
        local text = ('%s %s: %s'):format(model, slot, why)
        lost[text] = (lost[text] or 0) + 1
    end

    for _, source in ipairs(tables()) do
        local count, changed, unread, last = 0, 0, 0, nil
        local model = source.model and ('`%s` AS m,'):format(source.model) or ''
        local fields = ('`%s` AS k, %s `%s`'):format(source.key, model, table.concat(source.columns, '`, `'))
        repeat
            local from = last and ('WHERE `%s` > ?'):format(source.key) or ''
            local rows = MySQL.query.await(('SELECT %s FROM `%s` %s ORDER BY `%s` LIMIT 500'):format(fields, source.name, from, source.key), { last })
            for _, row in ipairs(rows) do
                last, count = row.k, count + 1
                for _, column in ipairs(source.columns) do
                    local old = row[column]
                    if old and old ~= '' then
                        local ok, look = pcall(json.decode, old)
                        if not ok or type(look) ~= 'table' then
                            unread = unread + 1
                        elseif Looks.convert(look, row.m, convert, onLost) then
                            changed = changed + 1
                            if write then write(source, column, row.k, old, json.encode(look)) end
                        end
                    end
                end
            end
        until #rows < 500
        local odd = unread > 0 and (', %d are no readable JSON and stay as they are'):format(unread) or ''
        print(('%s: %d rows, %d looks change%s'):format(source.name, count, changed, odd))
    end

    local texts = {}
    for text, times in pairs(lost) do texts[#texts + 1] = ('  %d x %s'):format(times, text) end
    table.sort(texts)
    if #texts > 0 then print(('^3%d kinds of pieces have no new number and stay as they are:^7'):format(#texts)) end
    for i = 1, math.min(#texts, 20) do print(texts[i]) end
end

---@return Convert?
local function converter()
    local before, after = Numbers.load('before'), Numbers.load('after')
    if not before or not after then
        print(('data/%s.json is missing. In the game: /{{command}} learn %s'):format(before and 'after' or 'before', before and 'after' or 'before'))
        return nil
    end
    local moved = Numbers.load('remap')
    return Numbers.converter(before, after, moved and moved.rows or {})
end

local function preview()
    local convert = converter()
    if not convert then return end
    walk(convert)
    print('Nothing was written. To write it: {{command}} apply')
end

local function apply()
    local convert = converter()
    if not convert then return end
    MySQL.query.await(BACKUP)

    local run, queries = os.date('%Y%m%d-%H%M%S'), {}
    walk(convert, function(source, column, key, old, new)
        queries[#queries + 1] = {
            query = 'INSERT INTO clothing_migrate_backup (run, source, field, row_key, old) VALUES (?, ?, ?, ?, ?)',
            values = { run, source.name, column, key, old },
        }
        queries[#queries + 1] = { query = ('UPDATE `%s` SET `%s` = ? WHERE `%s` = ?'):format(source.name, column, source.key), values = { new, key } }
    end)
    if #queries == 0 then return print('Nothing to change') end
    if not MySQL.transaction.await(queries) then return print('^1The database refused the change; nothing was written.^7') end

    -- The saved numbers are those of `after` now, so it becomes the `before` of the next change.
    Numbers.save('undo-' .. run, { before = Numbers.load('before'), remap = Numbers.load('remap') })
    Numbers.save('before', Numbers.load('after'))
    Numbers.save('remap', { rows = {} })
    print(('^2%d looks written.^7 To undo it: {{command}} undo %s'):format(#queries // 2, run))
end

---@param run string?
local function undo(run)
    local state = run and run:find('^[%d-]+$') and Numbers.load('undo-' .. run)
    if not state then return print('Which run? It is the number `{{command}} apply` printed, for example: {{command}} undo 20261224-201500') end

    local keys, queries = {}, {}
    for _, source in ipairs(tables()) do keys[source.name] = source.key end
    for _, row in ipairs(MySQL.query.await('SELECT source, field, row_key, old FROM clothing_migrate_backup WHERE run = ?', { run })) do
        if not keys[row.source] then return print(('^1Table %s is not in config/server.lua any more; nothing was written.^7'):format(row.source)) end
        queries[#queries + 1] = {
            query = ('UPDATE `%s` SET `%s` = ? WHERE `%s` = ?'):format(row.source, row.field, keys[row.source]),
            values = { row.old, row.row_key },
        }
    end
    local looks = #queries
    if looks == 0 then return print('This run is undone already') end
    queries[#queries + 1] = { query = 'DELETE FROM clothing_migrate_backup WHERE run = ?', values = { run } }
    if not MySQL.transaction.await(queries) then return print('^1The database refused the change; nothing was written.^7') end

    Numbers.save('before', state.before)
    Numbers.save('remap', state.remap or { rows = {} })
    print(('^2%d looks are as they were before the run.^7'):format(looks))
end

---@param src integer
---@param when string?
local function learn(src, when)
    local function tell(text, kind) TriggerClientEvent('ox_lib:notify', src, { description = text, type = kind }) end
    if when ~= 'before' and when ~= 'after' then
        return tell('learn before: the clothes are still right. learn after: packs or game changed', 'error')
    end

    local numbers, count = Numbers.clean(lib.callback.await('{{name}}:numbers', src))
    if not numbers then return tell('This client could not read its clothes. Update FiveM and try again', 'error') end
    Numbers.save(when, numbers)
    tell(('Learned %d collections as "%s"'):format(count, when), 'success')
end

---Prints the new number of an old one, for numbers in config files.
---@param text string
local function number(text)
    local ped, slot, old = text:match('^([mf])%s+([%a_]+)%s+(%d+)$')
    if not ped then return print('For example: {{command}} number m jbib 630') end
    local convert = converter()
    if not convert then return end
    local new, collection, index = convert(('mp_%s_freemode_01'):format(ped), slot, math.tointeger(tonumber(old)))
    print(new and ('%s -> %d (collection "%s", index %d)'):format(old, new, collection, index) or old .. ' has no new number')
end

local HELP = '{{command}} learn before | learn after (in the game), preview | apply | undo <run> | number <m|f> <slot> <number> (server console)'

lib.addCommand('{{command}}', {
    help = HELP,
    restricted = 'group.admin',
    params = {
        { name = 'action', type = 'string', help = 'learn, preview, apply, undo, number', optional = true },
        { name = 'value', type = 'longString', help = 'before or after, or the run to undo', optional = true },
    },
}, function(src, args)
    if src > 0 then
        if args.action == 'learn' then return learn(src, args.value) end
        return TriggerClientEvent('ox_lib:notify', src, { description = HELP, type = 'info' })
    end
    if args.action == 'preview' then return preview() end
    if args.action == 'number' then return number(args.value or '') end
    if args.action ~= 'apply' and args.action ~= 'undo' then return print(HELP) end
    if #GetPlayers() > 0 then return print('Somebody is connected: a script could save the old numbers again. Try it with an empty server.') end
    if busy then return print('Still working on it') end

    busy = true
    local ok, err = pcall(args.action == 'apply' and apply or undo, args.value)
    busy = false
    if not ok then print(('^1%s^7'):format(err)) end
end)

AddEventHandler('playerConnecting', function(_, refuse)
    if not busy then return end
    refuse('The clothes in the database are being converted. Try again in a minute.')
    CancelEvent()
end)
