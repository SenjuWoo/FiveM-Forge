-- What a drawable number stands for. Numbers run through all collections in a row, so every added pack and every game update moves
-- the ones behind it.
Numbers = {}

---@alias Slots table<string, { first: integer, count: integer }>
---@alias NumberTable table<string, { name: string, slots: Slots }[]> by ped model

local resource = GetCurrentResourceName()

---@param name string
---@return table?
function Numbers.load(name) return json.decode(LoadResourceFile(resource, ('data/%s.json'):format(name)) or 'null') end

---@param name string
---@param value table
function Numbers.save(name, value) SaveResourceFile(resource, ('data/%s.json'):format(name), json.encode(value), -1) end

---The table a client sent, or nil when it is not one.
---@param sent any
---@return NumberTable?
---@return integer collections
function Numbers.clean(sent)
    local out, total = {}, 0
    if type(sent) ~= 'table' then return nil, 0 end
    for _, model in ipairs({ 'mp_m_freemode_01', 'mp_f_freemode_01' }) do
        if type(sent[model]) ~= 'table' or #sent[model] == 0 then return nil, 0 end
        out[model] = {}
        for i, collection in ipairs(sent[model]) do
            local slots = {}
            if type(collection) ~= 'table' or type(collection.slots) ~= 'table' then return nil, 0 end
            for slot, run in pairs(collection.slots) do
                if math.type(run.first) ~= 'integer' or math.type(run.count) ~= 'integer' or run.first < 0 then return nil, 0 end
                slots[slot] = { first = run.first, count = run.count }
            end
            out[model][i] = { name = tostring(collection.name):lower(), slots = slots }
            total = total + 1
        end
    end
    return out, total
end

---@param before NumberTable
---@param after NumberTable
---@param moved { ped: string, from: string, slot: string, first: integer, count: integer, to: string, at: integer }[]
---@return fun(model: string, slot: string, number: integer, collection: string?, index: integer?): integer?, string?, integer? change
function Numbers.converter(before, after, moved)
    local moves = {}
    for _, row in ipairs(moved) do
        local key = ('%s %s %s'):format(row.ped, row.slot, row.from:lower())
        moves[key] = moves[key] or {}
        table.insert(moves[key], row)
    end

    local function place(model, slot, number)
        for _, collection in ipairs(before[model]) do
            local run = collection.slots[slot]
            if run and number >= run.first and number < run.first + run.count then return collection.name, number - run.first end
        end
    end

    local function number(model, slot, name, index)
        for _, collection in ipairs(after[model]) do
            local run = collection.slots[slot]
            if run and collection.name == name then return index < run.count and run.first + index or nil end
        end
    end

    local function convert(model, slot, old, name, index)
        if not name then name, index = place(model, slot, old) end
        if not name then return nil, nil, nil end
        name = name:lower()
        for _, row in ipairs(moves[('%s %s %s'):format(model, slot, name)] or {}) do
            if index >= row.first and index < row.first + row.count then
                name, index = row.to:lower(), row.at + index - row.first
                break
            end
        end
        return number(model, slot, name, index), name, index
    end

    local known = {} -- the same few thousand questions come up again in every row
    return function(model, slot, old, name, index)
        local key = ('%s %s %s %s %s'):format(model, slot, old, name or '?', index or '?')
        local got = known[key]
        if not got then
            got = table.pack(convert(model, slot, old, name, index))
            known[key] = got
        end
        return got[1], got[2], got[3]
    end
end
