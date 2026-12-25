-- Which networked vehicles, peds and props the scripts of clients create. `entitywatch` in the console prints the list.

local REFUSE <const> = false -- true: clients may create only the models in ALLOWED. Read the list of a normal evening first
local ALLOWED <const> = {} ---@type table<integer, true> { [`prop_cs_burger_01`] = true }

local TYPES <const> = { 'ped', 'vehicle', 'prop' }
local ROWS <const> = 500 -- different models to remember; a cheater can send any number

---@type table<integer, { type: string, count: integer, script: string, last: string }> by model
local seen = {}
local rows, unlisted = 0, 0

---Traffic and pedestrians are the game's own: population types 1 to 5. Props always have type 0.
---@param entity integer
---@return boolean
local function byScript(entity)
    return GetEntityType(entity) == 3 or GetEntityPopulationType(entity) > 5
end

---@param entity integer
---@param model integer
local function remember(entity, model)
    local row = seen[model]
    if not row then
        if rows == ROWS then
            unlisted = unlisted + 1
            return
        end
        row = { type = TYPES[GetEntityType(entity)] or 'unknown', count = 0, script = '', last = '' }
        seen[model] = row
        rows = rows + 1
    end
    row.count = row.count + 1
    row.script = GetEntityScript(entity) or 'unknown'
    row.last = GetPlayerName(NetworkGetEntityOwner(entity)) or 'unknown'
end

AddEventHandler('entityCreating', function(entity)
    if not byScript(entity) then return end

    local model = GetEntityModel(entity)
    if ALLOWED[model] then return end

    remember(entity, model)
    if REFUSE then CancelEvent() end
end)

RegisterCommand('entitywatch', function(src)
    local list = {}
    for model, row in pairs(seen) do
        list[#list + 1] = { count = row.count, text = ('%6d  %-7s  0x%08X  script %s, last by %s'):format(row.count, row.type, model & 0xFFFFFFFF, row.script, row.last) }
    end
    table.sort(list, function(a, b) return a.count > b.count end)

    print(('%d models created by clients, %d more not listed%s'):format(rows, unlisted, src ~= 0 and (' (asked by %s)'):format(GetPlayerName(src)) or ''))
    for _, row in ipairs(list) do print(row.text) end
end, true)
