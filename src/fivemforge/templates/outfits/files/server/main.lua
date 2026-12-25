local FILE = 'data/outfits.json'
local SEX = { [`mp_m_freemode_01`] = 'male', [`mp_f_freemode_01`] = 'female' }

---@class Outfit
---@field id string
---@field label string
---@field grade integer lowest grade that may wear it
---@field male Look?
---@field female Look?

---@type table<string, Outfit[]> by job
local outfits = json.decode(LoadResourceFile(GetCurrentResourceName(), FILE) or '{}') or {}
local wearing = {} ---@type table<integer, { job: string, grade: integer }>

---@param src integer
---@return 'male'|'female'|nil
local function sexOf(src) return SEX[GetEntityModel(GetPlayerPed(src))] end

---The job of a player who stands at the locker of that job, else the reason why not.
---@param src integer
---@param index any
---@return table? job
---@return string? reason
local function atLocker(src, index)
    index = Guard.int(index, 1, #Config.Lockers)
    local locker = index and Config.Lockers[index]
    if not locker or not Guard.near(src, locker.coords, Config.Distance + 1.5) then return nil, 'too_far' end
    local job = Framework.job(src)
    if not job or job.name ~= locker.job then return nil, 'wrong_job' end
    return job
end

lib.callback.register('{{name}}:list', function(src, index)
    if not Guard.allow(src, 'list', 1, 5) then return nil, 'refused' end
    local job, reason = atLocker(src, index)
    if not job then return nil, reason end
    local sex = sexOf(src)
    if not sex then return nil, 'wrong_ped' end

    local list = {}
    for _, outfit in ipairs(outfits[job.name] or {}) do
        if outfit[sex] and outfit.grade <= job.grade then list[#list + 1] = { id = outfit.id, label = outfit.label } end
    end
    return list
end)

lib.callback.register('{{name}}:wear', function(src, index, id)
    if not Guard.allow(src, 'wear', 1, 5) then return nil, 'refused' end
    local job, reason = atLocker(src, index)
    if not job then return nil, reason end

    for _, outfit in ipairs(outfits[job.name] or {}) do
        if outfit.id == id and outfit.grade <= job.grade then
            local look = outfit[sexOf(src) or '']
            if not look then return nil, 'wrong_ped' end
            wearing[src] = { job = job.name, grade = outfit.grade }
            return look
        end
    end
    return nil, 'refused'
end)

RegisterNetEvent('{{name}}:off', function() wearing[source] = nil end)

Framework.onJobChange(function(src, job)
    local worn = wearing[src]
    if not worn or (job and job.name == worn.job and job.grade >= worn.grade) then return end
    wearing[src] = nil
    TriggerClientEvent('{{name}}:undress', src)
end)

AddEventHandler('playerDropped', function() wearing[source] = nil end)

local COMPONENTS = { [1] = true, [3] = true, [4] = true, [5] = true, [6] = true, [7] = true, [8] = true, [9] = true, [10] = true, [11] = true }
local PROPS = { [0] = true, [1] = true, [2] = true, [6] = true, [7] = true }

---The pieces of a look a client sent, copied field by field, or nil when anything in it is odd.
---@param rows any
---@param allowed table<integer, boolean>
---@return Piece[]?
local function pieces(rows, allowed)
    if type(rows) ~= 'table' or #rows > 12 then return nil end
    local out = {}
    for i = 1, #rows do
        local row = rows[i]
        if type(row) ~= 'table' then return nil end
        local slot, index, texture = Guard.int(row.slot, 0, 11), Guard.int(row.index, -1, 511), Guard.int(row.texture, 0, 255)
        if not slot or not allowed[slot] or not index or not texture then return nil end
        if type(row.collection) ~= 'string' or #row.collection > 64 or row.collection:find('[^%w_]') then return nil end
        out[i] = { slot = slot, collection = row.collection, index = index, texture = texture }
    end
    return out
end

lib.addCommand('saveoutfit', {
    help = locale('save_help'),
    restricted = 'group.admin',
    params = {
        { name = 'job', type = 'string', help = locale('save_job') },
        { name = 'id', type = 'string', help = locale('save_id') },
        { name = 'grade', type = 'number', help = locale('save_grade') },
        { name = 'label', type = 'longString', help = locale('save_label') },
    },
}, function(src, args)
    if src == 0 then return print('saveoutfit is for a player: it stores what that player wears') end
    local function tell(key, kind) TriggerClientEvent('ox_lib:notify', src, { description = locale(key), type = kind }) end
    local sex = sexOf(src)
    if not sex then return tell('wrong_ped', 'error') end

    local sent = lib.callback.await('{{name}}:read', src)
    local components = type(sent) == 'table' and pieces(sent.components, COMPONENTS)
    local props = type(sent) == 'table' and pieces(sent.props, PROPS)
    if not components or not props then return tell('refused', 'error') end

    local list, found = outfits[args.job] or {}, nil
    outfits[args.job] = list
    for _, outfit in ipairs(list) do
        if outfit.id == args.id then found = outfit end
    end
    if not found then
        found = { id = args.id }
        list[#list + 1] = found
    end
    found.label, found.grade, found[sex] = args.label, args.grade, { components = components, props = props }
    SaveResourceFile(GetCurrentResourceName(), FILE, json.encode(outfits, { indent = true }), -1)
    tell('saved', 'success')
end)
