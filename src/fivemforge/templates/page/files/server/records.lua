-- Keeps the files and decides who may do what. Everything a client sends is checked against Config.Sections.
-- Saved in this resource's own key-value store, one entry for each file; replace `store` when you have a database.
local sections = {} ---@type table<string, { config: table, files: table<integer, table>, last: integer }>

local store = {
    ---@param section string
    ---@param file table
    save = function(section, file) SetResourceKvp(('file:%s:%d'):format(section, file.id), json.encode(file)) end,
    ---@param section string
    ---@param id integer
    delete = function(section, id) DeleteResourceKvp(('file:%s:%d'):format(section, id)) end,
    ---@param section string
    ---@return table<integer, table>
    ---@return integer last the highest number that was ever given
    load = function(section)
        local files, last, prefix = {}, GetResourceKvpInt('last:' .. section), ('file:%s:'):format(section)
        local handle = StartFindKvp(prefix)
        local key = FindKvp(handle)
        while key do
            local file = json.decode(GetResourceKvpString(key))
            files[file.id] = file
            key = FindKvp(handle)
        end
        EndFindKvp(handle)
        return files, last
    end,
}

for _, config in ipairs(Config.Sections) do
    local files, last = store.load(config.id)
    sections[config.id] = { config = config, files = files, last = last }
end

---@param src integer
---@return string? name what this player signs with, nil without access
---@return boolean delete
local function access(src)
--@if framework=standalone
    if not Config.Everybody and not IsPlayerAceAllowed(tostring(src), Config.Permission) then return nil, false end
    return GetPlayerName(src), Config.Everybody or IsPlayerAceAllowed(tostring(src), '{{name}}.delete')
--@else
    local job = Framework.job(src)
    local least = job and Config.Jobs[job.name]
    if not least or job.grade < least or Config.Duty and not job.duty then return nil, false end
    return Framework.charName(src), job.grade >= Config.DeleteGrade
--@end
end

---@param section table
---@return integer
local function count(section)
    local want, sum = section.config.count, 0
    for _, file in pairs(section.files) do
        if not want or file.values[want.field] == want.value then sum = sum + 1 end
    end
    return sum
end

---Keeps only fields that exist, with values of the right kind.
---@param section table
---@param values any
---@return table? clean
---@return string? problem a key in locales/
---@return string? field
local function clean(section, values)
    if type(values) ~= 'table' then return nil, 'refused' end
    local out = {}
    for _, field in ipairs(section.config.fields) do
        local value = values[field.id]
        if value == '' then value = nil end
        if value == nil then
            if field.required then return nil, 'missing', field.id end
        elseif field.type == 'number' then
            value = Guard.int(value, 0, field.max or 1000000000)
            if not value then return nil, 'not_a_number', field.id end
        elseif type(value) ~= 'string' or #value > (field.max or 200) * 4 or utf8.len(value) == nil or utf8.len(value) > (field.max or 200) then
            return nil, 'too_long', field.id
        elseif field.type == 'date' and not value:match('^%d%d%d%d%-%d%d%-%d%d$') then
            return nil, 'refused', field.id
        elseif field.type == 'picture' and not value:match('^https://[%w%.%-]+/[^%s"\'<>]*$') then
            return nil, 'no_picture', field.id
        elseif field.type == 'choice' then
            local known = false
            for _, option in ipairs(field.options) do known = known or option.id == value end
            if not known then return nil, 'refused', field.id end
        end
        out[field.id] = value
    end
    return out
end

local ACTIONS = {}

function ACTIONS.start(_, me, delete)
    local counts = {}
    for id, section in pairs(sections) do counts[id] = count(section) end
    return { me = me, delete = delete, counts = counts }
end

---The newest hundred files with these words in any field.
function ACTIONS.list(data)
    local section = sections[data.section]
    if not section then return { problem = 'refused' } end

    local words = type(data.query) == 'string' and data.query:sub(1, 60):lower() or ''
    local found = {}
    for _, file in pairs(section.files) do
        local match = words == ''
        for _, value in pairs(file.values) do match = match or tostring(value):lower():find(words, 1, true) ~= nil end
        if match then found[#found + 1] = file end
    end
    table.sort(found, function(a, b) return a.changed > b.changed or a.changed == b.changed and a.id > b.id end)

    local rows = {}
    for i = 1, math.min(#found, 100) do
        local row = { id = found[i].id, changed = found[i].changed }
        for _, field in ipairs(section.config.fields) do
            if field.list then row[field.id] = found[i].values[field.id] end
        end
        rows[i] = row
    end
    return { rows = rows, found = #found, count = count(section) }
end

function ACTIONS.read(data)
    local section = sections[data.section]
    local file = section and section.files[data.id]
    return file or { problem = 'gone' }
end

function ACTIONS.write(data, me)
    local section = sections[data.section]
    if not section then return { problem = 'refused' } end
    local values, problem, field = clean(section, data.values)
    if not values then return { problem = problem, field = field } end

    local file
    if data.id then
        file = section.files[data.id]
        if not file then return { problem = 'gone' } end
        if file.version ~= data.version then return { problem = 'changed_meanwhile' } end -- somebody else saved it in the meantime
    else
        local many = 0
        for _ in pairs(section.files) do many = many + 1 end
        if many >= Config.MaxFiles then return { problem = 'full' } end
        section.last = section.last + 1
        SetResourceKvpInt('last:' .. section.config.id, section.last)
        file = { id = section.last, version = 0, by = me, created = os.time() }
        section.files[file.id] = file
    end
    file.values, file.version, file.changed, file.changedBy = values, file.version + 1, os.time(), me
    store.save(section.config.id, file)
    TriggerEvent('{{name}}:written', section.config.id, file) -- for your other server scripts
    return file
end

function ACTIONS.delete(data, _, delete)
    local section = sections[data.section]
    if not section or not delete then return { problem = 'not_allowed' } end
    if not section.files[data.id] then return { problem = 'gone' } end
    section.files[data.id] = nil
    store.delete(section.config.id, data.id)
    return { ok = true }
end

RegisterNetEvent('{{name}}:ask', function(id, what, data)
    local src = source
    if math.type(id) ~= 'integer' or type(what) ~= 'string' or not ACTIONS[what] then return end
    if not Guard.allow(src, 'ask', 4, 12) then return TriggerClientEvent('{{name}}:answer', src, id, { problem = 'slow_down' }) end

    local me, delete = access(src) -- asked every time: somebody may have lost the job a minute ago
    if not me then return TriggerClientEvent('{{name}}:answer', src, id, { refused = true, problem = 'no_access' }) end
    TriggerClientEvent('{{name}}:answer', src, id, ACTIONS[what](type(data) == 'table' and data or {}, me, delete))
end)

---A file written by another script: exports['{{name}}']:add('vehicles', { plate = '46EEK572', status = 'stolen' }, 'Camera 12')
exports('add', function(section, values, by)
    local answer = ACTIONS.write({ section = section, values = values }, by or GetInvokingResource() or '{{name}}')
    return answer.id, answer.problem
end)
